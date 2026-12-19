"""Secrets: one record per secret, one gate, one reveal (Brendon's rules, 11 Dec).

1. Both the game and Kit understand what a secret is.
2. Both are in lock step about each secret's gate.
3. Revealing changes the game state for both.

A secret is a Module Map clue: something the PC has not earned yet. Its record is the book's
(``_module_map.book.secrets``, built by kit_module_map.Projector.secrets_block), the same in every
room. ``status`` is the one place that decides whether a secret is sealed, earnable here, or
earned; Kit's packet, Kit's roll calls and the engine's own checks all ask it. ``reveal_events`` is
the one way a secret becomes earned: a ``secret_revealed`` event, whose reducer
(``apply``) records the learning book-wide and opens every way it opens in this room, whatever
area the PC stands in. Arriving in another room opens that room's ways too
(kit_module_map.project).

Rooms with no Module Map keep the older claim path (kit_claims.learned_events).
"""
import re

SEALED, EARNABLE, EARNED = 'sealed', 'earnable', 'earned'
# check: a roll passed (Kit's roll_call.secret, the engine's own check). told: someone present who
# knows it said it. found: a perceivable secret delivered where it is (Kit said it, or declared it).
# judged: the host's ruling, with its why, for a secret in scope that no route opens (Brendon:
# the host has room to decide, and is prompted when play stalls). Always tagged in the ledger and
# counted apart from what the engine earned, so a ruling never reads as engine progress.
CAUSES = ('check', 'told', 'found', 'judged')
DECLARABLE = ('found', 'told', 'judged')  # what decision.reveals and record may claim; a roll is the dice's
STALL_TURNS = 4  # turns in this room with a needed secret still unearned before the packet says so
STALL_RULE = ('The player may be stuck: the secrets in stalled are needed for an ending and still unearned '
              'after {turns} turns here. Your call: show a fingerprint, let a route open in the fiction, '
              'or rule it found with decision.reveals [{{"secret", "how": "judged", "why"}}]. A judged '
              'reveal is recorded as your ruling.')

RULE = ('secrets: the book\'s secrets in scope here. sealed: no way to it is open from here; say nothing '
        'that gives it away. earnable: a route is open (routes); when the PC earns it, it is theirs. '
        'earned: the PC knows it; say it freely. To let a roll find one, name it in roll_call.secret: a '
        'pass reveals it, opens what it opens, and the player hears its player_text after your pass line. '
        'A truth told by someone who knows it (claims, stance truth) reveals it the same way. A notice '
        'route means it is there to be seen: when you show it, declare decision.reveals '
        '[{"secret", "how": "found"}] (or "told" with "by": who told it). A hidden secret is earned only '
        'by a roll or a teller; a reveal from no open route is refused with the routes. fingerprint: '
        'what may be seen of a secret before it is earned; always safe to show. When the fiction '
        'earns a secret no route covers, you may rule it: "how": "judged" with a "why". '
        'elsewhere: the book\'s other unearned secrets, by id and about, so you can foreshadow them.')


def table(source):
    """The book's secret records, or {} on a room with no Module Map."""
    mm = (source or {}).get('_module_map')
    if not isinstance(mm, dict):
        return {}
    return ((mm.get('book') or {}).get('secrets')) or {}


def location(source):
    return ((source or {}).get('_module_map') or {}).get('location')


def learned(state):
    """Every secret the PC has earned: the book's record plus this room's."""
    book = (state or {}).get('book') or {}
    here = ((state or {}).get('claims') or {}).get('learned') or ()
    return set(book.get('learned') or ()) | set(here)


def present(state):
    """Actor keys the PC can hear right now: in the PC's area and able to speak."""
    area = (state or {}).get('area')
    return {key for key, actor in ((state or {}).get('actors') or {}).items()
            if isinstance(actor, dict) and actor.get('location') == area
            and actor.get('status') not in ('dead', 'fled', 'unconscious')}


def routes(record, source, state):
    """The routes to this secret open from where the PC stands."""
    out = []
    loc = location(source)
    for spot in record.get('at') or ():
        if spot.get('location') == loc and record.get('exposure') == 'perceivable':
            out.append({'route': 'notice'})  # there to be seen: delivered when shown
        if spot.get('location') == loc:
            route = {'route': 'passive' if spot.get('how') == 'passive' else 'check',
                     'skills': list(spot.get('skills') or ())}
            if spot.get('dc'):
                route['dc'] = spot['dc']
            out.append(route)
    tellers = sorted(set(record.get('told') or ()) & present(state))
    if tellers:
        out.append({'route': 'told', 'by': tellers})
    return out


def status(secret_id, source, state):
    """sealed, earnable or earned. An unknown id is sealed."""
    record = table(source).get(secret_id)
    if record is None:
        return SEALED
    if secret_id in learned(state) or record.get('exposure') == 'public':
        return EARNED
    return EARNABLE if routes(record, source, state) else SEALED


