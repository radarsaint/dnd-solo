"""The Module Map overlay: one whole-book Map, projected onto each compiled room (Box 1 -> Box 3).

docs/rebuild/MODULE_MAP.md is the contract. A Module Map says, once per book, who is where,
what they want and know, what sets them off, which clues open which ways, which clocks run
and how the book ends. The existing engines (agenda, claims, story brief, attitudes, triggers,
combat morale, timed procedures, world response) read per-room JSON; this module projects the
Map into that JSON, so on a prepared book those engines run without changes.

Where the Map lives: ``<db>.adventure/module_map.json``, beside the prepared book's
``source.txt`` and ``index.json``. Attach one with

    python3 -m runtime.kit_agent adventure map --db kit.sqlite --module-map map.json

or add ``--module-map map.json`` to ``adventure import``, ``ingest``, ``prepare`` or ``compile``.
Attaching checks the Map against the pinned source (schema, every quote at its offset, every
cross-reference, every location projects and mounts), copies it there, and overlays the rooms
already compiled. From then on ``kit_adventure.compile_location`` projects it onto every room it
compiles (the next room compiles on arrival, so play needs no host step). A Map pinned to
another source (``book.source_sha256``) is never used.

The projection runs AFTER the draft validator (I1): the compiled room stays the authority on
text, areas, exits and facts; the Map adds to it, rebinds actors and replaces the compiler's
guessed triggers. A projected room carries ``_module_map`` (I2): the per-room host situation
reading (kit_situation) and the opening skim's actor pruning and trigger deferral
(kit_skim._stamp_beat) are skipped for it, and world response is on by default (E5).

Session scope (E1): the agenda (clocks, pacing), NPC attitudes, the claims the player has
learned and Kit's open threads live in ``state['book']`` (a session key) and follow the
player from room to room. Each room sees only what it carries: an attitude only for an actor
in that room, a learned claim only when that room has the claim, and a thread only if it names
no unrevealed secret of the room it was planted in (the same rule as Kit's player notes).

The book's endings (E3) are evaluated over that session state after every commit. The first
ending met is latched in ``state['book']['ending']``: the next packet says so plainly
(``input.private.module``) and ``status`` reports the module complete. Endings ``judged`` by
Kit and book-level ``said`` conditions are not machine checks: they are never auto-detected.
Before an ending, the packet lists them (``module.judged_endings``) and Kit declares one met in
``decision.module_ending`` {id, why}; its ``module_ending`` event latches it the same way.

Stdlib only; Python 3.8. No model calls.
"""
import copy
import hashlib
import json
import re
from pathlib import Path

MAP_FILE = 'module_map.json'
SCHEMA_PATH = Path(__file__).resolve().parent / 'data' / 'module_map.schema.json'
MAX_CLAIMS = 8          # I3: claims per room (found here first, then known here)
MAX_ADDED_FACTS = 12    # I3: hidden mm_ facts a room may gain for roots
MAX_SECRETS = 6         # per actor (knowledge / secrets lists in dm_only)
ROOM_LOCAL = ('said', 'clue_learned', 'person_damaged', 'attitude_at_most', 'any')


