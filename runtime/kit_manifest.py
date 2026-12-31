"""Three-layer one-pass packets (plan update #3, PR2): SessionManifest, RoomManifest, TurnDelta.

The live host is one long chat that keeps earlier tool output in context (see
docs/architecture/MANIFESTS.md). Re-sending ~53 KB of unchanged instructions, schema and
personality core every turn makes the packet slow to read and fills the chat until it is cut.
So the packet is split by how often each part changes, stable material first, so the
unchanged prefix can be cached:

* ``session_manifest``: the core, the instructions (invariants) and the output contract
  (schema, limits, retry note). Changes only if the code or the voice files change.
* ``room_manifest``: the room's static DM truth for the scene (source ids, constraints,
  dm_only, missing layers). Changes when the room or area does.
* the turn delta: everything else, i.e. what this turn is (the move, the event, attitudes,
  positions, reveal status, story pressure, memory, history).

Each manifest is content-hashed. Once the host has been sent a manifest's body, later packets
carry only ``{'hash': h, 'cached': True}``. Kit echoes both hashes with her output
(``manifest``: {session, room}); a missing or wrong echo is refused with a pointer to
``rehydrate``, which returns the full bodies, so a lost copy costs one retry, not a bad turn.
Nothing is trimmed: ``join(split(packet))`` is the full packet, byte for byte.
"""
import copy
import hashlib
import json
import re

from .state_context import InvalidChange, encode

SESSION_KEYS = ('performance_variant', 'instructions', 'act_rules', 'schema', 'performance_limits', 'host_retry')
SESSION_PRIVATE_KEYS = ('personality_core', 'available_reactions')
ROOM_DM_KEYS = ('source_id', 'source_ref', 'map_ref', 'fixture_only', 'level_context', 'campaign_context',
                'constraints', 'dm_only', 'missing_production_layers')
FULL_EVERY = 8               # re-send both bodies at least every 8 committed turns
REJECT_STREAK = 2            # after this many rejections the next packet gets rejection_notice
MANIFEST_ECHO = '{"session": "<session_manifest.hash>", "room": "<room_manifest.hash>"}'
MANIFEST_RULE = ('session_manifest and room_manifest are copies you keep; "cached": true means use the copy you '
                 'were sent (rehydrate --turn-id T if lost). Echoing "manifest" in your output is optional. '
                 'voice_anchor is Kit\'s voice, every turn; persona_refresh is her whole personality again at a '
                 'new scene or a long one: read it before you narrate.')


class ManifestMismatch(InvalidChange):
    """The output did not echo the manifest hashes of the packet it answers."""


def digest(value):
    return hashlib.sha256(encode(value).encode('utf-8')).hexdigest()[:16]


def split(packet):
    """(session body, room body, delta) of a full one-pass packet. The delta keeps the
    packet's key order with the manifest parts removed."""
    # Copy only the dicts this pops from (packet, input, private, dm_context), not the whole
    # ~60 KB packet: the bodies and delta share the untouched leaves with the packet, which
    # stays as it was. (Was a full deepcopy, done twice per prepare: latbench REPORT.md.)
    delta = dict(packet)
    delta['input'] = dict(delta['input'])
    private = delta['input']['private'] = dict(delta['input']['private'])
    if isinstance(private.get('dm_context'), dict):
        private['dm_context'] = dict(private['dm_context'])
    session = {key: delta.pop(key) for key in SESSION_KEYS if key in delta}
    session.update({key: private.pop(key) for key in SESSION_PRIVATE_KEYS if key in private})
    session = compact_session(session)
    dm = private.get('dm_context') or {}
    room = {key: dm.pop(key) for key in ROOM_DM_KEYS if key in dm}
    return session, room, delta


def join(session, room, delta):
    """The full packet again (key order aside), for tests and for a host that rehydrates."""
    packet = copy.deepcopy(delta)
    for key in ('session_manifest', 'room_manifest', 'manifest_rule'):
        packet.pop(key, None)
    session = expand_session(session)
    packet.update({key: session[key] for key in SESSION_KEYS if key in session})
    private = packet['input']['private']
    private.update({key: session[key] for key in SESSION_PRIVATE_KEYS if key in session})
    if 'dm_context' in private:
        private['dm_context'].update(room)
    return packet