def in_scope(secret_id, record, source, state):
    loc = location(source)
    return (any(spot.get('location') == loc for spot in record.get('at') or ())
            or loc in (record.get('way') or ())
            or bool(set(record.get('told') or ()) & present(state)))


def packet_view(source, state):
    """Kit's status table: every in-scope secret with its truth's status and open routes (DCs are
    for Kit only), and the book's other unearned secrets by id and about. None off the Map."""
    records = table(source)
    if not records:
        return None
    rows, elsewhere = {}, {}
    for sid, record in records.items():
        state_of = status(sid, source, state)
        if in_scope(sid, record, source, state):
            row = {'about': record['about'], 'status': state_of}
            if state_of == EARNABLE:
                row['routes'] = routes(record, source, state)
            if record.get('player_text'):
                row['player_text'] = record['player_text']
            if state_of != EARNED and record.get('fingerprint'):
                row['fingerprint'] = record['fingerprint']
            if record.get('required'):
                row['required'] = True
            rows[sid] = row
        elif state_of != EARNED:
            elsewhere[sid] = record['about']
    view = {'rule': RULE, 'here': rows}
    turns = sum((((state or {}).get('room') or {}).get('turns_in') or {}).values())
    stuck = sorted(sid for sid, row in rows.items() if row.get('required') and row['status'] != EARNED)
    if stuck and turns >= STALL_TURNS:
        view['stalled'] = {'secrets': stuck, 'turns_here': turns, 'rule': STALL_RULE.format(turns=turns)}
    if elsewhere:
        view['elsewhere'] = elsewhere
    earned = sorted(sid for sid in learned(state) if sid in records and sid not in rows)
    if earned:
        view['earned'] = earned
    return view


def check_route(secret_id, skill, source, state):
    """The open check route a roll with ``skill`` would earn, or None."""
    record = table(source).get(secret_id)
    if record is None or secret_id in learned(state):
        return None
    for route in routes(record, source, state):
        if route['route'] in ('check', 'passive') and (not skill or skill in route['skills']):
            return route
    return None


def refusal(secret_id, source, state):
    """Why ``secret_id`` cannot be revealed that way from here, naming the routes open here (or,
    when none is, every route the book gives it)."""
    record = table(source).get(secret_id)
    if record is None:
        return f'{secret_id!r} is not one of the book\'s secrets.'
    if secret_id in learned(state):
        return f'{secret_id} is already earned.'
    here = []
    for route in routes(record, source, state):
        if route['route'] == 'told':
            here.append('told by ' + ' or '.join(route['by']))
        elif route['route'] == 'notice':
            here.append('found: it is there to be seen')
        else:
            here.append('a roll: ' + '/'.join(route['skills']))
    if here:
        return f'{secret_id} cannot be revealed that way; open routes here: {"; ".join(here)}.'
    spots = ', '.join('%s at %s' % ('/'.join(s.get('skills') or ()), s.get('location'))
                      for s in record.get('at') or ())
    tellers = ', '.join(record.get('told') or ())
    ways = '; '.join(part for part in (spots and f'found by {spots}', tellers and f'told by {tellers}') if part)
    return f'{secret_id} is sealed from here' + (f' (routes: {ways}).' if ways else '.')


def reveal_events(source, state, secret_id, cause, evidence, by=None, skill=None, why=None):
    """The one reveal: [secret_revealed] when the cause matches an open route, [] when the PC
    already knows it. Raises ValueError with the open routes otherwise; nothing is committed."""
    if cause not in CAUSES:
        raise ValueError(f'unknown reveal cause {cause!r}')
    record = table(source).get(secret_id)
    if record is None:
        raise ValueError(refusal(secret_id, source, state))
    if secret_id in learned(state):
        return []
    open_routes = routes(record, source, state)
    if cause == 'told':
        ok = any(r['route'] == 'told' and by in r['by'] for r in open_routes)
    elif cause == 'check':
        ok = check_route(secret_id, skill, source, state) is not None
    elif cause == 'judged':
        ok = in_scope(secret_id, record, source, state)  # the host's ruling, on what is here
    else:  # found: a perceivable secret shown where it is. Never a hidden one: that needs a roll.
        ok = any(r['route'] == 'notice' for r in open_routes)
    if not ok:
        raise ValueError(refusal(secret_id, source, state))
    event = {'type': 'secret_revealed', 'secret': secret_id, 'cause': cause, 'learners': ['pc'],
             'evidence': evidence}
    if by:
        event['by'] = by
    if cause == 'judged':
        event['why'] = why
    return [event]


