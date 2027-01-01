"""Room loader: mount any room file in the repo's room format, chain rooms in one session.

This module is the design; the short version:

* ``load_room(path)`` reads a room file and checks, up front, only what the first framing
  needs (stage 1/2: areas, exits, facts, actors, the starting area) plus a structural
  check of every later-stage block, without building any of it. A room that cannot mount
  raises ``RoomMountError``: ``problems`` names what is missing for the host, and
  ``TABLE_LINE`` is the plain, brief line Kit says at the table instead of improvising.
* An area may carry ``room_link`` ({room: <path>, area: <area in that room>}). Arriving in
  it mounts that room (``Runtime.mount_room``): the room left is archived with how it
  resolved (left or bypassed), the PC carries over (HP, gold, what they took), and nothing
  room-scoped crosses. Coming back restores the archived room.
* ``stage(source, state)`` says where play is in a room: approach, first_look, explore, or
  resolution. Stages are read from state, not a rail: a PC may start in, barge into, or
  bypass any of them.

Mechanic blocks are optional and turn on only from what the file declares (combat,
claims, story, attitudes, agenda, texture_palette). No model calls.
"""
import copy
import json
import re
import warnings
from pathlib import Path

from .state_context import PLAYER_NOTE_LIMIT, InvalidChange

ROOT = Path(__file__).resolve().parents[1]

# What Kit says at the table when a room cannot mount. Plain and brief: no improvised
# room, no engineering talk. (GPT owns Kit's voice; this is the floor, not a style.)
TABLE_LINE = "I can't run that room yet; it isn't set up for play. We can stop here or go another way."

REQUIRED = ('id', 'starting_area', 'areas', 'exits', 'facts', 'actors')
# Every block a room file may declare. Anything else is an unsupported feature: the loader
# refuses it rather than mounting a room whose data nothing reads.
KNOWN_BLOCKS = set(REQUIRED) | {
    'resources', 'fixture_only', 'stub', 'source_ref', 'map_ref', 'test_precondition', 'level_context',
    'campaign_context', 'public_performance', 'numeric_facts', 'leak_phrases', 'leak_keywords', 'claims',
    'room_rules', 'attitudes', 'story', 'texture_palette', 'combat', 'agenda',
    'triggers'}
# The JSON type of each block (anything not listed is an object). A wrong type is refused at
# mount, before any engine reads it.
BLOCK_TYPES = {'id': str, 'starting_area': str, 'source_ref': str, 'map_ref': str, 'test_precondition': str,
               'fixture_only': bool, 'stub': bool, 'room_rules': list, 'triggers': list}
CARRIED_LIMIT = 24  # things taken out of rooms, kept as text; the oldest go first
STAGES = ('approach', 'first_look', 'explore', 'resolution')

# State that belongs to the character and the session; everything else belongs to the room
# and is archived when the PC leaves it (state_context.Runtime.mount_room).
SESSION_KEYS = ('schema_version', 'kit', 'player_character', 'player_sheet', 'pc_state', 'roll_seed',
                'elapsed_seconds', 'rooms', 'carried', 'scene_id', 'scenes_closed', 'memory_trimmed',
                'pc_conditions', 'pc_condition_terms', 'campaign_log', 'pc_resources',
                'sheet_import', 'long_rests', 'party', 'places', 'source_warnings',
                'book',  # book: a Module Map book's session-wide state (runtime/kit_module_map.py, E1)
                'with_party', 'party_stayed')  # who travels with the PC (runtime/kit_with_party.py)


class RoomMountError(InvalidChange):
    """A room that cannot mount. str() is the host's error; table_line is Kit's."""

    def __init__(self, room, problems):
        self.room, self.problems, self.table_line = str(room), list(problems), TABLE_LINE
        super().__init__(f"Room {self.room} can't be mounted: " + '; '.join(self.problems))

    def host_view(self):
        return {'stage': 'rejected', 'error': 'room_unmountable', 'room': self.room,
                'problems': self.problems, 'table_line': self.table_line, 'committed': False}


def room_path(ref):
    path = Path(ref)
    return path if path.is_absolute() else ROOT / path


def read_room(ref):
    path = room_path(ref)
    if not path.is_file():
        raise RoomMountError(ref, [f'no room file at {path}'])
    try:
        source = json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, UnicodeDecodeError) as exc:
        raise RoomMountError(ref, [f'not valid JSON ({exc})']) from None
    if not isinstance(source, dict):
        raise RoomMountError(ref, ['the file is not a JSON object'])
    return source


