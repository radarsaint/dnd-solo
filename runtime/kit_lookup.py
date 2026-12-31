"""Kit's look-ups (her toolset, T2; docs/rebuild/KIT_RULES_THE_TURN.md).

At the table a DM flips to the module, the character sheet, a stat block or her own notes in
the middle of a turn. Kit asks with decision.look_up; the answer comes back at once, for her
eyes only, and nothing commits. Everything here is written for her to read: plain sentences.

Hidden things keep their rule (Brendon, 2026-12-13): her card says THAT they are here and what
would reveal them; WHAT one is, she learns only by asking for it by its handle ("hidden 1").
A name search never names a hidden thing.
"""
import re

from . import kit_card, kit_notebook

WHAT_WORKS = ('What you can look up: "hidden 1" (what a hidden thing on your card is); "notes" (the book\'s notes '
              'for you about this place); the name of a place (here, or one way on, to read ahead), '
              'person or thing in the book (for example "the sarcophagus" or "the nave"); "sheet" (the '
              'character\'s whole sheet); "stats: <name or hidden N>" (a creature\'s numbers); "said: '
              '<word>" (what you have already told the player that mentions it); and "notebook" or "notebook: <words>" '
              '(your open threads, how people feel about the player, and what has been revealed).')
SAID_LIMIT = 5


def look_up(runtime, source, state, queries):
    """{query: answer} for each thing she asked about."""
    hidden = {handle: (kind, key) for handle, kind, key, _ in kit_card.hidden_things(source, state)}
    told = {}
    for query in queries:
        asked = str(query).strip()
        low = asked.casefold()
        if re.fullmatch(r'hidden \d+', low):
            told[asked] = kit_card.look_up(source, state, [low])[low]
        elif low in ('sheet', 'the sheet', 'character sheet', 'my sheet', 'his sheet', 'her sheet'):
            told[asked] = sheet(state)
        elif low.startswith('stats:'):
            told[asked] = stats(source, state, asked.split(':', 1)[1].strip(), hidden)
        elif low == 'notebook' or low.startswith('notebook:'):
            told[asked] = kit_notebook.look_up(source, state, asked.split(':', 1)[1].strip() if ':' in asked else '')
        elif low in ('notes', 'book notes', 'the notes', 'my notes'):
            told[asked] = notes(source, state, hidden)
        elif low.startswith('said:'):
            told[asked] = said(runtime, asked.split(':', 1)[1].strip())
        else:
            told[asked] = book(source, state, asked, hidden, runtime.path)
    return told


def notes(source, state, hidden):
    """The book's hidden DM notes for this spot that are not things to be found, word for word."""
    findable = {key for kind, key in hidden.values() if kind == 'thing'}
    known = set(state.get('known_facts') or ())
    lines = [str(fact.get('text') or '').strip() for key, fact in (source.get('facts') or {}).items()
             if isinstance(fact, dict) and not fact.get('visible') and key not in known
             and fact.get('area') == state.get('area') and key not in findable and fact.get('text')]
    if not lines:
        return 'The book has no notes here that the player has not learned.'
    return ' | '.join(lines)


def _plain(text):
    return re.sub(r'^(?:the|a|an)\s+', '', str(text or '').strip().casefold())


def _words(value):
    return {_plain(value), _plain(str(value).replace('_', ' '))} - {''}


def sheet(state):
    """The character's whole sheet, as she would read it."""
    data = state.get('player_sheet') or {}
    if not data:
        return 'There is no character sheet in this game; what the player has told you is all there is.'
    out = []
    head = ' '.join(str(data[key]) for key in ('ancestry', 'class') if data.get(key))
    out.append('%s%s%s.' % (data.get('name') or 'The character', ', ' + head if head else '',
                             ', level %s' % data['level'] if data.get('level') else ''))
    stand = kit_card.where_things_stand(state)
    if stand:
        out.append('Right now: ' + stand.split(': ', 1)[-1])
    if data.get('ac'):
        out.append('Armor Class %s; speed %s feet.' % (data['ac'], data.get('speed_ft', 30)))
    abilities = data.get('abilities') or {}
    if abilities:
        out.append('Abilities: %s.' % ', '.join('%s %s' % (key.upper(), value) for key, value in abilities.items()))
    skills = data.get('skills') or {}
    if skills:
        out.append('Skill bonuses: %s.' % ', '.join('%s %+d' % (key.replace('_', ' '), value)
                                                     for key, value in skills.items() if type(value) is int))
    passives = data.get('passives') or {}
    if passives:
        out.append('Passive scores: %s.' % ', '.join('%s %s' % (key, value) for key, value in passives.items()))
    for key, label in (('features', 'Features'), ('spells', 'Spells'), ('gear', 'Gear')):
        values = data.get(key)
        if isinstance(values, dict):
            values = [str(item) for group in values.values()
                      for item in (group if isinstance(group, list) else [group])]
        if values:
            out.append('%s: %s.' % (label, ', '.join(str(value) for value in values)))
    if data.get('gold_gp') is not None:
        out.append('Gold: %s.' % data['gold_gp'])
    return ' '.join(out)


