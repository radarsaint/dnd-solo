"""One opening beat. Every verb reads this record. Python keeps it.

The host still skims and quotes. This module does not choose an opening from the
whole book. It records, from the validated pages, what the player can hear, what
stays behind the screen, and what the people in the beat want. Player acts go to
the general adjudicator and Kit; this module does not answer them.

What the player has heard or seen is ``observed``. Kit's reading of tactics stays
in ``private`` and is never spoken as fact.
"""
import re

_PLACE = (
    'road', 'street', 'lane', 'trail', 'path', 'clearing', 'hall', 'room',
    'bridge', 'square', 'yard', 'wood', 'forest', 'shore', 'cellar', 'cave',
)
_SCREENISH = re.compile(
    r'\b(?:seem|actually|in truth|not what they|will lie|the truth is|secretly)\b',
    re.I)
_LOOK = re.compile(r'\b(?:look|looking|glance|scan|survey|peer)\b', re.I)
_TALK = re.compile(r'\b(?:talk|speak|say|call out|hail|ask|greet)\b', re.I)
_INITIATIVE = re.compile(r'\b(?:roll initiative|initiative)\b', re.I)
def _skim():
    from . import kit_skim
    return kit_skim


def player_line(text):
    """A sentence the player can be standing in. A note behind the screen is not."""
    skim = _skim()
    if skim._go_fail(text) or skim._unsafe(text) or skim._blocks_quote(text):
        return False
    if _SCREENISH.search(text or '') or _FRONT.search(text or ''):
        return False
    return skim._scene_line(text)


_FRONT = re.compile(
    r'\b(?:credits?|licen[sc]e|copyright|how to|how-to|how to (?:play|run|use|read)|'
    r'guidelines?|arbitrat(?:e|ion|ing)|rules|procedure|synopsis|'
    r'introduction|preface|foreword|contents|front matter|legal notice|trademark|'
    r'published by|villain|background|appendix|dungeon master|for the dm|'
    r'using this (?:book|adventure)|getting started|character creation|'
    r'ability scores?|make sure you|ask (?:the|each) players?|'
    r'read the (?:following|boxed|rules)|this is the number|'
    r'advantage or disadvantage|(?:\d+-)?sided die|\bd(?:4|6|8|10|12|20)\b|'
    r'your character|character sheets?|roleplaying|estimated time|'
    r'starting the (?:adventure|game)|dungeons?\s*(?:and|&)\s*dragons|'
    r"that's up to you|up to you|for example|"
    r"a character (?:can|can't|cannot|must|may|should)|"
    r'if the (?:fun|players?|characters?|party)|'
    r'when the (?:players?|characters?|party|fun)|'
    r'appendix)\b|\bDC\b',
    re.I)
_SPEAKER_LINE = re.compile(r'^([^:]{1,48}): (.*)$')
_NOT_CREATURE = re.compile(
    r'^(?:wisdom|check|hour|hours|day|days|mile|miles|gold|foot|feet|word|words|'
    r'page|pages|character|characters|player|players|party|time|times|level|'
    r'section|chapter|part|area|room|dc)$',
    re.I)
_COUNT = re.compile(
    r'\b(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+'
    r'([A-Za-z][A-Za-z]+)\b',
    re.I)
_NOT_CREATURE = re.compile(
    _NOT_CREATURE.pattern[:-2] + r'|hide|hides|hiding|wait|waits|waiting|attack|attacks|'
    r'look|looks|notice|notices|come|comes|close|anyone|careful)$',
    re.I)
_ORDERS = re.compile(
    r'\b(?:wants?|wanted)\s+(?:to\s+)?([^.]{3,80})'
    r'|\b(?:has orders to|ordered to|orders to)\s+([^.]{3,80})',
    re.I)
_CUE = re.compile(
    r'\b(?:hid(?:e|es|ing|den)|wait(?:s|ing)?|ambush(?:es|ed|ing)?|attack(?:s|ed|ing)?)\b',
    re.I)


def place_noun(name, fiction):
    """The place word inside the read-aloud. A heading is not consulted."""
    return _place_in(fiction)