def first_framing_problems(source):
    """What stage 1 and 2 need, checked up front: the areas, exits, facts, and actors the
    PC can meet on arrival, and a starting area. Names every problem, not just the first."""
    problems = [f'missing {key}' for key in REQUIRED if key not in source]
    if problems:
        return problems
    problems = block_type_problems(source)
    if problems:
        return problems
    areas = source['areas']
    if not areas:
        return ['areas must name at least one area']
    problems = [f'area {key} must be an object' for key, area in areas.items() if not isinstance(area, dict)]
    if problems:
        return problems
    problems = area_field_problems(areas)
    if problems:
        return problems
    if source['starting_area'] not in areas:
        problems.append(f"starting_area {source['starting_area']!r} is not one of the areas")
    for key, edge in source['exits'].items():
        ends = edge.get('areas') if isinstance(edge, dict) else None
        if not (isinstance(ends, list) and len(ends) == 2 and len(set(ends)) == 2 and all(a in areas for a in ends)):
            problems.append(f'exit {key} must join two of the areas')
        elif not isinstance(edge.get('secret'), bool):
            problems.append(f'exit {key} needs secret true or false')
        elif not all(isinstance((edge.get('labels') or {}).get(a), str) for a in ends):
            problems.append(f'exit {key} needs a label as seen from each of its two areas')
    for key, fact in source['facts'].items():
        if key.startswith('_'):
            continue
        if not (isinstance(fact, dict) and fact.get('area') in areas and isinstance(fact.get('text'), str)
                and isinstance(fact.get('visible'), bool)):
            problems.append(f'fact {key} needs an area, text, and visible')
            continue
        handling = fact.get('handling')
        if handling is not None and not (isinstance(handling, dict) and handling.get('nouns') and
                                         (handling.get('holds') is None or handling['holds'] in source['facts'])):
            problems.append(f'fact {key} handling needs nouns, and holds must name a fact')
        elif handling is not None and handling.get('parts') is not None and not (
                isinstance(handling['parts'], list) and
                all(isinstance(part, str) and part.strip() for part in handling['parts'])):
            problems.append(f'fact {key} handling parts must be a list of words (the claw of a carcass)')
        if isinstance(handling, dict):
            for field in ('interior', 'contents'):
                # What lies behind a watched feature (#97 review): never shown until it fires.
                value = handling.get(field)
                if value is not None and not (isinstance(value, list) and
                                              all(isinstance(w, str) and w.strip() for w in value)):
                    problems.append(f'fact {key} handling {field} must be a list of words')
    for key, actor in source['actors'].items():
        if not (isinstance(actor, dict) and actor.get('location') in areas and actor.get('status')):
            problems.append(f'actor {key} needs a location among the areas and a status')
        elif actor.get('status') == 'hidden':
            # Hidden is left only by a trigger, and seen by nobody before it: visible must be false.
            if actor.get('visible') is not False:
                problems.append(f'actor {key} is hidden and needs "visible": false until its trigger fires')
    for key, area in areas.items():
        link = area.get('room_link')
        if link is not None and not (isinstance(link, dict) and isinstance(link.get('room'), str)
                                     and isinstance(link.get('area'), str)):
            problems.append(f'area {key} room_link needs room and area')
    from .kit_reveal import check_layer
    return problems + secrecy_problems(source) + tease_problems(source) + fighter_problems(source) + \
        alarm_problems(source) + check_layer(source)


class RoomWarning(UserWarning):
    """A room that mounts but will make Kit invent something the file should say."""


ALARM_WORDS = re.compile(r"\b(bells?|horns?|gongs?|alarms?|whistles?|klaxons?|signal fires?|"
                         r"(?:shouts?|calls?|cr(?:y|ies)) for help|raises? the alarm)\b", re.I)


def alarm_problems(source):
    """A fact's ``alarm`` says who answers it: ``responders`` (each ``who``, ``count``, and a
    ``stat_block`` the engine can use) and ``arrives_in_rounds`` (watchroom playtest: Kit had
    to invent the bell's responders)."""
    from . import srd_creatures
    problems = []
    for key, fact in (source.get('facts') or {}).items():
        alarm = fact.get('alarm') if isinstance(fact, dict) else None
        if alarm is None:
            continue
        responders = alarm.get('responders') if isinstance(alarm, dict) else None
        if not (isinstance(responders, list) and responders and all(
                isinstance(r, dict) and isinstance(r.get('who'), str) and r['who'].strip() and
                type(r.get('count')) is int and r['count'] >= 1 and srd_creatures.stat_block(r.get('stat_block'))
                for r in responders) and type(alarm.get('arrives_in_rounds')) is int and alarm['arrives_in_rounds'] >= 0):
            problems.append(f'fact {key} alarm needs responders (each who, count 1+, stat_block inline or '
                            '{"srd": ...}) and arrives_in_rounds (0+)')
    return problems


def alarm_warnings(source):
    """Facts that read as an alarm (a bell, a horn, a shout for help) with no responders."""
    return [f'fact {key} looks like an alarm ({ALARM_WORDS.search(json.dumps(fact)).group(0)}) but lists no '
            'responders: add "alarm": {"responders": [{"who", "count", "stat_block"}], "arrives_in_rounds"} '
            'or Kit will have to invent who answers it'
            for key, fact in (source.get('facts') or {}).items()
            if isinstance(fact, dict) and 'alarm' not in fact and ALARM_WORDS.search(json.dumps(fact))]


def fighters(source):
    """Actors who can fight: armed (``armed`` true), guarding an exit (``guards``), starting
    hostile, or carrying combat stats already."""
    start = ((source.get('attitudes') or {}).get('start') or {}) if isinstance(source.get('attitudes'), dict) else {}
    combat = ((source.get('combat') or {}).get('actors') or {}) if isinstance(source.get('combat'), dict) else {}
    return [key for key, actor in (source.get('actors') or {}).items() if isinstance(actor, dict) and (
        actor.get('armed') is True or actor.get('guards') or start.get(key) == 'hostile' or
        actor.get('stat_block') is not None or key in combat)]


