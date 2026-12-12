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

SEALED, EARNABLE, EARNED = 'sealed', 'earnable', 'earned'
CAUSES = ('check', 'told', 'found')

RULE = ('secrets: the book\'s secrets in scope here. sealed: no way to it is open from here; say nothing '
        'that gives it away. earnable: a route is open (routes); when the PC earns it, it is theirs. '
        'earned: the PC knows it; say it freely. To let a roll find one, name it in roll_call.secret: a '
        'pass reveals it, opens what it opens, and the player hears its player_text after your pass line. '
        'A truth told by someone who knows it (claims, stance truth) reveals it the same way. '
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
    if secret_id in learned(state):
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
            if record.get('required'):
                row['required'] = True
            rows[sid] = row
        elif state_of != EARNED:
            elsewhere[sid] = record['about']
    view = {'rule': RULE, 'here': rows}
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
    """Why ``secret_id`` cannot be revealed from here, naming the routes that are open."""
    record = table(source).get(secret_id)
    if record is None:
        return f'{secret_id!r} is not one of the book\'s secrets.'
    if secret_id in learned(state):
        return f'{secret_id} is already earned.'
    spots = ', '.join('%s at %s' % ('/'.join(s.get('skills') or ()), s.get('location'))
                      for s in record.get('at') or ())
    tellers = ', '.join(record.get('told') or ())
    ways = '; '.join(part for part in (spots and f'found by {spots}', tellers and f'told by {tellers}') if part)
    return f'{secret_id} is sealed from here' + (f' (routes: {ways}).' if ways else '.')


def reveal_events(source, state, secret_id, cause, evidence, by=None, skill=None):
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
    else:  # found: in plain sight here (a perceivable clue delivered by the engine)
        ok = any(r['route'] in ('check', 'passive') for r in open_routes)
    if not ok:
        raise ValueError(refusal(secret_id, source, state))
    event = {'type': 'secret_revealed', 'secret': secret_id, 'cause': cause, 'learners': ['pc'],
             'evidence': evidence}
    if by:
        event['by'] = by
    return [event]


def apply(source, state, event, require):
    """The reducer for secret_revealed: the PC knows it book-wide; this room's ways it opens are
    known from anywhere in the room; its fact here, when the PC stands by it, is revealed."""
    from . import kit_module_map
    secret_id = event.get('secret')
    records = table(source)
    require(secret_id in records, 'Unknown secret')
    require(event.get('cause') in CAUSES, 'secret_revealed needs a known cause')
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