def main_place(text):
    """The place word the read-aloud uses most ("cave" over a passing "trails"); the
    earliest on a tie. '' when it names no place. Plurals count ("trails")."""
    best, best_key = '', None
    for noun in _PLACE:
        hits = list(re.finditer(r'\b%ss?\b' % noun, text or '', re.I))
        if hits:
            key = (-len(hits), hits[0].start())
            if best_key is None or key < best_key:
                best, best_key = noun, key
    return best


def _place_in(text):
    """Earliest place word in this text. Room only when the text says room."""
    found = ''
    at = None
    for noun in _PLACE:
        match = re.search(r'\b%s\b' % noun, text or '', re.I)
        if not match:
            continue
        if at is None or match.start() < at:
            at = match.start()
            found = noun
    return found


def kit_line(title):
    """Kit names a place in her own voice. The book's notes are not in the line."""
    name = (title or 'here').strip()
    folded = name.casefold()
    if folded in ('here', 'the here'):
        folded = 'the start'
    elif not folded.startswith('the '):
        folded = 'the ' + folded
    return "We'll start at %s. What do you do?" % folded


def _find_clause(text):
    match = re.search(r'\b(?:notices?|spots?|finds?)\s+(.{3,})$', text or '', re.I)
    if not match:
        return ''
    clause = match.group(1).strip().rstrip('.')
    if _skim()._go_fail(clause) or _SCREENISH.search(clause):
        return ''
    if len(clause.split()) < 2:
        return ''
    return 'You notice %s.' % clause


def _goal_from(encounter, fiction, means):
    """What the encounter text says they want. The generic line is a last resort."""
    blob = encounter or ''
    match = _ORDERS.search(blob)
    if match:
        piece = (match.group(1) or match.group(2) or '').strip().rstrip('.')
        if match.group(1):
            return 'They want %s.' % piece, False
        return 'They have orders to %s.' % piece, False
    match = _CUE.search(blob)
    if match:
        sentence = _skim().normalize(match.string[max(0, match.start() - 40):match.end() + 60])
        sentence = sentence.split('.')[0].strip()
        if sentence:
            if not sentence[0].isupper():
                sentence = sentence[0].upper() + sentence[1:]
            return sentence.rstrip('.') + '.', False
    if means == 'ambush':
        return 'They are waiting in ambush.', False
    if fiction or encounter:
        return 'They want to meet whoever is here.', True
    return '', True


def _creature_name(phrase):
    words = [word for word in phrase.split() if word]
    if not words:
        return ''
    head = words[-1]
    if _NOT_CREATURE.match(head):
        return ''
    if len(head) < 3:
        return ''
    return head


def _people(fiction, encounter):
    """Creatures and NPCs the encounter puts here. Setup patrons are not among them."""
    from .kit_adventure import SEE_RE, _introduced_names, _slug
    skim = _skim()
    heard = ' '.join(fiction).casefold()
    people = []
    seen = set()

    def add(key, name, hidden, kind):
        stem = key[:-1] if key and key.endswith('s') and len(key) > 4 else key
        if not key or key in seen or stem in seen or _NOT_CREATURE.match(name or ''):
            return
        if _FRONT.search(name or ''):
            return
        seen.add(key)
        seen.add(stem)
        people.append({
            'id': key, 'name': name, 'hidden': bool(hidden), 'kind': kind,
            'revealed': not hidden, 'addressable': not hidden,
        })

    for name in _introduced_names(' '.join(fiction)):
        add(_slug(name), name, False, 'speaker')
    if skim._CHILD.search(heard):
        add('children', 'Children', False, 'speaker')
    from .kit_adventure import _GREET
    # A named person who hails is already on the list. A nameless greeting still is.
    for sentence in skim._sentences(' '.join(fiction)) or fiction:
        if _GREET.search(sentence) and not _introduced_names(sentence):
            add('greeter', 'Greeter', False, 'speaker')
            break
    for name in _introduced_names(encounter or ''):
        add(_slug(name), name, name.casefold() not in heard, 'speaker')
    blob = encounter or ''
    for match in SEE_RE.finditer(blob):
        name = _creature_name(match.group(1))
        if name:
            add(_slug(name), name.title(), name.casefold() not in heard, 'creature')
    for match in _COUNT.finditer(blob):
        name = _creature_name(match.group(1))
        if not name:
            continue
        sentence = skim.normalize(blob[max(0, match.start() - 20):match.end() + 80])
        if not _CUE.search(sentence) and 'stat' not in sentence.casefold():
            continue
        add(_slug(name), name.title(), name.casefold() not in heard, 'creature')
    return people