def fighter_problems(source):
    """Every actor who can fight has a stat block the combat engine can use: inline
    (ac, hp, attacks) or an SRD reference ({"srd": "Guard"}, runtime/srd_creatures.py), or an
    entry in the room's combat block (watchroom playtest: the warden's fight ran off-engine)."""
    from . import srd_creatures
    combat = ((source.get('combat') or {}).get('actors') or {}) if isinstance(source.get('combat'), dict) else {}
    problems = []
    for key in fighters(source):
        actor = source['actors'][key]
        if key in combat and actor.get('stat_block') is None:
            continue
        if srd_creatures.stat_block(actor.get('stat_block')) is None:
            problems.append(f'actor {key} can fight but has no usable stat_block: give one inline '
                            f'(ac, hp, attacks) or cite an SRD creature, e.g. {{"srd": "Guard"}} '
                            '(known: any SRD 5.1 creature by name)')
        guards = actor.get('guards')
        if guards is not None and not (isinstance(guards, list) and all(g in (source.get('exits') or {}) for g in guards)):
            problems.append(f'actor {key} guards must list exit ids')
    return problems


AREA_STRINGS = ('called', 'arrival')  # optional; `name` is required
AREA_BOOLS = ('outside', 'beyond', 'no_refreshment')


def area_field_problems(areas):
    """Each area's own fields have their JSON types: `name` a non-empty string (Nagatha,
    705df01: a numeric name loaded), `called` and `arrival` strings, flags booleans."""
    problems = []
    for key, area in areas.items():
        if not (isinstance(area.get('name'), str) and area['name'].strip()):
            problems.append(f'area {key} name must be a non-empty string')
        problems += [f'area {key} {field} must be a string' for field in AREA_STRINGS
                     if field in area and not isinstance(area[field], str)]
        problems += [f'area {key} {field} must be true or false' for field in AREA_BOOLS
                     if field in area and not isinstance(area[field], bool)]
    return problems


def block_type_problems(source):
    problems = []
    for key, value in source.items():
        if key.startswith('_') or key not in KNOWN_BLOCKS:
            continue  # unsupported blocks are named by unsupported()
        kind = BLOCK_TYPES.get(key, dict)
        if key in ('id', 'starting_area'):
            if not (isinstance(value, str) and value.strip()):
                problems.append(f'{key} must be a non-empty string')
        elif not isinstance(value, kind) or (kind is bool) != isinstance(value, bool):
            problems.append(f'{key} must be {_KIND_NAMES[kind]}')
    return problems


_KIND_NAMES = {str: 'a string', bool: 'true or false', list: 'a list', dict: 'an object'}


def _strings(value, minimum=1):
    return isinstance(value, list) and len(value) >= minimum and all(isinstance(v, str) and v.strip() for v in value)


def secrecy_problems(source):
    """The leak guards' blocks (kit_guards.leak_sets / leak_phrases), by shape and reference:
    a malformed guard would otherwise mount and then fail mid-play, in the guard itself."""
    problems = []
    for key, entry in (source.get('leak_keywords') or {}).items():
        if key.startswith('_'):
            continue
        if not isinstance(entry, dict):
            problems.append(f'leak_keywords {key} must be an object')
            continue
        groups = entry.get('groups')
        if not (isinstance(groups, list) and groups and all(_strings(group) for group in groups)):
            problems.append(f'leak_keywords {key} needs groups: one or more lists of non-empty words')
        revealed = entry.get('revealed_by')
        if revealed is not None:
            facts = [revealed] if isinstance(revealed, str) else revealed
            if not _strings(facts, minimum=0):
                problems.append(f'leak_keywords {key} revealed_by must name a fact or a list of facts')
            else:
                problems += [f'leak_keywords {key} revealed_by names no fact: {fact!r}'
                             for fact in facts if fact not in source['facts']]
    phrases = source.get('leak_phrases')
    if phrases is not None:
        listed = phrases.get('phrases', [])
        if not _strings(listed, minimum=0):
            problems.append('leak_phrases phrases must be a list of non-empty strings')
            listed = []
        named = phrases.get('player_may_name', [])
        if not _strings(named, minimum=0):
            problems.append('leak_phrases player_may_name must be a list of non-empty strings')
        else:
            lowered = {p.casefold() for p in listed}
            problems += [f'leak_phrases player_may_name {name!r} is not one of the phrases'
                         for name in named if name.casefold() not in lowered]
    return problems


def approaches(source):
    """Outside areas the PC can stand in before going in: outside, not marked ``beyond``
    (past the room), and joined by an exit to an inside area."""
    areas = source.get('areas') or {}
    inside = set(room_areas(source))
    found = []
    for key, area in areas.items():
        if not (isinstance(area, dict) and area.get('outside')) or area.get('beyond'):
            continue
        if any(isinstance(edge, dict) and key in (edge.get('areas') or ()) and inside & set(edge.get('areas') or ())
               for edge in (source.get('exits') or {}).values()):
            found.append(key)
    return found