def layered(packet, cached_session=False, cached_room=False, parts=None, hashes=None):
    """The packet as three layers, stable first. Returns (layered packet, hashes, room body).
    ``parts``/``hashes``: a split(packet) and its digests the caller already made."""
    session, room, delta = parts or split(packet)
    hashes = hashes or {'session': digest(session), 'room': digest(room)}
    # Her card leads (the cue card first, every packet): what she reads first is the turn, then the
    # copies she keeps. Order inside one message does not change what a host can cache across
    # messages; a resent room body (6k characters) once stood between her and her card.
    card = {'first_try': delta['first_try']} if 'first_try' in delta else {}
    out = {**card,
           'session_manifest': {'hash': hashes['session'], **({'cached': True} if cached_session else {'body': session})},
           'room_manifest': {'hash': hashes['room'], **({'cached': True} if cached_room else {'body': room})},
           'manifest_rule': MANIFEST_RULE, **{k: v for k, v in delta.items() if k != 'first_try'}}
    return out, hashes, room


def manifest_cache(recent):
    """Hashes and areas already sent, carried forward on the newest timing row.

    A body the host has been sent is never put in a later packet. Rehydrate is how a lost
    copy comes back. The old 8-turn resend is not used: it was the area-change and long-scene
    packet growing back to a full manifest.
    """
    for row in reversed(list(recent or ())):
        cache = row.get('manifest_cache')
        if isinstance(cache, dict):
            return cache
    return {'session': [], 'rooms': {}, 'rule': False, 'loaded': []}


def remember_cache(cache, session=None, room_id=None, room_hash=None, area=None, rule=False, loaded=None,
                   source_hash=None):
    rooms = {key: {'hash': value.get('hash'), 'areas': list(value.get('areas') or []),
                   **({'source_hash': value['source_hash']} if 'source_hash' in value else {})}
             for key, value in (cache.get('rooms') or {}).items() if isinstance(value, dict)}
    out = {'session': list(cache.get('session') or []), 'rooms': rooms,
           'rule': bool(cache.get('rule')), 'loaded': list(cache.get('loaded') or [])}
    if session and session not in out['session']:
        out['session'].append(session)
    if room_id and room_hash:
        entry = rooms.get(str(room_id))
        if entry is None or entry['hash'] != room_hash or source_hash is not None and entry.get('source_hash') != source_hash:
            entry = rooms[str(room_id)] = {'hash': room_hash, 'areas': []}
        if source_hash is not None:
            entry['source_hash'] = source_hash
        if area and area not in entry['areas']:
            entry['areas'].append(area)
    if rule:
        out['rule'] = True
    if loaded and loaded not in out['loaded']:
        out['loaded'].append(loaded)
    return out


_EPISODE_KEEP = ('turn_id', 'actor_ref', 'goal', 'kit_choice', 'spoken', 'public_event', 'player_input')


def slim_repeat(delta):
    """A later turn's host delta: this turn's new state, not the accumulated scene.

    The host already holds the session, the room, earlier episodes, and the procedure
    text from the opening. Sending them again is what made every per-turn packet larger
    than main, and what made an eight-turn scene climb from about 9 KB to about 23 KB.
    """
    delta = dict(delta)
    if isinstance(delta.get('input'), dict):
        delta['input'] = dict(delta['input'])
        private = dict((delta['input'].get('private') or {}))
        history = list(private.get('dialogue_history') or [])
        if len(history) > 1:
            private['dialogue_history'] = history[-1:]
        state = dict(private.get('kit_state') or {})
        episodes = list(state.get('episodes') or [])
        if episodes:
            last = {key: episodes[-1][key] for key in _EPISODE_KEEP if key in episodes[-1]}
            spoken = last.get('spoken') or ''
            if spoken.startswith('same as dialogue_history['):
                last['spoken'] = 'same as dialogue_history[0].spoken'
            state['episodes'] = [last]
            private['kit_state'] = state
        context = dict(private.get('dm_context') or {})
        context.pop('recent_rhythm', None)
        private['dm_context'] = context
        delta['input']['private'] = private
    if isinstance(delta.get('first_try'), list):
        delta['first_try'] = [line for line in delta['first_try']
                              if not str(line).startswith('appraisal.label:')]
    return delta