def _layout_stream(page_text):
    """Left column, then right column, when a wide gap splits the extract.

    pdftotext -layout puts two columns on one line. The read-aloud is down one
    side. The other side is a sidebar and is not the encounter under the box.
    """
    pages = []
    for page in (page_text or '').split('\f'):
        lefts, rights, gapped = [], [], False
        for line in page.split('\n'):
            parts = [part.strip() for part in re.split(r'\s{3,}', line.rstrip()) if part.strip()]
            if len(parts) >= 2:
                gapped = True
                lefts.append(parts[0])
                rights.append(' '.join(parts[1:]))
            elif parts:
                lefts.append(parts[0])
        if gapped:
            pages.append('\n'.join(lefts + [''] + rights))
        else:
            pages.append(page)
    return '\f'.join(pages)


def _best_stream(page_text, burst):
    """The extract order in which the host's read-aloud is one contiguous span."""
    skim = _skim()
    burst_norm = skim.normalize(burst or '')
    layout = _layout_stream(page_text)
    for stream in (layout, page_text or ''):
        if not burst_norm or skim._contiguous(burst_norm, skim.normalize(stream)):
            return stream
    return page_text or ''


def _stops_unit(plain):
    """A new location or an appendix ends this opening. A sidebar does not."""
    skim = _skim()
    if not plain:
        return False
    if skim._LATER.match(plain) or skim._KEYED.match(plain):
        return True
    if re.match(r'^appendix\b', plain, re.I):
        return True
    return False


def _sidebar_line(plain):
    """How-to, a procedure, or a contents line sitting in the other column."""
    if not plain:
        return False
    if re.match(
            r'^(?:how to|how-to|procedure|contents|credits|synopsis|sidebar)\b',
            plain, re.I):
        return True
    if _skim()._heading_line(plain) and (_FRONT.search(plain) or re.search(r'\bDC\b', plain)):
        return True
    return False


def _encounter_sentence(sentence):
    """A creature, an order, or a notice in the text under the read-aloud."""
    from .kit_adventure import SEE_RE
    if SEE_RE.search(sentence or ''):
        return True
    if _ORDERS.search(sentence or ''):
        return True
    if _COUNT.search(sentence or '') and _CUE.search(sentence or ''):
        return True
    if re.search(r'\b(?:notices?|spots?|finds?)\b', sentence or '', re.I) and not _skim()._SCENE_VERB.search(
            re.sub(r'\b(?:notices?|spots?|finds?)\b', '', sentence or '', flags=re.I)):
        return True
    return False


def _split_opening(page_text, burst, allow_rejoin=False):
    """The read-aloud that holds the burst, and the encounter text after it.

    Works on a boxed extract and on pdftotext -layout, which does not write ``>``.
    Setup before the read-aloud, and a sidebar in the other column, are not the beat.
    """
    skim = _skim()
    stream = _best_stream(page_text, burst).replace('\f', '\n')
    lines = stream.split('\n')
    burst_norm = skim.normalize(burst or '')
    start = None
    for index, line in enumerate(lines):
        plain = skim.normalize(line.strip().lstrip('>').strip())
        if burst_norm and skim._contiguous(burst_norm, plain):
            start = index
            break
    if start is None:
        for index, line in enumerate(lines):
            if line.strip().startswith('>'):
                start = index
                break
    if start is None:
        return [], ''
    while start > 0 and lines[start - 1].strip().startswith('>'):
        start -= 1
    fiction = []
    encounter = []
    fiction_closed = False
    index = start
    while index < len(lines):
        raw = lines[index].strip()
        index += 1
        if not raw:
            continue
        plain = raw.lstrip('>').strip()
        if _stops_unit(plain) or (skim._heading_line(plain) and not raw.startswith('>')
                                  and not _sidebar_line(plain)):
            if fiction or encounter:
                break
            continue
        if _sidebar_line(plain):
            continue
        if allow_rejoin and raw.startswith('>'):
            # A second marked read-aloud block resumes the printed fiction after
            # an intervening DM instruction; those instructions are never spoken.
            fiction_closed = False
        for sentence in skim._sentences(plain) or ([skim.normalize(plain)] if skim.normalize(plain) else []):
            if not sentence:
                continue
            # Prep ends the current box, not a later explicitly marked player box.
            # The encounter can still sit past a sidebar, on the next page.
            if skim._go_fail(sentence) or _SCREENISH.search(sentence):
                fiction_closed = True
                continue
            if skim._blocks_quote(sentence) and not _encounter_sentence(sentence):
                continue
            if _encounter_sentence(sentence) and not skim._contiguous(burst_norm, skim.normalize(sentence)):
                if skim._blocks_quote(sentence) and not _COUNT.search(sentence) and 'stat' not in sentence.casefold():
                    continue
                encounter.append(sentence)
            elif not fiction_closed and (
                    player_line(sentence) or skim._contiguous(burst_norm, skim.normalize(sentence))):
                if sentence not in fiction:
                    fiction.append(skim.normalize(sentence))
    return fiction, '\n'.join(encounter)