def tease_problems(source):
    """Brendon's ruling: the doorway carries the room's tease (what can be seen or heard from
    outside that points toward the hook, and who is audibly there). An approach without one
    does not mount."""
    problems = []
    hooks = {hook.get('id') for story in (source.get('story') or {}).values() if isinstance(story, dict)
             for hook in story.get('hooks') or () if isinstance(hook, dict)}
    for key in approaches(source):
        tease = source['areas'][key].get('tease')
        if not (isinstance(tease, dict) and isinstance(tease.get('text'), str) and tease['text'].strip()):
            problems.append(f'area {key} is an approach and needs a tease: text (what is seen or heard from '
                            'outside that points toward the hook), points_to (the hook), heard (who is audible)')
            continue
        if hooks and tease.get('points_to') not in hooks:
            problems.append(f"area {key} tease points_to {tease.get('points_to')!r} is not a story hook")
        heard = tease.get('heard', [])
        if heard is None:
            heard = []
        elif isinstance(heard, (str, dict)):
            heard = [heard]
        if not isinstance(heard, list):
            problems.append(f'area {key} tease heard must be a list of {HEARD_EXAMPLE} entries '
                            f'(or {HEARD_AMBIENT} when nobody is named). A plain string is the sound.')
            continue
        normalized = []
        for item in heard:
            fixed = _heard_item(item)
            if fixed is None:
                problems.append(
                    f'area {key} tease heard entry {item!r} needs a sound. '
                    f'Each entry is {HEARD_EXAMPLE}, or {HEARD_AMBIENT} when nobody is named. '
                    'A plain string is taken as that sound with actor "none".')
                continue
            normalized.append(fixed)
            if fixed['actor'] != 'none' and fixed['actor'] not in (source.get('actors') or {}):
                problems.append(f"area {key} tease heard {fixed['actor']!r} is not an actor")
            elif fixed['actor'] != 'none' and ((source.get('actors') or {}).get(fixed['actor']) or {}).get('status') == 'hidden':
                # A heard actor is named to Kit and the player: a hidden one would be given away.
                problems.append(f"area {key} tease heard {fixed['actor']!r} is hidden until a trigger "
                                'fires; put the sound in the tease text without naming it')
        tease['heard'] = normalized
    return problems


HEARD_EXAMPLE = '{"actor": "warden", "sound": "a chair creaking"}'
HEARD_AMBIENT = '{"actor": "none", "sound": "water dripping"}'


def _heard_item(item):
    """A tease.heard entry as {actor, sound}. A string, or a sound with no actor, is ambient."""
    if isinstance(item, str) and item.strip():
        return {'actor': 'none', 'sound': item.strip()}
    if not isinstance(item, dict):
        return None
    actor = item.get('actor', 'none')
    if not isinstance(actor, str) or not actor.strip():
        actor = 'none'
    else:
        actor = actor.strip()
    sound = item.get('sound')
    if not (isinstance(sound, str) and sound.strip()):
        return None
    return {'actor': actor, 'sound': sound.strip()}


def unsupported(source):
    problems = [f'unsupported block {key!r}' for key in source if not key.startswith('_') and key not in KNOWN_BLOCKS]
    return problems


def later_stage_problems(source):
    """Every later-stage block, validated without being built: no card engine, no brief, no
    fight is created here. The texture palette is not checked here at all: it is checked per
    area the first time play draws on it (kit_texture.area_palette)."""
    from . import kit_agenda, kit_attitude, kit_brief, kit_claims, kit_triggers
    problems = []
    checks = [('claims', kit_claims.compile_claims), ('attitudes', kit_attitude.compile_attitudes),
              ('agenda', kit_agenda.compile_agenda),
              ('story', kit_brief.compile_story), ('triggers', kit_triggers.compile_triggers)]
    for block, check in checks:
        if source.get(block):
            try:
                check(source)
            except (InvalidChange, KeyError, TypeError, AttributeError) as exc:
                problems.append(f'{block}: {exc}')
    if not any(problem.startswith('triggers:') for problem in problems):
        # Hidden is left only by a trigger: a hidden actor no trigger wakes would never appear.
        woken = {key for trigger in (source.get('triggers') or ()) for key in trigger['actors']}
        # A source-checked opening can introduce a speaker on a later, marked
        # read-aloud chunk. Its introduction is committed by opening_cursor and
        # actor_status, not a combat/enter trigger; it is not an orphan.
        staged = (set(source.get('_opening_staged_people') or ())
                  if source.get('_opening_verified') is True else set())
        # In a source-attested opening, the native Perception/Stealth path can
        # reveal actors through actor_status even without an entry trigger.
        # These are not orphan actors: the accepted scene gives them an explicit
        # discovery path, and its staged people have a read-aloud reveal path.
        discoverable = (set(source.get('_opening_people') or ())
                        if source.get('_opening_verified') is True else set())
        problems += [f'actor {key} is hidden but no trigger wakes it (an orphan: it would never appear)'
                     for key, actor in (source.get('actors') or {}).items()
                     if isinstance(actor, dict) and actor.get('status') == 'hidden'
                     and key not in woken and key not in staged and key not in discoverable]
    return problems


