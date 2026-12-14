"""Kit's card: what her tools lay out before she rules the turn (docs/rebuild/KIT_RULES_THE_TURN.md).

Kit is the DM. Before she decides, a master DM's screen shows her, in plain English: where
things stand, what the dice settled and what he must hear of it, what he can't know yet, and
how a good DM plays this kind of moment, with the reason. She reads it first; her ruling and
her words stay hers. These lines join the top of the packet (first_try).

Hidden things: she is told THAT something here is hidden (how many creatures, how many unfound
things), never WHAT (Brendon, 2026-12-13). Names stay out of her view (kit_reveal.withhold;
tests/test_kit_monster_initiative); she learns what one is when the player passes the roll that
finds it. Letting her look one up herself is a later experiment.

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
    'look': 'If anyone would notice it just by being here, tell the player without a roll. Ask for a roll only '
            'when it is truly uncertain whether the character finds it, so the roll means something.',
    'talk': 'The person answers in their own voice, from what they want and what they know. Ask for a social '
            'roll only when their answer is truly uncertain, the player\'s approach could change their mind, '
            'and the result matters.',
    'recall': 'Whatever the character\'s background would teach them, they already know. Ask for a knowledge '
              'roll only for what goes beyond that.',
    'move': 'The character goes where the player said. If more than one way fits, name the ways and let the '
            'player choose.',
    'use': 'Go by the character sheet and the thing itself: say what it does here and what it costs.',
    'fight': 'Say each hit, miss and number plainly so the player can keep their sheet up to date, then let '
             'them act.',
    'rest': 'Say what the rest restores and how much time passes.',
    'ask_dm': 'The player is asking you, the DM, not anyone in the scene. Answer plainly as Kit. Nobody in the '
              'scene hears it, and any roll you asked for is still waiting.',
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


def hidden_counts(source, state):
    """(creatures, things) here the player has not perceived or found. Counts only, no names."""
    from . import state_context
    creatures = sum(1 for key, actor in (state.get('actors') or {}).items()
                    if state_context.unperceived({**((source.get('actors') or {}).get(key) or {}), **actor}))
    known = set(state.get('known_facts') or ())
    things = sum(1 for key, fact in (source.get('facts') or {}).items()
                 if isinstance(fact, dict) and not fact.get('visible') and key not in known
                 and fact.get('area') == state.get('area'))
    return creatures, things


def _how_many(n, one, many):
    return '%s %s' % ({1: 'one', 2: 'two', 3: 'three'}.get(n, str(n)), one if n == 1 else many)


def lines(source, state, body, planning_input, move_kind=None):
    """The card, as first_try lines. ``state`` is the state once this turn's events land."""
    out = []
    stand = where_things_stand(state)
    if stand:
        out.append('The player\'s character right now: ' + stand)
    kind = body.get('kind')
    outcome = planning_input.get('check_outcome') or {}
    if outcome.get('result') in ('pass', 'fail'):
        out.append('The player rolled and the roll %s. Tell them what that means here: on a pass they get what '
                   'this roll could find; on a fail they get only what anyone would see. Never say the target '
                   'number (DC).' % ('passed' if outcome['result'] == 'pass' else 'failed'))
    elif outcome.get('result') == 'kit_rules':
        out.append('The player rolled, and the book gives no target number for this. You decide what the roll '
                   'finds.')
    if kind == 'kit_ruling':
        out.append('Nothing is decided yet: you decide what happens. If the outcome is uncertain and it matters, '
                   'ask for a roll (roll_call, with a line for a pass and a line for a fail). Otherwise tell the '
                   'player what happens.')
        hint = str(planning_input.get('accepted_public_event') or '').strip()
        if hint:
            out.append('Your notes suggest saying: "%s" This is only a suggestion. Use it, ask the player '
                       'something better, or just decide.' % hint)
    elif kind not in ('opening', 'social') and not body.get('table_talk'):
        told = _sentences_with_numbers(planning_input.get('accepted_public_event'))
        if told:
            out.append('Tell the player these results in your own words, numbers included: ' + ' '.join(told))
    creatures, things = hidden_counts(source or {}, state)
    if creatures or things:
        found = ' and '.join(filter(None, (
            _how_many(creatures, 'creature the player has not noticed', 'creatures the player has not noticed')
            if creatures else '',
            _how_many(things, 'thing the player has not found', 'things the player has not found') if things else '')))
        out.append('Something here is hidden: %s. You are not told what yet. You may let the player sense that '
                   'something is there, but do not make up what it is; when the player passes the roll that '
                   'would find it, you will be told.' % found)
    craft = MOVE_CRAFT.get(move_kind or '')
    if craft:
        out.append('How a good DM handles this: ' + craft)
    return out