def fiction_lines(page_text, burst, allow_rejoin=False):
    """Player lines from this opening, in order. A later location is not included."""
    fiction, _encounter = _split_opening(page_text, burst, allow_rejoin=allow_rejoin)
    return fiction


def opening_text(page_text, burst):
    """The read-aloud plus the encounter under it. Setup before the box is left out."""
    box, encounter = _split_opening(page_text, burst)
    return '\n'.join(box + ([encounter] if encounter else []))


def screen_lines(page_text, fiction):
    skim = _skim()
    heard = {line.casefold() for line in fiction}
    out = []
    for sentence in skim._sentences(page_text or ''):
        if not sentence or sentence.casefold() in heard:
            continue
        if player_line(sentence):
            continue
        out.append(skim.normalize(sentence))
    return out


def build_beat(page_text, burst, place_name):
    """The one record for this opening, read from the box and the encounter under it.

    An empty location index does not matter. The text is enough.
    """
    _box, encounter = _split_opening(page_text, burst)
    fiction = fiction_lines(page_text, burst)
    noun = _place_in(' '.join(fiction))
    people = _people(fiction, encounter)
    means = 'ambush' if any(person['kind'] == 'creature' and person['hidden'] for person in people) else (
        'meet' if people else 'none')
    goal, generic = _goal_from(encounter, fiction, means)
    find = _find_clause(encounter)
    holds = any(person.get('hidden') for person in people)
    for person in people:
        person['goal'] = goal or 'They are in this scene.'
        person['motive'] = person['goal']
    return {
        'fiction': fiction,
        'heard': 0,
        'place_noun': noun,
        'place_name': (place_name or '').strip(),
        'screen': screen_lines(page_text, fiction),
        'notice': {
            'holds': holds, 'pending': False, 'resolved': False, 'find': find,
        },
        'people': people,
        'pressure': {
            'goal': goal, 'means': means, 'acted': False, 'bypassed': False,
            'goal_generic': bool(generic),
        },
        'private': {
            'tactics': 'from cover' if means == 'ambush' else '',
            'intent': goal,
        },
        'observed': {
            'heard': [],
            'seen': [person['id'] for person in people if not person['hidden']],
            'find': '',
        },
    }


def look_line(beat):
    noun = (beat or {}).get('place_noun') or ''
    name = (beat or {}).get('place_name') or ''
    if noun == 'room':
        return 'You look around the room.'
    if noun in ('road', 'street', 'lane', 'trail', 'path', 'track'):
        return 'You look along the %s.' % noun
    if noun:
        return 'You look around the %s.' % noun
    if name:
        return 'You look around %s.' % name
    return 'You look around.'



def _working_start():
    """Honest last resort: a Kit-voiced start, not a stall and not a rules title."""
    return [{'title': 'Here', 'page': 1, 'quote': '', 'kit_line': kit_line('here')}]


def _boxed_lines(loc, text):
    """Attested boxed read-aloud already stored on the location, or in its span."""
    contents = loc.get('contents') or {}
    lines = [re.sub(r'\s+', ' ', line).strip()
             for line in (contents.get('read_aloud') or []) if str(line).strip()]
    if lines:
        return lines
    body = loc.get('body') or [0, 0]
    span = (text or '')[body[0]:body[1]]
    found = []
    for raw in span.split('\n'):
        stripped = raw.strip()
        if stripped.startswith('>'):
            found.append(re.sub(r'\s+', ' ', stripped.lstrip('>').strip()))
    return [line for line in found if line]