def tease_warnings(source):
    """A tease in a room with no story hooks whose points_to names nothing in the file (no
    hook, fact, actor or area): it mounts, but the author hears it (PR 145 bug 11: a typo
    pointed nowhere, silently). Rooms with hooks are held to them by tease_problems."""
    if any(isinstance(story, dict) and story.get('hooks') for story in (source.get('story') or {}).values()):
        return []
    known = set(source.get('facts') or {}) | set(source.get('actors') or {}) | set(source.get('areas') or {})
    lines = []
    for key in approaches(source):
        tease = source['areas'][key].get('tease')
        points = tease.get('points_to') if isinstance(tease, dict) else None
        if points is not None and points not in known:
            lines.append(f'area {key} tease points_to {points!r} names no story hook, fact, actor or area in '
                         'this room: fix the id, or the tease points nowhere')
    return lines


def check_room(source, ref='room'):
    problems = first_framing_problems(source)
    if not problems:
        problems = unsupported(source) or later_stage_problems(source)
    if problems:
        raise RoomMountError(ref, problems)
    for line in alarm_warnings(source) + tease_warnings(source):
        warnings.warn(f'ROOM WARNING {ref}: {line}', RoomWarning, stacklevel=3)
    source.setdefault('resources', {})
    return source


def load_room(ref):
    source = read_room(ref)
    try:
        return check_room(source, ref)
    except RoomMountError:
        raise
    except (AttributeError, TypeError, KeyError, ValueError, IndexError) as exc:
        # A shape no check above names yet: still Kit's plain line, never a traceback.
        raise RoomMountError(ref, [f'malformed room data ({type(exc).__name__}: {exc})']) from None


def load_link(link, db=None):
    """The room an area's ``room_link`` leads to, checked down to its arrival area. A link
    into an imported adventure location that is not compiled yet is compiled first
    (runtime/kit_adventure.py), so moving on needs no host step. ``db`` is this save: the
    link is read against it, never against the save a cached room file was made for."""
    if isinstance(link, dict) and link.get('adventure'):
        from .kit_adventure import local_link
        link = local_link(link, db)
        from .kit_adventure import ensure_compiled
        ensure_compiled(link)
    source = load_room(link['room'])
    from .kit_adventure import resolved_arrival
    if resolved_arrival(link,source) not in source['areas']:
        raise RoomMountError(link['room'], [f"room_link area {link['area']!r} is not one of its areas"])
    return source


def _same_file(a, b):
    return room_path(a).resolve() == room_path(b).resolve()


def inward(source, area):
    """Where the PC stands when Kit's go puts him inside (kit_acts go.into): past a threshold
    area, by an open (not secret) way, into the room's own starting area. Else ``area``."""
    start = source.get('starting_area')
    if area == start or not (source['areas'].get(area) or {}).get('outside') or start not in source['areas']:
        return area
    ways = [e for e in (source.get('exits') or {}).values()
            if area in (e.get('areas') or ()) and start in (e.get('areas') or ()) and not e.get('secret')]
    return start if ways else area


def _same_place(a, b):
    """The same room file, or the same compiled room of the same book: an adventure's rooms are
    stored as rooms/<book sha>/<place>.json, so those three parts name the place wherever the
    save lives (Book A bench, 2026-12-19: room links copied from a shared prep cache named another
    save's folder, and every walk of two hops or more was refused).
    """
    try:
        first, second = room_path(a), room_path(b)
        if first.resolve() == second.resolve():
            return True
    except (OSError, ValueError):
        return False
    tail = [part.casefold() for part in first.parts[-3:]], [part.casefold() for part in second.parts[-3:]]
    return len(tail[0]) == 3 and tail[0][0] == 'rooms' and tail[0] == tail[1]


def known_routes(source, state):
    """The places he has been that lie more than one way on, and the known way to each, for a
    walk told in one breath ("back up the stair, through the mill, out to the yard"): {room id:
    {"name", "hops": [{"exit", "into"?}, ...], "through": [names of the places passed]}}.

    Only rooms he has been in (state["rooms"]) and exits he knows are walked; nothing new is
    loaded from the book or compiled. Each hop into another room goes inside it (Book A rerun,
    2026-12-15: Kit walked the player and Wren home in one telling and the tools moved him one place).
    """
    archive = state.get('rooms') or {}
    kept = {rid: ((value.get('state') or {}).get('room') or {}).get('path') for rid, value in archive.items()}
    sources = {source.get('id'): source}
    here = source.get('id')
    queue = [(here, state.get('area'), [], [])]
    reached = {here}
    out = {}
    while queue:
        rid, start, hops, through = queue.pop(0)
        src = sources[rid]
        known = state.get('known_exits') if rid == here else (archive[rid].get('state') or {}).get('known_exits')
        exits = src.get('exits') or {}
        inner, frontier = {start: hops}, [start]
        while frontier:
            area = frontier.pop(0)
            for key in known or ():
                ends = (exits.get(key) or {}).get('areas') or ()
                if area in ends:
                    other = next((a for a in ends if a != area), None)
                    if other and other not in inner:
                        inner[other] = inner[area] + [{'exit': key}]
                        frontier.append(other)
        name = ((src.get('areas') or {}).get(src.get('starting_area')) or {}).get('name') or rid
        for area, path in inner.items():
            link = ((src.get('areas') or {}).get(area) or {}).get('room_link')
            if not link or len(path) == len(hops):
                continue
            target = next((r for r, p in kept.items() if p and _same_place(p, link['room'])), None)
            if not target or target in reached:
                continue
            try:
                other_source = load_room(kept[target])
            except (InvalidChange, OSError, ValueError):
                continue
            from .kit_adventure import resolved_arrival
            arrival = inward(other_source, resolved_arrival(link, other_source))
            if arrival not in (other_source.get('areas') or {}):
                continue
            reached.add(target)
            sources[target] = other_source
            walked = path[:-1] + [{**path[-1], 'into': True}]
            passed = through + ([name] if rid != here else [])
            out[target] = {'name': ((other_source.get('areas') or {}).get(other_source.get('starting_area')) or {})
                           .get('name') or (other_source['areas'][arrival] or {}).get('name') or target,
                           'hops': walked, 'through': passed}
            queue.append((target, arrival, walked, passed))
    return out