def stats(source, state, name, hidden):
    """A creature's numbers: one the player can see, by name, or a hidden one by its handle."""
    from . import state_context
    actors = source.get('actors') or {}
    low = _plain(name)
    key = None
    if low in hidden and hidden[low][0] == 'creature':
        key = hidden[low][1]
    else:
        for actor_key, spec in actors.items():
            live = {**(spec if isinstance(spec, dict) else {}), **((state.get('actors') or {}).get(actor_key) or {})}
            if low in _words(actor_key) | _words(live.get('name') or '') and not state_context.unperceived(live):
                key = actor_key
                break
    if key is None:
        return ('No creature the player can see is called "%s". A hidden one can be asked for by its handle, '
                'like "stats: hidden 1".' % name)
    spec = actors.get(key) or {}
    block = spec.get('stat_block') or {}
    out = ['%s.' % (spec.get('name') or key.replace('_', ' '))]
    hp = ((state.get('combat') or {}).get('hp') or {}).get(key)
    if block.get('ac') is not None:
        out.append('Armor Class %s.' % block['ac'])
    if block.get('hp') is not None:
        out.append('Hit points %s%s.' % (block['hp'], ' (now %s)' % hp if hp is not None and hp != block['hp'] else ''))
    for attack in block.get('attacks') or ():
        line = '%s: %+d to hit, %s %s damage' % (str(attack.get('name') or 'attack').capitalize(), attack.get('to_hit', 0),
                                                 attack.get('damage', '?'), attack.get('type', ''))
        save = attack.get('save') or {}
        if save.get('ability'):
            condition = save.get('condition')
            if isinstance(condition, dict):
                condition = '%s%s' % (condition.get('name') or '', ' for %s rounds' % condition['rounds']
                                      if condition.get('rounds') else '')
            line += '; a DC %s %s save%s' % (save.get('dc', '?'), str(save['ability']).upper(),
                                             ' or be ' + str(condition) if condition else '')
        out.append(line.replace('  ', ' ') + '.')
    for field, label in (('stealth', 'Stealth'), ('initiative', 'Initiative')):
        if type(block.get(field)) is int:
            out.append('%s %+d.' % (label, block[field]))
    if spec.get('motive'):
        out.append('It wants: %s' % spec['motive'])
    if block.get('_srd'):
        out.append('(From %s.)' % block['_srd'])
    return ' '.join(out)


def said(runtime, word):
    """What she has already told the player that mentions the word, most recent last."""
    if not word:
        return 'Say what to look for, like "said: the miller".'
    needle = _plain(word)
    found = [line for line in runtime.kit_spoken_lines() if needle in line.casefold()]
    if not found:
        return 'You have not told the player anything that mentions "%s" yet.' % word
    shown = found[-SAID_LIMIT:]
    lead = ('You have mentioned it %d times; the last %d:' % (len(found), len(shown))
            if len(found) > len(shown) else 'What you told the player:')
    return lead + ' ' + ' / '.join(shown)


def book(source, state, query, hidden, db=None):
    """What the book says about a place, person or thing she can name. Never a hidden thing's name."""
    from . import state_context
    low = _plain(query)
    if not low:
        return WHAT_WORKS
    known = set(state.get('known_facts') or ())
    areas = source.get('areas') or {}
    for key, area in areas.items():
        if isinstance(area, dict) and low in _words(key) | _words(area.get('name') or '') | _words(area.get('called') or ''):
            return _place(source, state, key, area, known)
    for key, fact in (source.get('facts') or {}).items():
        if not isinstance(fact, dict):
            continue
        handling = fact.get('handling') or {}
        names = _words(key).union(*(_words(noun) for noun in handling.get('nouns') or ()))
        if low not in names:
            continue
        if not fact.get('visible') and key not in known:
            handle = next((h for h, (kind, k) in hidden.items() if k == key), None)
            return ('That is not something the player has found. %s' % (
                'It is %s on your card: look it up by that handle if you want to know it now.' % handle
                if handle else 'It is not on your card here, so it is likely elsewhere in the book.'))
        out = [fact.get('text') or key.replace('_', ' ')]
        for move, label in (('look', 'A closer look'), ('move', 'Moving it'), ('handle', 'Handling it')):
            if handling.get(move):
                out.append('%s: %s' % (label, handling[move]))
        if handling.get('holds'):
            out.append('Something is inside it; searching or opening it finds what.')
        return ' '.join(out)
    for key, spec in (source.get('actors') or {}).items():
        if not isinstance(spec, dict):
            continue
        live = {**spec, **((state.get('actors') or {}).get(key) or {})}
        if low not in _words(key) | _words(spec.get('name') or ''):
            continue
        if state_context.unperceived(live):
            return 'Nobody the player has met goes by that name.'
        return _person(state, key, live)
    ahead = _ahead(source, state, low, db)
    if ahead:
        return ahead
    return 'Nothing in the book matches "%s". %s' % (query, WHAT_WORKS)