def _opening_cluster(locations, start_key):
    """The adventure opening and the first keyed area around it, in book order."""
    start_loc = locations.get(start_key) or {}
    start_off = start_loc.get('offset') or 0
    first_room = None
    for loc in locations.values():
        if loc.get('type') != 'room':
            continue
        off = loc.get('offset') or 0
        if off >= start_off and (first_room is None or off < first_room):
            first_room = off
    start_chapter = start_loc.get('chapter')
    keys = []
    for loc in sorted(locations.values(), key=lambda item: item.get('offset') or 0):
        key = loc.get('key')
        off = loc.get('offset') or 0
        if key == start_key:
            keys.append(key)
            continue
        if loc.get('type') == 'scene':
            if first_room is not None and off > first_room:
                continue
            chapter = loc.get('chapter')
            if start_chapter and chapter and chapter != start_chapter and off > start_off:
                continue
            keys.append(key)
            continue
        if loc.get('type') == 'room' and first_room is not None and off == first_room:
            # A later numbered area is not an alternate opening when a scene
            # already sits in front of it. The first room is an opening only
            # when it is the book's start.
            if key == start_key or start_loc.get('type') == 'room' or start_off >= off:
                keys.append(key)
    return keys


def _player_quotes(loc, text):
    """Player-facing lines from this recorded section, including typography without '>'."""
    lines = [line for line in _boxed_lines(loc, text) if player_line(line)]
    if lines:
        return lines
    from .kit_skim import _sentences, _safe_box
    body = loc.get('body') or [0, 0]
    if not (isinstance(body, (list, tuple)) and len(body) >= 2 and body[1] > body[0]):
        return []
    found = []
    for sentence in _sentences((text or '')[body[0]:body[1]]):
        text_line = re.sub(r'\s+', ' ', sentence).strip()
        if not text_line or not _safe_box(text_line) or not player_line(text_line):
            continue
        found.append(text_line)
        if len(found) >= 2:
            break
    return found


def playable_picker_starts(db, end_page=None):
    """Picker entries from sections the index has already classified as playable.

    Playable means an adventure opening or a keyed area or encounter that has
    attested boxed read-aloud. Candidates are never invented by scanning or
    filtering heading text. If the index has no such section, one working
    start is returned so the table never stalls.
    """
    from .kit_adventure import _load
    try:
        index, text = _load(db)
    except Exception:
        return _working_start()
    locations = index.get('locations') or {}
    start_key = index.get('start')
    picks = []
    seen = set()
    for key in _opening_cluster(locations, start_key):
        loc = locations.get(key) or {}
        if not loc.get('playable_start'):
            continue
        page = loc.get('page') or 1
        if end_page is not None and page > end_page:
            continue
        lines = _player_quotes(loc, text)
        if not lines:
            continue
        # Tell accept the page of the attested boxed line. A cross-page
        # section may open on an earlier page than its box; filtering still
        # uses the location heading page so the pick stays in window.
        body = loc.get('body') or [0, 0]
        if isinstance(body, (list, tuple)) and len(body) >= 2 and body[1] > body[0]:
            from .kit_skim import _anchor
            at = body[0] + _anchor(text[body[0]:body[1]], lines[0])
            for item in index.get('pages') or []:
                if item.get('start', 0) <= at <= item.get('end', at):
                    page = item.get('page') or page
                    break
        title = (loc.get('name') or loc.get('pick') or '').strip()
        if title and (_skim()._procedural_title(title) or _FRONT.search(title)):
            noun = _place_in(' '.join(lines))
            title = ('The %s' % noun) if noun else ''
            if not title and lines:
                title = ' '.join(lines[0].split()[:6]).rstrip(' ,.;:')
            if title and (_skim()._procedural_title(title) or _FRONT.search(title)):
                continue
        if not title:
            continue
        fold = title.casefold()
        if fold in seen:
            continue
        seen.add(fold)
        picks.append({
            'title': title,
            'page': page,
            'quote': ' '.join(lines[:2]),
            'id': loc.get('key'),
        })
        if len(picks) >= 4:
            break
    if picks:
        return picks
    start_loc = locations.get(start_key) or {}
    title = (start_loc.get('name') or '').strip()
    if (title and not _skim()._procedural_title(title) and not _FRONT.search(title)):
        return [{'title': title, 'page': start_loc.get('page') or 1, 'quote': '',
                 'kit_line': kit_line(title), 'id': start_loc.get('key') or start_key}]
    return _working_start()