def arrive(old_source, state, link, inside=False, db=None):
    """(the linked room, the state on arrival in it): the room loaded and checked, the room
    left archived, the arrival area observed, and the new room's context within its caps."""
    from .state_context import Runtime
    from .kit_adventure import local_link
    link = local_link(link, db)
    source = load_link(link)
    seen = ((state.get('rooms') or {}).get(source.get('id')) or {}).get('state', {}).get('room', {}).get('path')
    if source.get('id') == old_source.get('id') or seen and _same_file(seen, link['room']) is False:
        # Room ids key the archive: a second file with the same id would overwrite a room left.
        raise RoomMountError(link['room'], [f"room id {source.get('id')!r} is already used by another room file"])
    from .kit_adventure import resolved_arrival
    arrival=resolved_arrival(link,source)
    if inside:  # Kit's words put the PC inside, not on the doorstep
        arrival = inward(source, arrival)
    new = mounted_state(old_source, state, source, arrival, link['room'])
    if arrival!=link['area'] and not inside:
        new['room']['arrival_compatibility']={'requested':link['area'],'resolved':arrival,
            'basis':'Pinned indexed one-way connection; legacy reciprocal anchor absent.'}
    Runtime._observe(new, source)
    check_context(source, new, ref=link['room'])
    return source, new


# Room context budgets (Claude's review of #87): the room file's own share of Kit's private input,
# dm_only without play-grown canon and procedure state, and claims_here. They were set just above
# the richest suite room (6c) and refused anything richer; a real book's opening came in 71 bytes
# over and the book never opened (free play, 2026-12-31). Brendon: "right now the cap is
# arbitrary". A room is never refused for its size. The budget still bounds the room's share so
# Kit's memory is not trimmed to make room: over it, the clues furthest down the room lose their
# supporting detail (fit_claims_here), never a truth; what is still over is noted, not refused.
DM_ONLY_ROOM_MAX_BYTES = 9700
CLAIMS_HERE_MAX_BYTES = 3150
PLAY_GROWN_DM_ONLY = ('canon_here', 'procedures_private')  # bounded by their own limits
# What every clue keeps, however rich the room: what it is about, its truth, its DC and the PC's band.
CLAIM_CORE = ('about', 'truth', 'dc', 'pc_band', 'player_roll')


def context_over(source, state, dm_only=None, claims=None):
    """The room's parts over their budget, as plain notes ([] when it fits). Never raises."""
    from . import kit_claims
    from .state_context import Runtime, encode
    if dm_only is None:
        dm_only = Runtime.dm_only(source, state)
    if claims is None and source.get('claims'):
        claims = kit_claims.claims_here(source, state, state.get('player_sheet'))
    room_part = {k: v for k, v in dm_only.items() if k not in PLAY_GROWN_DM_ONLY}
    over = []
    for name, value, cap in (('dm_only', room_part, DM_ONLY_ROOM_MAX_BYTES),
                             ('claims_here', claims or {}, CLAIMS_HERE_MAX_BYTES)):
        size = len(encode(value).encode())
        if size > cap:
            over.append('%s is %d bytes in area %s (budget %d)' % (name, size, state.get('area'), cap))
    return over


def check_context(source, state, dm_only=None, claims=None, ref=None):
    """Kept for callers that checked a room's size at mount: a room is never refused for its size
    (context_over says what is over; fit_claims_here makes the packet's share fit)."""
    return context_over(source, state, dm_only=dm_only, claims=claims)


def fit_claims_here(packet, cap=CLAIMS_HERE_MAX_BYTES):
    """Fit Kit's claims_here to its budget in place: from the last clue up, drop the supporting
    detail (the book's quote, each NPC's band, passives) and keep CLAIM_CORE. Returns the ids
    slimmed. A clue is never dropped; a room still over after this goes out as it is."""
    from .state_context import encode
    slimmed = []
    claims = (packet or {}).get('claims') or {}
    for key in reversed(list(claims)):
        if len(encode(packet).encode()) <= cap:
            break
        entry = claims[key]
        core = {field: entry[field] for field in CLAIM_CORE if field in entry}
        if core != entry:
            core['detail'] = 'slimmed to fit; look up its place for the rest'
            claims[key] = core
            slimmed.append(key)
    return slimmed


def outside(source, area):
    return bool(((source.get('areas') or {}).get(area) or {}).get('outside'))


def room_areas(source):
    return [key for key, area in (source.get('areas') or {}).items() if not (area or {}).get('outside')]


def resolution(source, state):
    """How the PC left this room: 'left' (they were inside) or 'bypassed' (never went in)."""
    inside = set(room_areas(source))
    return 'left' if inside & set(state.get('visited') or ()) else 'bypassed'