def _ahead(source, state, low, db=None):
    """A place one way on from here (an area's room_link), read ahead the way a DM turns the page
    (Book A rerun, 2026-12-15: she could not read the landing before the player walked into it).
    Its description and the book's notes for it; what is to be found there stays hidden."""
    from . import kit_rooms
    from .kit_adventure import resolved_arrival
    exits = [e for e in (source.get('exits') or {}).values() if isinstance(e, dict)]
    for key, area in (source.get('areas') or {}).items():
        link = area.get('room_link') if isinstance(area, dict) else None
        if not isinstance(link, dict) or not link.get('room'):
            continue
        ways = [str(e.get('name') or '') for e in exits if key in (e.get('areas') or ())]
        names = set().union(*(_words(re.sub(r'^the way (?:to|into|back to)\s+', '', w, flags=re.I)) for w in ways)) \
            if ways else set()
        if low not in names:
            continue
        name = ways[0] if ways else ''
        try:
            other = kit_rooms.load_link(link, db)
        except Exception:  # an unreadable room ahead is no answer, never a crash
            return None
        arrival = resolved_arrival(link, other)
        inside = [k for k in kit_rooms.room_areas(other) if k in other['areas']] or [arrival]
        known = set(state.get('known_facts') or ())
        out = []
        for spot in inside:
            there = {'area': spot, 'known_facts': list(known)}
            try:
                hidden = {h: (kind, k) for h, kind, k, _ in kit_card.hidden_things(other, there)}
            except Exception:
                hidden = {}
            out.append(_place(other, there, spot, other['areas'][spot], known).replace(' The player is not here now.', ''))
            told = notes(other, there, hidden)
            if not told.startswith('The book has no notes'):
                out.append('The book\'s notes for you there: ' + told)
            if hidden:
                out.append('%d hidden thing%s there; you will see %s on your card when they are there.' % (
                    len(hidden), '' if len(hidden) == 1 else 's', 'it' if len(hidden) == 1 else 'them'))
        out.append('This is a place ahead of the player, %s; they have not been there.' % (
            'through %s' % name if name else 'one way on'))
        return ' '.join(out)
    return None


def _place(source, state, key, area, known):
    out = ['%s.' % (area.get('name') or key.replace('_', ' '))]
    for field in ('description', 'text', 'read_aloud', 'summary'):
        if isinstance(area.get(field), str) and area[field].strip():
            out.append(area[field].strip())
    seen = [fact.get('text') for fact_key, fact in (source.get('facts') or {}).items()
            if isinstance(fact, dict) and fact.get('area') == key and (fact.get('visible') or fact_key in known)
            and fact.get('text')]
    if seen:
        out.append('What anyone there can see: ' + ' '.join(seen))
    exits = [exit for exit in (source.get('exits') or ())
             if isinstance(exit, dict) and key in (exit.get('from'), exit.get('to'))]
    if exits:
        ways = []
        for exit in exits:
            other = exit.get('to') if exit.get('from') == key else exit.get('from')
            name = (source.get('areas') or {}).get(other, {}).get('name') or str(other).replace('_', ' ')
            ways.append(name)
        out.append('Ways on: %s.' % ', '.join(dict.fromkeys(ways)))
    if key != state.get('area'):
        out.append('The player is not here now.')
    return ' '.join(out)


def _person(state, key, live):
    out = ['%s.' % (live.get('name') or key.replace('_', ' '))]
    if live.get('motive'):
        out.append('Wants: %s' % live['motive'])
    attitude = live.get('attitude') or ((state.get('attitudes') or {}).get(key))
    if attitude:
        out.append('Feels toward the player: %s.' % attitude)
    for field, label in (('knowledge', 'Knows'), ('secrets', 'Keeps to themselves')):
        values = live.get(field) or []
        texts = [value.get('text') if isinstance(value, dict) else str(value) for value in values]
        texts = [text for text in texts if text]
        if texts:
            out.append('%s: %s' % (label, ' '.join(texts)))
    profile = live.get('communication_profile') or {}
    voice = '; '.join('%s %s' % (k, v) for k, v in profile.items() if isinstance(v, str))
    if voice:
        out.append('How they talk: %s.' % voice.rstrip('.'))
    if live.get('location') and live.get('location') != state.get('area'):
        out.append('They are not where the player is now.')
    return ' '.join(out)