def plan_sends(recent, committed=None):
    """Which bodies the host already holds: hashes sent in full within the last FULL_EVERY
    prepared turns. A rejection streak no longer clears them: the host still holds the body,
    so re-sending ~50 KB after every bad turn only made the retry slower. See rejection_notice;
    a host or model that really lost the body runs rehydrate."""
    held = {'session': set(), 'room': set()}
    rows = list(recent)
    if committed is not None:
        # Only committed turns count toward the window (#150 retest 4: bursts of abandoned
        # prepares pushed a body out and forced a 60 KB resend). A body sent with an abandoned
        # prepare still reached the host, so rows after the window's oldest committed turn stay.
        window, seen = [], 0
        for row in reversed(rows):
            window.append(row)
            seen += row['turn_id'] in committed
            if seen >= FULL_EVERY:
                break
        rows = list(reversed(window))
    else:
        rows = rows[-FULL_EVERY:]
    for row in rows:
        record = row.get('manifest') or {}
        for layer in ('session', 'room'):
            if layer in (record.get('sent') or ()):
                held[layer].add(record[layer])
    return held


def rejection_notice(recent, session_hash):
    """After a prepared turn that hit REJECT_STREAK rejections, the next packet carries the
    last rejection reasons and the session hash to re-read, not the full body again.
    None when the latest prepared turn had no streak."""
    rows = list(recent)
    if not rows:
        return None
    closers = ('engine_line', 'stood_after_retry')
    attempts = [a for a in rows[-1].get('attempts') or () if a.get('outcome') in ('rejected',) + closers]
    # A turn that closed only after her retry counts as the streak by itself (#127; the exit rule).
    if len(attempts) < REJECT_STREAK and not any(a.get('outcome') in closers for a in attempts):
        return None
    reasons = _distinct_reasons(a.get('reason') for a in attempts)
    return {'rejections': len(attempts), 'reasons': reasons, 'session_hash': session_hash,
            'note': ('Your last turn needed several tries before it went through. Before you write '
                     'this decision, check it against every reason below so the same thing is not '
                     'refused again, using the session_manifest you already hold (same hash). If '
                     'you no longer have that body, run rehydrate for this turn_id (CLI: rehydrate '
                     '--turn-id T) instead of guessing.')}


# Host boilerplate the engine appends to many refusals; the notice keeps it once, not per reason.
# The engine's standing advice appended to a reason (resubmit, degraded mode, abandon) is not
# a reason. The degraded and abandon paragraphs also match when an older record cut them short.
_BOILERPLATE = re.compile(r'\s*(?:No turn was committed\.|Resubmit[^.]*\.|Revise[^.]*and resubmit\.|'
                          r'Degraded mode is available for this turn\..*?(?:still checked\.|$)|'
                          r'If this turn keeps coming back to you, there is a simpler way to send it\..*?'
                          r'(?:still checked\.|$)|'
                          r'This turn keeps failing\..*?(?:simpler decision\.|$))\s*', re.S)


def strip_boilerplate(reason):
    """A rejection reason without the engine's standing advice, ready to be stored or cut."""
    return _BOILERPLATE.sub(' ', str(reason or '')).strip()


def _distinct_reasons(raw):
    """Every rejection reason, in order, without repeats or repeated boilerplate."""
    out = []
    for reason in raw:
        if not reason:
            continue
        text = strip_boilerplate(reason)
        if text and text not in out:
            out.append(text)
    return out


def check_echo(output, record):
    """A layered turn's output echoes the hashes it was sent."""
    if not record:
        return
    echo = output.get('manifest')
    expected = {'session': record['session'], 'room': record['room']}
    if echo != expected:
        sent_body = isinstance(echo, dict) and (
            'body' in echo or 'room_manifest' in echo or 'session_manifest' in echo or 'cached' in echo
            or any(isinstance(value, dict) for value in echo.values()))
        paste = {'manifest': expected}
        exc = ManifestMismatch(
            f'manifest echo {json.dumps(echo)} does not match this turn\'s manifests '
            f'{json.dumps(expected)}. Expected shape is exactly {MANIFEST_ECHO}: the two hashes only, '
            'never the manifest body.'
            + (' You sent a manifest body or a cached wrapper.' if sent_body else '')
            + ' Paste this and complete the same turn_id once (do not prepare again): '
            + json.dumps(paste)
            + ' If you lost a manifest body, run rehydrate for this turn_id '
            '(CLI: rehydrate --turn-id T), then resubmit with "manifest" set to these hashes.')
        exc.fix = paste
        raise exc


