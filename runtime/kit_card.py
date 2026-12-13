"""Kit's card: what her tools lay out before she rules the turn (docs/rebuild/KIT_RULES_THE_TURN.md).

Kit is the DM. Before she decides, a master DM's screen shows her, in plain English: where
things stand, what the dice settled and what he must hear of it, what he can't know yet, and
how a good DM plays this kind of moment, with the reason. She reads it first; her ruling and
her words stay hers. These lines join the top of the packet (first_try).

Only what the runtime already knows goes on the card. The craft lines restate guidance the
repo already holds (kit_moves' eight moves, docs/voice/20-skills-working-model.md); nothing
here is invented rules text. Standard library and runtime helpers only; nothing here speaks
to the player.
"""

import re

# How a good DM plays each of the player's eight moves (kit_moves), with the reason.
# Sources: kit_moves' module docstring (Brendon, 2026-11-13) and the social-check rule in
# docs/voice/20-skills-working-model.md.
MOVE_CRAFT = {
    'look': 'what anyone would notice lands without a roll (passive first); call a check only for what is '
            'truly uncertain, so a roll means something',
    'talk': 'the person answers in their own voice from what they want and know; call a social check only when '
            'their answer is truly uncertain, his approach could move them, and the result matters',
    'recall': 'what his background would know, he knows; a knowledge check only goes past that',
    'move': 'he goes where he said; if more than one way fits, name the ways on and let him choose',
    'use': 'go by his sheet and the thing itself: what it does here, and what it costs him',
    'fight': 'tell each hit, miss and number plainly so he can track his sheet; then hand him the floor',
    'rest': 'say what the rest restores and what the time costs here',
    'ask_dm': 'answer him as Kit, plainly; nothing in the scene hears it and a waiting roll still waits',
}

_NUMBER = re.compile(r'\d')
_SENTENCE = re.compile(r'(?<=[.!?])\s+')


def _sentences_with_numbers(text):
    return [part.strip() for part in _SENTENCE.split(str(text or '')) if _NUMBER.search(part)]


def where_things_stand(state):
    """His HP, slots and conditions, as he'd read them off his sheet. None without a sheet."""
    from . import kit_judgment, kit_reactions
    sheet = state.get('player_sheet') or {}
    if not sheet:
        return None
    name = (state.get('player_character') or {}).get('name') or sheet.get('name') or 'The PC'
    parts = []
    current = kit_judgment._current_hp(state, sheet)
    if type(sheet.get('hp')) is int and current is not None:
        parts.append('HP %d/%d' % (current, sheet['hp']))
    combat = state.get('combat') or {}
    if combat.get('pc_dead'):
        parts.append('dead')
    elif combat.get('pc_down'):
        saves = combat.get('death_saves') or {}
        parts.append('down, death saves %s successes, %s failures' % (saves.get('successes', 0), saves.get('failures', 0))
                     if not combat.get('pc_stable') else 'down, stable')
    try:
        resources = kit_reactions.current(state)
    except Exception:  # noqa: BLE001 - a sheet view must never cost the turn
        resources = None
    if resources and (resources.get('slots') or resources.get('uses')):
        parts.append(kit_reactions.ready(resources).rstrip('.').replace('Left: ', 'left: '))
    conditions = [str(c) for c in state.get('pc_conditions') or ()]
    if conditions:
        parts.append('conditions: ' + ', '.join(conditions))
    return '%s: %s.' % (name, '; '.join(parts)) if parts else None


def hidden_here(source, state):
    """Who is here but unperceived: names only, for her eyes."""
    from . import state_context
    names = []
    for key, actor in (state.get('actors') or {}).items():
        spec = (source.get('actors') or {}).get(key) or {}
        if state_context.unperceived({**spec, **actor}):
            names.append(str(spec.get('name') or actor.get('name') or key.replace('_', ' ')))
    return names


def lines(source, state, body, planning_input, move_kind=None):
    """The card, as first_try lines. ``state`` is the state once this turn's events land."""
    out = []
    stand = where_things_stand(state)
    if stand:
        out.append('Where things stand: ' + stand)
    kind = body.get('kind')
    outcome = planning_input.get('check_outcome') or {}
    if outcome.get('result') in ('pass', 'fail'):
        out.append('The roll is in, a %s: tell him what that means here. A pass gives what this check can find, '
                   'a fail the plain view; the DC stays behind your screen.' % outcome['result'])
    elif outcome.get('result') == 'kit_rules':
        out.append('The roll is in and the book gives no number for it: you rule what it finds.')
    if kind == 'kit_ruling':
        out.append('Nothing is settled yet: you rule it. If the outcome is uncertain and it matters, call a roll '
                   '(roll_call, with your pass and fail lines); otherwise tell him what happens.')
        hint = str(planning_input.get('accepted_public_event') or '').strip()
        if hint:
            out.append('Your tools\' read, a hint only: "%s" Use it, ask him something better, or rule.' % hint)
    elif kind not in ('opening', 'social') and not body.get('table_talk'):
        told = _sentences_with_numbers(planning_input.get('accepted_public_event'))
        if told:
            out.append('He must hear, in your words: ' + ' '.join(told))
    hidden = hidden_here(source or {}, state)
    if hidden:
        out.append("He can't know yet: " + ', '.join(hidden) + ' (here, unseen). Say nothing that gives them away.')
    craft = MOVE_CRAFT.get(move_kind or '')
    if craft:
        out.append('A good DM here: ' + craft + '.')
    return out
