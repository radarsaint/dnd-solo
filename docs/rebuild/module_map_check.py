"""Check a Kit Module Map (docs/MODULE_MAP.md) and, optionally, project it onto compiled rooms.

    python3 module_map_check.py MAP.json SOURCE.txt                 # schema + spans + references
    python3 module_map_check.py MAP.json SOURCE.txt --project REPO  # also: ingest SOURCE with REPO's
                                                                    # kit_adventure in a temp dir,
                                                                    # project, mount, run the engines

Stdlib only (Python 3.8). Uses ``jsonschema`` when installed, else a small built-in validator
for the subset of draft-07 the schema uses. The projector here is a REFERENCE SKETCH that
proves the contract against today's engines; it is not production code and writes nothing into
the repo (it reads the repo and works in a temporary directory).
"""
import copy
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / 'module_map.schema.json'


# ---------------------------------------------------------------------------
# 1. Schema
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
        return [] if len(hits) == 1 else [f'{path}: matches {len(hits)} of oneOf (needs exactly 1)']
    kinds = {'object': dict, 'array': list, 'string': str, 'boolean': bool, 'null': type(None)}
    kind = schema.get('type')
    if kind == 'integer':
        if not (isinstance(value, int) and not isinstance(value, bool)):
            return [f'{path}: not an integer']
    elif kind and not isinstance(value, kinds[kind]):
        return [f'{path}: not {kind}']
    if 'const' in schema and value != schema['const']:
        out.append(f'{path}: must be {schema["const"]!r}')
    if 'enum' in schema and value not in schema['enum']:
        out.append(f'{path}: {value!r} not in enum')
    if isinstance(value, str):
        if len(value) < schema.get('minLength', 0) or len(value) > schema.get('maxLength', 10 ** 9):
            out.append(f'{path}: length out of range')
        if 'pattern' in schema and not re.search(schema['pattern'], value):
            out.append(f'{path}: does not match {schema["pattern"]}')
    if isinstance(value, int) and not isinstance(value, bool):
        if value < schema.get('minimum', -10 ** 18) or value > schema.get('maximum', 10 ** 18):
            out.append(f'{path}: out of range')
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0) or len(value) > schema.get('maxItems', 10 ** 9):
            out.append(f'{path}: item count out of range')
        for i, item in enumerate(value):
            out += _mini_validate(item, schema.get('items', {}), root, f'{path}[{i}]')
    if isinstance(value, dict):
        if len(value) < schema.get('minProperties', 0):
            out.append(f'{path}: too few properties')
        for key in schema.get('required', ()):
            if key not in value:
                out.append(f'{path}: missing {key}')
        props = schema.get('properties', {})
        for key, item in value.items():
            if 'propertyNames' in schema:
                out += _mini_validate(key, schema['propertyNames'], root, f'{path}.<{key}>')
            if key in props:
                out += _mini_validate(item, props[key], root, f'{path}.{key}')
            elif schema.get('additionalProperties') is False:
                out.append(f'{path}: unexpected {key}')
            elif isinstance(schema.get('additionalProperties'), dict):
                out += _mini_validate(item, schema['additionalProperties'], root, f'{path}.{key}')
    return out


def schema_problems(doc):
    schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
    try:
        import jsonschema
    except ImportError:
        return 'built-in', _mini_validate(doc, schema, schema)
    validator = jsonschema.Draft7Validator(schema)
    return 'jsonschema ' + getattr(jsonschema, '__name__', ''), [
        f'{"/".join(str(p) for p in e.absolute_path)}: {e.message[:200]}' for e in validator.iter_errors(doc)]


# ---------------------------------------------------------------------------
# 2. Spans: checked once, at prep
# ---------------------------------------------------------------------------
def norm(text):
    return ' '.join(str(text or '').replace('’', "'").split()).casefold()


def span_ok(text, span):
    """The kit_adventure._quote_at_source_offset rule: the quote's words, whitespace-flexible,
    start at the offset."""
    words = str(span['quote']).split()
    if not words or not 0 <= span['offset'] < len(text):
        return False
    pattern = r'\s+'.join(re.escape(w) for w in words)
    return re.match(pattern, text[span['offset']:]) is not None


def walk(value, path='$'):
    if isinstance(value, dict):
        yield path, value
        for key, item in value.items():
            yield from walk(item, f'{path}.{key}')
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from walk(item, f'{path}[{i}]')