def stage(source, state):
    """Where play stands in this room, read from state (never a rail):
    approach (outside, not yet in), first_look (inside, no turn yet in this area),
    explore (inside, play under way), resolution (outside again, or past it: left or bypassed)."""
    area = state.get('area')
    if outside(source, area) and ((source.get('areas') or {}).get(area) or {}).get('beyond'):
        return 'resolution'  # past the room: going on without going in is a bypass
    if outside(source, area):
        visited_inside = set(room_areas(source)) & set(state.get('visited') or ())
        others = [a for a in state.get('visited') or () if outside(source, a) and a != area]
        if visited_inside or others:
            return 'resolution'
        return 'approach'
    turns_here = (state.get('room') or {}).get('turns_in', {}).get(area, 0)
    return 'first_look' if not turns_here else 'explore'


def _room_totals(state):
    gold = 0
    took = list((state.get('scene') or {}).get('pc_took') or ())
    return {'gold': gold, 'damage': int((state.get('combat') or {}).get('pc_damage') or 0), 'took': len(took)}, took


def fold_pc(source, state):
    """What the PC takes out of a room: current HP after any fight, gold won or lost at its
    tables and paid in its tolls, and what they took. Only what changed since the room was
    last left is folded, so leaving a room twice never counts it twice.
    Returns (sheet, carried, totals)."""
    sheet = copy.deepcopy(state.get('player_sheet'))
    carried = list(state.get('carried') or [])
    totals, took = _room_totals(state)
    folded = (state.get('room') or {}).get('folded') or {'gold': 0, 'damage': 0, 'took': 0}
    if sheet:
        damage = totals['damage'] - folded['damage']
        if damage and isinstance(sheet.get('hp'), (int, float)) and not isinstance(sheet.get('hp'), bool):
            sheet['hp'] = max(0, sheet['hp'] - damage)
        gold = totals['gold'] - folded['gold']
        if gold and isinstance(sheet.get('gold_gp'), (int, float)):
            sheet['gold_gp'] = max(0, sheet['gold_gp'] + gold)
    carried += [{'item': item, 'from': source.get('id')} for item in took[folded['took']:]]
    return sheet, carried[-CARRIED_LIMIT:], totals  # oldest first out


def initial_room(source, ref=None):
    return {'id': source.get('id'), 'path': str(ref) if ref else None, 'turns_in': {}, 'seeded_facts': []}


def known_fact_ids(source, state):
    """Every fact the player has learned in this room, in any area: revealed facts, and the
    facts of claims learned in play."""
    from . import kit_claims
    learned = set(((state or {}).get('claims') or {}).get('learned') or ())
    claims = kit_claims.compile_claims(source) if learned else {}
    return set((state or {}).get('known_facts') or ()) | {
        claims[key].get('fact') for key in learned if key in claims and claims[key].get('fact')}


def room_private_kit(source, kit, state=None):
    """(what of Kit's memory stays with this room, the player notes that travel on).

    A player note stays with the room only while it names a secret that is still unrevealed.
    What the player has learned follows them (Nagatha, 705df01: "Nik knows the marked deck is
    rigged" was archived after the deck was revealed in public). A hidden fact is revealed
    once it is known; a keyword set once one of its revealing facts is known (the same rule
    the leak guard applies); a leak phrase once a known fact says it or a revealed set covers
    it ("marked deck" under the marked_deck set). A note naming a revealed secret and an
    unrevealed one stays with the room."""
    from . import kit_guards
    facts = source.get('facts') or {}
    known = known_fact_ids(source, state)
    known_text = ' '.join(kit_guards.normalize(str(facts[key].get('text') or '')) for key in known if key in facts)
    sets = kit_guards.leak_sets(source)
    revealed = lambda entry: any(kit_guards.normalize(t) in known_text for t in entry.get('revealed_texts') or ())
    open_sets = [entry for entry in sets if not revealed(entry)]
    phrases = [p for p in kit_guards.leak_phrases(source)['phrases']
               if kit_guards.normalize(p) not in known_text and
               not any(revealed(entry) and kit_guards._sentence_hits(p, entry['groups']) for entry in sets)]
    hidden = [str(fact.get('text') or '').casefold() for key, fact in facts.items()
              if isinstance(fact, dict) and not fact.get('visible') and key not in known]

    def secret(note):
        text = str(note.get('note') or '').casefold()
        return (any(p in text for p in phrases) or any(h and h in text for h in hidden) or
                any(kit_guards._sentence_hits(sentence, entry['groups'])
                    for entry in open_sets for sentence in re.split(r'(?<=[.!?])\s+', text)))
    notes = list(kit.get('player_notes') or [])
    return ({'episodes': list(kit.get('episodes') or []), 'current_appraisal': kit.get('current_appraisal'),
             'player_notes': [n for n in notes if secret(n)]},
            [n for n in notes if not secret(n)])


def _keep(state, key, value):
    if value:
        state[key] = value
    else:
        state.pop(key, None)