class MapError(ValueError):
    """A Module Map that cannot be used for this book. ``problems`` names each reason."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__('; '.join(self.problems))


# ---------------------------------------------------------------------------
# 1. Checking a Map (the checker's rules: docs/rebuild/module_map_check.py)
# ---------------------------------------------------------------------------
def _mini_validate(value, schema, root, path='$'):
    """The draft-07 subset module_map.schema.json uses. Returns a list of problems."""
    if '$ref' in schema:
        node = root
        for part in schema['$ref'].lstrip('#/').split('/'):
            node = node[part]
        return _mini_validate(value, node, root, path)
    out = []
    if 'oneOf' in schema:
        hits = [s for s in schema['oneOf'] if not _mini_validate(value, s, root, path)]
        return [] if len(hits) == 1 else ['%s: matches %d of oneOf (needs exactly 1)' % (path, len(hits))]
    kinds = {'object': dict, 'array': list, 'string': str, 'boolean': bool, 'null': type(None)}
    kind = schema.get('type')
    if kind == 'integer':
        if not (isinstance(value, int) and not isinstance(value, bool)):
            return ['%s: not an integer' % path]
    elif kind and not isinstance(value, kinds[kind]):
        return ['%s: not %s' % (path, kind)]
    if 'const' in schema and value != schema['const']:
        out.append('%s: must be %r' % (path, schema['const']))
    if 'enum' in schema and value not in schema['enum']:
        out.append('%s: %r not in enum' % (path, value))
    if isinstance(value, str):
        if len(value) < schema.get('minLength', 0) or len(value) > schema.get('maxLength', 10 ** 9):
            out.append('%s: length out of range' % path)
        if 'pattern' in schema and not re.search(schema['pattern'], value):
            out.append('%s: does not match %s' % (path, schema['pattern']))
    if isinstance(value, int) and not isinstance(value, bool):
        if value < schema.get('minimum', -10 ** 18) or value > schema.get('maximum', 10 ** 18):
            out.append('%s: out of range' % path)
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0) or len(value) > schema.get('maxItems', 10 ** 9):
            out.append('%s: item count out of range' % path)
        for i, item in enumerate(value):
            out += _mini_validate(item, schema.get('items', {}), root, '%s[%d]' % (path, i))
    if isinstance(value, dict):
        if len(value) < schema.get('minProperties', 0):
            out.append('%s: too few properties' % path)
        for key in schema.get('required', ()):
            if key not in value:
                out.append('%s: missing %s' % (path, key))
        props = schema.get('properties', {})
        for key, item in value.items():
            if 'propertyNames' in schema:
                out += _mini_validate(key, schema['propertyNames'], root, '%s.<%s>' % (path, key))
            if key in props:
                out += _mini_validate(item, props[key], root, '%s.%s' % (path, key))
            elif schema.get('additionalProperties') is False:
                out.append('%s: unexpected %s' % (path, key))
            elif isinstance(schema.get('additionalProperties'), dict):
                out += _mini_validate(item, schema['additionalProperties'], root, '%s.%s' % (path, key))
    return out


def schema_problems(doc):
    schema = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
    return _mini_validate(doc, schema, schema)


def _norm(text):
    return ' '.join(str(text or '').replace('’', "'").split()).casefold()


def span_ok(text, span):
    """kit_adventure._quote_at_source_offset's rule: the quote's words, whitespace-flexible,
    start at the offset."""
    words = str(span.get('quote') or '').split()
    offset = span.get('offset')
    if not words or not isinstance(offset, int) or not 0 <= offset < len(text):
        return False
    pattern = r'\s+'.join(re.escape(w) for w in words)
    return re.match(pattern, text[offset:]) is not None


def _walk(value, path='$'):
    if isinstance(value, dict):
        yield path, value
        for key, item in value.items():
            for found in _walk(item, '%s.%s' % (path, key)):
                yield found
    elif isinstance(value, list):
        for i, item in enumerate(value):
            for found in _walk(item, '%s[%d]' % (path, i)):
                yield found


def span_problems(doc, text):
    out = []
    if hashlib.sha256(text.encode('utf-8')).hexdigest() != doc['book']['source_sha256']:
        out.append('book.source_sha256 does not match the prepared source text')
    for path, node in _walk(doc):
        if set(node) == {'offset', 'quote'} and not span_ok(text, node):
            out.append('%s: quote is not at its offset' % path)
        if set(node) == {'text', 'src'} and _norm(node['text']) not in _norm(node['src'].get('quote')):
            out.append('%s: sourced text is not inside its quote' % path)
        if set(node) == {'value', 'src'} and not re.search(r'(?<!\d)%d(?!\d)' % node['value'], node['src']['quote']):
            out.append('%s: DC %s is not stated in its quote' % (path, node['value']))
        if ('srd' in node or 'book' in node) and 'src' in node and isinstance(node.get('src'), dict):
            name = node.get('srd') or node.get('book')
            if _norm(name) not in _norm(node['src'].get('quote')):
                out.append('%s: stats src does not name %r' % (path, name))
            if 'hp' in node and not re.search(r'(?<!\d)%d(?!\d)' % node['hp'], node['src'].get('quote') or ''):
                out.append('%s: HP %s is not stated in its quote' % (path, node['hp']))
    return out


def condition_refs(cond):
    kind, value = next(iter(cond.items()))
    if kind in ('any', 'all'):
        for item in value:
            for ref in condition_refs(item):
                yield ref
    elif kind == 'said':
        for who in value['by']:
            yield 'people', who
    elif kind == 'clue_learned':
        yield 'clues', value
    elif kind == 'person_damaged':
        yield 'people', value
    elif kind in ('attitude_at_most', 'person_status'):
        yield 'people', value['person']
    elif kind == 'clock_full':
        yield 'clocks', value
    elif kind == 'location_reached':
        yield 'locations', value


def reference_problems(doc):
    pools = {k: doc.get(k) or {} for k in ('locations', 'people', 'clues', 'clocks', 'factions', 'encounters')}
    out = []

    def need(pool, key, where):
        if key not in pools[pool]:
            out.append('%s: unknown %s %r' % (where, pool[:-1], key))
    need('locations', doc['book']['start'], 'book.start')
    for lid, loc in pools['locations'].items():
        for c in loc['connections']:
            need('locations', c['to'], 'locations.%s.connections' % lid)
            if c.get('found_by'):
                need('clues', c['found_by'], 'locations.%s.connections.found_by' % lid)
                reveal = pools['clues'].get(c['found_by'], {}).get('reveals_connection') or {}
                if reveal != {'from': lid, 'to': c['to']} or not c['secret']:
                    out.append('locations.%s: found_by %s must reveal this secret connection' % (lid, c['found_by']))
            for who in c.get('guarded_by') or ():
                need('people', who, 'locations.%s.guarded_by' % lid)
        scene = loc.get('scene') or {}
        for hook in scene.get('hooks') or ():
            need('people', hook['by'], 'locations.%s.hooks' % lid)
            if pools['people'].get(hook['by'], {}).get('location') != lid:
                out.append('locations.%s.hooks.%s: by must be someone at this location' % (lid, hook['id']))
            if hook['primary'] and 'said' not in json.dumps(hook['delivered_when']):
                out.append('locations.%s.hooks.%s: a primary hook is delivered by speech (said)' % (lid, hook['id']))
            for pool, key in condition_refs(hook['delivered_when']):
                need(pool, key, 'locations.%s.hooks' % lid)
        for t in scene.get('thresholds') or ():
            if t.get('trigger'):
                for pool, key in condition_refs(t['trigger']):
                    need(pool, key, 'locations.%s.thresholds' % lid)
            if t.get('shift') and not t.get('trigger'):
                out.append('locations.%s: a threshold shift needs a trigger' % lid)
            for who in (t.get('shift') or {}).get('people') or ():
                need('people', who, 'locations.%s.thresholds.shift' % lid)
    woken = set()
    for eid, enc in pools['encounters'].items():
        need('locations', enc['location'], 'encounters.%s' % eid)
        for who in enc['people']:
            need('people', who, 'encounters.%s' % eid)
            if pools['people'].get(who, {}).get('location') != enc['location']:
                out.append('encounters.%s: %s is not placed at %s' % (eid, who, enc['location']))
            if enc['trigger']['on'] != 'none':
                woken.add(who)
        for proc in enc.get('on_combat_start') or ():
            need('locations', proc['to'], 'encounters.%s.on_combat_start' % eid)
            if proc['person'] not in enc['people']:
                out.append('encounters.%s: a warn_and_return runner must be in the encounter' % eid)
        if enc['trigger']['on'] == 'none' and enc['starts_combat']:
            out.append('encounters.%s: no trigger cannot start combat' % eid)
        if enc.get('leader') and enc['leader'] not in enc['people']:
            out.append('encounters.%s: the leader must be in the encounter' % eid)
    for pid, p in pools['people'].items():
        need('locations', p['location'], 'people.%s' % pid)
        if p.get('faction'):
            need('factions', p['faction'], 'people.%s.faction' % pid)
        for cid in p.get('knows') or {}:
            need('clues', cid, 'people.%s.knows' % pid)
        for mid, move in (p.get('moves') or {}).items():
            for cid in move.get('needs') or ():
                need('clues', cid, 'people.%s.moves.%s' % (pid, mid))
                if cid not in (p.get('knows') or {}):
                    out.append('people.%s.moves.%s: needs a clue %s does not know' % (pid, mid, pid))
            if move.get('ticks'):
                need('clocks', move['ticks'], 'people.%s.moves.%s' % (pid, mid))
        if p['hidden'] and pid not in woken:
            out.append('people.%s is hidden but no encounter trigger wakes them (an orphan)' % pid)
        if (p.get('morale') or {}).get('toward'):
            need('locations', p['morale']['toward'], 'people.%s.morale' % pid)
    for fid, f in pools['factions'].items():
        for who in f['members']:
            need('people', who, 'factions.%s.members' % fid)
        for mid, move in (f.get('moves') or {}).items():
            if move.get('ticks'):
                need('clocks', move['ticks'], 'factions.%s.moves.%s' % (fid, mid))
        if f.get('acts_in') not in (None, '*'):
            for lid in f['acts_in']:
                need('locations', lid, 'factions.%s.acts_in' % fid)
    for cid, c in pools['clues'].items():
        for where in c.get('found_at') or ():
            need('locations', where['location'], 'clues.%s.found_at' % cid)
        for who, band in (c.get('known_by') or {}).items():
            need('people', who, 'clues.%s.known_by' % cid)
            if (pools['people'].get(who, {}).get('knows') or {}).get(cid) != band:
                out.append('clues.%s.known_by %s disagrees with people.%s.knows' % (cid, who, who))
        if c.get('concealed_by'):
            need('people', c['concealed_by']['person'], 'clues.%s.concealed_by' % cid)
        for lid in c.get('leads_to') or ():
            need('locations', lid, 'clues.%s.leads_to' % cid)
    for kid, clock in pools['clocks'].items():
        if clock['scope'] != 'book':
            for lid in clock['scope']:
                need('locations', lid, 'clocks.%s.scope' % kid)
        if clock.get('owner') and clock['owner'] not in pools['people'] and clock['owner'] not in pools['factions']:
            out.append('clocks.%s: owner names no person or faction' % kid)
    for ending in doc['endings']:
        for pool, key in condition_refs(ending['when']):
            need(pool, key, 'endings.%s' % ending['id'])
        for lid in ending.get('where') or ():
            need('locations', lid, 'endings.%s.where' % ending['id'])
    return out


def check(doc, text, index=None):
    """Every problem with ``doc`` as the Map of this pinned source: schema, every quote at its
    offset, every cross-reference, and (given the book's index) every Map location is a
    location of the prepared book. [] when the Map is usable."""
    if not isinstance(doc, dict):
        return ['a Module Map is one JSON object']
    found = schema_problems(doc)
    if found:
        return ['schema: ' + p for p in found[:40]]
    found = span_problems(doc, text) + reference_problems(doc)
    if index is not None:
        known = (index.get('locations') or {})
        found += ['locations.%s: not a location of the prepared book' % loc
                  for loc in doc['locations'] if loc not in known]
        found += place_problems(doc, known)
    return found


def place_problems(doc, known):
    """A location's places sit inside its own text, have their own ids, and join only
    places before them (or ``here``, the location's lead-in)."""
    out = []
    for loc, entry in (doc.get('locations') or {}).items():
        body = (known.get(loc) or {}).get('body')
        earlier = {'here'}
        for n, place in enumerate(entry.get('places') or ()):
            where = 'locations.%s.places[%d]' % (loc, n)
            offset = place['from']['offset']
            if body and not body[0] < offset < body[1]:
                out.append('%s: from is not inside this location\'s text' % where)
            if place['id'] in earlier or place['id'].startswith('to_'):
                out.append('%s: id %r is taken' % (where, place['id']))
            for other in place.get('joins') or ():
                if other not in earlier:
                    out.append('%s: joins %r, which is not here or a place before it' % (where, other))
            earlier.add(place['id'])
    return out


# ---------------------------------------------------------------------------
# 2. Where the Map lives
# ---------------------------------------------------------------------------
def map_path(db):
    from .kit_adventure import folder_for
    return folder_for(db) / MAP_FILE


def load_for(db, sha):
    """The attached Map for source ``sha``, or None (none attached, or pinned to another source)."""
    path = map_path(db)
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or (doc.get('book') or {}).get('source_sha256') != sha:
        return None
    return doc


def _read(source):
    if isinstance(source, dict):
        return copy.deepcopy(source)
    try:
        return json.loads(Path(source).read_text(encoding='utf-8'))
    except OSError as exc:
        raise MapError(['cannot read the Module Map: %s' % exc])
    except ValueError as exc:
        raise MapError(['the Module Map is not JSON: %s' % exc])


def overlay(db, key, room, sidecar, index, text, doc=None):
    """``room`` with the attached Map projected onto it (I1), or ``room`` unchanged when no Map
    covers this location. Runs after kit_adventure.validate; the result must still mount."""
    from . import kit_rooms
    doc = doc if doc is not None else load_for(db, index.get('sha256'))
    if not doc or key not in (doc.get('locations') or {}):
        return room
    try:
        projected = Projector(doc, text, index).project(key, room, sidecar)
        kit_rooms.check_room(copy.deepcopy(projected), key)
        fit(projected)
    except kit_rooms.RoomMountError as exc:
        raise MapError(['location %s: the projected room does not mount: %s' % (key, '; '.join(exc.problems))])
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        if isinstance(exc, MapError):
            raise
        raise MapError(['location %s: the Map does not project: %s: %s' % (key, type(exc).__name__, exc)])
    sidecar['module_map'] = {key2: projected['_module_map'][key2]
                             for key2 in ('version', 'location', 'source_sha256', 'added_facts', 'dropped_actors')}
    return projected


def fit(room):
    """I3: the projected room's DM context fits kit_rooms' caps; trims known-here claims (then
    the rest past four) until it does. Raises RoomMountError when it still cannot fit."""
    from . import kit_rooms
    for _ in range(MAX_CLAIMS + 1):
        try:
            kit_rooms.check_context(room, _mount_state(room))
            return room
        except kit_rooms.RoomMountError:
            claims = room.get('claims') or {}
            spare = [k for k, c in claims.items() if not c.get('fact')] or \
                [k for k in list(claims)[4:]]
            if not spare:
                raise
            claims.pop(spare[-1])
            if not claims:
                room.pop('claims', None)
    kit_rooms.check_context(room, _mount_state(room))
    return room


def _mount_state(room):
    area = room['starting_area']
    return {'area': area, 'actors': copy.deepcopy(room.get('actors') or {}),
            'known_facts': [k for k, f in room['facts'].items() if f.get('area') == area and f.get('visible')],
            'known_exits': [], 'visited': [area], 'claims': {'said': [], 'learned': []}}


def install(db, source):
    """Attach a Map to the prepared book: check it, keep it beside the book, overlay the rooms
    already compiled. Raises MapError naming every problem; nothing is written then."""
    from . import kit_adventure
    doc = _read(source)
    try:
        index, text = kit_adventure._load(db)
    except kit_adventure.IngestError as exc:
        raise MapError(exc.problems)
    problems = check(doc, text, index)
    if problems:
        raise MapError(problems)
    # Every Map location must project and mount before the Map is kept (checked once, at prep).
    rooms = {}
    for loc in doc['locations']:
        try:
            draft, sidecar = kit_adventure.draft_room(db, loc, index, text, mapped=doc['locations'][loc])
            projected = overlay(db, loc, draft, dict(sidecar), index, text, doc=doc)
        except kit_adventure.IngestError as exc:
            problems += ['location %s: %s' % (loc, p) for p in exc.problems]
            continue
        except MapError as exc:
            problems += exc.problems
            continue
        rooms[loc] = _summary(projected)
    if problems:
        raise MapError(problems)
    path = map_path(db)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
    overlaid, recompiled = [], []
    for loc in sorted(index['locations']):
        room_path = kit_adventure.room_file(db, loc, index['sha256'])
        if not room_path.is_file():
            continue
        room = json.loads(room_path.read_text(encoding='utf-8'))
        entry = doc['locations'].get(loc) or {}
        linked = {((a.get('room_link') or {}).get('adventure') or {}).get('location')
                  for a in (room.get('areas') or {}).values()}
        reshaped = bool(entry.get('places')) or any(c['to'] not in linked for c in entry.get('connections') or ())
        if room.get('_module_map') or reshaped:
            # Projected by an earlier Map, or this Map adds places or ways: compile it again,
            # so the room has the Map's shape and nothing of an old Map stays.
            kit_adventure.compile_location(db, loc, neighbours=False, source_sha=index['sha256'])
            recompiled.append(loc)
            continue
        side_path = room_path.with_suffix('.provenance.json')
        sidecar = json.loads(side_path.read_text(encoding='utf-8')) if side_path.is_file() else {'fields': {}}
        projected = overlay(db, loc, room, sidecar, index, text, doc=doc)
        if projected is not room:
            room_path.write_text(json.dumps(projected, ensure_ascii=False, indent=1), encoding='utf-8')
            side_path.write_text(json.dumps(sidecar, ensure_ascii=False, indent=1), encoding='utf-8')
            overlaid.append(loc)
    return {'stage': 'module_map_attached', 'map': str(path), 'title': doc['book']['title'],
            'source_sha256': doc['book']['source_sha256'], 'locations': sorted(doc['locations']),
            'overlaid': overlaid, 'recompiled': recompiled, 'rooms': rooms,
            'unresolved': list(doc.get('unresolved') or ())}


def _summary(room):
    agenda = room.get('agenda') or {}
    return {'actors': sorted(room.get('actors') or {}), 'claims': sorted(room.get('claims') or {}),
            'agents': sorted(agenda.get('agents') or {}), 'clocks': sorted(agenda.get('pressures') or {}),
            'triggers': [t['id'] for t in room.get('triggers') or ()],
            'hooks': [h['id'] for h in ((room.get('story') or {}).get('here') or {}).get('hooks') or ()]}


# ---------------------------------------------------------------------------
# 3. The projection (MODULE_MAP.md B.3)
# ---------------------------------------------------------------------------
def _slug(text):
    return re.sub(r'[^a-z0-9]+', '_', str(text).casefold()).strip('_')[:40] or 'x'


def _plain(cond):
    """A Map condition with its Text values reduced to strings (for the room's book block)."""
    kind, value = next(iter(cond.items()))
    if kind in ('any', 'all'):
        return {kind: [_plain(item) for item in value]}
    if kind == 'judged':
        return {'judged': value.get('text') if isinstance(value, dict) else str(value)}
    return {kind: copy.deepcopy(value)}


class Projector:
    """Module Map + one compiled room (kit_adventure.compile_location output and its provenance
    sidecar) -> the per-room JSON today's engines read."""

    def __init__(self, doc, text, index):
        self.m, self.text, self.index = doc, text, index
        self.sha = doc['book']['source_sha256']

    def room_id(self, loc):
        return 'adv-%s-%s' % (self.sha[:8], _slug(loc))

    def keys(self, pid, base=None):
        """Actor keys are book-global: the person id (``_n`` per head when counted). With
        ``base`` (a slug of the name) these are the keys the compiler gave the same creature."""
        n = self.m['people'][pid].get('count', 1)
        base = base or pid
        return [base] if n == 1 else ['%s_%d' % (base, i) for i in range(1, n + 1)]

    def here(self, loc):
        return {pid: p for pid, p in self.m['people'].items() if p['location'] == loc}

    # -- facts -----------------------------------------------------------------------
    @staticmethod
    def area_at(room, prov, offset):
        """The area whose text holds ``offset``: a Map place inside the location, else the
        starting area (the area of the nearest compiled fact at or before it)."""
        start = room.get('starting_area', 'here')
        if not isinstance(offset, int):
            return start
        best = None
        for key, fact in room['facts'].items():
            cite = ((prov.get('fields') or {}).get('facts.%s' % key) or {}).get('offset')
            if isinstance(cite, int) and cite <= offset and (best is None or cite > best[0]):
                best = (cite, fact.get('area') or start)
        return best[1] if best and best[1] in (room.get('areas') or {}) else start

    @staticmethod
    def held_read_aloud(room, prov, src):
        """The room's read-aloud from a trigger's own sentence on ("Suddenly the frost begins to
        move..."): it describes the moment the trigger fires, so it is hidden on
        arrival and shown when the trigger fires. Returns those fact keys, now hidden."""
        if not src or not isinstance(src.get('offset'), int):
            return []
        held = []
        cites = {key: ((prov.get('fields') or {}).get('facts.%s' % key) or {}).get('offset') for key in room['facts']}
        before = [(off, key) for key, off in cites.items() if isinstance(off, int) and off <= src['offset']]
        # Only the trigger's own place: a later place inside the same location keeps its read-aloud.
        area = room['facts'][max(before)[1]].get('area') if before else None
        for key, fact in room['facts'].items():
            cite = {'offset': cites[key]}
            if area is not None and fact.get('area') != area:
                continue
            if fact.get('visible') and isinstance(cite.get('offset'), int) and cite['offset'] >= src['offset']:
                fact['visible'] = False
                held.append(key)
        return held

    def fact_for(self, room, prov, span, extra):
        """The compiled fact whose cited sentence covers ``span``; else a hidden ``mm_`` fact
        carrying the quote (a DM truth this room needs as a root)."""
        lo, hi = span['offset'], span['offset'] + len(span['quote'])
        best = None
        for key in room['facts']:
            cite = (prov.get('fields') or {}).get('facts.%s' % key) or {}
            if not isinstance(cite.get('offset'), int):
                continue
            a, b = cite['offset'], cite['offset'] + len(cite.get('quote') or '')
            overlap = min(b, hi) - max(a, lo)
            if overlap > 0 and (best is None or overlap > best[0]):
                best = (overlap, key)
        if best:
            return best[1]
        key = 'mm_%s' % hashlib.sha256(span['quote'].encode('utf-8')).hexdigest()[:8]
        if key in room['facts']:
            return key
        if len(extra) >= MAX_ADDED_FACTS:
            return next(iter(room['facts']))  # I3: past the cap, root on the room itself
        room['facts'][key] = {'area': room.get('starting_area', 'here'), 'visible': False,
                              'text': span['quote'][:300]}
        extra.append(key)
        return key

    @staticmethod
    def spans_of(field):
        return [field['src']] if 'src' in field else list(field.get('from') or ())

    def roots_for(self, room, prov, field, extra):
        return [self.fact_for(room, prov, s, extra) for s in self.spans_of(field)[:2]]

    # -- conditions --------------------------------------------------------------------
    def condition(self, cond, loc, claims):
        """A kit_brief condition for a room-local Map condition, or None (book-level: E3)."""
        kind, value = next(iter(cond.items()))
        if kind == 'said':
            out = {'by': [k for pid in value['by'] for k in self.keys(pid)
                          if self.m['people'][pid]['location'] == loc],
                   'any': list(value['any'])}
            if value.get('challenge'):
                out['challenge'] = True
            return {'said': out} if out['by'] else None
        if kind == 'clue_learned':
            return {'claim_learned': value} if value in claims else None
        if kind == 'person_damaged':
            return {'actor_damaged': self.keys(value)[0]} if self.m['people'][value]['location'] == loc else None
        if kind == 'attitude_at_most':
            pid = value['person']
            return ({'attitude_at_most': {'actor': self.keys(pid)[0], 'level': value['level']}}
                    if self.m['people'][pid]['location'] == loc else None)
        if kind == 'any':
            items = [c for c in (self.condition(i, loc, claims) for i in value) if c]
            return {'any': items} if items else None
        return None

    def book_block(self, loc):
        """What E3 needs in every room: the endings, the clock sizes, and the people they name."""
        m = self.m
        named = set()
        for ending in m['endings']:
            for pool, key in condition_refs(ending['when']):
                if pool == 'people':
                    named.add(key)
        return {'start': m['book']['start'],
                'clocks': {k: c['segments'] for k, c in (m.get('clocks') or {}).items()},
                'endings': [{'id': e['id'], 'kind': e['kind'], 'when': _plain(e['when']),
                             'text': e['text']['text'], **({'where': list(e['where'])} if e.get('where') else {})}
                            for e in m['endings']],
                'people': {pid: {'keys': self.keys(pid), 'location': m['people'][pid]['location'],
                                 'start': (m['people'][pid].get('attitude') or {}).get('start', 'indifferent')}
                           for pid in sorted(named)},
                'secrets': self.secrets_block()}

    def secrets_block(self):
        """Every clue of the book as one secret record (kit_secrets): what it is about, where it
        can be found and by which skills, who can tell it, the way it opens, and whether an ending
        needs it. The same table in every room, so a reveal anywhere is checked against one record."""
        m = self.m
        required = {key for e in m['endings'] for pool, key in condition_refs(e['when']) if pool == 'clues'}
        out = {}
        for cid, c in m['clues'].items():
            record = {'about': c['about'], 'exposure': c['exposure'],
                      'at': [dict({'location': f['location'], 'how': f['how'], 'skills': list(f['skills'])},
                                  **({'dc': f['dc']['value']} if f.get('dc') else {}))
                             for f in c.get('found_at') or ()],
                      'told': sorted(k for pid in (c.get('known_by') or {}) if pid in m['people']
                                     for k in self.keys(pid))}
            if c.get('learned_text'):
                record['player_text'] = c['learned_text']['text']
            if c.get('fingerprint'):
                record['fingerprint'] = c['fingerprint']['text']
            rc = c.get('reveals_connection')
            if rc:
                record['way'] = [rc['from'], rc['to']]
            if cid in required:
                record['required'] = True
            out[cid] = record
        return out

    @staticmethod
    def ways_here(m, loc, exits_to):
        """{clue: [exit]}: this room's ways a clue opens, from either end. Learning the clue opens
        them wherever the PC is when it is learned, and on every later arrival (kit_secrets)."""
        out = {}
        for cid, c in m['clues'].items():
            rc = c.get('reveals_connection') or {}
            if loc not in (rc.get('from'), rc.get('to')):
                continue
            other = rc['to'] if rc.get('from') == loc else rc.get('from')
            if other in exits_to:
                out[cid] = [exits_to[other]]
        return out

    # -- the room ------------------------------------------------------------------------
    def project(self, loc, room, prov):
        from . import srd_creatures, kit_adventure
        m, room = self.m, copy.deepcopy(room)
        extra, people = [], self.here(loc)
        exits_to = {}
        for key, edge in room['exits'].items():
            other = next((a for a in edge['areas'] if a != room.get('starting_area', 'here')), None)
            link = (room['areas'].get(other) or {}).get('room_link') or {}
            target = (link.get('adventure') or {}).get('location')
            if target:
                exits_to[target] = key
        # The Map's checked connection sentence ("A door leads into the mill at area 3.") names
        # its way, even where the indexer quoted another sentence about that area (#247).
        for c in (m['locations'].get(loc) or {}).get('connections') or ():
            key = exits_to.get(c['to'])
            quote = ((c.get('src') or {}).get('quote') or '') if isinstance(c.get('src'), dict) else ''
            if not key or not quote:
                continue
            aliases = room['exits'][key].setdefault('aliases', [])
            for word in re.findall(r'[a-z0-9]+', quote.casefold()):
                if word in kit_adventure._EXIT_NOUNS and word not in aliases:
                    aliases.append(word)
        # actors: the Map is the authority on who is here
        bound, actors = {}, {}
        for pid, p in people.items():
            keys = self.keys(pid)
            compiled = self.keys(pid, _slug(p['name']))  # the compiler's keys for this creature
            bound[pid] = keys
            goal = p.get('goal_now') or p.get('wants')
            for n, key in enumerate(keys, 1):
                actor = copy.deepcopy(room['actors'].get(compiled[n - 1]) or room['actors'].get(key) or {})
                actor.update(name=p['name'] if len(keys) == 1 else '%s %d' % (p['name'], n),
                             location=self.area_at(room, prov, (p.get('presence') or {}).get('offset')),
                             status='hidden' if p['hidden'] else 'alive', visible=not p['hidden'])
                stats = p.get('stats')
                if stats and 'srd' in stats:
                    actor['stat_block'] = {'srd': stats['srd'].casefold()}
                    if 'hp' in stats:
                        actor['stat_block'] = dict(srd_creatures.stat_block(actor['stat_block']), hp=stats['hp'])
                    line = srd_creatures.CREATURES.get(stats['srd'].casefold()) or {}
                    if line.get('abilities'):
                        actor['stats'] = {'srd_basis': stats['srd'], 'abilities': dict(line['abilities']),
                                          'skills': {s: line[s] for s in ('perception', 'stealth') if s in line}}
                elif stats and 'book' in stats and 'stat_block' not in actor:
                    entry = self.index['stat_blocks'][stats['book'].casefold()]
                    actor['stat_block'] = kit_adventure.parse_stat_block(self.text, entry)[0]
                elif not stats:
                    actor.pop('stat_block', None)
                    actor['role'] = 'speaker'
                if goal:
                    actor['motive'] = (p.get('wants') or goal)['text']
                    if p.get('goal_now'):
                        actor['immediate_goal'] = p['goal_now']['text']
                    else:
                        actor.pop('immediate_goal', None)
                    actor['goal_authority'] = 'source' if 'src' in goal else 'inferred'
                    actor['goal_evidence'] = [dict(unit='book', **s) for s in self.spans_of(goal)]
                if p.get('traits'):
                    actor['traits'] = [t['text'] for t in p['traits']]
                if p.get('voice'):
                    actor['communication_profile'] = dict(p['voice'])
                known = p.get('knows') or {}
                actor['knowledge'] = [m['clues'][c]['truth']['text'] for c in known
                                      if m['clues'][c]['exposure'] != 'hidden'][:MAX_SECRETS]
                actor['secrets'] = [m['clues'][c]['truth']['text'] for c in known
                                    if m['clues'][c]['exposure'] == 'hidden'][:MAX_SECRETS]
                if (p.get('morale') or {}).get('line'):
                    actor['retreat_condition'] = p['morale']['line']['text']
                guards = [exits_to[c['to']] for c in m['locations'][loc]['connections']
                          if pid in (c.get('guarded_by') or ()) and c['to'] in exits_to]
                if guards:
                    actor['guards'] = guards
                actors[key] = actor
        claimed = {k for pid, p in people.items() for k in self.keys(pid, _slug(p['name'])) + bound[pid]}
        dropped = sorted(set(room['actors']) - claimed)
        renamed = {c: k for pid, p in people.items() for c, k in zip(self.keys(pid, _slug(p['name'])), bound[pid])}
        for t in room.get('triggers') or ():
            t['actors'] = [renamed.get(k, k) for k in t['actors']]
        room['actors'] = actors
        # combat: morale and leaders
        combat = {}
        for pid, p in people.items():
            if p.get('morale') and p.get('stats'):
                for key in bound[pid]:
                    line = srd_creatures.stat_block(actors[key].get('stat_block'))
                    if line:
                        exit_key = exits_to.get(p['morale'].get('toward'))
                        combat.setdefault('actors', {})[key] = dict(line, retreat={
                            'when': list(p['morale']['flees_when']), 'toward': exit_key, 'exit': exit_key,
                            'text': (p['morale'].get('line') or {}).get('text') or 'The %s runs.' % p['name'].lower()})
        for eid, enc in m['encounters'].items():
            if enc['location'] == loc and enc.get('leader'):
                combat['leader'] = bound[enc['leader']][0]
                combat['underlings'] = [k for pid in enc['people'] if pid != enc['leader'] for k in bound[pid]]
        if combat:
            room['combat'] = combat
        else:
            room.pop('combat', None)
        # triggers: a Map encounter supersedes the compiler's presence-only guess
        triggers, procs = [], []
        covered = {k for enc in m['encounters'].values() if enc['location'] == loc
                   for pid in enc['people'] for k in bound[pid]}
        for t in room.get('triggers') or ():
            if not set(t['actors']) & covered and set(t['actors']) <= set(actors):
                triggers.append(t)
        for eid, enc in m['encounters'].items():
            if enc['location'] != loc or enc['trigger']['on'] == 'none':
                continue
            keys = [k for pid in enc['people'] for k in bound[pid]]
            if enc['trigger']['on'] == 'enter':
                on = {'enter': self.area_at(room, prov, (enc['trigger'].get('src') or {}).get('offset'))}
            else:
                fact = self.fact_for(room, prov, enc['trigger']['feature'], extra)
                handling = room['facts'][fact].setdefault('handling', {'nouns': []})
                handling['nouns'] = sorted(set(handling.get('nouns') or ()) | set(enc['trigger']['nouns']))
                on = {'disturb': fact}
            trigger = {'id': eid, 'on': on, 'actors': keys, 'starts_combat': enc['starts_combat']}
            held = self.held_read_aloud(room, prov, enc['trigger'].get('src'))
            if held:
                trigger['reveals'] = held
            if enc.get('surprise'):
                s = enc['surprise']
                trigger['surprise'] = {'dc': s['dc']['value']} if 'dc' in s else {'stealth': s['stealth']}
            if enc.get('reveal'):
                trigger['reveal'] = enc['reveal']['text']
            if enc.get('check'):
                trigger['check'] = {'skill': enc['check']['skill'], 'dc': enc['check']['dc']['value']}
            triggers.append(trigger)
            for n, proc in enumerate(enc.get('on_combat_start') or (), 1):
                procs.append({'id': '%s_%d' % (eid, n), 'kind': 'warn_and_return', 'actor': bound[proc['person']][0],
                              'destination_unit': 'book', 'destination_room': self.room_id(proc['to']),
                              'after_rounds': proc['after_rounds'],
                              'evidence': dict(unit='book', **proc['src'])})
        if triggers:
            room['triggers'] = triggers
        else:
            room.pop('triggers', None)
        if procs:
            room['_timed_procedures'] = procs
        # claims: found here (first), or known by someone here
        found_here, known_here, guard = [], [], []
        for cid, c in m['clues'].items():
            found = [f for f in c.get('found_at') or () if f['location'] == loc]
            holders = {k: band for pid, band in (c.get('known_by') or {}).items() if pid in people for k in bound[pid]}
            if not found and not holders:
                continue
            how = found[0] if found else {'how': 'talk', 'skills': ['insight'],
                                          'words': sorted({w for f in c.get('found_at') or () for w in f['words']})}
            claim = {'about': c['about'], 'truth': c['truth']['text'], 'source': 'adventure', 'exposure': c['exposure'],
                     'roots': [], 'pc_check': how['skills'][0],
                     'pc_access': 'passive' if how['how'] == 'passive' else 'roll',
                     'subject_words': list(how['words'])}
            if len(how['skills']) > 1:
                claim['pc_checks'] = list(how['skills'])
            if found:
                claim['fact'] = self.fact_for(room, prov, c['truth']['src'], extra)
                claim['roots'].append(claim['fact'])
                fact = room['facts'][claim['fact']]
                if c.get('learned_text') and not fact.get('visible'):
                    # a hidden fact quotes the DM's truth; finding it, the PC learns the player's words
                    fact['text'] = c['learned_text']['text']
            claim['roots'] += sorted(holders)
            if holders:
                claim['holders'] = holders
            if how.get('dc'):
                claim['dc'] = how['dc']['value']
            con = c.get('concealed_by')
            if con and con['person'] in people:
                claim['concealer'], claim['conceal_skill'] = bound[con['person']][0], con['skill']
            for field in ('learned_text', 'fingerprint'):
                if c.get(field):
                    claim[field] = c[field]['text']
            rc = c.get('reveals_connection')
            if rc and rc['from'] == loc and rc['to'] in exits_to:
                claim['reveals_exit'] = exits_to[rc['to']]  # E2: learning it reveals the way
            (found_here if found else known_here).append((cid, claim, c))
        claims = {}
        for cid, claim, c in (found_here + known_here)[:MAX_CLAIMS]:
            claims[cid] = claim
            if c['exposure'] == 'hidden':
                guard += list(c.get('guard_words') or ())
        if claims:
            room['claims'] = claims
        else:
            room.pop('claims', None)
        if guard:
            room['leak_phrases'] = {'phrases': sorted(set(guard))}
        # attitudes
        start = {k: p['attitude']['start'] for pid, p in people.items() if p.get('attitude') for k in bound[pid]}
        groups = {}
        for fid, f in (m.get('factions') or {}).items():
            members = [k for pid in f['members'] if pid in people for k in bound[pid]]
            if members:
                groups[fid] = {'members': members, 'follows': f.get('follows', True)}
        if start or groups:
            room['attitudes'] = dict(**({'start': start} if start else {}), **({'groups': groups} if groups else {}))
        # agenda: people with moves, factions acting here, clocks in scope
        pressures = {}
        for kid, clock in (m.get('clocks') or {}).items():
            if clock['scope'] == 'book' or loc in clock['scope']:
                pressures[kid] = {'segments': clock['segments'], 'ticks_on': clock['ticks_on']['text'][:200],
                                  'when_full': clock['when_full']['text'][:200],
                                  'roots': self.roots_for(room, prov, clock['when_full'], extra), 'areas': '*'}

        def moves_of(owner, roots):
            out = {}
            for mid, mv in (owner.get('moves') or {}).items():
                item = {'does': mv['does']['text'][:200], 'trigger': mv['trigger'],
                        'roots': roots + self.roots_for(room, prov, mv['does'], extra)[:1]}
                needs = [c for c in mv.get('needs') or () if c in claims]
                if len(needs) != len(mv.get('needs') or ()):
                    continue  # needs a clue this room does not carry: not playable here
                if needs:
                    item['needs'] = needs
                if mv.get('ticks') in pressures:
                    item['ticks'] = mv['ticks']
                out[mid] = item
            return out
        agents = {}
        for pid, p in people.items():
            moves = moves_of(p, [bound[pid][0]])
            if moves and (p.get('wants') or p.get('goal_now')):
                agents[pid] = {'kind': 'npc' if p['kind'] == 'npc' else 'monster', 'actor': bound[pid][0],
                               'disposition': p.get('disposition', 'neutral'),
                               'wants': (p.get('wants') or p['goal_now'])['text'][:200],
                               'roots': [bound[pid][0]], 'moves': moves}
        for fid, f in (m.get('factions') or {}).items():
            members = [bound[pid][0] for pid in f['members'] if pid in people]
            if not (f.get('acts_in') == '*' or members or loc in (f.get('acts_in') or ())):
                continue
            roots = members[:1] or self.roots_for(room, prov, f['wants'], extra)[:1]
            moves = moves_of(f, roots)
            if moves:
                agents[fid] = {'kind': 'faction', 'areas': '*', 'disposition': 'hostile' if any(
                    m['people'][pid].get('disposition') == 'hostile' for pid in f['members']) else 'neutral',
                    'wants': f['wants']['text'][:200], 'roots': roots, 'moves': moves}
        if agents or pressures:
            room['agenda'] = {'every': 1, 'agents': agents, 'pressures': pressures}
            if m['locations'][loc].get('pace'):
                room['agenda']['pace'] = {room.get('starting_area', 'here'): m['locations'][loc]['pace']}
        else:
            room.pop('agenda', None)
        # story
        scene = m['locations'][loc].get('scene') or {}
        story = {}
        if scene.get('about'):
            story['about'] = scene['about']['text']
        if scene.get('purposes'):
            story['purposes'] = [{'what': p['what']['text'], 'for': p['for']['text'], 'roots': []}
                                 for p in scene['purposes']]
        hooks = []
        for h in scene.get('hooks') or ():
            cond = self.condition(h['delivered_when'], loc, claims)
            if cond:
                hooks.append({'id': h['id'], 'text': h['text']['text'], 'primary': h['primary'],
                              'by': bound[h['by']][0], 'within_beats': h.get('within_beats', 3),
                              'delivered_when': cond, 'roots': [bound[h['by']][0]]})
        if hooks:
            story['hooks'] = hooks
        thresholds = []
        for t in scene.get('thresholds') or ():
            item = {'when': t['when']['text'], 'then': t['then']['text'], 'roots': []}
            cond = self.condition(t['trigger'], loc, claims) if t.get('trigger') else None
            if cond:
                item['trigger'] = cond
                if t.get('shift'):
                    shift = {'actors': [k for pid in t['shift']['people'] if pid in people for k in bound[pid]]}
                    shift.update({'to': t['shift']['to']} if 'to' in t['shift'] else {'by': t['shift']['by']})
                    if shift['actors']:
                        item['shift'] = shift
            thresholds.append(item)
        if thresholds:
            story['thresholds'] = thresholds
        endings = [e['text'] for e in scene.get('endings') or ()]
        endings += [e['text']['text'] for e in m['endings'] if loc in (e.get('where') or ())]
        endings = list(dict.fromkeys(endings))
        if endings:
            story['endings'] = endings[:6]
        if story:
            room['story'] = {room.get('starting_area', 'here'): story}
        if m['locations'][loc].get('situation'):
            room['level_context'] = {'active_here': True, 'pressure_here': m['locations'][loc]['situation']['text']}
        room['_module_map'] = {'version': m['module_map_version'], 'location': loc, 'source_sha256': self.sha,
                               'added_facts': extra, 'dropped_actors': dropped, 'book': self.book_block(loc),
                               'read_aloud': self.read_aloud(loc)}
        ways = self.ways_here(m, loc, exits_to)
        if ways:
            room['_module_map']['ways'] = ways
        return room

    def read_aloud(self, loc):
        """Whether the book boxes player read-aloud for this place. With none (a web export, a
        book that never boxes its fiction) the opening is the host's to narrate (kit_skim.host_opens)."""
        from .kit_skim import boxed_lines
        body = ((self.index.get('locations') or {}).get(loc) or {}).get('body') or [0, 0]
        try:
            return bool(boxed_lines(self.text[int(body[0]):int(body[1])]))
        except (TypeError, ValueError):
            return True  # unreadable: keep the book's own opening path


# ---------------------------------------------------------------------------
# 4. Session scope (E1): the book's live state follows the player from room to room
# ---------------------------------------------------------------------------
BOOK_KEY = 'book'


def marker(source):
    mm = (source or {}).get('_module_map')
    return mm if isinstance(mm, dict) else None


def book_state(state, mm):
    """The session's book record for this Map's source (a fresh one for another book)."""
    book = state.get(BOOK_KEY)
    if not isinstance(book, dict) or book.get('sha') != mm.get('source_sha256'):
        book = {'sha': mm.get('source_sha256'), 'agenda': None, 'attitudes': {}, 'learned': [],
                'threads': {}, 'visited': [], 'ending': None}
        state[BOOK_KEY] = book
    return book


def travelling_threads(source, state):
    """Kit's open threads that may leave this room: those that name no unrevealed secret of it
    (kit_rooms.room_private_kit, the rule her player notes follow)."""
    from . import kit_threads
    return kit_threads.travelling(source, state)


def fold(source, state):
    """This Map room's live book-wide state into the session book: the agenda (clocks, pacing),
    attitudes, learned claims, travelling threads, and the location as reached."""
    mm = marker(source)
    if not mm:
        return None
    book = book_state(state, mm)
    if state.get('agenda'):
        book['agenda'] = copy.deepcopy(state['agenda'])
    for key, entry in (state.get('attitudes') or {}).items():
        book['attitudes'][key] = copy.deepcopy(entry)
    learned = list(((state.get('claims') or {}).get('learned') or ()))
    book['learned'] = list(dict.fromkeys(list(book['learned']) + learned))
    book['threads'] = travelling_threads(source, state)
    if mm.get('location') and mm['location'] not in book['visited']:
        book['visited'].append(mm['location'])
    return book


def project(source, state):
    """Arriving in a Map room: the session book's state, scoped to what this room carries."""
    mm = marker(source)
    if not mm:
        return None
    book = book_state(state, mm)
    if book.get('agenda'):
        state['agenda'] = copy.deepcopy(book['agenda'])
    actors = source.get('actors') or {}
    held = {key: copy.deepcopy(entry) for key, entry in book['attitudes'].items() if key in actors}
    if held:
        state.setdefault('attitudes', {}).update(held)
    claims = source.get('claims') or {}
    learned = [key for key in book['learned'] if key in claims]
    if learned:
        mem = state.setdefault('claims', {'said': [], 'learned': []})
        mem['learned'] = list(dict.fromkeys(list(mem.get('learned') or ()) + learned))
        known = state.setdefault('known_exits', [])
        for key in learned:
            way = claims[key].get('reveals_exit')
            if way in (source.get('exits') or {}) and way not in known:
                known.append(way)  # E2 across rooms: a way learned of elsewhere is known here
    for key in book['learned']:
        # A secret learned anywhere opens its ways here, whether or not this room holds its claim.
        for way in (mm.get('ways') or {}).get(key) or ():
            known = state.setdefault('known_exits', [])
            if way in (source.get('exits') or {}) and way not in known:
                known.append(way)
    threads = dict(state.get('open_threads') or {})
    threads.update(copy.deepcopy(book['threads']))
    if threads:
        state['open_threads'] = threads
    if mm.get('location') and mm['location'] not in book['visited']:
        book['visited'].append(mm['location'])
    return book


# ---------------------------------------------------------------------------
# 5. Book-level conditions and endings (E3)
# ---------------------------------------------------------------------------
def _states(state):
    """(actors, state) for the room in play and every room archived this session."""
    yield state.get('actors') or {}, state
    for room in (state.get('rooms') or {}).values():
        held = (room or {}).get('state') or {}
        yield held.get('actors') or {}, held


def _keys(block, pid):
    return ((block.get('people') or {}).get(pid) or {}).get('keys') or [pid]


def _attitude(block, state, pid):
    from .kit_attitude import LEVELS
    levels = []
    book = state.get(BOOK_KEY) or {}
    for key in _keys(block, pid):
        entry = (state.get('attitudes') or {}).get(key) or (book.get('attitudes') or {}).get(key)
        levels.append(entry['level'] if entry else ((block.get('people') or {}).get(pid) or {}).get('start', 'indifferent'))
    return min(levels, key=LEVELS.index) if levels else 'indifferent'


def holds(cond, source, state):
    """True when a Map condition is met over the session (this room, rooms left, the book).
    ``said`` (a line in one room) and ``judged`` (Kit's call) are never met here."""
    mm = marker(source) or {}
    block = mm.get('book') or {}
    book = state.get(BOOK_KEY) or {}
    kind, value = next(iter(cond.items()))
    if kind == 'any':
        return any(holds(item, source, state) for item in value)
    if kind == 'all':
        return all(holds(item, source, state) for item in value)
    if kind == 'clue_learned':
        return value in set(book.get('learned') or ()) | set(((state.get('claims') or {}).get('learned') or ()))
    if kind == 'clock_full':
        size = (block.get('clocks') or {}).get(value)
        filled = max(int((((state.get('agenda') or {}).get('clocks') or {}).get(value)) or 0),
                     int(((((book.get('agenda') or {}).get('clocks')) or {}).get(value)) or 0))
        return size is not None and filled >= size
    if kind == 'location_reached':
        return value in (book.get('visited') or ()) or value == mm.get('location')
    if kind == 'person_status':
        keys = _keys(block, value['person'])
        return any((actors.get(key) or {}).get('status') in value['is'] for actors, _ in _states(state) for key in keys)
    if kind == 'person_damaged':
        from . import kit_brief
        keys = _keys(block, value)
        for actors, held in _states(state):
            for key in keys:
                if key in actors and kit_brief.holds({'actor_damaged': key}, source, held):
                    return True
        return False
    if kind == 'attitude_at_most':
        from .kit_attitude import LEVELS
        return LEVELS.index(_attitude(block, state, value['person'])) <= LEVELS.index(value['level'])
    return False


def endings_met(source, state):
    block = (marker(source) or {}).get('book') or {}
    return [e for e in block.get('endings') or () if holds(e['when'], source, state)]


def after_commit(source, state):
    """After every commit in a Map room: fold the room into the session book, then latch the
    first ending whose condition now holds."""
    mm = marker(source)
    if not mm:
        return None
    book = fold(source, state)
    if not book.get('ending'):
        met = endings_met(source, state)
        if met:
            book['ending'] = {'id': met[0]['id'], 'kind': met[0]['kind'], 'text': met[0]['text'],
                              'location': mm.get('location')}
    return book.get('ending')


ENDING_RULE = ('The adventure has reached one of its endings ({kind}): {text} Say so plainly this turn: '
               'play out how it lands, then tell the player in your own voice that the adventure is over. '
               'Start nothing new.')


def packet_view(source, state):
    """The private packet's ``module`` block: present once an ending is met, saying so plainly."""
    mm = marker(source)
    if not mm:
        return None
    ending = (state.get(BOOK_KEY) or {}).get('ending')
    if not ending:
        met = endings_met(source, state)
        if not met:
            return None
        ending = {'id': met[0]['id'], 'kind': met[0]['kind'], 'text': met[0]['text']}
    return {'complete': True, 'ending': {k: ending[k] for k in ('id', 'kind', 'text')},
            'rule': ENDING_RULE.format(kind=ending['kind'], text=ending['text'])}


# Endings the engine cannot detect: their condition is Kit's call (``judged``) or something said
# in one room (``said``). Kit declares one in decision.module_ending when the committed fiction
# meets it; the event latches it exactly as a detected ending (Book A's "Wren Fenn has been
# brought back to the mill yard" could never be reached before).
JUDGED_RULE = ('These endings are your call; the engine cannot detect them. When what has happened in '
               'play (committed, not planned or hoped) meets one, declare decision.module_ending '
               '{id, why}: why names what happened that meets it. Never declare one ahead of the fiction.')
MODULE_ENDING_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['id', 'why'],
    'properties': {'id': {'type': 'string'}, 'why': {'type': 'string'}}}


def _needs_judgment(when):
    """True when a condition has a judged or said part: the engine never finds it met alone."""
    if not isinstance(when, dict):
        return False
    if 'judged' in when or 'said' in when:
        return True
    return any(_needs_judgment(part) for key in ('any', 'all') for part in when.get(key) or ())


# A DM always knows when the story is over, whether or not the notes list an ending. When the book's
# map names none (a read of a starter, 2026-12-31: three free games played to the dragon's return and
# could never be recorded as finished), the ending is hers to declare in her own words.
STORY_COMPLETE = {'id': 'story_complete', 'kind': 'judged',
                  'text': 'its story has plainly reached its end in play: its main problem resolved, for good or '
                          'ill (your notes list no ending for this book).'}


def judged_offer(source, state):
    """The book's endings Kit may declare met (none once an ending is latched)."""
    mm = marker(source)
    if not mm or (state.get(BOOK_KEY) or {}).get('ending'):
        return []
    block = mm.get('book') or {}
    if not block.get('endings'):
        return [dict(STORY_COMPLETE)]
    return [{'id': e['id'], 'kind': e['kind'], 'text': e['text']}
            for e in block.get('endings') or () if _needs_judgment(e.get('when'))]


def judged_view(source, state):
    """The private packet's ``module`` block before any ending: the endings that are Kit's call."""
    offer = judged_offer(source, state)
    return {'complete': False, 'judged_endings': offer, 'rule': JUDGED_RULE} if offer else None


def check_module_ending(decl, source, state):
    from .state_context import require
    require(isinstance(decl, dict) and set(decl) == {'id', 'why'}, 'module_ending is {id, why}')
    offered = {e['id'] for e in judged_offer(source, state)}
    require(decl['id'] in offered, 'module_ending names one of the packet\'s module.judged_endings'
            + (' (%s)' % ', '.join(sorted(offered)) if offered else '; there are none to declare now'))
    require(isinstance(decl['why'], str) and len(decl['why'].split()) >= 4,
            'module_ending.why says what happened in play that meets the ending')


def ending_event(decl, turn_id):
    return {'type': 'module_ending', 'ending': decl['id'],
            'evidence': ('Kit judged the ending met with turn %s: %s' % (turn_id, decl['why']))[:400]}


def apply_ending(source, state, event):
    """Latch a judged ending, as after_commit latches a detected one. The first ending stands."""
    from .state_context import require
    mm = marker(source)
    require(mm is not None, 'module_ending needs a Module Map room')
    endings = (mm.get('book') or {}).get('endings') or ()
    found = [e for e in endings if e['id'] == event.get('ending')]
    if not endings and event.get('ending') == STORY_COMPLETE['id']:
        found = [dict(STORY_COMPLETE, when={'judged': True})]
    require(found and _needs_judgment(found[0].get('when')), 'module_ending names a judged ending of this book')
    book = book_state(state, mm)
    if not book.get('ending'):
        book['ending'] = {'id': found[0]['id'], 'kind': found[0]['kind'], 'text': found[0]['text'],
                          'location': mm.get('location'), 'judged': True}


def status_view(state):
    """``status``'s module line: in progress, or complete with the ending met."""
    book = (state or {}).get(BOOK_KEY)
    if not isinstance(book, dict):
        return None
    ending = book.get('ending')
    if ending:
        return {'status': 'complete', 'ending': ending.get('id'), 'kind': ending.get('kind'),
                'text': ending.get('text')}
    return {'status': 'in_progress', 'locations_reached': list(book.get('visited') or ())}