def letter_slot(alts, token):
    """A one-letter pick matches a slot on the picker. Nothing else."""
    if not re.fullmatch(r'[A-Za-z]', (token or '').strip()):
        return None
    letter = token.strip().casefold()
    for alt in alts or []:
        title = (alt.get('title') or '').strip()
        if title.casefold() == letter:
            return alt
        if re.match(r'^%s[.)](?:\s|$)' % letter, title, re.I):
            return alt
    return None


def _load(runtime):
    skim = _skim()
    try:
        path = runtime.path
    except Exception:
        return None, None
    data = skim._read(path)
    beat = data.get('beat')
    if not isinstance(beat, dict):
        return data, None
    if beat.get('source_verified'):
        # Visibility belongs to committed runtime state, not a cached opening.
        # Work on a copy: reading the projection must never write the sidecar.
        import copy
        beat = copy.deepcopy(beat)
        _revision, state = runtime.load()
        source = runtime.source()
        def stem(name):
            return re.sub(r'[^a-z]', '', str(name).casefold()).rstrip('s')
        for person in beat.get('people') or ():
            candidates = [key for key in source.get('_opening_people') or ()
                          if key == person.get('id') or
                          stem((source.get('actors', {}).get(key) or {}).get('name')) == stem(person.get('name'))]
            known = candidates and all((state.get('actors', {}).get(key) or {}).get('visible') and
                                      (state.get('actors', {}).get(key) or {}).get('status') != 'hidden'
                                      for key in candidates)
            if known:
                person.update(hidden=False, revealed=True, addressable=True)
                seen = beat.setdefault('observed', {}).setdefault('seen', [])
                if person['id'] not in seen:
                    seen.append(person['id'])
    return data, beat


def _save(runtime, data):
    _skim()._write(runtime.path, data)


def _mark_heard(beat, sentences):
    observed = beat.setdefault('observed', {'heard': [], 'seen': [], 'find': ''})
    heard = observed.setdefault('heard', [])
    for sentence in sentences:
        if sentence and sentence not in heard:
            heard.append(sentence)
    beat['heard'] = max(int(beat.get('heard') or 0), len(heard))


def _reveal(beat, person_ids):
    observed = beat.setdefault('observed', {'heard': [], 'seen': [], 'find': ''})
    seen = observed.setdefault('seen', [])
    for person in beat.get('people') or []:
        if person['id'] in person_ids or not person_ids:
            if person.get('hidden') and person['id'] not in person_ids and person_ids:
                continue
        if person_ids and person['id'] not in person_ids:
            continue
        person['revealed'] = True
        person['addressable'] = True
        person['hidden'] = False
        if person['id'] not in seen:
            seen.append(person['id'])


def _named(beat, action):
    folded = (action or '').casefold()
    found = []
    for person in beat.get('people') or []:
        name = (person.get('name') or '').casefold()
        if name and name in folded:
            found.append(person)
    return found


def _overlap(sentence, other):
    skim = _skim()
    words = skim._words(sentence)
    have = skim._words(other)
    if len(words) < 6 or len(have) < 6:
        return False
    span = 6
    return any(words[i:i + span] == have[j:j + span]
               for i in range(len(words) - span + 1)
               for j in range(len(have) - span + 1))


def _labelled_spoken(text):
    """Speaker-labelled lines, or None when the text is an unlabelled paragraph."""
    rows = []
    found = False
    for raw in (text or '').split('\n'):
        line = raw.strip()
        if not line:
            continue
        match = _SPEAKER_LINE.match(line)
        speaker = match.group(1).strip() if match else ''
        if (match and speaker and not speaker.endswith('.')
                and len(speaker.split()) <= 5
                and (speaker in ('Kit', 'Narrator') or speaker[:1].isupper())):
            rows.append((speaker, match.group(2)))
            found = True
        else:
            rows.append(('', line))
    return rows if found else None


