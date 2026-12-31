"""Flags: what the tools think, offered to Kit as a short list she can pick from or ignore.

Brendon, 2026-12-15: the tools are a heads-up display with buttons. Everything they *think* (a read
of the player's words, a roll they settled) reaches her as a numbered flag: one plain sentence, a
short list of what it might be (each labelled by what happens), then two ignores. She answers with
decision.flags, for example {"1": "c"}. An unanswered flag means the tools do not act on their
guess; the turn is never refused for silence. An act she sends outright wins over the flag. The
"misread" ignore goes on a list we read later to find where the tools get it wrong
(tools/kit_misreads.py). What the tools *guard* is not a flag (docs/rebuild/KIT_RULES_THE_TURN.md).
"""

from .state_context import require

LETTERS = 'abcdefgh'
IGNORE_NOW = 'Ignore this: it does not bear on this turn.'
IGNORE_MISREAD = 'Ignore this: the tools misread the player.'
MOST_EXITS = 3

SCHEMA = {
    'type': 'object',
    'additionalProperties': {'anyOf': [
        {'type': 'string'},
        {'type': 'object', 'additionalProperties': False, 'required': ['pick'],
         'properties': {'pick': {'type': 'string'}, 'why': {'type': 'string'}}}]}}


def _way(label):
    """An exit label as what happens: "He leaves by the way to the Loft."."""
    text = str(label).strip().rstrip('.')
    low = text[:1].lower() + text[1:]
    if low.startswith('into '):
        return 'They go %s.' % low
    if low.startswith('the way') or low.startswith('the '):
        return 'They leave by %s.' % low
    return 'They go this way: %s.' % text


def _place(label):
    """The place an exit label leads to: "The way to Grinding Floor." -> "the Grinding Floor"."""
    text = str(label).strip().rstrip('.')
    for lead in ('The way to ', 'the way to ', 'Into ', 'into '):
        if text.startswith(lead):
            text = text[len(lead):].split(' (')[0]
            break
    return text if text.lower().startswith('the ') else 'the ' + text


def build(acts):
    """The turn's flags from its act offers: [{id, about, says, options: [{key, label, act?, ignore?}],
    silence}]. Today one kind: the tools read the player's words as a move."""
    flags = []
    go = (acts or {}).get('go') or {}
    if go.get('hint'):
        exits = go.get('exits') or {}
        order = [go['hint']] + [key for key in exits if key != go['hint']]
        options = []
        for key in order[:MOST_EXITS]:
            if key in (go.get('doors') or ()) and key == go['hint']:
                # Another place: he can stop at its way in or go on inside (arrival is contextual).
                place = _place(exits.get(key) or key)
                options.append({'label': 'They go to %s and stop at the way in, seeing only what shows '
                                         'from there.' % place, 'act': {'go': {'exit': key}}})
                options.append({'label': 'They go on into %s.' % place, 'act': {'go': {'exit': key, 'into': True}}})
            else:
                options.append({'label': _way(exits.get(key) or key), 'act': {'go': {'exit': key}}})
        options.append({'label': 'They stay where they are: the words were not a move.', 'act': {'go': {'exit': 'none'}}})
        options.append({'label': 'Their words were unclear: you ask them what they mean (your question goes in '
                                 'ask_player).', 'ask': True})
        options += [{'label': IGNORE_NOW, 'ignore': 'not_relevant'},
                    {'label': IGNORE_MISREAD, 'ignore': 'misread'}]
        for letter, option in zip(LETTERS, options):
            option['key'] = letter
        flags.append({'id': str(len(flags) + 1), 'about': 'go',
                      'says': "The tools read the player's words as leaving here.",
                      'options': options, 'silence': {'go': {'exit': 'none'}}})
    roll = (acts or {}).get('roll') or {}
    if roll.get('skill'):
        name = str(roll['skill']).replace('_', ' ').title()
        options = [{'label': 'Call it: tell the player to roll %s, in your own words.' % name, 'keep': True},
                   {'label': 'No roll is needed: you say what happens.'},
                   {'label': IGNORE_NOW, 'ignore': 'not_relevant'},
                   {'label': IGNORE_MISREAD, 'ignore': 'misread'}]
        for letter, option in zip(LETTERS, options):
            option['key'] = letter
        flags.append({'id': str(len(flags) + 1), 'about': 'roll',
                      'says': 'The tools think this needs %s %s roll from the player.' % (
                          'an' if name[:1] in 'AEIOU' else 'a', name),
                      'options': options, 'silence': None})
    return flags