def span_problems(doc, text):
    out = []
    if hashlib.sha256(text.encode('utf-8')).hexdigest() != doc['book']['source_sha256']:
        out.append('book.source_sha256 does not match the source text')
    for path, node in walk(doc):
        if set(node) == {'offset', 'quote'} and not span_ok(text, node):
            out.append(f'{path}: quote is not at its offset')
        if 'src' in node and 'text' in node and set(node) == {'text', 'src'} and \
                norm(node['text']) not in norm(node['src'].get('quote')):
            out.append(f'{path}: sourced text is not inside its quote')
        if set(node) == {'value', 'src'} and not re.search(r'(?<!\d)%d(?!\d)' % node['value'], node['src']['quote']):
            out.append(f'{path}: DC {node["value"]} is not stated in its quote')
        if ('srd' in node or 'book' in node) and 'src' in node:
            name = node.get('srd') or node.get('book')
            if norm(name) not in norm(node['src']['quote']):
                out.append(f'{path}: stats src does not name {name!r}')
            if 'hp' in node and not re.search(r'(?<!\d)%d(?!\d)' % node['hp'], node['src']['quote']):
                out.append(f'{path}: HP {node["hp"]} is not stated in its quote')
    return out


# ---------------------------------------------------------------------------
# 3. References
# ---------------------------------------------------------------------------
def condition_refs(cond):
    kind, value = next(iter(cond.items()))
    if kind in ('any', 'all'):
        for item in value:
            yield from condition_refs(item)
    elif kind == 'said':
        for who in value['by']:
            yield 'people', who
    elif kind == 'clue_learned':
        yield 'clues', value
    elif kind == 'person_damaged':
        yield 'people', value
    elif kind == 'attitude_at_most':
        yield 'people', value['person']
    elif kind == 'person_status':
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
            out.append(f'{where}: unknown {pool[:-1]} {key!r}')
    need('locations', doc['book']['start'], 'book.start')
    for lid, loc in pools['locations'].items():
        for c in loc['connections']:
            need('locations', c['to'], f'locations.{lid}.connections')
            if c.get('found_by'):
                need('clues', c['found_by'], f'locations.{lid}.connections.found_by')
                reveal = pools['clues'].get(c['found_by'], {}).get('reveals_connection') or {}
                if reveal != {'from': lid, 'to': c['to']} or not c['secret']:
                    out.append(f'locations.{lid}: found_by {c["found_by"]} must reveal this secret connection')
            for who in c.get('guarded_by') or ():
                need('people', who, f'locations.{lid}.guarded_by')
        scene = loc.get('scene') or {}
        for hook in scene.get('hooks') or ():
            need('people', hook['by'], f'locations.{lid}.hooks')
            if pools['people'].get(hook['by'], {}).get('location') != lid:
                out.append(f'locations.{lid}.hooks.{hook["id"]}: by must be someone at this location')
            if hook['primary'] and 'said' not in json.dumps(hook['delivered_when']):
                out.append(f'locations.{lid}.hooks.{hook["id"]}: a primary hook is delivered by speech (said)')
            for pool, key in condition_refs(hook['delivered_when']):
                need(pool, key, f'locations.{lid}.hooks')
        for t in scene.get('thresholds') or ():
            for pool, key in condition_refs(t.get('trigger') or {'any': [{'judged': {}}]}) if t.get('trigger') else ():
                need(pool, key, f'locations.{lid}.thresholds')
            if t.get('shift') and not t.get('trigger'):
                out.append(f'locations.{lid}: a threshold shift needs a trigger')
            for who in (t.get('shift') or {}).get('people') or ():
                need('people', who, f'locations.{lid}.thresholds.shift')
    woken = set()
    for eid, enc in pools['encounters'].items():
        need('locations', enc['location'], f'encounters.{eid}')
        for who in enc['people']:
            need('people', who, f'encounters.{eid}')
            if pools['people'].get(who, {}).get('location') != enc['location']:
                out.append(f'encounters.{eid}: {who} is not placed at {enc["location"]}')
            if enc['trigger']['on'] != 'none':
                woken.add(who)
        for proc in enc.get('on_combat_start') or ():
            need('locations', proc['to'], f'encounters.{eid}.on_combat_start')
            if proc['person'] not in enc['people']:
                out.append(f'encounters.{eid}: a warn_and_return runner must be in the encounter')
        if enc['trigger']['on'] == 'none' and enc['starts_combat']:
            out.append(f'encounters.{eid}: no trigger cannot start combat')
    for pid, p in pools['people'].items():
        need('locations', p['location'], f'people.{pid}')
        if p.get('faction'):
            need('factions', p['faction'], f'people.{pid}.faction')
        for cid in p.get('knows') or {}:
            need('clues', cid, f'people.{pid}.knows')
        for mid, move in (p.get('moves') or {}).items():
            for cid in move.get('needs') or ():
                need('clues', cid, f'people.{pid}.moves.{mid}')
                if cid not in (p.get('knows') or {}):
                    out.append(f'people.{pid}.moves.{mid}: needs a clue {pid} does not know')
            if move.get('ticks'):
                need('clocks', move['ticks'], f'people.{pid}.moves.{mid}')
        if p['hidden'] and pid not in woken:
            out.append(f'people.{pid} is hidden but no encounter trigger wakes them (an orphan)')
        if (p.get('morale') or {}).get('toward'):
            need('locations', p['morale']['toward'], f'people.{pid}.morale')
    for fid, f in pools['factions'].items():
        for who in f['members']:
            need('people', who, f'factions.{fid}.members')
        for mid, move in (f.get('moves') or {}).items():
            if move.get('ticks'):
                need('clocks', move['ticks'], f'factions.{fid}.moves.{mid}')
        if f.get('acts_in') not in (None, '*'):
            for lid in f['acts_in']:
                need('locations', lid, f'factions.{fid}.acts_in')
    for cid, c in pools['clues'].items():
        for where in c.get('found_at') or ():
            need('locations', where['location'], f'clues.{cid}.found_at')
        for who, band in (c.get('known_by') or {}).items():
            need('people', who, f'clues.{cid}.known_by')
            if (pools['people'].get(who, {}).get('knows') or {}).get(cid) != band:
                out.append(f'clues.{cid}.known_by {who} disagrees with people.{who}.knows')
        if c.get('concealed_by'):
            need('people', c['concealed_by']['person'], f'clues.{cid}.concealed_by')
        for lid in c.get('leads_to') or ():
            need('locations', lid, f'clues.{cid}.leads_to')
    for kid, clock in pools['clocks'].items():
        if clock['scope'] != 'book':
            for lid in clock['scope']:
                need('locations', lid, f'clocks.{kid}.scope')
        if clock.get('owner') and clock['owner'] not in pools['people'] and clock['owner'] not in pools['factions']:
            out.append(f'clocks.{kid}: owner names no person or faction')
    for ending in doc['endings']:
        for pool, key in condition_refs(ending['when']):
            need(pool, key, f'endings.{ending["id"]}')
        for lid in ending.get('where') or ():
            need('locations', lid, f'endings.{ending["id"]}.where')
    return out