def _guard_body(beat, text, skim, pending, hidden_names, private):
    kept = []
    for sentence in skim._sentences(text) or ([text] if (text or '').strip() else []):
        if any(_overlap(sentence, screen) for screen in beat.get('screen') or []):
            continue
        if private and private.casefold() in sentence.casefold() and private.casefold() not in (
                (beat.get('observed') or {}).get('find') or '').casefold():
            continue
        if pending and _INITIATIVE.search(sentence):
            continue
        if pending and any(re.search(r'\b%s\b' % re.escape(name), sentence, re.I) for name in hidden_names):
            continue
        kept.append(sentence)
    cleaned = ' '.join(kept).strip()
    noun = beat.get('place_noun') or ''
    if noun and noun != 'room':
        cleaned = re.sub(r'\bthe room\b', 'the %s' % noun, cleaned, flags=re.I)
    return cleaned


def _hidden_named(speaker, hidden_names):
    if not speaker or not hidden_names:
        return False
    return any(re.search(r'\b%s\b' % re.escape(name), speaker, re.I) for name in hidden_names)


def guard_spoken(beat, text):
    """Correct a host line that speaks the screen, jumps the notice, or names the unrevealed.

    Observed facts may stay. Kit's private tactics may not be said as if the player knew them.
    Speaker-labelled performances keep each speaker on their own line; an accepted
    NPC reply is never folded into a Narrator paragraph.
    """
    if not beat or not text:
        return text
    skim = _skim()
    notice = beat.get('notice') or {}
    pressure = beat.get('pressure') or {}
    pending = bool(notice.get('pending') and not notice.get('resolved') and not pressure.get('bypassed'))
    seen = {item.casefold() for item in (beat.get('observed') or {}).get('seen') or []}
    hidden_names = []
    for person in beat.get('people') or []:
        if person.get('id', '').casefold() in seen or person.get('revealed'):
            continue
        if person.get('name'):
            hidden_names.append(person['name'])
    private = ' '.join(
        part for part in ((beat.get('private') or {}).get('tactics'),) if part)
    rows = _labelled_spoken(text)
    if rows is None:
        cleaned = _guard_body(beat, text, skim, pending, hidden_names, private)
        if pending and _INITIATIVE.search(text or '') and 'perception' not in cleaned.casefold():
            cleaned = (cleaned + ' Roll Perception.').strip()
        if not cleaned:
            cleaned = "That's as far as the page goes. What do you do?"
        return cleaned
    kept_lines = []
    for speaker, body in rows:
        if _hidden_named(speaker, hidden_names) and pending:
            continue
        cleaned = _guard_body(beat, body, skim, pending, hidden_names, private)
        if speaker and speaker not in ('Narrator', 'Kit'):
            cleaned = _repair_npc_body(beat, speaker, cleaned)
        if not cleaned:
            continue
        kept_lines.append('%s: %s' % (speaker, cleaned) if speaker else cleaned)
    cleaned = '\n'.join(kept_lines).strip()
    if pending and _INITIATIVE.search(text or '') and 'perception' not in cleaned.casefold():
        added = False
        out = []
        for line in kept_lines:
            if line.startswith('Kit: ') and not added:
                out.append(line.rstrip('.!?') + '. Roll Perception.')
                added = True
            else:
                out.append(line)
        if not added:
            out.append('Kit: Roll Perception.')
        cleaned = '\n'.join(out).strip()
    if not cleaned:
        cleaned = "Kit: That's as far as the page goes. What do you do?"
    return cleaned


def guard_runtime(runtime, text):
    _data, beat = _load(runtime)
    return guard_spoken(beat, text)


def _repair_npc_body(beat, speaker, body):
    """Do not rewrite NPC speech. Instruction vocabulary is rejected later."""
    return body


def _person_named(beat, speaker):
    want = (speaker or '').casefold()
    if not want:
        return None
    for person in (beat or {}).get('people') or []:
        name = (person.get('name') or '').casefold()
        ident = (person.get('id') or '').casefold()
        if not name:
            continue
        if want == name or want == ident or want in name or name in want:
            return person
    return None
