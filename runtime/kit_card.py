"""Kit's card: what her tools lay out before she rules the turn (docs/rebuild/KIT_RULES_THE_TURN.md).

Kit is the DM. Before she decides, a master DM's screen shows her, in plain English: where
things stand, what the dice settled and what he must hear of it, what he can't know yet, and
how a good DM plays this kind of moment, with the reason. She reads it first; her ruling and
her words stay hers. These lines join the top of the packet (first_try).

Hidden things (Brendon, 2026-12-13): she is told THAT something here is hidden and, plainly,
what would reveal each one (the roll and DC, what to disturb or search), never WHAT it is.
She can ask (look_up in her decision): nothing commits and she is told, then sends her turn. Names stay out of her view (kit_reveal.withhold;
tests/test_kit_monster_initiative); otherwise she learns what one is when the player passes
the roll that finds it.

Only what the runtime already knows goes on the card. The craft lines restate guidance the
repo already holds (kit_moves' eight moves, docs/voice/20-skills-working-model.md); nothing
here is invented rules text. Standard library and runtime helpers only; nothing here speaks
to the player.
"""

import re

from . import kit_notebook

# How a good DM plays each of the player's eight moves (kit_moves), with the reason.
# Sources: kit_moves' module docstring (Brendon, 2026-11-13) and the social-check rule in
# docs/voice/20-skills-working-model.md.
MOVE_CRAFT = {
    'look': 'If anyone would notice it just by being here, it usually works best to tell the player without a '
            'roll. A roll tends to mean the most when it is truly uncertain whether the character finds it.',
    'talk': 'This usually plays best with the person answering in their own voice, from what they want and what '
            'they know. A social roll tends to earn its place only when their answer is truly uncertain, the '
            'player\'s approach could change their mind, and the result matters.',
    'recall': 'What the character\'s background would teach them, they most likely already know; a knowledge '
              'roll is usually best kept for what goes beyond that.',
    'move': 'The character most likely goes where the player said. If more than one way fits, naming the ways '
            'and letting the player choose usually works well.',
    'use': 'Going by the character sheet and the thing itself usually works best: what it does here, and what '
           'it costs.',
    'fight': 'Saying each hit, miss and number plainly helps the player keep their sheet up to date; then '
             'handing them the floor keeps the fight moving.',
    'rest': 'It usually helps to say what the rest restores and how much time passes.',
    'ask_dm': 'The player seems to be asking you, the DM, rather than anyone in the scene. A plain answer as Kit '
              'usually fits; nobody in the scene hears it, and any roll you asked for is still waiting.',
}

_NUMBER = re.compile(r'\d')
_SENTENCE = re.compile(r'(?<=[.!?])\s+')


def _sentences_with_numbers(text):
    return [part.strip() for part in _SENTENCE.split(str(text or '')) if _NUMBER.search(part)]


def _sheet_now(state):
    """His sheet as it stands now, read once for every reader (her card, the player's sheet
    line): name, HP, whether he is down, slots and uses left, conditions. None without a sheet."""
    from . import kit_judgment, kit_reactions
    sheet = state.get('player_sheet') or {}
    if not sheet:
        return None
    now = {'name': (state.get('player_character') or {}).get('name') or sheet.get('name') or 'The PC',
           'hp': None, 'life': None, 'saves': None, 'slots': [], 'uses': [],
           'conditions': [str(c) for c in state.get('pc_conditions') or ()]}
    current = kit_judgment._current_hp(state, sheet)
    if type(sheet.get('hp')) is int and current is not None:
        now['hp'] = (current, sheet['hp'])
    combat = state.get('combat') or {}
    if combat.get('pc_dead'):
        now['life'] = 'dead'
    elif combat.get('pc_down'):
        now['life'] = 'stable' if combat.get('pc_stable') else 'dying'
        saves = combat.get('death_saves') or {}
        now['saves'] = (saves.get('successes', 0), saves.get('failures', 0))
    try:
        resources = kit_reactions.current(state)
    except Exception:  # noqa: BLE001 - a sheet view must never cost the turn
        resources = None
    if resources:
        now['slots'], now['uses'] = kit_reactions.left(resources)
    return now


