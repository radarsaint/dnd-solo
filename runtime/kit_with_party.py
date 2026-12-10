"""Who travels with the party: someone present joins the PC, or leaves.

Kit says it ("the stray dog trots after you", "the guide turns back toward town") and
declares it, so her words stick: with_party {"joins": [actor ids], "leaves": [actor ids]}.
Joining is Kit's call (a book may say so, the fiction may earn it); the engine checks only
that the person is here, seen and able to go. A follower then goes where the PC goes: through
an exit inside a room, and into the next room the PC enters, where it is present and seen.

The follower's card (name, stat block, what it knows and wants) is kept in the session under
``with_party`` and given back to each room's source while it travels, so every reader of the
room knows who it is. It is not a fighting companion (runtime/kit_party.py): it fights only if
the fight engine is told it does. Stdlib only, no model calls.
"""
import copy

from .state_context import require

KEY = 'with_party'
STAYED = 'party_stayed'  # those who left the party: their cards, by the room they stayed in
SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {
    'joins': {'type': 'array', 'items': {'type': 'string'}},
    'leaves': {'type': 'array', 'items': {'type': 'string'}}}}
CARD_DROPS = ('location', 'visible', 'hidden')
EVENT = 'with_party'


def travelling(state):
    return (state or {}).get(KEY) or {}


def check(decl, source, state):
    """Joins: someone here, seen, alive and not already travelling. Leaves: someone travelling."""
    require(isinstance(decl, dict) and set(decl) <= {'joins', 'leaves'} and
            all(isinstance(decl.get(k, []), list) for k in ('joins', 'leaves')),
            'with_party is {"joins": [actor ids], "leaves": [actor ids]}')
    actors = (state or {}).get('actors') or {}
    party = travelling(state)
    for key in decl.get('joins') or ():
        actor = actors.get(key)
        require(actor is not None and actor.get('location') == state.get('area') and actor.get('visible')
                and actor.get('status') == 'alive',
                f'with_party.joins {key!r} is not someone here and seen: use an actor id present now')
        require(key not in party, f'{key!r} already travels with the party')
    for key in decl.get('leaves') or ():
        require(key in party, f'with_party.leaves {key!r} is not travelling with the party')
    require(not set(decl.get('joins') or ()) & set(decl.get('leaves') or ()),
            'with_party: one person cannot join and leave on the same turn')


def event(decl, source, state, turn_id):
    """The event that records the change, with each joiner's card taken from the room now."""
    if not decl or not (decl.get('joins') or decl.get('leaves')):
        return None
    cards = {}
    for key in decl.get('joins') or ():
        card = {**copy.deepcopy((source.get('actors') or {}).get(key) or {}),
                **copy.deepcopy(state['actors'][key])}
        cards[key] = {k: v for k, v in card.items() if k not in CARD_DROPS}
    names = [cards[k].get('name') or k for k in cards] + [travelling(state)[k]['card'].get('name') or k
                                                         for k in decl.get('leaves') or ()]
    return {'type': EVENT, 'joins': cards, 'leaves': list(decl.get('leaves') or ()),
            'evidence': f"Kit declared on turn {turn_id}: {', '.join(names)} "
                        f"{'join' if cards else 'leave'} the party."}


def apply(state, source, ev):
    """Reduce a with_party event. A leaver stays where the PC is now, in this room."""
    party = state.setdefault(KEY, {})
    for key, card in (ev.get('joins') or {}).items():
        require(isinstance(card, dict), 'with_party card must be an object')
        # Rejoining where they stayed: their own book is elsewhere (from_room None).
        stayed = (state.get(STAYED) or {}).pop(key, None)
        party[key] = {'card': copy.deepcopy(card), 'from_room': None if stayed else source.get('id')}
    for key in ev.get('leaves') or ():
        require(key in party, 'Unknown travelling actor')
        item = party.pop(key)
        if item.get('from_room') != source.get('id'):
            # Not from this room's book: its source must keep knowing them when the PC returns.
            state.setdefault(STAYED, {})[key] = {'card': item['card'], 'room': source.get('id')}
        actor = (state.get('actors') or {}).get(key)
        if actor is not None:
            actor['location'] = state['area']
    if not party:
        state.pop(KEY, None)


def follow_move(state):
    """The PC went through an exit inside this room: followers go too."""
    for key in travelling(state):
        actor = (state.get('actors') or {}).get(key)
        if actor is not None:
            actor['location'] = state['area']


def leave_room(left_state, state):
    """Archiving the room left: travellers are not left behind in it."""
    for key in travelling(state):
        (left_state.get('actors') or {}).pop(key, None)


def arrive(new_state, area):
    """Entering a room: each traveller is here and seen, with its card's status."""
    actors = new_state.setdefault('actors', {})
    for key, item in travelling(new_state).items():
        card = item['card']
        actors[key] = {**{k: copy.deepcopy(v) for k, v in card.items() if k in
                          ('name', 'status', 'knowledge', 'secrets', 'stat_block', 'motive',
                           'immediate_goal', 'traits', 'communication_profile', 'role')},
                       'location': area, 'visible': True}
        actors[key].setdefault('status', 'alive')
        actors[key].setdefault('knowledge', [])
        actors[key].setdefault('secrets', [])


def into_source(source, state):
    """A room's source with its travellers' cards, so every reader knows who they are."""
    party = travelling(state)
    stayed = {key: item for key, item in ((state or {}).get(STAYED) or {}).items()
              if item.get('room') == source.get('id')}
    if not party and not stayed:
        return source
    actors = source.setdefault('actors', {})
    for key, item in party.items():
        if key not in actors:
            actors[key] = {**copy.deepcopy(item['card']), 'location': state.get('area'), 'visible': True}
    for key, item in stayed.items():
        if key not in actors:
            where = ((state.get('actors') or {}).get(key) or {}).get('location') or state.get('area')
            actors[key] = {**copy.deepcopy(item['card']), 'location': where, 'visible': True}
    return source