# Compact output contract (latency PR): the one-pass JSON Schema is ~9.5 KB, most of it
# boilerplate ("type": "string", "additionalProperties": false, a "required" list repeating
# every key). The session manifest carries this lossless shorthand instead; expand_schema
# turns it back into the exact JSON Schema (tests/test_kit_latency.py checks the round trip).
SCHEMA_NOTATION = ('schema shorthand: "string" "integer" "boolean" "number" are those types; '
                   '"string(a..b)" has that length range (either end may be empty); "enum:x|y" is one of '
                   'those strings, "int:0|1" one of those integers; [T] is an array of T; an object '
                   'lists its keys, every key required unless it ends in "?", no other keys allowed; '
                   '"//" is a note; "T|null" is T or null; [T, "max:n"] holds at most n items; '
                   '{"$raw": ...} is plain JSON Schema.')
_SCALARS = ('string', 'integer', 'boolean', 'number')


def compact_schema(node):
    keys = set(node)
    kind = node.get('type')
    if keys == {'type'} and kind in _SCALARS:
        return kind
    if keys == {'type'} and isinstance(kind, list) and len(kind) == 2 and kind[0] in _SCALARS and kind[1] == 'null':
        return kind[0] + '|null'
    if keys == {'type', 'enum'} and kind == 'string' and all(
            isinstance(v, str) and '|' not in v and v for v in node['enum']):
        return 'enum:' + '|'.join(node['enum'])
    if keys == {'type', 'enum'} and kind == 'integer' and all(
            isinstance(v, int) and not isinstance(v, bool) for v in node['enum']):
        return 'int:' + '|'.join(str(v) for v in node['enum'])
    if kind == 'string' and keys - {'type'} and keys <= {'type', 'minLength', 'maxLength'}:
        return f"string({node.get('minLength', '')}..{node.get('maxLength', '')})"
    if keys == {'type', 'items'} and kind == 'array':
        return [compact_schema(node['items'])]
    if keys == {'type', 'items', 'maxItems'} and kind == 'array' and isinstance(node['maxItems'], int) \
            and not isinstance(node['maxItems'], bool):
        return [compact_schema(node['items']), f"max:{node['maxItems']}"]
    if (kind == 'object' and node.get('additionalProperties') is False and 'properties' in node
            and keys <= {'type', 'additionalProperties', 'properties', 'required', 'description'}
            and not any(name.endswith('?') or name.startswith('$') or name == '//'
                        for name in node['properties'])):
        names = list(node['properties'])
        required = node.get('required')
        in_order = [name for name in names if name in (required or ())]
        if required is not None and list(required) != in_order:
            return {'$raw': node}
        out = {}
        if 'description' in node:
            out['//'] = node['description']
        for name in names:
            optional = required is None or name not in required
            out[name + ('?' if optional else '')] = compact_schema(node['properties'][name])
        if required is None:
            out['$no_required'] = True
        return out
    return {'$raw': node}


def expand_schema(node):
    if isinstance(node, list):
        out = {'type': 'array', 'items': expand_schema(node[0])}
        if len(node) == 2:
            out['maxItems'] = int(node[1][len('max:'):])
        return out
    if isinstance(node, str):
        if node in _SCALARS:
            return {'type': node}
        if node.endswith('|null') and node[:-len('|null')] in _SCALARS:
            return {'type': [node[:-len('|null')], 'null']}
        if node.startswith('enum:'):
            return {'type': 'string', 'enum': node[5:].split('|')}
        if node.startswith('int:'):
            return {'type': 'integer', 'enum': [int(v) for v in node[4:].split('|')]}
        low, high = node[len('string('):-1].split('..')
        out = {'type': 'string'}
        if low:
            out['minLength'] = int(low)
        if high:
            out['maxLength'] = int(high)
        return out
    if '$raw' in node:
        return node['$raw']
    out = {'type': 'object', 'additionalProperties': False, 'properties': {}}
    required = []
    for name, child in node.items():
        if name in ('//', '$no_required'):
            continue
        bare = name[:-1] if name.endswith('?') else name
        out['properties'][bare] = expand_schema(child)
        if not name.endswith('?'):
            required.append(bare)
    if not node.get('$no_required'):
        out['required'] = required
    if '//' in node:
        out['description'] = node['//']
    return out


def compact_session(session):
    """The session body as sent: the schema in shorthand, with the notation beside it."""
    if isinstance(session.get('schema'), dict) and 'schema_notation' not in session:
        session = dict(session, schema=compact_schema(session['schema']), schema_notation=SCHEMA_NOTATION)
    return session


def expand_session(session):
    if 'schema_notation' in session:
        session = {key: value for key, value in session.items() if key != 'schema_notation'}
        session['schema'] = expand_schema(session['schema'])
    return session