# ---------------------------------------------------------------------------
# 4. Reference projection (MODULE_MAP.md section B) and the engine smoke test
# ---------------------------------------------------------------------------
def _slug(text):
    return re.sub(r'[^a-z0-9]+', '_', str(text).casefold()).strip('_')[:40] or 'x'


ROOM_LOCAL = ('said', 'clue_learned', 'person_damaged', 'attitude_at_most', 'any')


class Projector:
    """Module Map + one compiled room (kit_adventure.compile_location output and its
    provenance sidecar) -> the per-room JSON today's engines read."""

    def __init__(self, doc, text, index):
        self.m, self.text, self.index = doc, text, index
        self.sha = doc['book']['source_sha256']

    def room_id(self, loc):
        return f'adv-{self.sha[:8]}-{_slug(loc)}'

    def keys(self, pid, base=None):
        """Actor keys are book-global: the person id (``_n`` per head when counted). With
        ``base`` (a slug of the name) these are the keys the compiler gave the same creature."""
        n = self.m['people'][pid].get('count', 1)
        base = base or pid
        return [base] if n == 1 else [f'{base}_{i}' for i in range(1, n + 1)]

    def here(self, loc):
        return {pid: p for pid, p in self.m['people'].items() if p['location'] == loc}

    # -- facts --------------------------------------------------------------------------
    def fact_for(self, room, prov, span, extra):
        """The compiled fact whose cited sentence covers ``span``; else a hidden ``mm_`` fact
        carrying the quote (a DM truth this room needs as a root)."""
        lo, hi = span['offset'], span['offset'] + len(span['quote'])
        best = None
        for key in room['facts']:
            cite = (prov.get('fields') or {}).get(f'facts.{key}') or {}
            if not isinstance(cite.get('offset'), int):
                continue
            a, b = cite['offset'], cite['offset'] + len(cite.get('quote') or '')
            overlap = min(b, hi) - max(a, lo)
            if overlap > 0 and (best is None or overlap > best[0]):
                best = (overlap, key)
        if best:
            return best[1]
        key = f'mm_{hashlib.sha256(span["quote"].encode()).hexdigest()[:8]}'
        if key not in room['facts']:
            room['facts'][key] = {'area': 'here', 'visible': False, 'text': span['quote'][:300]}
            extra.append(key)
        return key

    def spans_of(self, field):
        return [field['src']] if 'src' in field else list(field.get('from') or ())

    def roots_for(self, room, prov, field, extra):
        return [self.fact_for(room, prov, s, extra) for s in self.spans_of(field)[:2]]

    # -- conditions ------------------------------------------------------------------------
    def condition(self, cond, loc, claims):
        """A kit_brief condition for a room-local Module Map condition, or None (book-level: E3)."""
        kind, value = next(iter(cond.items()))
        if kind == 'said':
            out = {'by': [k for pid in value['by'] for k in self.keys(pid) if self.m['people'][pid]['location'] == loc],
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

    # -- the room ----------------------------------------------------------------------------
    def project(self, loc, room, prov):
        from runtime import srd_creatures, kit_adventure
        m, room = self.m, copy.deepcopy(room)
        extra, people = [], self.here(loc)
        exits_to = {}
        for key, edge in room['exits'].items():
            other = next(a for a in edge['areas'] if a != 'here')
            link = (room['areas'].get(other) or {}).get('room_link') or {}
            target = (link.get('adventure') or {}).get('location')
            if target:
                exits_to[target] = key
        # actors: the map is the authority on who is here
        bound, actors = {}, {}
        for pid, p in people.items():
            keys = self.keys(pid)
            compiled = self.keys(pid, _slug(p['name']))  # the compiler's keys for this creature
            bound[pid] = keys
            goal = p.get('goal_now') or p.get('wants')
            for n, key in enumerate(keys, 1):
                actor = copy.deepcopy(room['actors'].get(compiled[n - 1]) or room['actors'].get(key) or {})
                actor.update(name=p['name'] if len(keys) == 1 else f'{p["name"]} {n}', location='here',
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
                    actor['goal_evidence'] = [{'unit': 'book', **s} for s in self.spans_of(goal)]
                if p.get('traits'):
                    actor['traits'] = [t['text'] for t in p['traits']]
                if p.get('voice'):
                    actor['communication_profile'] = dict(p['voice'])
                known = p.get('knows') or {}
                actor['knowledge'] = [m['clues'][c]['truth']['text'] for c in known if m['clues'][c]['exposure'] != 'hidden']
                actor['secrets'] = [m['clues'][c]['truth']['text'] for c in known if m['clues'][c]['exposure'] == 'hidden']
                if p.get('morale', {}).get('line'):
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
                            'text': (p['morale'].get('line') or {}).get('text') or f'The {p["name"].lower()} runs.'})
        for eid, enc in m['encounters'].items():
            if enc['location'] == loc and enc.get('leader'):
                combat['leader'] = bound[enc['leader']][0]
                combat['underlings'] = [k for pid in enc['people'] if pid != enc['leader'] for k in bound[pid]]
        if combat:
            room['combat'] = combat
        # triggers: a map encounter supersedes the compiler's presence-only guess
        triggers, procs = [], []
        covered = {k for enc in m['encounters'].values() if enc['location'] == loc for pid in enc['people'] for k in bound[pid]}
        for t in room.get('triggers') or ():
            if not set(t['actors']) & covered and set(t['actors']) <= set(actors):
                triggers.append(t)
        for eid, enc in m['encounters'].items():
            if enc['location'] != loc or enc['trigger']['on'] == 'none':
                continue
            keys = [k for pid in enc['people'] for k in bound[pid]]
            if enc['trigger']['on'] == 'enter':
                on = {'enter': 'here'}
            else:
                fact = self.fact_for(room, prov, enc['trigger']['feature'], extra)
                handling = room['facts'][fact].setdefault('handling', {'nouns': []})
                handling['nouns'] = sorted(set(handling.get('nouns') or ()) | set(enc['trigger']['nouns']))
                on = {'disturb': fact}
            trigger = {'id': eid, 'on': on, 'actors': keys, 'starts_combat': enc['starts_combat']}
            if enc.get('surprise'):
                s = enc['surprise']
                trigger['surprise'] = {'dc': s['dc']['value']} if 'dc' in s else {'stealth': s['stealth']}
            if enc.get('reveal'):
                trigger['reveal'] = enc['reveal']['text']
            triggers.append(trigger)
            for n, proc in enumerate(enc.get('on_combat_start') or (), 1):
                procs.append({'id': f'{eid}_{n}', 'kind': 'warn_and_return', 'actor': bound[proc['person']][0],
                              'destination_unit': 'book', 'destination_room': self.room_id(proc['to']),
                              'after_rounds': proc['after_rounds'],
                              'evidence': {'unit': 'book', **proc['src']}})
        if triggers:
            room['triggers'] = triggers
        else:
            room.pop('triggers', None)
        if procs:
            room['_timed_procedures'] = procs
        # claims: found here, or known by someone here
        claims, guard = {}, []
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
                claim['reveals_exit'] = exits_to[rc['to']]  # inert until engine step E2
            claims[cid] = claim
            if c['exposure'] == 'hidden':
                guard += list(c.get('guard_words') or ())
        if claims:
            room['claims'] = claims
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
            room['attitudes'] = {**({'start': start} if start else {}), **({'groups': groups} if groups else {})}
        # agenda: people with moves, factions acting here, clocks in scope
        pressures = {}
        for kid, clock in m['clocks'].items():
            if clock['scope'] == 'book' or loc in clock['scope']:
                pressures[kid] = {'segments': clock['segments'], 'ticks_on': clock['ticks_on']['text'],
                                  'when_full': clock['when_full']['text'],
                                  'roots': self.roots_for(room, prov, clock['when_full'], extra), 'areas': ['here']}

        def moves_of(owner, roots):
            out = {}
            for mid, mv in (owner.get('moves') or {}).items():
                item = {'does': mv['does']['text'], 'trigger': mv['trigger'],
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
                agents[fid] = {'kind': 'faction', 'areas': ['here'], 'disposition': 'hostile' if any(
                    m['people'][pid].get('disposition') == 'hostile' for pid in f['members']) else 'neutral',
                    'wants': f['wants']['text'][:200], 'roots': roots, 'moves': moves}
        if agents or pressures:
            room['agenda'] = {'every': 1, 'agents': agents, 'pressures': pressures}
            if m['locations'][loc].get('pace'):
                room['agenda']['pace'] = {'here': m['locations'][loc]['pace']}
        # story
        scene = m['locations'][loc].get('scene') or {}
        story = {}
        if scene.get('about'):
            story['about'] = scene['about']['text']
        if scene.get('purposes'):
            story['purposes'] = [{'what': p['what']['text'], 'for': p['for']['text'], 'roots': []} for p in scene['purposes']]
        hooks = []
        for h in scene.get('hooks') or ():
            cond = self.condition(h['delivered_when'], loc, claims)
            if cond:
                hooks.append({'id': h['id'], 'text': h['text']['text'], 'primary': h['primary'], 'by': bound[h['by']][0],
                              'within_beats': h.get('within_beats', 3), 'delivered_when': cond, 'roots': [bound[h['by']][0]]})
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
            room['story'] = {'here': story}
        if m['locations'][loc].get('situation'):
            room['level_context'] = {'active_here': True, 'pressure_here': m['locations'][loc]['situation']['text']}
        room['_module_map'] = {'version': m['module_map_version'], 'location': loc, 'source_sha256': self.sha,
                               'added_facts': extra, 'dropped_actors': dropped}
        return room


def smoke(doc, source_path, repo):
    """Ingest the source with the repo's own compiler, project, mount, and run each engine."""
    import warnings
    warnings.simplefilter('ignore')
    sys.path.insert(0, str(Path(repo).resolve()))
    from runtime import (kit_adventure, kit_rooms, kit_agenda, kit_claims, kit_brief, kit_world_response,
                         kit_attitude, kit_combat, kit_triggers)
    from runtime.state_context import Runtime
    text = Path(source_path).read_text(encoding='utf-8')
    problems, report = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / 'kit.sqlite'
        kit_adventure.import_adventure(db, text=text)
        index, pinned = kit_adventure._load(db)
        projector = Projector(doc, pinned, index)
        for loc in doc['locations']:
            compiled = kit_adventure.compile_location(db, loc, neighbours=False)
            path = Path(compiled['room'])
            before = json.loads(path.read_text(encoding='utf-8'))
            prov = json.loads(path.with_suffix('.provenance.json').read_text(encoding='utf-8'))
            room = projector.project(loc, before, prov)
            try:
                room = kit_rooms.check_room(room, loc)  # the loader's own mount check
            except kit_rooms.RoomMountError as exc:
                problems.append(f'location {loc}: projected room does not mount: {exc.problems}')
                continue
            rt = Runtime(Path(tmp) / f'play_{_slug(loc)}.sqlite')
            try:
                rt.initialize(room, 'here')
                _, state = rt.load()
                kit_rooms.check_context(room, state)
                agenda = kit_agenda.agenda_here(room, state) or {}
                claims = (kit_claims.claims_here(room, state, None) if room.get('claims') else {}) or {}
                brief = kit_brief.brief(room, state)
                late = copy.deepcopy(state)
                late.setdefault('story', {})['here'] = {'beats': 3, 'delivered': [], 'scene': kit_brief.scene_key(state)}
                offer = kit_world_response.offer(room, state, {'kind': 'action'}) or {}
                fighters = kit_combat.config(room).get('actors') or {}
                report[loc] = {
                    'compiled_before': {'actors': len(before['actors']), 'claims': len(before.get('claims') or {}),
                                        'agenda': bool(before.get('agenda')), 'story': bool(before.get('story'))},
                    'agenda': {'agents': sorted(agenda.get('agents') or {}), 'pressures': sorted(agenda.get('pressures') or {}),
                               'must_advance': agenda.get('must_advance')},
                    'claims_here': {k: {'pc_band': v['pc_band'], 'npc_bands': v['npc_bands']}
                                    for k, v in (claims.get('claims') or {}).items()},
                    'brief': {'wants': {p['actor']: p.get('wants') for p in brief['present']},
                              'hooks': [h['id'] for h in brief['hooks']],
                              'raise_now_after_3_beats': kit_brief.brief(room, late)['raise_now'],
                              'thresholds': len(brief['thresholds']), 'endings': brief['endings']},
                    'world_response_offer': {k: v['goal_authority'] for k, v in (offer.get('actors') or {}).items()},
                    'attitudes': kit_attitude.attitudes_here(room, state),
                    'fighters': {k: bool(v.get('retreat')) for k, v in fighters.items()},
                    'triggers': [(t['id'], t['on'], t.get('starts_combat', True)) for t in kit_triggers.pending(room, state)],
                    'timed_procedures': [p['id'] for p in room.get('_timed_procedures') or ()],
                    'added_facts': room['_module_map']['added_facts'],
                    'dropped_actors': room['_module_map']['dropped_actors'],
                }
            except Exception as exc:  # report every room, never stop at the first
                problems.append(f'location {loc}: {type(exc).__name__}: {exc}')
            finally:
                rt.close()
    return problems, report


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    doc = json.loads(Path(argv[0]).read_text(encoding='utf-8'))
    text = Path(argv[1]).read_text(encoding='utf-8')
    how, problems = schema_problems(doc)
    print(f'schema ({how}): {"OK" if not problems else "FAIL"}')
    for p in problems[:40]:
        print('  ', p)
    failed = bool(problems)
    if not problems:
        for label, check in (('spans', lambda: span_problems(doc, text)), ('references', lambda: reference_problems(doc))):
            found = check()
            failed = failed or bool(found)
            print(f'{label}: {"OK" if not found else "FAIL"}')
            for p in found[:40]:
                print('  ', p)
    if '--project' in argv and not failed:
        repo = argv[argv.index('--project') + 1]
        found, report = smoke(doc, argv[1], repo)
        failed = failed or bool(found)
        print(f'projection onto compiled rooms (repo engines, unchanged): {"OK" if not found else "FAIL"}')
        for p in found:
            print('  ', p)
        print(json.dumps(report, indent=1, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