def apply(source, state, event, require):
    """The reducer for secret_revealed: the PC knows it book-wide; this room's ways it opens are
    known from anywhere in the room; its fact here, when the PC stands by it, is revealed."""
    from . import kit_module_map
    secret_id = event.get('secret')
    records = table(source)
    require(secret_id in records, 'Unknown secret')
    require(event.get('cause') in CAUSES, 'secret_revealed needs a known cause')
    require(event['cause'] != 'judged' or (isinstance(event.get('why'), str) and event['why'].strip()),
            'a judged reveal records why')
    mm = source['_module_map']
    book = kit_module_map.book_state(state, mm)
    if secret_id not in book['learned']:
        book['learned'].append(secret_id)
    claim = (source.get('claims') or {}).get(secret_id)
    if claim is not None:
        mem = state.setdefault('claims', {'said': [], 'learned': []})
        mem.setdefault('learned', [])
        if secret_id not in mem['learned']:
            mem['learned'].append(secret_id)
        fact = (source.get('facts') or {}).get(claim.get('fact') or '')
        if fact and fact.get('area') == state.get('area') and claim['fact'] not in state['known_facts']:
            state['known_facts'].append(claim['fact'])
    for way in (mm.get('ways') or {}).get(secret_id) or ():
        if way in (source.get('exits') or {}) and way not in state['known_exits']:
            state['known_exits'].append(way)


def facts_revealed(source, state, items):
    """The fact ids her declared reveals uncover this turn, for those that would pass the gate on
    ``state``. A reveal that would not pass adds nothing here; turn_events refuses it later."""
    out = []
    claims = source.get('claims') or {}
    for item in items or ():
        try:
            if not isinstance(item, dict) or not reveal_events(source, state, item.get('secret'), item.get('how'),
                                                               '', by=item.get('by'), why=item.get('why')):
                continue
        except (ValueError, KeyError, TypeError):
            continue
        fact = (claims.get(item['secret']) or {}).get('fact')
        if fact:
            out.append(fact)
            out += [f for f, owner in fact_owners(source).items() if owner == item['secret'] and f != fact]
    return out


_SUBJECT_STOP = frozenset('the and with from that this his her its their there here into onto not but for '
                          'are was were has have had one two who what when which them they she him'.split())


def _subject_words(text):
    words = re.findall(r"[a-z]+", re.sub(r"[\u2019']s\b", '', str(text or '').casefold()))
    return {w for w in words if len(w) >= 3 and w not in _SUBJECT_STOP}


def fact_owners(source):
    """{fact id: secret id} for the facts a secret uncovers: its own fact, and the hidden lines in
    the same place that describe the same thing (sharing two or more of its words). A book often
    says one secret in several sentences ("An iron key hangs from his belt." / "The key shines with
    fresh oil."); revealing the secret reveals the thing, not one sentence (free play, 2026-12-18:
    a judged reveal of the oiled key, then "iron key hangs" refused as still hidden). Another
    secret's own fact is never taken."""
    claims = {key: claim for key, claim in (source.get('claims') or {}).items()
              if isinstance(claim, dict) and claim.get('fact') and key in table(source)}
    owners = {claim['fact']: key for key, claim in claims.items()}
    facts = source.get('facts') or {}
    for key, claim in claims.items():
        own = facts.get(claim['fact']) or {}
        words = _subject_words(own.get('text'))
        if len(words) < 2:
            continue
        for fact_id, fact in facts.items():
            if fact_id in owners or not isinstance(fact, dict) or fact.get('visible', True) is not False:
                continue
            if fact.get('area') != own.get('area'):
                continue
            if len(words & _subject_words(fact.get('text'))) >= 2:
                owners[fact_id] = key
    return owners


def check_form(items):
    """The shape of decision.reveals and record's secrets, without the gate (the gate is checked
    against the state after the turn's own events). Raises ValueError."""
    for item in items or ():
        if not isinstance(item, dict) or not isinstance(item.get('secret'), str):
            raise ValueError('each reveal is {"secret": id, "how": "found", "told" or "judged", '
                             '"by"?: who told it, "why"?: the ruling\'s reason}')
        how = item.get('how')
        if how not in DECLARABLE:
            raise ValueError(f'{item["secret"]}: how is "found", "told" or "judged"; a roll reveals '
                             'through roll_call.secret')
        if how == 'told' and not isinstance(item.get('by'), str):
            raise ValueError(f'{item["secret"]}: a told reveal names "by", the one who told it')
        if how == 'judged' and not (isinstance(item.get('why'), str) and len(item['why'].split()) >= 4):
            raise ValueError(f'{item["secret"]}: a judged reveal says why, in a sentence: what in the '
                             'fiction earned it')


def declared_events(source, state, items, evidence):
    """decision.reveals and record's secrets: [{secret, how: found|told|judged, by?, why?}], each
    through the one reveal. Raises ValueError naming the secret and its open routes; then nothing
    commits."""
    check_form(items)
    events, seen = [], set()
    for item in items or ():
        if item['secret'] in seen:
            continue
        seen.add(item['secret'])
        events += reveal_events(source, state, item['secret'], item['how'], evidence, by=item.get('by'),
                                why=item.get('why'))
    return events