def keeps_roll(chosen):
    """Whether she kept the roll the tools called (picked "Call it")."""
    return any(item.get('about') == 'roll' and item.get('keep') for item in chosen or ())


def card_lines(flags):
    """Her card's lines for the flags: plain sentences she can skim. How to answer is in the
    session's act rules (read once), not on every card."""
    out = []
    for flag in flags or ():
        out.append('Flag %s. %s What it might be: %s Answer in flags, for example {"%s": "%s"}; left '
                   'unanswered, it changes nothing.' % (
                       flag['id'], flag['says'],
                       ' '.join('%s) %s' % (option['key'], option['label']) for option in flag['options']),
                       flag['id'], flag['options'][0]['key']))
    return out


def packet_view(flags):
    """The flags in the private packet: each letter and what it does, without the card's words."""
    return [{'id': flag['id'], 'about': flag['about'],
             'letters': {option['key']: option.get('act') or ('ask' if option.get('ask') else 'keep' if option.get('keep')
                                                             else option.get('ignore') or 'no_roll')
                         for option in flag['options']}} for flag in flags or ()]


def _pick(answer):
    if isinstance(answer, dict):
        return str(answer.get('pick') or '').strip().casefold(), str(answer.get('why') or '').strip()
    return str(answer or '').strip().casefold().rstrip(')').strip(), ''


def apply(plan, flags):
    """Fill her decision from her flag answers, in place, and return what she chose per flag:
    [{flag, about, pick, label, ignore?, why?}]. An act she sent outright wins; a flag left
    unanswered takes its silence (the tools do not act on their guess)."""
    # A slip in answering the tools' own questions is a note, never her turn sent back
    # (Kit-first loop; Book A bench: "There is no flag 2 this turn"). A slipped answer is
    # dropped and the flag counts as unanswered.
    chosen = []
    answers = (plan or {}).get('flags') or {}
    if not isinstance(answers, dict):
        chosen.append({'slip': 'flags is an object, {"<flag number>": "<letter>"}; your answers were set aside.'})
        answers = {}
    by_id = {flag['id']: flag for flag in flags or ()}
    for key in list(answers):
        if str(key) not in by_id:
            chosen.append({'slip': 'There was no flag %s this turn%s, so that answer was set aside.' % (
                key, ' (the flags were %s)' % ', '.join(sorted(by_id)) if by_id else '')})
            answers = {k: v for k, v in answers.items() if k != key}
    for flag in flags or ():
        field = next(iter(flag['silence'])) if flag.get('silence') else None
        answer = answers.get(flag['id'])
        if answer is None:
            if field and field not in plan and not plan.get('ask_player'):
                plan.update(flag['silence'])
            chosen.append({'flag': flag['id'], 'about': flag['about'], 'pick': None, 'label': 'left unanswered'})
            continue
        letter, why = _pick(answer)
        option = next((o for o in flag['options'] if o['key'] == letter), None)
        if option is None or (option.get('ask') and not plan.get('ask_player')):
            chosen.append({'flag': flag['id'], 'about': flag['about'], 'pick': None, 'label': 'left unanswered',
                           'slip': ('Flag %s has no option %r (the options were %s), so it counts as unanswered.'
                                    % (flag['id'], letter, ', '.join(o['key'] for o in flag['options']))
                                    if option is None else
                                    'Flag %s %s means asking the player, and there was no ask_player, so it '
                                    'counts as unanswered.' % (flag['id'], letter))})
            if field and field not in plan and not plan.get('ask_player'):
                plan.update(flag['silence'])
            continue
        if option.get('ask'):
            pass  # she asks first: the question is the whole turn, so no act is filled in
        elif field and field not in plan:
            plan.update(option.get('act') or flag['silence'])
        chosen.append({'flag': flag['id'], 'about': flag['about'], 'pick': letter, 'label': option['label'],
                       **({'ignore': option['ignore']} if option.get('ignore') else {}),
                       **({'asked': True} if option.get('ask') else {}),
                       **({'keep': True} if option.get('keep') else {}),
                       **({'why': why[:300]} if why else {})})
    return chosen


def misreads(chosen):
    """The flags she marked as the tools misreading the player."""
    return [item for item in chosen or () if item.get('ignore') == 'misread']