def carry_intentions(old_source, state, left, new, new_source, going):
    """Kit's open threads and plan beats across a room boundary (#28, cross-room intentions).

    Threads that name no secret of the room left go on (``going``). Beats go on when their owner
    and roots stand in the room arrived in (kit_plan.travelling); the rest stay archived with the
    room left. A revisited room's own archived threads and beats come back beside them."""
    from . import kit_plan
    threads = dict(new.get('open_threads') or {})  # the revisited room's own, if any
    threads.update(copy.deepcopy(going))
    _keep(new, 'open_threads', threads)
    restored = kit_plan.current(new)
    probe = {k: v for k, v in new.items() if k != 'kit_plan'}
    go, stay = kit_plan.travelling(kit_plan.current(state), old_source, new_source, probe)
    ids = {beat['id'] for beat in go}
    beats = go + [beat for beat in restored if beat['id'] not in ids]
    _keep(new, 'kit_plan', {'beats': beats} if beats else None)
    _keep(left, 'kit_plan', {'beats': stay} if stay else None)


def mounted_state(old_source, state, new_source, area, ref):
    """The state after the PC arrives in ``area`` of ``new_source``: the room left is
    archived under state['rooms'] with how it resolved; the character and the session
    carry over; a room seen before comes back as it was left."""
    if area not in new_source['areas']:
        raise RoomMountError(ref, [f'room_link area {area!r} is not one of its areas'])
    from . import kit_scenes
    kit_scenes.leave_place(state, old_source.get('id'))
    if old_source.get('_module_map') or new_source.get('_module_map'):
        # E1: a Module Map book's agenda, attitudes, learned claims and travelling threads
        # are the session's, not the room's: fold the room left into the session book.
        from . import kit_module_map
        kit_module_map.fold(old_source, state)
    sheet, carried, totals = fold_pc(old_source, state)
    from . import kit_threads
    going = kit_threads.travelling(old_source, state)
    rooms = copy.deepcopy(state.get('rooms') or {})
    left = {key: copy.deepcopy(value) for key, value in state.items() if key not in SESSION_KEYS}
    # A thread that travels is moved, not copied: the room left keeps only the ones that name
    # its secrets, so one paid off elsewhere is not brought back by a return.
    _keep(left, 'open_threads', {k: v for k, v in (left.get('open_threads') or {}).items() if k not in going})
    left['room'] = dict(left.get('room') or initial_room(old_source), folded=totals)
    from . import kit_with_party
    kit_with_party.leave_room(left, state)  # travellers are not left behind in the room left
    rooms[old_source.get('id')] = {'resolution': resolution(old_source, state), 'state': left}
    new = {key: copy.deepcopy(value) for key, value in state.items() if key in SESSION_KEYS}
    # Kit's private memory of a room stays with the room (its secrets are guarded only by its
    # own leak blocks): her episodes, her current appraisal, and any player note that names one
    # of the room's secrets. Player notes that don't travel on; her public lines are public.
    kit = new.get('kit') or {}
    private, notes = room_private_kit(old_source, kit, state)
    left['kit'] = private
    new['kit'] = {**kit, 'episodes': [], 'current_appraisal': None, 'player_notes': notes}
    if sheet is not None:
        new['player_sheet'] = sheet
        if state.get('pc_resources'):
            # Spent slots and uses stay spent across a room change; only a rest gives them back.
            from . import kit_reactions
            new['pc_resources'] = kit_reactions.carry_spent(kit_reactions.build(sheet), state['pc_resources'])
    new['carried'] = carried
    archived = rooms.pop(new_source.get('id'), None)
    if archived:
        back = copy.deepcopy(archived['state'])
        back.pop('pc_resources', None)  # an older archive's copy: the session's slots are current
        kept = back.pop('kit', None) or {}
        new.update(back)
        new['kit'] = {**new['kit'], 'episodes': kept.get('episodes') or [],
                      'current_appraisal': kept.get('current_appraisal'),
                      'player_notes': (new['kit'].get('player_notes', []) +
                                       (kept.get('player_notes') or []))[-PLAYER_NOTE_LIMIT:]}
    else:
        new.update(visited=[], known_facts=[], known_exits=[], actors=copy.deepcopy(new_source['actors']),
                   resources=copy.deepcopy(new_source.get('resources') or {}), rhythm=[],
                   room=initial_room(new_source, ref))
        from . import kit_save  # a room left before a resume: its public status from the save
        kit_save.apply_carry(new, new_source, kit_save.carry_for(state, new_source.get('id')))
        from . import kit_judgment
        seeded = kit_judgment.initial_state(new_source)
        if seeded:
            # Same one-time copy as Runtime.initialize. A revisit keeps the archived lists.
            new['judgment'] = seeded
    new['area'] = area
    kit_scenes.enter_place(new, new_source.get('id'), bool(new_source.get('_repeatable')))
    kit_scenes.apply_actors(new, new_source)
    kit_with_party.arrive(new, area)  # whoever travels with the PC is here
    new['room'] = {k: v for k, v in (new.get('room') or {}).items() if k != 'came_by'}  # came from another room
    if area not in new['visited']:
        new['visited'].append(area)
    carry_intentions(old_source, state, left, new, new_source, going)
    new['rooms'] = rooms
    from . import kit_save  # local: kit_save reads this module
    kit_save.fold_room_exit(old_source, state, new)  # the room file is gone once the next one mounts
    if new_source.get('_module_map'):
        # E1: the session book, scoped to what this room carries (its actors, claims, clocks).
        from . import kit_module_map
        kit_module_map.project(new_source, new)
    return new