def where_things_stand(state):
    """His HP, slots and conditions, as he'd read them off his sheet. None without a sheet."""
    now = _sheet_now(state)
    if now is None:
        return None
    parts = []
    if now['hp']:
        parts.append('HP %d/%d' % now['hp'])
    if now['life'] == 'dead':
        parts.append('dead')
    elif now['life'] == 'stable':
        parts.append('down, stable')
    elif now['life'] == 'dying':
        parts.append('down, death saves %s successes, %s failures' % now['saves'])
    if now['slots'] or now['uses']:
        parts.append('left: ' + ', '.join(['L%d %d/%d' % slot for slot in now['slots']] +
                                          ['%s %d/%d' % use for use in now['uses']]))
    if now['conditions']:
        parts.append('conditions: ' + ', '.join(now['conditions']))
    return '%s: %s.' % (now['name'], '; '.join(parts)) if parts else None


def _ordinal(n):
    return '%d%s' % (n, 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th'))


def _count(n, word):
    return '%d %s' % (n, word if n == 1 else word + ('es' if word.endswith('s') else 's'))


def sheet_line(state):
    """The player's own sheet, one glance long, shown BESIDE Kit's words after a turn (never
    inside them): 'Nik: HP 14/20 · spell slots left: 1st 2/4, 2nd 3/3 · second wind 1/1 · prone'.
    None without a sheet."""
    now = _sheet_now(state)
    if now is None:
        return None
    parts = ['HP %d/%d' % now['hp']] if now['hp'] else []
    if now['life'] == 'dead':
        parts.append('dead')
    elif now['life'] == 'stable':
        parts.append('down and stable')
    elif now['life'] == 'dying':
        parts.append('down, death saves: %s, %s' % (_count(now['saves'][0], 'success'),
                                                    _count(now['saves'][1], 'failure')))
    if now['slots']:
        parts.append('spell slots left: ' + ', '.join('%s %d/%d' % (_ordinal(level), left, most)
                                                      for level, left, most in now['slots']))
    parts += ['%s %d/%d' % use for use in now['uses']]
    parts += now['conditions']
    return '%s: %s' % (now['name'], ' · '.join(parts)) if parts else None


def _noun(source, key):
    """A visible feature's plain name for her (its first handling noun), never a hidden one."""
    fact = (source.get('facts') or {}).get(key) or {}
    if not fact.get('visible'):
        return None
    nouns = (fact.get('handling') or {}).get('nouns') or []
    return nouns[0] if nouns else str(key).replace('_', ' ')


def _when(source, trigger, handles=None, state=None):
    """What sets a trigger off, in words, without naming anything hidden: a hidden spot is
    named by its handle on her card."""
    kind, target = next(iter((trigger.get('on') or {'': ''}).items()))
    if kind == 'disturb':
        noun = _noun(source, target)
        said = ('the player disturbs the %s' % noun if noun else
                'the player disturbs %s' % (handles or {}).get(target, 'a certain spot here'))
    elif kind == 'enter':
        area = (source.get('areas') or {}).get(target) or {}
        place = area.get('name') or str(target).replace('_', ' ')
        said = ('its moment comes here in %s (the player is already here)' % place
                if target == (state or {}).get('area') else 'the player enters %s' % place)
    else:
        return None
    check = trigger.get('check')
    if check:
        said += ' (the book first asks for a %s roll, DC %d)' % (check['skill'].replace('_', ' ').title(), check['dc'])
    return said


def hidden_things(source, state):
    """Everything here the player has not perceived or found, as (handle, kind, key, how it comes
    out) for her card. No names: only what would reveal each one, and how the hidden things
    lead to each other (by handle)."""
    from . import kit_moves, state_context
    fired = set(state.get('triggers_fired') or ())
    triggers = [t for t in source.get('triggers') or () if isinstance(t, dict) and t.get('id') not in fired]
    creatures = [key for key, actor in (state.get('actors') or {}).items()
                 if state_context.unperceived({**((source.get('actors') or {}).get(key) or {}), **actor})]
    known = set(state.get('known_facts') or ())
    facts = source.get('facts') or {}
    things = [key for key, fact in facts.items()
              if isinstance(fact, dict) and not fact.get('visible') and key not in known
              and fact.get('area') == state.get('area')]
    if source.get('_module_map'):
        # A Module Map book: its hidden DM text is her book notes, not things to find (Book A table
        # test: 29 "hidden things" in the mill yard, a sidebar heading and a plain exit among them).
        # A hidden thing is one a secret uncovers, one held inside another, one a trigger brings out,
        # or magic. The notes stay guarded as before; book_notes counts them for her card.
        things = [key for key in things if _findable(source, triggers, key)]
    handle = {key: 'hidden %d' % (n + 1) for n, key in enumerate(creatures + things)}
    found = []
    for key in creatures:
        spec = (source.get('actors') or {}).get(key) or {}
        how = []
        for trigger in triggers:
            if key in (trigger.get('actors') or ()):
                when = _when(source, trigger, handle, state)
                if when:
                    how.append('It stays hidden until %s; then it %s.' % (
                        when, 'attacks' if trigger.get('starts_combat', True) else 'shows itself'))
                surprise = trigger.get('surprise') or {}
                if type(surprise.get('stealth')) is int:
                    spec = {**spec, 'stat_block': {**(spec.get('stat_block') or {}), 'stealth': surprise['stealth']}}
        stealth = kit_moves.known_stealth(spec.get('stat_block'))
        passive = ((state.get('player_sheet') or {}).get('passives') or {}).get('perception')
        if stealth is not None:
            how.append('If the player looks, their Perception roll has to beat its Stealth (%+d) to notice it.'
                       % stealth)
            how.append('While it sneaks and they are not looking, it makes a secret Stealth roll (d20%+d) against '
                       'their passive Perception%s, which works as their armor class: meet or beat it and it stays '
                       'hidden; below it, they notice it. When that roll matters it is yours to make (roll).'
                       % (stealth, ' (%d)' % passive if type(passive) is int else ''))
        else:
            how.append('If the player looks, a Perception roll you call decides whether they notice it. While it '
                       'sneaks and they are not looking, a secret Stealth roll against their passive Perception '
                       'decides it; when that matters it is yours to make (roll).')
        found.append(('creature', key, ' '.join(how)))
    for key in things:
        fact = facts[key]
        how = []
        for other, held in facts.items():
            holds = (held.get('handling') or {}).get('holds') if isinstance(held, dict) else None
            if key == holds or (isinstance(holds, list) and key in holds):
                noun = _noun(source, other)
                if noun:
                    how.append('It is in the %s: searching or opening the %s finds it.' % (noun, noun))
                elif other in handle:
                    how.append('It is inside %s.' % handle[other])
        for trigger in triggers:
            if key in (trigger.get('reveals') or ()):
                when = _when(source, trigger, handle, state)
                if when:
                    how.append('It comes out when %s.' % when)
            if (trigger.get('on') or {}).get('disturb') == key:
                woken = [handle[a] for a in trigger.get('actors') or () if a in handle]
                if woken:
                    how.append('Disturbing it wakes %s.' % ' and '.join(woken))
        how += _secret_ways(source, state, key)
        if fact.get('magic'):
            how.append('Detect Magic would sense it.')
        if not any(line.startswith(('It is in', 'It is inside', 'It comes out', 'A ', 'An ', 'Anyone', 'Someone'))
                   for line in how):
            how.append('The book does not say how it is found; a careful search of the right spot, with an '
                       'Investigation or Perception roll you call, is fair.')
        found.append(('thing', key, ' '.join(how)))
    return [(handle[key], kind, key, how) for kind, key, how in found]


def _secret_of(source, key):
    """The book secret that uncovers fact ``key``, or None."""
    from . import kit_secrets
    return kit_secrets.fact_owners(source).get(key) if source.get('_module_map') else None


def _findable(source, triggers, key):
    facts = source.get('facts') or {}
    if _secret_of(source, key) or (facts.get(key) or {}).get('magic'):
        return True
    for held in facts.values():
        holds = (held.get('handling') or {}).get('holds') if isinstance(held, dict) else None
        if key == holds or (isinstance(holds, list) and key in holds):
            return True
    return any(key in (t.get('reveals') or ()) or (t.get('on') or {}).get('disturb') == key for t in triggers)


def _secret_ways(source, state, key):
    """How the book says its secret is found from here, in plain sentences."""
    from . import kit_secrets
    secret = _secret_of(source, key)
    record = kit_secrets.table(source).get(secret) if secret else None
    if not record:
        return []
    out = []
    for route in kit_secrets.routes(record, source, state):
        if route['route'] == 'notice':
            out.append('Anyone looking here would see it.')
        elif route['route'] in ('check', 'passive'):
            skills = ' or '.join(str(s).capitalize() for s in route.get('skills') or ()) or 'a'
            dc = route.get('dc')
            out.append('%s %s roll you call finds it%s.' % (
                'An' if skills[:1] in 'AEIOU' else 'A', skills, ' (the book suggests %s)' % (dc.get('value') if isinstance(dc, dict) else dc) if dc else ''))
        elif route['route'] == 'told':
            out.append('Someone here knows it and could tell it.')
    if out:
        out.append('Look it up to learn its secret\'s name for roll_call.secret.')
    return out


def book_notes(source, state):
    """How many of the book's hidden DM notes for this spot are not things to be found."""
    if not source.get('_module_map'):
        return 0
    known = set(state.get('known_facts') or ())
    findable = {key for _, kind, key, _ in hidden_things(source, state) if kind == 'thing'}
    return sum(1 for key, fact in (source.get('facts') or {}).items()
               if isinstance(fact, dict) and not fact.get('visible') and key not in known
               and fact.get('area') == state.get('area') and key not in findable)


def look_up(source, state, handles):
    """Hidden things and notebook searches she asked for, for her eyes only."""
    from .state_context import InvalidChange
    things = {handle: (kind, key) for handle, kind, key, _ in hidden_things(source, state)}
    told = {}
    for handle in handles:
        topic, _, query = handle.partition(':')
        if topic.strip() == 'notebook':
            told[handle] = kit_notebook.look_up(source, state, query)
            continue
        if handle not in things:
            raise InvalidChange('look_up: "%s" is not one of the hidden things on your card this turn (%s).'
                                % (handle, ', '.join(things) or 'there are none'))
        kind, key = things[handle]
        if kind == 'creature':
            spec = (source.get('actors') or {}).get(key) or {}
            told[handle] = ' '.join(filter(None, (str(spec.get('name') or key.replace('_', ' ')) + '.',
                                                   'It wants: %s' % spec['motive'] if spec.get('motive') else '')))
        else:
            told[handle] = str(((source.get('facts') or {}).get(key) or {}).get('text') or key.replace('_', ' '))
            secret = _secret_of(source, key)
            if secret:
                told[handle] += (' This is the book\'s secret "%s": a roll you call with roll_call.secret "%s" '
                                 'reveals it on a pass; when the fiction earns it another way, decision.reveals '
                                 'records it.' % (secret, secret))
    return told


def knowledge_line(read):
    """Her card's line when the player asks what their character knows, or None."""
    if not read:
        return None
    skill = str(read.get('skill') or 'a knowledge').replace('_', ' ').title()
    if read.get('beyond'):
        return ('The player asked what their character knows, and this most likely goes beyond what their '
                f'background would teach them. A {skill} check is the book\'s suggestion: calling it '
                '(roll_call; the DC stays with you) or answering from what they would already know is yours. '
                'host_facts has what fits the place and what must not be named yet.')
    return ('The player asked what their character knows, and their background most likely covers it: '
            'answering in a sentence or two from host_facts, with no roll, usually plays best, and a roll '
            'is still yours to call if you judge otherwise.')


def player_words(body):
    """The top of the card: what the player said, exactly, and that asking them is always open."""
    said = ' '.join(str(body.get('action') or '').split())
    if not said or (said.startswith('[') and said.endswith(']')):
        return None  # nothing the player said: an internal marker such as "[scene entry]"
    return ('The player said, word for word: "%s" If what they mean is unclear and it matters to what happens, '
            'you are free to ask them (ask_player, a short question in your own voice); asking is the whole turn '
            'and nothing happens until they answer. When the meaning is clear enough, ruling on what they most '
            'likely meant keeps the game moving.' % said[:600])


YOUR_TOOLS = ('Everything on this card is information for you, not orders: what happens is your call. Whatever '
              'the turn, you can ask the player what they mean (ask_player), call for a roll (roll_call), look '
              'something up (look_up: a hidden thing, the book, the sheet, a creature\'s numbers, your notebook, '
              'what you have already said), roll dice of your own (roll), or check your turn before it counts '
              '("draft": true). None of those commits anything until you send your turn.')


def lines(source, state, body, planning_input, move_kind=None, notebook_state=None):
    """The card, as first_try lines. ``state`` is the state once this turn's events land."""
    out = []
    stand = where_things_stand(state)
    if stand:
        out.append('The player\'s character right now: ' + stand)
    kind = body.get('kind')
    outcome = planning_input.get('check_outcome') or {}
    if outcome.get('result') in ('pass', 'fail'):
        out.append('The player rolled and the roll %s. A strong move here is to tell them what that means: on a '
                   'pass, what this roll could find; on a fail, only what anyone would see. The target number '
                   '(DC) is best kept behind your screen; a line that says it comes back to you.'
                   % ('passed' if outcome['result'] == 'pass' else 'failed'))
    elif outcome.get('result') == 'found':
        out.append('The player\'s %s answers the roll you called, and the book has that roll find something: '
                   'the player will most likely want to hear what it found, in your own words.' % outcome['rolled'])
    elif outcome.get('result') == 'kit_rules':
        rolled = outcome.get('rolled')
        out.append('The player rolled%s for the roll you called, and there is no target number for it, so what '
                   'the roll finds is your call. If it finds one of the hidden things here, the lines about them '
                   'say how the book has each found; reveal what it finds in your decision (reveals).'
                   % (' %s' % rolled if rolled else ''))
    if kind == 'kit_ruling':
        out.append('Nothing is decided yet: what happens is your call. If the outcome is uncertain and it '
                   'matters, a roll is probably the right move (roll_call, with a line for a pass and a line for '
                   'a fail); otherwise telling the player what happens usually works best.')
        hint = str(planning_input.get('accepted_public_event') or '').strip()
        if hint:
            out.append('Your notes suggest: "%s" This is only a suggestion: use it, ask the player something '
                       'better, or decide another way.' % hint)
    elif kind not in ('opening', 'social') and not body.get('table_talk'):
        told = _sentences_with_numbers(planning_input.get('accepted_public_event'))
        if told:
            out.append('The player will most likely want to hear these results, numbers included, in your own '
                       'words: ' + ' '.join(told))
    hidden = hidden_things(source or {}, state)
    if hidden:
        intro = ('There are hidden things here. You are not told what they are yet; if the player passes the '
                 'roll that finds one, you will be told then. If you want to know one now, put look_up: '
                 '["hidden 1"] in your decision and send it; nothing is committed, the tools tell you what it is, '
                 'and you send your turn again without look_up. Letting the player sense that something is there '
                 'can work well; making up what it is tends to go wrong, and naming a hidden creature comes back to '
                 'you.')
        out.append(intro)
        grouped = {}
        for handle, kind, _, how in hidden:
            grouped.setdefault((kind, how), []).append(handle)
        for (kind, how), handles in grouped.items():
            if len(handles) == 1:
                out.append('%s (a %s): %s' % (handles[0].capitalize(), kind, how))
            else:
                names = ', '.join(handles[:-1]) + ' and ' + handles[-1]
                out.append('%s (%ss): %s' % (names[0].upper() + names[1:], kind, how.replace('It ', 'Each ', 1)))
    notes = book_notes(source or {}, state)
    if notes:
        out.append('The book has %d note%s for you about this place that the player has not learned (who people '
                   'really are, what they hide, how things work). %s yours to read with look_up "notes"; they '
                   'are not things to be found, and they stay unsaid until the player learns them.'
                   % (notes, '' if notes == 1 else 's', 'It is' if notes == 1 else 'They are'))
    craft = MOVE_CRAFT.get(move_kind or '')
    if craft:
        out.append('What usually works well here: ' + craft)
    out.extend(kit_notebook.card_lines(source, state if notebook_state is None else notebook_state))
    return out
