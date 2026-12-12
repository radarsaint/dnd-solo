"""Module Map prep (Box 1): a prepared adventure -> a checked Module Map, one batch at a time.

The host model reads; Python cuts, checks and merges. It never calls a model.

* ``adventure map-plan --db kit.sqlite`` cuts the prepared book (``<db>.adventure/source.txt``)
  into ordered batches: the opening first and small (front matter plus the start location),
  then chapters or keyed-area groups, then the rest. Every page of the book is in some batch,
  so a book whose places the index missed (unnumbered headings) is still read in full. The
  reply carries the next batch's exact source text; ``--batch ID`` shows any other batch.
* ``adventure map-submit --db kit.sqlite --batch ID --input-file frag.json`` checks a host's
  Map fragment for that batch: the schema (runtime/data/module_map.schema.json, the contract in
  docs/rebuild/MODULE_MAP.md), that every quote is really in the book (whitespace, quote marks,
  dashes, read-aloud marks and hyphenation are forgiven; Python fills in the offsets), and the
  cross-references. It merges the fragment into ``<db>.adventure/map.json`` and names the next
  batch, or returns field-named problems. References to things another batch will map are
  reported, not refused.
* ``adventure map-status --db kit.sqlite``: what is mapped, what is next, and whether play
  can start (the start location and every place it connects to are mapped).

The Map's start location becomes the book's start (``index.json`` ``start``), so
``start --start <pick>`` opens where the book says play begins.

Shortcuts a fragment may use (Python expands them to the full schema): a quote is a plain
string; a reading of the host's own is a plain string or ``{"text": ...}`` and is grounded on
its entry's own quote; ids are slugged; a location may be named by its number ("1"), its
index key ("book-1") or its heading. Stdlib only, Python 3.8.
"""
import copy
import json
import re
import time
from pathlib import Path

from . import kit_adventure, pc_sheet

PLAN_FILE = 'map_plan.json'
MAP_FILE = 'map.json'
FRAGMENTS = 'map_batches'
PLAN_VERSION = 2
SCHEMA_FILE = Path(__file__).resolve().parent / 'data' / 'module_map.schema.json'

OPENING_MIN = 4500      # an opening shorter than this takes the next place too
OPENING_MAX = 9000      # the opening batch is kept small: about three pages
FRONT_MAX = 6000        # at most this much front matter goes into the opening
BATCH_MAX = 9000        # a later batch: about three pages
SHOW_BATCHES = 12       # batches listed in a plan reply (the file has them all)
QUOTE_MIN, QUOTE_MAX, TEXT_MAX = 8, 1200, 300

SECTIONS = ('book', 'locations', 'factions', 'people', 'encounters', 'clues', 'clocks', 'endings', 'unresolved')
ID_SECTIONS = ('locations', 'factions', 'people', 'encounters', 'clues', 'clocks')
SKILLS = ('acrobatics', 'animal_handling', 'arcana', 'athletics', 'deception', 'history', 'insight',
          'intimidation', 'investigation', 'medicine', 'nature', 'perception', 'performance', 'persuasion',
          'religion', 'sleight_of_hand', 'stealth', 'survival')
LEVELS = ('hostile', 'unfriendly', 'indifferent', 'friendly', 'helpful')
BANDS = ('knows', 'close', 'anchored', 'unaware')
AWARENESS = ('ambush', 'alert', 'unaware', 'asleep', 'parley')
MOVE_TRIGGERS = ('stall', 'elsewhere', 'engaged', 'odd', 'any')
FLEES = ('damaged', 'underling_down', 'leader_gone')
STATUSES = ('dead', 'fled', 'unconscious', 'defeated', 'gone')
CONDITION_KINDS = ('said', 'clue_learned', 'person_damaged', 'attitude_at_most', 'clock_full', 'person_status',
                   'location_reached', 'judged', 'any', 'all')
DEFAULT_SKILLS = {'search': ['investigation'], 'talk': ['insight'], 'recall': ['history'], 'passive': ['perception']}
_STOP = frozenset(('the', 'and', 'that', 'with', 'from', 'this', 'they', 'their', 'there', 'have', 'into', 'when',
                   'what', 'which', 'will', 'were', 'been', 'only', 'them', 'then', 'than', 'your', 'about',
                   'after', 'before', 'where', 'while', 'would', 'could', 'should', 'character', 'characters',
                   'area', 'room'))

HOW = [
    'Read text. Write ONE JSON object for this batch with only what its text says: any of book, locations, '
    'people, encounters, clues, clocks, factions, endings, unresolved (the Module Map shape; see example).',
    'Quote the book (a plain string copied from text, 8+ characters; leave out "> " marks and line breaks) for: '
    'a location name (its heading), each connection src (the sentence saying where it leads), a person\'s '
    'presence (the sentence putting them there), stats src, a trigger src, a DC, a clue truth, a clock '
    'when_full, and an ending the book states.',
    'Your own reading (wants, goal_now, traits, about, hooks, moves, reveal, why) is a plain string; it is '
    'grounded on its entry\'s own quote. Never invent exits, people, DCs, HP or secrets; put gaps in unresolved.',
    'Ids: lowercase_with_underscores. Locations: use the ids listed in locations (a number like "1" works); '
    'a place the index missed gets a short id and a name quote of its heading.',
    'Opening batch: set book.start to where play begins. A hidden person needs an encounter whose trigger '
    '(on: enter or disturb, with src) wakes them.',
]

EXAMPLE = {
    'book': {'start': '1', 'situation': 'A toll keeper is paid to turn strangers back.'},
    'locations': {'1': {
        'name': '1. Mill Bridge',
        'connections': [{'to': '2', 'src': 'The bridge leads to area 2.'},
                        {'to': '4', 'secret': True, 'src': 'A secret trapdoor under the loose floorboards drops to area 4.',
                         'found_by': 'trapdoor'}],
        'scene': {'hooks': [{'by': 'brannoc', 'text': 'He asks the stranger for two copper to cross.'}]}}},
    'people': {'brannoc': {
        'name': 'Brannoc Vey', 'kind': 'npc', 'location': '1',
        'presence': 'Brannoc Vey, a tired toll keeper, sits in the booth.', 'stats': None,
        'wants': 'To be paid and left alone.', 'goal_now': 'turn back anyone who asks about the abbey grain',
        'attitude': 'indifferent', 'knows': ['trapdoor'],
        'moves': {'turn_back': {'does': 'Tells anyone asking about the abbey to go home.', 'trigger': 'stall'}}},
        'eel': {'name': 'Sluice Eel', 'kind': 'creature', 'location': '4', 'hidden': True,
                'presence': 'A sluice eel hides under the barge and strikes at anyone who wades into the water.',
                'stats': {'book': 'Sluice Eel'}}},
    'encounters': {'eel_strike': {
        'location': '4', 'people': ['eel'], 'awareness': 'ambush', 'starts_combat': True,
        'trigger': {'on': 'disturb', 'nouns': ['water'],
                    'src': 'strikes at anyone who wades into the water.'}}},
    'clues': {'trapdoor': {
        'truth': 'A secret trapdoor under the loose floorboards drops to area 4.',
        'learned_text': 'One floorboard rings hollow under your heel: a trapdoor, its edges worn smooth.',
        'found_at': [{'location': '1', 'how': 'search', 'skills': ['perception'],
                      'dc': {'value': 13, 'src': 'A DC 13 Wisdom (Perception) check spots the trapdoor.'}}]}},
    'clocks': {'barge': {'segments': 6, 'when_full': 'The barge leaves on the morning current at dawn.'}},
    'endings': [{'id': 'barge_gone', 'kind': 'failure', 'when': {'clock_full': 'barge'},
                 'text': 'If it leaves, the abbey grain is lost.'}],
    'unresolved': ['Brannoc has no stat block.'],
}


class MapError(ValueError):
    """A map step that cannot run at all (no prepared book, unknown batch)."""


# ---------------------------------------------------------------- files

def _paths(db):
    folder = kit_adventure.folder_for(db)
    return {'folder': folder, 'plan': folder / PLAN_FILE, 'map': folder / MAP_FILE, 'frags': folder / FRAGMENTS}


def _read(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)


def _book(db):
    folder = kit_adventure.folder_for(db)
    if not (folder / 'index.json').is_file() or not (folder / 'source.txt').is_file():
        raise MapError('no prepared book for this save. Run: python3 -m runtime.kit_agent adventure prepare '
                       '<book.pdf> --db %s' % db)
    index, text = kit_adventure._load(db)
    return index, text


def _slug(text):
    out = re.sub(r'[^a-z0-9]+', '_', str(text).casefold().replace('’', '')).strip('_')
    out = re.sub(r'^[^a-z]+', '', out)[:40].strip('_')
    return out or 'x'


# ---------------------------------------------------------------- cutting the book

_HEADING_SKIP = re.compile(
    r'^(?:armor class|hit points|speed|str|dex|con|int|wis|cha|skills|senses|languages|challenge|damage|'
    r'condition|saving throws|actions|reactions|legendary|proficiency)\b|^[\d(+\-–— /]+$', re.I)


def _heading_offsets(text):
    """Offsets of lines that look like a section heading in any layout: short, capitalized, no
    sentence end, followed by prose. Numbered or not; this is only where a batch may be cut."""
    out = []
    at = 0
    lines = text.split('\n')
    for i, line in enumerate(lines):
        stripped = line.strip().lstrip('\f')
        if 2 <= len(stripped) <= 60 and not stripped.startswith('>') and \
                (stripped[0].isupper() or stripped[0].isdigit()) and stripped[-1] not in '.,;!?' and \
                len(stripped.split()) <= 9 and not _HEADING_SKIP.match(stripped):
            following = next((ln.strip() for ln in lines[i + 1:i + 4] if ln.strip()), '')
            if len(following) > len(stripped) + 20:
                out.append(at + len(line) - len(line.lstrip()))
        at += len(line) + 1
    return out


def _paragraph_offsets(text, lo, hi):
    out = []
    for match in re.finditer(r'\n', text[lo:hi]):
        out.append(lo + match.end())
    return out


def _page_of(pages, offset):
    page = 1
    for item in pages:
        if item.get('start', 0) <= offset:
            page = item.get('page', page)
        else:
            break
    return page


def _split_big(text, lo, hi, cuts, limit):
    """Pieces of [lo, hi) no longer than limit, cut at the latest page start, then line start."""
    pieces = []
    while hi - lo > limit:
        inner = [c for c in cuts if lo + limit // 3 < c <= lo + limit]
        if not inner:
            inner = [c for c in _paragraph_offsets(text, lo, lo + limit) if c > lo + limit // 3]
        cut = max(inner) if inner else lo + limit
        pieces.append((lo, cut))
        lo = cut
    pieces.append((lo, hi))
    return pieces


def _places(index):
    """Index locations in book order: (offset, key, record)."""
    out = []
    for key, loc in (index.get('locations') or {}).items():
        if isinstance(loc, dict) and isinstance(loc.get('offset'), int):
            out.append((loc['offset'], key, loc))
    return sorted(out, key=lambda item: item[0])


def _heading_label(text, lo):
    line = text[lo:lo + 200].lstrip('\f\n ').split('\n', 1)[0].strip().lstrip('> ').strip()
    return line[:70]


def _start_guess(index, text, front_end):
    """Where the book says play begins, read mechanically: the index's 'begins' sentence or a
    begins/arrive sentence in the front matter naming an area, else the first keyed place."""
    places = _places(index)
    rooms = [(off, key, loc) for off, key, loc in places if loc.get('type') == 'room']
    by_bare = {}
    for _off, key, loc in rooms:
        by_bare.setdefault(str(loc.get('bare') or loc.get('number') or '').casefold(), []).append(key)
    said = [str(index.get('book_says') or '')]
    said += re.findall(r'[^.\n]*\b(?:begins?|starts?|arriv\w*|opens?)\b[^.\n]*\.', text[:front_end], re.I)
    for sentence in said:
        for ref in kit_adventure.AREA_REF_RE.findall(sentence):
            keys = by_bare.get(ref.casefold()) or []
            if len(keys) == 1:
                return keys[0]
        for _off, key, loc in rooms:
            name = str(loc.get('name') or '').strip()
            if len(name) > 3 and re.search(r'\b' + re.escape(name) + r'\b', sentence, re.I):
                return key
    start = index.get('start')
    if start in (index.get('locations') or {}) and (index['locations'][start] or {}).get('type') == 'room':
        return start
    return rooms[0][1] if rooms else None


def build_plan(index, text):
    """Ordered batches covering every character of the source, the opening first."""
    total = len(text)
    places = _places(index)
    rooms = [p for p in places if p[2].get('type') == 'room']
    chapters = sorted(c['offset'] for c in index.get('chapters') or () if isinstance(c.get('offset'), int))
    headings = _heading_offsets(text)
    # "Level 2: ...", "Part 3. ...", "Chapter 1: ..." open a new batch the way an indexed chapter does
    chapters = sorted(set(chapters) | {h for h in headings if _PART_RE.match(_heading_label(text, h))})
    pages = index.get('pages') or []
    page_starts = sorted(p['start'] for p in pages if isinstance(p.get('start'), int) and p['start'] > 0)
    strong = sorted(set([0] + chapters + [p[0] for p in places] + headings + [total]))
    strong = [c for c in strong if 0 <= c <= total]
    units = [(a, b) for a, b in zip(strong, strong[1:]) if b > a]
    # front matter: everything before the first keyed place (or the first chapter with one)
    front_end = rooms[0][0] if rooms else 0
    start = _start_guess(index, text, front_end or min(total, 40000))
    start_range = None
    if start:
        loc = index['locations'][start]
        body = loc.get('body') or [loc['offset'], loc['offset']]
        nxt = [o for o, _k, _l in places if o > loc['offset']] + [c for c in chapters if c > loc['offset']] + [total]
        start_range = (loc['offset'], max(body[1] if len(body) > 1 else 0, min(nxt)) if False else min(nxt))
    # the opening: the front matter (or as much as fits) plus the start place
    opening = []
    if front_end:
        if front_end <= FRONT_MAX:
            opening.append((0, front_end))
        else:
            front_units = [(a, b) for a, b in units if b <= front_end and not _list_like(text[a:b])]
            start_text = text[start_range[0]:start_range[1]].casefold() if start_range else ''
            picked, used = [], 0
            for a, b in sorted(front_units, key=lambda u: (_front_rank(text, u, start_text), u[0])):
                if _front_rank(text, (a, b), start_text) > 2:
                    break
                if used + (b - a) > FRONT_MAX:
                    if _front_rank(text, (a, b), start_text) == 0 and used < FRONT_MAX // 2:
                        b = a + FRONT_MAX // 2
                    else:
                        continue
                picked.append((a, b))
                used += b - a
            if not picked:
                picked = [(0, min(front_end, FRONT_MAX))]
            opening.extend(sorted(picked))
        if start_range:
            opening.append(start_range)
    else:
        # no keyed places: read from the top, unit by unit, until a place-sized opening is in hand
        hi = 0
        for a, b in units:
            if hi >= OPENING_MIN or (hi and b > OPENING_MAX):
                break
            hi = b
        opening.append((0, hi or min(total, OPENING_MAX)))
    opening = _merge_ranges(opening)
    if sum(b - a for a, b in opening) > OPENING_MAX + FRONT_MAX:
        opening = [(a, min(b, a + OPENING_MAX)) for a, b in opening]
    # everything else: grouped units, never across a chapter start, oversize units split
    taken = _merge_ranges(opening)
    rest = _subtract(units, taken)
    batches = [{'id': 'open', 'kind': 'opening', 'ranges': [list(r) for r in opening]}]
    current, size = [], 0

    def flush():
        if current:
            batches.append({'id': 'b%03d' % (len(batches)), 'kind': None, 'ranges': [list(r) for r in _merge_ranges(current)]})
    for a, b in rest:
        pieces = _split_big(text, a, b, page_starts, BATCH_MAX) if b - a > BATCH_MAX else [(a, b)]
        for lo, hi in pieces:
            new_chapter = any(lo == c for c in chapters)
            if current and (size + hi - lo > BATCH_MAX or new_chapter or lo != current[-1][1]):
                flush()
                current, size = [], 0
            current.append((lo, hi))
            size += hi - lo
    flush()
    for batch in batches:
        lo = batch['ranges'][0][0]
        hi = batch['ranges'][-1][1]
        here = [key for off, key, _loc in places if any(a <= off < b for a, b in batch['ranges'])]
        batch['locations'] = here
        batch['pages'] = [_page_of(pages, lo), _page_of(pages, max(lo, hi - 1))]
        batch['chars'] = sum(b - a for a, b in batch['ranges'])
        batch['title'] = _heading_label(text, lo if batch['kind'] != 'opening' or not here else lo)
        if batch['kind'] is None:
            batch['kind'] = 'areas' if any((index['locations'][k] or {}).get('type') == 'room' for k in here) \
                else 'pages'
    indexed = {p[0] for p in rooms}
    named = []
    for off in headings:
        if off in indexed or off in chapters:
            continue
        label = _heading_label(text, off)
        if label and _place_id(label) not in ('x', 'place') and \
                not re.match(r'^(?:day|chapter|part|appendix)\b', label, re.I):
            named.append({'id': _place_id(label), 'heading': label, 'offset': off, 'page': _page_of(pages, off)})
    return {'version': PLAN_VERSION, 'source_sha256': index['sha256'], 'chars': total, 'start_guess': start,
            'batches': batches, 'headings': named, 'made_at': time.strftime('%Y-%m-%dT%H:%M:%S')}


def _place_id(label):
    """The id a place the index missed gets from its heading: 'The Ox and Lantern' -> ox_and_lantern."""
    return re.sub(r'^(?:the|a|an)_', '', _slug(label))[:40] or 'place'


_PART_RE = re.compile(r'^(?:chapter|part|level|book|act|appendix)\s+[\w-]{1,4}\s*[:.\-]', re.I)
_FRONT_WANTED = re.compile(r'background|overview|synopsis|summary|hook|story so far|begin|start|premise', re.I)
_FRONT_OK = re.compile(r'running|how to use|introduc|adventure', re.I)


def _list_like(piece):
    """A contents page or a table: mostly short lines that are not sentences."""
    lines = [ln.strip() for ln in piece.split('\n') if ln.strip()]
    if len(lines) < 8:
        return False
    short = sum(1 for ln in lines if len(ln) < 45 and ln[-1:] not in '.!?')
    return short > 0.7 * len(lines)


def _front_rank(text, unit, start_text):
    """0: the section the start's own text names (how you get there); 1: background or hook;
    2: running the adventure; 3: anything else."""
    label = _heading_label(text, unit[0])
    bare = re.sub(r'^(?:the|a|an)\s+', '', label, flags=re.I).strip().casefold()
    if start_text and len(bare) >= 6 and bare in start_text:
        return 0
    if _FRONT_WANTED.search(label):
        return 1
    if _FRONT_OK.search(label):
        return 2
    return 3


def _merge_ranges(ranges):
    out = []
    for a, b in sorted((int(a), int(b)) for a, b in ranges if b > a):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _subtract(units, taken):
    out = []
    for a, b in units:
        pieces = [(a, b)]
        for ta, tb in taken:
            nxt = []
            for pa, pb in pieces:
                if tb <= pa or ta >= pb:
                    nxt.append((pa, pb))
                    continue
                if pa < ta:
                    nxt.append((pa, ta))
                if tb < pb:
                    nxt.append((tb, pb))
            pieces = nxt
        out.extend(p for p in pieces if p[1] > p[0])
    return out


def load_plan(db, rebuild=False):
    index, text = _book(db)
    paths = _paths(db)
    plan = _read(paths['plan'])
    started = paths['frags'].is_dir() and any(paths['frags'].glob('*.json'))
    stale = not isinstance(plan, dict) or plan.get('source_sha256') != index['sha256'] or \
        (plan.get('version') != PLAN_VERSION and not started)
    if rebuild and started and isinstance(plan, dict) and plan.get('source_sha256') == index['sha256']:
        raise MapError('this book already has mapped batches; cutting it again would misalign them. '
                       'Start a fresh save to re-plan.')
    if rebuild or stale:
        plan = build_plan(index, text)
        _write(paths['plan'], plan)
    return plan, index, text


def _batch(plan, bid):
    for batch in plan['batches']:
        if batch['id'] == bid:
            return batch
    raise MapError('no batch %r. Batches: %s' % (bid, ', '.join(b['id'] for b in plan['batches'][:40])))


# ---------------------------------------------------------------- finding quotes in the book

def _fold(text):
    return ''.join(c for c in str(text).casefold() if c.isalnum())


class Finder(object):
    """Find a quote in the source, forgiving whitespace, line breaks, quote marks, dashes,
    read-aloud marks and a hyphen at a line end: only letters and digits are compared, and a
    match must start and end on a word boundary of the source."""

    _OPEN = '"\'(“‘['
    _CLOSE = '.,;:!?)"\'”’]'

    def __init__(self, text, ranges=None):
        self.text = text
        chars, where = [], []
        for lo, hi in (ranges or [(0, len(text))]):
            for i in range(lo, hi):
                for c in text[i].casefold():
                    if c.isalnum():
                        chars.append(c)
                        where.append(i)
            chars.append('\0')  # ranges never run together
            where.append(hi)
        self.stream = ''.join(chars)
        self.where = where

    def find(self, quote):
        key = _fold(quote)
        hits = []
        if len(key) < 3:
            return hits
        at = self.stream.find(key)
        while at >= 0:
            s, e = self.where[at], self.where[at + len(key) - 1] + 1
            if (s == 0 or not self.text[s - 1].isalnum()) and (e >= len(self.text) or not self.text[e].isalnum()):
                hits.append(self._widen(s, e))
            at = self.stream.find(key, at + 1)
        return hits

    def _widen(self, s, e):
        while s > 0 and self.text[s - 1] in self._OPEN:
            s -= 1
        while e < len(self.text) and self.text[e] in self._CLOSE:
            e += 1
        return s, e


# ---------------------------------------------------------------- normalizing a fragment

class _Ctx(object):
    def __init__(self, text, batch, index, base, headings=()):
        self.headings = {h['id']: h for h in headings or ()}
        self.text = text
        self.batch = batch
        self.index = index
        self.base = base  # the merged map before this fragment
        self.errors = []
        self.notes = []
        self.in_batch = Finder(text, [tuple(r) for r in batch['ranges']])
        self._book = None
        self.first_span = None
        self.frag_locations = {}

    def err(self, path, message):
        self.errors.append('%s: %s' % (path, message))

    def book_finder(self):
        if self._book is None:
            self._book = Finder(self.text)
        return self._book


def _pick(hits, hint=None, prefer=None, text=None):
    if not hits:
        return None
    if prefer == 'line':
        # a heading: the hit that starts a line
        lines = [h for h in hits if text is not None and (h[0] == 0 or text[h[0] - 1] in '\n\f')]
        return lines[0] if lines else hits[0]
    if prefer:
        inside = [h for h in hits if prefer[0] <= h[0] < prefer[1]]
        if inside:
            hits = inside
    if isinstance(hint, int):
        return min(hits, key=lambda h: abs(h[0] - hint))
    return hits[0]


def _span(ctx, value, path, prefer=None):
    """A quote -> {"offset", "quote"} with the book's exact words, or None (problem noted)."""
    hint = None
    if isinstance(value, dict):
        if set(value) - {'offset', 'quote'}:
            ctx.err(path, 'a quote is a string, or {"quote": "..."}; unexpected %s'
                    % ', '.join(sorted(set(value) - {'offset', 'quote'})))
            return None
        hint = value.get('offset') if isinstance(value.get('offset'), int) else None
        value = value.get('quote')
    if not isinstance(value, str) or not value.strip():
        ctx.err(path, 'needs a quote: a string copied from the batch text')
        return None
    quote = value.strip()
    if len(_fold(quote)) < 6:
        ctx.err(path, 'quote %r is too short to find; quote the whole sentence' % quote[:60])
        return None
    hits = ctx.in_batch.find(quote)
    where = 'batch'
    if not hits:
        hits = ctx.book_finder().find(quote)
        where = 'book'
    if not hits:
        near = _near_miss(ctx, quote)
        ctx.err(path, 'quote not found in the book: %r.%s Copy the words exactly from text (or write your '
                      'own reading as {"text": ...} where the field allows it)' % (quote[:80], near))
        return None
    s, e = _pick(hits, hint, prefer, ctx.text)
    exact = ctx.text[s:e]
    if len(exact) > QUOTE_MAX:
        ctx.err(path, 'quote is %d characters; quote one or two sentences (at most %d)' % (len(exact), QUOTE_MAX))
        return None
    if len(exact) < QUOTE_MIN:
        ctx.err(path, 'quote %r is shorter than %d characters; quote the whole phrase' % (exact, QUOTE_MIN))
        return None
    if where == 'book' and hint != s:
        ctx.notes.append('%s: quote found outside this batch (offset %d); kept' % (path, s))
    span = {'offset': s, 'quote': exact}
    if ctx.first_span is None:
        ctx.first_span = span
    return span


def _near_miss(ctx, quote):
    """The longest leading run of the quote that is in the batch, to show where it went wrong."""
    words = quote.split()
    best = 0
    for n in range(len(words) - 1, 1, -1):
        if ctx.in_batch.find(' '.join(words[:n])):
            best = n
            break
    if best >= 2 and best < len(words):
        return ' The batch has %r, but not followed by %r.' % (' '.join(words[:best])[:80], words[best])
    return ''


def _norm(text):
    return ' '.join(str(text or '').replace('’', "'").split()).casefold()


def _inside(ctx, text, span, path):
    """Sourced text must sit inside its quote: keep it, or use the book's own words for it."""
    if _norm(text) in _norm(span['quote']):
        return text
    hits = Finder(ctx.text, [(span['offset'], span['offset'] + len(span['quote']))]).find(text)
    if hits:
        s, e = hits[0]
        while e > s and ctx.text[e - 1] in '.,;:':
            e -= 1
        return ctx.text[s:e]
    ctx.err(path, 'text %r is not inside its quote %r. Quote the book for text, or make it your own reading '
                  '(a plain string, without src)' % (str(text)[:60], span['quote'][:80]))
    return None


def _sourced(ctx, value, path, prefer=None):
    """A field that must quote the book: "quote" | {"quote"} | {"text", "src"}."""
    if isinstance(value, dict) and 'text' in value and 'src' in value and set(value) <= {'text', 'src'}:
        span = _span(ctx, value['src'], path + '.src', prefer)
        if span is None:
            return None
        text = _inside(ctx, str(value['text']).strip(), span, path + '.text')
        if text is None:
            return None
        if len(text) > TEXT_MAX:
            ctx.err(path + '.text', 'is %d characters; keep text under %d (the long passage stays in src)'
                    % (len(text), TEXT_MAX))
            return None
        return {'text': text, 'src': span}
    if isinstance(value, dict) and set(value) <= {'quote', 'offset'}:
        value = dict(value)
    elif isinstance(value, dict) and set(value) == {'text'}:
        value = value['text']
    elif isinstance(value, dict):
        ctx.err(path, 'must quote the book: a string copied from text, or {"text": ..., "src": "<quote>"}')
        return None
    span = _span(ctx, value, path, prefer)
    if span is None:
        return None
    text = ' '.join(span['quote'].replace('\n> ', ' ').split())
    if _norm(text) not in _norm(span['quote']):
        text = span['quote']
    if len(text) > TEXT_MAX:
        cut = re.match(r'(.{20,%d}?[.!?])(?:\s|$)' % TEXT_MAX, text, re.S)
        text = cut.group(1) if cut and _norm(cut.group(1)) in _norm(span['quote']) else None
        if text is None:
            ctx.err(path, 'quote is long; give {"text": "<the part that matters, under %d characters>", '
                          '"src": "<the quote>"}' % TEXT_MAX)
            return None
    return {'text': text, 'src': span}


def _text(ctx, value, path, anchor=None, prefer=None):
    """Sourced or the host's reading. A plain string found in the book is the book's words;
    otherwise it is the host's reading, grounded on the entry's anchor quote."""
    if value is None:
        return None
    if isinstance(value, dict):
        keys = set(value)
        if keys <= {'text', 'src'} and 'src' in keys or keys <= {'quote', 'offset'}:
            return _sourced(ctx, value, path, prefer)
        if 'text' in keys and keys <= {'text', 'from', 'basis'}:
            if 'basis' in value and value['basis'] != 'interpretation':
                ctx.err(path + '.basis', 'basis is "interpretation" (or leave it out)')
                return None
            spans = []
            sources = value.get('from')
            if sources is not None:
                if not isinstance(sources, list):
                    sources = [sources]
                for i, item in enumerate(sources[:4]):
                    span = _span(ctx, item, '%s.from[%d]' % (path, i), prefer)
                    if span is not None:
                        spans.append(span)
                if len(spans) != len(sources[:4]):
                    return None
            return _interp(ctx, value['text'], path, spans, anchor)
        ctx.err(path, 'is a string (your reading or a book quote), {"text": ..., "src": "<quote>"} for the '
                      "book's words, or {\"text\": ..., \"from\": [\"<quote>\"]}; unexpected %s"
                % ', '.join(sorted(keys - {'text', 'src', 'from', 'basis', 'quote', 'offset'})) or 'shape')
        return None
    if not isinstance(value, str) or not value.strip():
        ctx.err(path, 'needs text')
        return None
    value = value.strip()
    if len(_fold(value)) >= 12:
        hits = ctx.in_batch.find(value)
        if hits:
            s, e = _pick(hits, None, prefer if prefer != 'line' else None, ctx.text)
            exact = ctx.text[s:e]
            if QUOTE_MIN <= len(exact) <= QUOTE_MAX:
                plain = ' '.join(exact.replace('\n> ', ' ').split())
                text = plain if _norm(plain) in _norm(exact) else exact
                if len(text) <= TEXT_MAX:
                    span = {'offset': s, 'quote': exact}
                    return {'text': text, 'src': span}
    return _interp(ctx, value, path, [], anchor)


def _interp(ctx, text, path, spans, anchor):
    text = str(text or '').strip()
    if not text:
        ctx.err(path + '.text', 'needs text')
        return None
    if len(text) > TEXT_MAX:
        ctx.err(path + '.text', 'is %d characters; keep it under %d' % (len(text), TEXT_MAX))
        return None
    if not spans:
        ground = anchor or ctx.first_span
        if ground is None:
            ctx.err(path, 'your reading needs a quote to stand on: add "from": ["<a sentence from text>"]')
            return None
        spans = [ground]
    return {'text': text, 'basis': 'interpretation', 'from': spans[:4]}


def _id(value, path, ctx):
    if not isinstance(value, str) or not value.strip():
        ctx.err(path, 'needs an id (lowercase_with_underscores)')
        return None
    return _slug(value)


def _ids(value, path, ctx):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        ctx.err(path, 'is a list of ids')
        return []
    out = []
    for i, item in enumerate(value):
        got = _id(item, '%s[%d]' % (path, i), ctx)
        if got and got not in out:
            out.append(got)
    return out


def _loc(ctx, value, path):
    """A location id: an index key, a number or label ("1", "A2", "area 1"), a heading, a place
    already mapped, or a new place this fragment names."""
    if not isinstance(value, (str, int)) or not str(value).strip():
        ctx.err(path, 'needs a location id')
        return None
    raw = str(value).strip()
    locations = ctx.index.get('locations') or {}
    if raw in locations or raw in ctx.base.get('locations', {}) or raw in ctx.frag_locations.values():
        return raw
    bare = re.sub(r'^(?:areas?|rooms?|locations?)\s+', '', raw, flags=re.I).strip().casefold()
    found = [k for k, loc in locations.items()
             if isinstance(loc, dict) and loc.get('type') == 'room' and
             str(loc.get('bare') or loc.get('number') or '').casefold() == bare]
    if len(found) > 1:
        here = [k for k in found if k in ctx.batch.get('locations', ())]
        found = here if len(here) == 1 else found
    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        ctx.err(path, '%r could be %s; use the full id' % (raw, ', '.join(sorted(found))))
        return None
    folded = _slug(raw)
    named = [k for k, loc in locations.items() if isinstance(loc, dict) and
             (loc.get('type') == 'room' or loc.get('from_map')) and
             folded in (_slug(loc.get('name') or ''), _slug(loc.get('heading') or ''), _slug(k))]
    if len(named) == 1:
        return named[0]
    if folded in ctx.frag_locations:
        return ctx.frag_locations[folded]
    if folded in ctx.base.get('locations', {}):
        return folded
    place = _place_id(raw)
    if place in ctx.headings or place in ctx.base.get('locations', {}):
        return place
    return place


def _skill(ctx, value, path):
    raw = str(value or '').casefold()
    inner = re.search(r'\(([^)]+)\)', raw)
    raw = inner.group(1) if inner else raw
    skill = re.sub(r'[^a-z]+', '_', raw.replace("'", '')).strip('_')
    if skill in SKILLS:
        return skill
    ctx.err(path, '%r is not a skill. Skills: %s' % (value, ', '.join(SKILLS)))
    return None


def _skills(ctx, value, path, default):
    if value is None:
        return list(default)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value:
        ctx.err(path, 'is a list of skills')
        return None
    out = [_skill(ctx, v, '%s[%d]' % (path, i)) for i, v in enumerate(value)]
    return out if all(out) else None


def _enum(ctx, value, path, allowed, default=None):
    if value is None:
        return default
    folded = str(value).strip().casefold().replace(' ', '_')
    if folded in allowed:
        return folded
    ctx.err(path, '%r is not one of %s' % (value, ', '.join(allowed)))
    return None


def _dc(ctx, value, path, candidates):
    """Only a DC the book states. {"value", "src"} or a number found in the entry's own quotes."""
    if value is None:
        return None
    if isinstance(value, dict):
        number = value.get('value')
        if type(number) is not int:
            ctx.err(path + '.value', 'is the DC number the book states')
            return None
        span = _span(ctx, value.get('src'), path + '.src') if value.get('src') is not None else None
        if value.get('src') is not None and span is None:
            return None
        pool = [span] if span else list(candidates)
    elif type(value) is int:
        number, pool = value, list(candidates)
    else:
        ctx.err(path, 'is {"value": 13, "src": "<the sentence stating DC 13>"}')
        return None
    for span in pool:
        if span and re.search(r'(?<!\d)%d(?!\d)' % number, span['quote']):
            return {'value': number, 'src': span}
    if type(value) is int:
        near = _dc_sentence(ctx, number, [c for c in candidates if c])
        if near:
            return {'value': number, 'src': near}
    ctx.err(path, 'DC %d is not stated in the quoted sentence. Give {"value": %d, "src": "<the sentence with '
                  'DC %d>"}, or leave the DC out (the engine default applies)' % (number, number, number))
    return None


def _dc_sentence(ctx, number, near):
    """The batch sentence that states "DC <number>", nearest the entry's own quote."""
    found = []
    for lo, hi in ctx.batch['ranges']:
        for match in re.finditer(r'\bDC\s*%d(?!\d)' % number, ctx.text[lo:hi]):
            at = lo + match.start()
            start = max(lo, max(ctx.text.rfind('. ', lo, at), ctx.text.rfind('\n', lo, at)) + 1)
            ends = [e for e in (ctx.text.find('. ', at, hi), ctx.text.find('\n', at, hi)) if e >= 0]
            end = min(ends) + 1 if ends else hi
            quote = ctx.text[start:end].strip()
            start = ctx.text.find(quote, start)
            if QUOTE_MIN <= len(quote) <= QUOTE_MAX:
                found.append({'offset': start, 'quote': quote})
    if not found:
        return None
    if near:
        return min(found, key=lambda f: min(abs(f['offset'] - n['offset']) for n in near))
    return found[0] if len(found) == 1 else None


def _condition(ctx, value, path, anchor):
    if isinstance(value, str):
        text = _text(ctx, value, path + '.judged', anchor)
        return {'judged': text} if text else None
    if not isinstance(value, dict) or len(value) != 1:
        ctx.err(path, 'is one condition: {"said": ...}, {"clue_learned": id}, {"person_damaged": id}, '
                      '{"attitude_at_most": {...}}, {"clock_full": id}, {"person_status": {...}}, '
                      '{"location_reached": loc}, {"judged": "..."}, {"any": [...]} or {"all": [...]}')
        return None
    kind, body = next(iter(value.items()))
    sub = '%s.%s' % (path, kind)
    if kind not in CONDITION_KINDS:
        ctx.err(path, '%r is not a condition. Use one of %s' % (kind, ', '.join(CONDITION_KINDS)))
        return None
    if kind in ('any', 'all'):
        if not isinstance(body, list) or not body:
            ctx.err(sub, 'is a list of conditions')
            return None
        items = [_condition(ctx, item, '%s[%d]' % (sub, i), anchor) for i, item in enumerate(body)]
        return {kind: items} if all(items) else None
    if kind == 'said':
        if not isinstance(body, dict):
            ctx.err(sub, 'is {"by": [person], "any": ["words"]}')
            return None
        words = body.get('any')
        words = [words] if isinstance(words, str) else words
        if not isinstance(words, list) or not words or not all(isinstance(w, str) and w.strip() for w in words):
            ctx.err(sub + '.any', 'is a list of words or phrases the speaker says')
            return None
        out = {'by': _ids(body.get('by'), sub + '.by', ctx), 'any': [w.strip()[:80] for w in words]}
        if not out['by']:
            ctx.err(sub + '.by', 'names who says it')
            return None
        if body.get('challenge') is not None:
            out['challenge'] = bool(body['challenge'])
        return {'said': out}
    if kind in ('clue_learned', 'person_damaged', 'clock_full'):
        got = _id(body, sub, ctx)
        return {kind: got} if got else None
    if kind == 'location_reached':
        got = _loc(ctx, body, sub)
        return {kind: got} if got else None
    if kind == 'judged':
        text = _text(ctx, body, sub, anchor)
        return {kind: text} if text else None
    if kind == 'attitude_at_most':
        if not isinstance(body, dict):
            ctx.err(sub, 'is {"person": id, "level": one of %s}' % ', '.join(LEVELS))
            return None
        person, level = _id(body.get('person'), sub + '.person', ctx), _enum(ctx, body.get('level'), sub + '.level', LEVELS)
        return {kind: {'person': person, 'level': level}} if person and level else None
    if kind == 'person_status':
        if not isinstance(body, dict):
            ctx.err(sub, 'is {"person": id, "is": [one of %s]}' % ', '.join(STATUSES))
            return None
        states = body.get('is')
        states = [states] if isinstance(states, str) else states
        if not isinstance(states, list) or not states:
            ctx.err(sub + '.is', 'is a list: %s' % ', '.join(STATUSES))
            return None
        got = [_enum(ctx, s, sub + '.is', STATUSES) for s in states]
        person = _id(body.get('person'), sub + '.person', ctx)
        return {kind: {'person': person, 'is': got}} if person and all(got) else None
    return None


def _content_words(text, limit=6):
    words = []
    for word in re.findall(r"[A-Za-z][A-Za-z'’-]{3,}", str(text or '')):
        folded = word.casefold().replace('’', "'").strip("'")
        if folded not in _STOP and folded not in words:
            words.append(folded)
    words.sort(key=len, reverse=True)
    return words[:limit]


def _body_range(ctx, loc_id):
    loc = (ctx.index.get('locations') or {}).get(loc_id) if loc_id else None
    if isinstance(loc, dict) and isinstance(loc.get('offset'), int):
        body = loc.get('body') or []
        end = body[1] if len(body) > 1 else loc['offset'] + 4000
        return (loc['offset'], max(end, loc['offset'] + 1))
    return None


def _norm_location(ctx, lid, raw, path):
    if not isinstance(raw, dict):
        ctx.err(path, 'is an object: {"name": "<heading>", "connections": [...]}')
        return None
    allowed = {'name', 'connections', 'situation', 'pace', 'scene', 'places'}
    extra = set(raw) - allowed
    if extra:
        ctx.err(path, 'unexpected %s (allowed: %s)' % (', '.join(sorted(extra)), ', '.join(sorted(allowed))))
    made = ((ctx.index.get('locations') or {}).get(lid) or {}).get('from_map')
    prefer = None if made else _body_range(ctx, lid)
    if prefer is None and lid in ctx.headings:
        prefer = (ctx.headings[lid]['offset'], ctx.headings[lid]['offset'] + 1)
    out = {}
    name = raw.get('name')
    if name is None and lid in (ctx.index.get('locations') or {}) and \
            not (ctx.index['locations'][lid] or {}).get('from_map'):
        loc = ctx.index['locations'][lid]
        heading = ctx.text[loc['offset']:loc['offset'] + 120].split('\n', 1)[0].strip()
        name = heading if len(heading) >= QUOTE_MIN else None
    if name is None:
        ctx.err(path + '.name', 'needs the heading quoted from text')
        return None
    out['name'] = _sourced(ctx, name, path + '.name', prefer or 'line')
    anchor = out['name']['src'] if out['name'] else None
    conns = raw.get('connections') or []
    if not isinstance(conns, list):
        ctx.err(path + '.connections', 'is a list of {"to", "src", "secret"}')
        conns = []
    out['connections'] = []
    for i, conn in enumerate(conns):
        cpath = '%s.connections[%d]' % (path, i)
        if not isinstance(conn, dict):
            ctx.err(cpath, 'is {"to": "<location>", "src": "<the sentence saying where it leads>", "secret": false}')
            continue
        extra = set(conn) - {'to', 'secret', 'src', 'found_by', 'guarded_by', 'one_way', 'how'}
        if extra:
            ctx.err(cpath, 'unexpected %s' % ', '.join(sorted(extra)))
        to = _loc(ctx, conn.get('to'), cpath + '.to')
        src = _span(ctx, conn.get('src'), cpath + '.src', prefer) if conn.get('src') is not None else None
        if conn.get('src') is None:
            ctx.err(cpath + '.src', 'quote the sentence that says this way leads to %s' % conn.get('to'))
        if not to or not src:
            continue
        item = {'to': to, 'secret': bool(conn.get('secret')), 'src': src}
        if conn.get('found_by'):
            item['found_by'] = _id(conn['found_by'], cpath + '.found_by', ctx)
        if conn.get('guarded_by'):
            item['guarded_by'] = _ids(conn['guarded_by'], cpath + '.guarded_by', ctx)
        out['connections'].append(item)
    if raw.get('situation') is not None:
        out['situation'] = _text(ctx, raw['situation'], path + '.situation', anchor, prefer)
    if raw.get('pace') is not None:
        if type(raw['pace']) is int and 1 <= raw['pace'] <= 12:
            out['pace'] = raw['pace']
        else:
            ctx.err(path + '.pace', 'is a whole number of turns, 1 to 12')
    if raw.get('scene') is not None:
        out['scene'] = _norm_scene(ctx, lid, raw['scene'], path + '.scene', anchor, prefer)
    if raw.get('places') is not None:
        out['places'] = _norm_places(ctx, raw['places'], path + '.places', anchor, prefer)
    return {k: v for k, v in out.items() if v is not None}


def _norm_places(ctx, raw, path, anchor, prefer):
    """Places inside one location (a challenge on a path, a balcony over a hall), in book
    order: {"id", "name", "from": <its first sentence>, "joins"?: [earlier place ids or "here"]}."""
    if not isinstance(raw, list) or not raw:
        ctx.err(path, 'is a list of {"id", "name", "from": "<its first sentence>", "joins"?}')
        return None
    out = []
    for i, place in enumerate(raw):
        ppath = '%s[%d]' % (path, i)
        if not isinstance(place, dict):
            ctx.err(ppath, 'is {"id", "name", "from", "joins"?}')
            continue
        extra = set(place) - {'id', 'name', 'from', 'joins'}
        if extra:
            ctx.err(ppath, 'unexpected %s' % ', '.join(sorted(extra)))
        pid = _id(place.get('id'), ppath + '.id', ctx)
        name = _text(ctx, place.get('name'), ppath + '.name', anchor, prefer)
        if place.get('from') is None:
            ctx.err(ppath + '.from', 'quote the first sentence of this place in the book')
        frm = _span(ctx, place['from'], ppath + '.from', prefer) if place.get('from') is not None else None
        if not (pid and name and frm):
            continue
        item = {'id': pid, 'name': name, 'from': frm}
        if place.get('joins'):
            item['joins'] = _ids(place['joins'], ppath + '.joins', ctx)
        out.append(item)
    return out or None


def _norm_scene(ctx, lid, raw, path, anchor, prefer):
    if not isinstance(raw, dict):
        ctx.err(path, 'is an object: about, purposes, hooks, thresholds, endings')
        return None
    out = {}
    extra = set(raw) - {'about', 'purposes', 'hooks', 'thresholds', 'endings'}
    if extra:
        ctx.err(path, 'unexpected %s' % ', '.join(sorted(extra)))
    if raw.get('about') is not None:
        out['about'] = _text(ctx, raw['about'], path + '.about', anchor, prefer)
    purposes = []
    for i, item in enumerate((raw.get('purposes') or [])[:6]):
        ppath = '%s.purposes[%d]' % (path, i)
        if not isinstance(item, dict):
            ctx.err(ppath, 'is {"what": ..., "for": ...}')
            continue
        what = _text(ctx, item.get('what'), ppath + '.what', anchor, prefer)
        why = _text(ctx, item.get('for'), ppath + '.for', anchor, prefer)
        if what and why:
            purposes.append({'what': what, 'for': why})
        elif item.get('what') is None or item.get('for') is None:
            ctx.err(ppath, 'needs what and for')
    if purposes:
        out['purposes'] = purposes
    hooks = []
    raw_hooks = raw.get('hooks') or []
    for i, item in enumerate(raw_hooks[:6]):
        hpath = '%s.hooks[%d]' % (path, i)
        if not isinstance(item, dict):
            ctx.err(hpath, 'is {"by": person, "text": "what they raise"}')
            continue
        by = _id(item.get('by'), hpath + '.by', ctx)
        speaker = (getattr(ctx, 'people', {}) or {}).get(by) or (ctx.base.get('people') or {}).get(by) or {}
        text = _text(ctx, item.get('text'), hpath + '.text', speaker.get('presence') or anchor, prefer)
        if not by or not text:
            continue
        hook = {'id': _slug(item.get('id') or ('%s_%d' % (by, i + 1)))[:32], 'by': by, 'text': text,
                'primary': bool(item.get('primary', i == 0))}
        if item.get('within_beats') is not None:
            if type(item['within_beats']) is int and 1 <= item['within_beats'] <= 12:
                hook['within_beats'] = item['within_beats']
            else:
                ctx.err(hpath + '.within_beats', 'is a whole number, 1 to 12')
        if item.get('delivered_when') is not None:
            cond = _condition(ctx, item['delivered_when'], hpath + '.delivered_when', anchor)
            if cond is None:
                continue
            hook['delivered_when'] = cond
        else:
            words = _content_words(text['text'], 3)
            hook['delivered_when'] = {'said': {'by': [by], 'any': words or [text['text'][:40]]}}
        hooks.append(hook)
    if hooks:
        out['hooks'] = hooks
    thresholds = []
    for i, item in enumerate((raw.get('thresholds') or [])[:6]):
        tpath = '%s.thresholds[%d]' % (path, i)
        if not isinstance(item, dict):
            ctx.err(tpath, 'is {"when": ..., "then": ...}')
            continue
        when = _text(ctx, item.get('when'), tpath + '.when', anchor, prefer)
        then = _text(ctx, item.get('then'), tpath + '.then', anchor, prefer)
        if not when or not then:
            if item.get('when') is None or item.get('then') is None:
                ctx.err(tpath, 'needs when and then')
            continue
        threshold = {'when': when, 'then': then}
        if item.get('trigger') is not None:
            cond = _condition(ctx, item['trigger'], tpath + '.trigger', anchor)
            if cond:
                threshold['trigger'] = cond
        if item.get('shift') is not None:
            shift = item['shift']
            if not isinstance(shift, dict):
                ctx.err(tpath + '.shift', 'is {"people": [ids], "to": level} or {"people": [ids], "by": -1}')
            else:
                got = {'people': _ids(shift.get('people'), tpath + '.shift.people', ctx)}
                if shift.get('to') is not None:
                    got['to'] = _enum(ctx, shift['to'], tpath + '.shift.to', LEVELS)
                if shift.get('by') is not None:
                    if type(shift['by']) is int and -4 <= shift['by'] <= 4:
                        got['by'] = shift['by']
                    else:
                        ctx.err(tpath + '.shift.by', 'is a step from -4 to 4')
                if got['people']:
                    threshold['shift'] = {k: v for k, v in got.items() if v is not None}
        thresholds.append(threshold)
    if thresholds:
        out['thresholds'] = thresholds
    endings = []
    for i, item in enumerate((raw.get('endings') or [])[:6]):
        got = _text(ctx, item, '%s.endings[%d]' % (path, i), anchor, prefer)
        if got:
            endings.append(got)
    if endings:
        out['endings'] = endings
    return {k: v for k, v in out.items() if v is not None}


def _norm_stats(ctx, value, path, presence, name):
    if value is None:
        return None
    if isinstance(value, str):
        value = {'srd': value}
    if not isinstance(value, dict) or not ({'srd', 'book'} & set(value)):
        ctx.err(path, 'is null (no stat block), {"srd": "<SRD creature>"} or {"book": "<the book\'s stat block '
                      'name>"}, with "src" naming it (defaults to the presence quote)')
        return None
    kind = 'srd' if 'srd' in value else 'book'
    creature = str(value.get(kind) or '').strip()
    if not creature:
        ctx.err(path + '.' + kind, 'names the creature')
        return None
    if kind == 'srd':
        from . import srd_creatures
        folded = creature.casefold()
        if folded not in srd_creatures.CREATURES and folded.endswith('s') and \
                folded[:-1] in srd_creatures.CREATURES:
            folded = folded[:-1]
        if folded not in srd_creatures.CREATURES:
            import difflib
            close = [k for k in srd_creatures.CREATURES if k.startswith(folded + ',') or k.startswith(folded + ' (')] \
                or difflib.get_close_matches(folded, list(srd_creatures.CREATURES), 3, 0.75)
            ctx.err(path + '.srd', '%r is not an SRD 5.1 creature name.%s Use its SRD name, {"book": ...} for the '
                                   "book's own stat block, or null (and say so in unresolved)"
                    % (creature, (' SRD has: %s.' % ', '.join(repr(c) for c in close[:4])) if close else ''))
            return None
        creature = folded
    src = _span(ctx, value['src'], path + '.src') if value.get('src') is not None else presence
    if src is None:
        if value.get('src') is None:
            ctx.err(path + '.src', 'quote the sentence that names the %r' % creature)
        return None
    stem = creature.casefold()  # the contract checker wants the whole name in the quote
    if stem not in _norm(src['quote']) and stem.rstrip('s') not in _norm(src['quote']):
        ctx.err(path + '.src', 'the quote must name %r (for example the sentence with "(see SRD)" or the stat '
                               'block reference); got %r' % (creature, src['quote'][:80]))
        return None
    out = {kind: creature, 'src': src}
    if value.get('hp') is not None:
        if type(value['hp']) is int and re.search(r'(?<!\d)%d(?!\d)' % value['hp'], src['quote']):
            out['hp'] = value['hp']
        else:
            ctx.err(path + '.hp', 'HP must be a number stated in src; leave it out otherwise')
    if kind == 'book':
        blocks = {str(k).casefold() for k in (ctx.index.get('stat_blocks') or {})}
        if creature.casefold() not in blocks:
            ctx.notes.append('%s: the indexer did not find a %r stat block; it is listed in unresolved' % (path, creature))
            ctx.unresolved_extra.append('%s: the book\'s %s stat block was not found by the indexer.' % (name, creature))
    return out


def _norm_person(ctx, pid, raw, path):
    if not isinstance(raw, dict):
        ctx.err(path, 'is an object: name, kind, location, presence, hidden, stats, wants, ...')
        return None
    allowed = {'name', 'kind', 'location', 'presence', 'count', 'hidden', 'faction', 'stats', 'disposition',
               'wants', 'goal_now', 'traits', 'voice', 'attitude', 'knows', 'morale', 'moves'}
    extra = set(raw) - allowed
    if extra:
        ctx.err(path, 'unexpected %s (allowed: %s)' % (', '.join(sorted(extra)), ', '.join(sorted(allowed))))
    loc = _loc(ctx, raw.get('location'), path + '.location') if raw.get('location') is not None else None
    if loc is None and raw.get('location') is None:
        only = list(ctx.frag_locations.values())
        if len(only) == 1:
            loc = only[0]
        else:
            ctx.err(path + '.location', 'which location are they at?')
    prefer = _body_range(ctx, loc)
    if raw.get('presence') is None:
        ctx.err(path + '.presence', 'quote the sentence that puts them at %s' % (loc or 'their location'))
        return None
    presence = _span(ctx, raw['presence'], path + '.presence', prefer)
    if presence is None or loc is None:
        return None
    name = str(raw.get('name') or pid.replace('_', ' ').title()).strip()[:80]
    out = {'name': name, 'location': loc, 'presence': presence}
    stats = _norm_stats(ctx, raw.get('stats'), path + '.stats', presence, name) if 'stats' in raw else None
    if raw.get('stats') is not None and stats is None:
        return None
    out['kind'] = _enum(ctx, raw.get('kind'), path + '.kind', ('npc', 'creature'),
                        'creature' if stats and not re.search(r'[A-Z][a-z]+ [A-Z]', name) else 'npc')
    if raw.get('count') is not None:
        if type(raw['count']) is int and 1 <= raw['count'] <= 12:
            out['count'] = raw['count']
        else:
            ctx.err(path + '.count', 'is how many, 1 to 12')
    out['hidden'] = bool(raw.get('hidden', False))
    out['stats'] = stats
    if raw.get('faction'):
        out['faction'] = _id(raw['faction'], path + '.faction', ctx)
    if raw.get('disposition') is not None:
        out['disposition'] = _enum(ctx, raw['disposition'], path + '.disposition', ('hostile', 'friendly', 'neutral'))
    for key in ('wants', 'goal_now'):
        if raw.get(key) is not None:
            out[key] = _text(ctx, raw[key], '%s.%s' % (path, key), presence, prefer)
    traits = raw.get('traits')
    if traits is not None:
        traits = [traits] if isinstance(traits, str) else traits
        out['traits'] = [t for t in (_text(ctx, item, '%s.traits[%d]' % (path, i), presence, prefer)
                                     for i, item in enumerate((traits or [])[:6])) if t]
    if raw.get('voice') is not None:
        voice = raw['voice']
        if isinstance(voice, str):
            voice = {'rhythm': voice}
        if isinstance(voice, dict) and set(voice) <= {'rhythm', 'humor'}:
            out['voice'] = {k: str(v)[:120] for k, v in voice.items() if v}
        else:
            ctx.err(path + '.voice', 'is {"rhythm": "...", "humor": "..."}')
    attitude = raw.get('attitude')
    if attitude is not None:
        if isinstance(attitude, str):
            attitude = {'start': attitude}
        if not isinstance(attitude, dict):
            ctx.err(path + '.attitude', 'is a level (%s) or {"start": level, "why": "..."}' % ', '.join(LEVELS))
        else:
            start = _enum(ctx, attitude.get('start'), path + '.attitude.start', LEVELS)
            why = _text(ctx, attitude.get('why') or 'How the book first presents them.', path + '.attitude.why',
                        presence, prefer)
            if start and why:
                out['attitude'] = {'start': start, 'why': why}
    knows = raw.get('knows')
    if knows is not None:
        if isinstance(knows, (list, str)):
            knows = {k: 'knows' for k in ([knows] if isinstance(knows, str) else knows)}
        if not isinstance(knows, dict):
            ctx.err(path + '.knows', 'is a list of clue ids, or {"clue_id": "knows"}')
        else:
            out['knows'] = {}
            for cid, band in knows.items():
                got = _id(cid, path + '.knows', ctx)
                band = _enum(ctx, band, '%s.knows.%s' % (path, cid), BANDS, 'knows')
                if got and band:
                    out['knows'][got] = band
    morale = raw.get('morale')
    if morale is not None:
        if not isinstance(morale, dict):
            ctx.err(path + '.morale', 'is {"flees_when": ["damaged"], "toward": loc, "line": "..."}')
        else:
            flees = morale.get('flees_when') or []
            flees = [flees] if isinstance(flees, str) else flees
            got = {'flees_when': [_enum(ctx, f, path + '.morale.flees_when', FLEES) for f in flees]}
            if not got['flees_when'] or not all(got['flees_when']):
                if not got['flees_when']:
                    ctx.err(path + '.morale.flees_when', 'is a list: %s' % ', '.join(FLEES))
            else:
                if morale.get('toward') is not None:
                    got['toward'] = _loc(ctx, morale['toward'], path + '.morale.toward')
                if morale.get('line') is not None:
                    got['line'] = _text(ctx, morale['line'], path + '.morale.line', presence, prefer)
                out['morale'] = {k: v for k, v in got.items() if v is not None}
    if raw.get('moves') is not None:
        out['moves'] = _norm_moves(ctx, raw['moves'], path + '.moves', presence, prefer)
    if out.get('knows') == {}:
        out.pop('knows')
    return {k: v for k, v in out.items() if v is not None or k == 'stats'}


def _norm_moves(ctx, raw, path, anchor, prefer=None):
    if isinstance(raw, list):
        raw = {(item.get('id') if isinstance(item, dict) and item.get('id') else 'move_%d' % (i + 1)): item
               for i, item in enumerate(raw)}
    if not isinstance(raw, dict):
        ctx.err(path, 'is {"move_id": {"does": "...", "trigger": "stall"}}')
        return None
    out = {}
    for mid, move in raw.items():
        mpath = '%s.%s' % (path, mid)
        if isinstance(move, str):
            move = {'does': move}
        if not isinstance(move, dict):
            ctx.err(mpath, 'is {"does": "...", "trigger": one of %s}' % ', '.join(MOVE_TRIGGERS))
            continue
        does = _text(ctx, move.get('does'), mpath + '.does', anchor, prefer)
        trigger = _enum(ctx, move.get('trigger'), mpath + '.trigger', MOVE_TRIGGERS, 'stall')
        if not does or not trigger:
            continue
        got = {'does': does, 'trigger': trigger}
        if move.get('needs'):
            got['needs'] = _ids(move['needs'], mpath + '.needs', ctx)
        if move.get('ticks'):
            got['ticks'] = _id(move['ticks'], mpath + '.ticks', ctx)
        out[_slug(mid)] = got
    return out


def _norm_encounter(ctx, eid, raw, path, people):
    if not isinstance(raw, dict):
        ctx.err(path, 'is an object: location, people, awareness, trigger, starts_combat')
        return None
    allowed = {'location', 'people', 'awareness', 'trigger', 'starts_combat', 'surprise', 'reveal', 'leader',
               'on_combat_start', 'check'}
    extra = set(raw) - allowed
    if extra:
        ctx.err(path, 'unexpected %s (allowed: %s)' % (', '.join(sorted(extra)), ', '.join(sorted(allowed))))
    who = _ids(raw.get('people'), path + '.people', ctx)
    if not who:
        ctx.err(path + '.people', 'names the people (ids) in this encounter')
        return None
    first = people.get(who[0]) or (ctx.base.get('people') or {}).get(who[0]) or {}
    loc = _loc(ctx, raw['location'], path + '.location') if raw.get('location') is not None else first.get('location')
    if not loc:
        ctx.err(path + '.location', 'where does it happen? (a location id, or people already placed)')
    prefer = _body_range(ctx, loc)
    anchor = first.get('presence')
    trig = raw.get('trigger')
    if isinstance(trig, str):
        trig = {'on': trig}
    if not isinstance(trig, dict) or trig.get('on') not in ('enter', 'disturb', 'none'):
        ctx.err(path + '.trigger', 'is {"on": "enter", "src": "<sentence saying when they act>"}, {"on": "disturb", '
                                   '"nouns": ["what is touched"], "src": "..."} or {"on": "none"}')
        return None
    trigger = {'on': trig['on']}
    if trig['on'] != 'none':
        if trig.get('src') is None:
            ctx.err(path + '.trigger.src', 'quote the sentence that says when they act')
            return None
        trigger['src'] = _span(ctx, trig['src'], path + '.trigger.src', prefer)
        if trigger['src'] is None:
            return None
        anchor = trigger['src']
        if trig['on'] == 'disturb':
            nouns = trig.get('nouns')
            nouns = [nouns] if isinstance(nouns, str) else nouns
            if not isinstance(nouns, list) or not nouns:
                ctx.err(path + '.trigger.nouns', 'what the PC touches or does that sets them off, e.g. ["water"]')
                return None
            trigger['nouns'] = [str(n).strip()[:30] for n in nouns if len(str(n).strip()) >= 2]
            feature = trig.get('feature')
            trigger['feature'] = _span(ctx, feature, path + '.trigger.feature', prefer) if feature is not None \
                else trigger['src']
            if trigger['feature'] is None:
                return None
    if not loc:
        return None
    starts = raw.get('starts_combat')
    out = {'location': loc, 'people': who,
           'awareness': _enum(ctx, raw.get('awareness'), path + '.awareness', AWARENESS,
                              'parley' if trigger['on'] == 'none' else 'alert'),
           'trigger': trigger,
           'starts_combat': bool(starts) if starts is not None else trigger['on'] != 'none'}
    surprise = raw.get('surprise')
    if surprise is not None:
        if isinstance(surprise, dict) and 'dc' in surprise:
            dc = _dc(ctx, surprise['dc'], path + '.surprise.dc', [trigger.get('src')])
            if dc:
                out['surprise'] = {'dc': dc}
        elif isinstance(surprise, dict) and 'stealth' in surprise and \
                (surprise['stealth'] is None or type(surprise['stealth']) is int):
            out['surprise'] = {'stealth': surprise['stealth']}
        elif surprise is True:
            out['surprise'] = {'stealth': None}
        else:
            ctx.err(path + '.surprise', 'is {"stealth": null} (their stat block\'s Stealth) or {"dc": {"value": n, '
                                        '"src": "<sentence>"}}')
    if raw.get('reveal') is not None:
        out['reveal'] = _text(ctx, raw['reveal'], path + '.reveal', anchor, prefer)
    check = raw.get('check')
    if check is not None:
        # The roll the book asks for before this moment ("make a Perception check"), against its
        # DC. Nothing to do with combat: the moment arrives whether the roll passes or fails.
        skill = str((check or {}).get('skill') or '').strip().lower().replace(' ', '_') if isinstance(check, dict) else ''
        if trigger['on'] != 'enter' or not isinstance(check, dict) or skill not in pc_sheet.SKILLS or 'dc' not in check:
            ctx.err(path + '.check', 'is {"skill": "perception", "dc": {"value": n, "src": "<sentence>"}} on an '
                                     'encounter whose trigger is "enter"')
        else:
            dc = _dc(ctx, check['dc'], path + '.check.dc', [trigger.get('src')])
            if dc:
                out['check'] = {'skill': skill, 'dc': dc}
    if raw.get('leader'):
        out['leader'] = _id(raw['leader'], path + '.leader', ctx)
    procs = raw.get('on_combat_start') or []
    if procs:
        out['on_combat_start'] = []
        for i, proc in enumerate(procs[:8]):
            ppath = '%s.on_combat_start[%d]' % (path, i)
            if not isinstance(proc, dict):
                ctx.err(ppath, 'is {"person", "to", "after_rounds", "src"}')
                continue
            rounds = proc.get('after_rounds')
            got = {'kind': 'warn_and_return', 'person': _id(proc.get('person'), ppath + '.person', ctx),
                   'to': _loc(ctx, proc.get('to'), ppath + '.to'),
                   'after_rounds': rounds if type(rounds) is int and 1 <= rounds <= 20 else None,
                   'src': _span(ctx, proc.get('src'), ppath + '.src', prefer)}
            if got['after_rounds'] is None:
                ctx.err(ppath + '.after_rounds', 'is the number of rounds before they come back (1-20)')
            if all(got.values()):
                out['on_combat_start'].append(got)
    return {k: v for k, v in out.items() if v is not None}


def _norm_clue(ctx, cid, raw, path):
    if not isinstance(raw, dict):
        ctx.err(path, 'is an object: truth, exposure, found_at, known_by')
        return None
    allowed = {'about', 'truth', 'exposure', 'found_at', 'known_by', 'concealed_by', 'reveals_connection',
               'learned_text', 'fingerprint', 'guard_words', 'leads_to'}
    extra = set(raw) - allowed
    if extra:
        ctx.err(path, 'unexpected %s (allowed: %s)' % (', '.join(sorted(extra)), ', '.join(sorted(allowed))))
    if raw.get('truth') is None:
        ctx.err(path + '.truth', 'quote the sentence that states the secret')
        return None
    first_loc = None
    for where in raw.get('found_at') or ():
        if isinstance(where, dict) and where.get('location') is not None:
            first_loc = _loc(ctx, where['location'], path + '.found_at')
            break
    prefer = _body_range(ctx, first_loc)
    truth = _sourced(ctx, raw['truth'], path + '.truth', prefer)
    if truth is None:
        return None
    anchor = truth['src']
    about = str(raw.get('about') or 'secret:%s/truth' % cid)
    if not re.match(r'^[a-z]+:[^/]+/.+$', about):
        about = 'secret:%s/%s' % (_slug(about) or cid, 'truth')
    out = {'about': about, 'truth': truth,
           'exposure': _enum(ctx, raw.get('exposure'), path + '.exposure', ('hidden', 'perceivable', 'public'), 'hidden')}
    found = raw.get('found_at') or []
    if isinstance(found, dict):
        found = [found]
    if found:
        out['found_at'] = []
        for i, where in enumerate(found[:4]):
            fpath = '%s.found_at[%d]' % (path, i)
            if not isinstance(where, dict):
                ctx.err(fpath, 'is {"location", "how": search|talk|recall|passive, "skills": [...], "dc"?}')
                continue
            how = _enum(ctx, where.get('how'), fpath + '.how', ('search', 'talk', 'recall', 'passive'), 'search')
            got = {'location': _loc(ctx, where.get('location'), fpath + '.location'), 'how': how,
                   'skills': _skills(ctx, where.get('skills'), fpath + '.skills', DEFAULT_SKILLS.get(how, ['investigation']))}
            words = where.get('words')
            words = [words] if isinstance(words, str) else words
            got['words'] = [str(w).strip()[:30] for w in (words or _content_words(truth['text'])) if len(str(w).strip()) >= 2][:12] \
                or [cid.replace('_', ' ')[:30]]
            if where.get('dc') is not None:
                got['dc'] = _dc(ctx, where['dc'], fpath + '.dc', [truth['src']])
                if got['dc'] is None:
                    continue
            if got['location'] and got['skills'] and how:
                out['found_at'].append(got)
    if raw.get('known_by') is not None:
        known = raw['known_by']
        if isinstance(known, (list, str)):
            known = {k: 'knows' for k in ([known] if isinstance(known, str) else known)}
        if isinstance(known, dict):
            out['known_by'] = {}
            for who, band in known.items():
                got = _id(who, path + '.known_by', ctx)
                band = _enum(ctx, band, '%s.known_by.%s' % (path, who), BANDS, 'knows')
                if got and band:
                    out['known_by'][got] = band
        else:
            ctx.err(path + '.known_by', 'is a list of person ids or {"person": "knows"}')
    if raw.get('concealed_by') is not None:
        conc = raw['concealed_by']
        if isinstance(conc, str):
            conc = {'person': conc, 'skill': 'deception'}
        if isinstance(conc, dict):
            got = {'person': _id(conc.get('person'), path + '.concealed_by.person', ctx),
                   'skill': _skill(ctx, conc.get('skill') or 'deception', path + '.concealed_by.skill')}
            if all(got.values()):
                out['concealed_by'] = got
        else:
            ctx.err(path + '.concealed_by', 'is {"person": id, "skill": "deception"}')
    if raw.get('reveals_connection') is not None:
        rc = raw['reveals_connection']
        if isinstance(rc, dict):
            got = {'from': _loc(ctx, rc.get('from'), path + '.reveals_connection.from'),
                   'to': _loc(ctx, rc.get('to'), path + '.reveals_connection.to')}
            if all(got.values()):
                out['reveals_connection'] = got
        else:
            ctx.err(path + '.reveals_connection', 'is {"from": loc, "to": loc}')
    for key in ('learned_text', 'fingerprint'):
        if raw.get(key) is not None:
            out[key] = _text(ctx, raw[key], '%s.%s' % (path, key), anchor, prefer)
    if found and raw.get('learned_text') is None:
        # truth quotes the book's DM prose ("the characters find..."); a found clue without
        # learned_text is spoken to the player in those words.
        ctx.notes.append('%s.learned_text: what the PC perceives on finding it, in the second person or '
                         'the read-aloud\'s words. Without it the player hears truth, the book\'s DM prose.' % path)
    if raw.get('guard_words') is not None:
        words = raw['guard_words']
        words = [words] if isinstance(words, str) else words
        out['guard_words'] = [str(w).strip()[:60] for w in (words or []) if len(str(w).strip()) >= 3][:8]
    if raw.get('leads_to') is not None:
        out['leads_to'] = [x for x in (_loc(ctx, v, path + '.leads_to') for v in
                                       ([raw['leads_to']] if isinstance(raw['leads_to'], str) else raw['leads_to']))
                           if x]
    return {k: v for k, v in out.items() if v is not None}


def _norm_clock(ctx, kid, raw, path):
    if not isinstance(raw, dict):
        ctx.err(path, 'is {"when_full": "<quote of what happens>", "segments": 4, "ticks_on": "..."}')
        return None
    extra = set(raw) - {'segments', 'ticks_on', 'when_full', 'scope', 'owner'}
    if extra:
        ctx.err(path, 'unexpected %s' % ', '.join(sorted(extra)))
    if raw.get('when_full') is None:
        ctx.err(path + '.when_full', 'quote what the book says happens when time runs out')
        return None
    full = _sourced(ctx, raw['when_full'], path + '.when_full')
    if full is None:
        return None
    segments = raw.get('segments', 4)
    if type(segments) is not int or not 2 <= segments <= 12:
        ctx.err(path + '.segments', 'is 2 to 12')
        return None
    out = {'segments': segments,
           'ticks_on': _text(ctx, raw.get('ticks_on') or 'Time passing in play.', path + '.ticks_on', full['src']),
           'when_full': full, 'scope': 'book'}
    scope = raw.get('scope')
    if scope not in (None, 'book', '*'):
        scope = [scope] if isinstance(scope, str) else scope
        out['scope'] = [x for x in (_loc(ctx, v, path + '.scope') for v in scope or []) if x] or 'book'
    if raw.get('owner'):
        out['owner'] = _id(raw['owner'], path + '.owner', ctx)
    return {k: v for k, v in out.items() if v is not None}


def _norm_faction(ctx, fid, raw, path, people):
    if not isinstance(raw, dict):
        ctx.err(path, 'is {"name", "wants", "members": [...]}')
        return None
    extra = set(raw) - {'name', 'wants', 'members', 'follows', 'acts_in', 'moves'}
    if extra:
        ctx.err(path, 'unexpected %s' % ', '.join(sorted(extra)))
    members = _ids(raw.get('members') or [], path + '.members', ctx)
    anchor = None
    for who in members:
        person = people.get(who) or (ctx.base.get('people') or {}).get(who)
        if person and person.get('presence'):
            anchor = person['presence']
            break
    if raw.get('wants') is None:
        ctx.err(path + '.wants', 'what does this group want?')
        return None
    out = {'name': str(raw.get('name') or fid.replace('_', ' ').title())[:80],
           'wants': _text(ctx, raw['wants'], path + '.wants', anchor), 'members': members}
    if raw.get('follows') is not None:
        out['follows'] = bool(raw['follows'])
    acts = raw.get('acts_in')
    if acts is not None:
        out['acts_in'] = '*' if acts == '*' else [x for x in (_loc(ctx, v, path + '.acts_in') for v in
                                                             ([acts] if isinstance(acts, str) else acts)) if x]
    if raw.get('moves') is not None:
        out['moves'] = _norm_moves(ctx, raw['moves'], path + '.moves', anchor)
    return {k: v for k, v in out.items() if v is not None}


def _norm_ending(ctx, i, raw, path):
    if not isinstance(raw, dict):
        ctx.err(path, 'is {"id", "kind": success|failure|other, "when": condition, "text": "..."}')
        return None
    extra = set(raw) - {'id', 'kind', 'when', 'text', 'where'}
    if extra:
        ctx.err(path, 'unexpected %s' % ', '.join(sorted(extra)))
    if raw.get('text') is None or raw.get('when') is None:
        ctx.err(path, 'needs when (a condition, or a sentence for Kit to judge) and text')
        return None
    text = _text(ctx, raw['text'], path + '.text')
    if text is None:
        return None
    anchor = text.get('src') or text['from'][0]
    when = _condition(ctx, raw['when'], path + '.when', anchor)
    kind = _enum(ctx, raw.get('kind'), path + '.kind', ('success', 'failure', 'other'), 'other')
    if when is None or kind is None:
        return None
    out = {'id': _slug(raw.get('id') or '%s_%d' % (kind, i + 1)), 'kind': kind, 'when': when, 'text': text}
    if raw.get('where') is not None:
        where = raw['where']
        out['where'] = [x for x in (_loc(ctx, v, path + '.where') for v in ([where] if isinstance(where, str) else where)) if x]
    return out


def _with_base(ctx, frag):
    """An entry another batch already mapped may be extended: the fields this fragment leaves
    out come from the Map (their quotes are checked again at their recorded offsets)."""
    out = dict(frag)
    for section in ('people', 'encounters', 'clues', 'clocks', 'factions'):
        entries = frag.get(section)
        if not isinstance(entries, dict):
            continue
        merged = {}
        for raw_id, raw in entries.items():
            old = (ctx.base.get(section) or {}).get(_slug(raw_id)) if isinstance(raw_id, str) else None
            if isinstance(old, dict) and isinstance(raw, dict):
                raw = dict(copy.deepcopy(old), **raw)
                ctx.notes.append('%s.%s: this id is already mapped by another batch; this fragment extends it '
                                 '(use a new id for a different %s)' % (section, raw_id, section[:-1]))
            merged[raw_id] = raw
        out[section] = merged
    if isinstance(frag.get('locations'), dict):
        merged = {}
        for raw_id, raw in frag['locations'].items():
            lid = ctx.frag_locations.get(str(raw_id))
            old = (ctx.base.get('locations') or {}).get(lid) if lid else None
            if isinstance(old, dict) and isinstance(raw, dict) and raw.get('name') is None:
                raw = dict(raw, name=copy.deepcopy(old['name']))
            merged[raw_id] = raw
        out['locations'] = merged
    return out


def normalize(ctx, frag):
    """The host's fragment -> Map-shaped sections with every quote found. Problems go to ctx."""
    out = {}
    if not isinstance(frag, dict):
        ctx.err('fragment', 'is one JSON object with any of: %s' % ', '.join(SECTIONS))
        return out
    extra = set(frag) - set(SECTIONS) - {'module_map_version'}
    if extra:
        ctx.err('fragment', 'unexpected %s (allowed: %s)' % (', '.join(sorted(extra)), ', '.join(SECTIONS)))
    for section in ID_SECTIONS:
        if frag.get(section) is not None and not isinstance(frag[section], dict):
            ctx.err(section, 'is an object keyed by id: {"<id>": {...}}')
            frag = dict(frag, **{section: {}})
    ctx.unresolved_extra = []
    # location ids first, so people and exits can name places this fragment adds
    for raw_id in (frag.get('locations') or {}):
        lid = _loc(ctx, raw_id, 'locations.<%s>' % raw_id)
        if lid:
            ctx.frag_locations[_slug(raw_id)] = lid
            ctx.frag_locations[str(raw_id)] = lid
    frag = _with_base(ctx, frag)
    people = {}
    for raw_id, raw in (frag.get('people') or {}).items():
        pid = _id(raw_id, 'people.<%s>' % raw_id, ctx)
        got = _norm_person(ctx, pid, raw, 'people.%s' % raw_id) if pid else None
        if got:
            people[pid] = got
    ctx.people = people
    locations = {}
    for raw_id, raw in (frag.get('locations') or {}).items():
        lid = ctx.frag_locations.get(str(raw_id))
        got = _norm_location(ctx, lid, raw, 'locations.%s' % raw_id) if lid else None
        if got and got.get('name'):
            locations[lid] = got
    if locations:
        out['locations'] = locations
    if people:
        out['people'] = people
    for section, fn in (('encounters', _norm_encounter), ('clues', _norm_clue), ('clocks', _norm_clock),
                        ('factions', _norm_faction)):
        got_all = {}
        for raw_id, raw in (frag.get(section) or {}).items():
            key = _id(raw_id, '%s.<%s>' % (section, raw_id), ctx)
            if not key:
                continue
            path = '%s.%s' % (section, raw_id)
            got = fn(ctx, key, raw, path, people) if section in ('encounters', 'factions') else fn(ctx, key, raw, path)
            if got:
                got_all[key] = got
        if got_all:
            out[section] = got_all
    endings = frag.get('endings')
    if endings is not None:
        if isinstance(endings, dict):
            endings = [dict(v, id=k) if isinstance(v, dict) else v for k, v in endings.items()]
        if not isinstance(endings, list):
            ctx.err('endings', 'is a list of {"id", "kind", "when", "text"}')
        else:
            got = [_norm_ending(ctx, i, item, 'endings[%d]' % i) for i, item in enumerate(endings)]
            if [g for g in got if g]:
                out['endings'] = [g for g in got if g]
    unresolved = frag.get('unresolved')
    if unresolved is not None:
        unresolved = [unresolved] if isinstance(unresolved, str) else unresolved
        if not isinstance(unresolved, list):
            ctx.err('unresolved', 'is a list of short sentences')
        else:
            out['unresolved'] = [str(u).strip()[:300] for u in unresolved if str(u).strip()]
    if ctx.unresolved_extra:
        out['unresolved'] = out.get('unresolved', []) + ctx.unresolved_extra
    book = frag.get('book')
    if book is not None:
        if not isinstance(book, dict):
            ctx.err('book', 'is {"start": "<location>", "situation": "..."}')
        else:
            extra = set(book) - {'start', 'situation', 'title', 'source_sha256'}
            if extra:
                ctx.err('book', 'unexpected %s (allowed: start, situation, title)' % ', '.join(sorted(extra)))
            got = {}
            if book.get('start') is not None:
                got['start'] = _loc(ctx, book['start'], 'book.start')
            if book.get('title'):
                got['title'] = str(book['title']).strip()[:120]
            if book.get('situation') is not None:
                got['situation'] = _text(ctx, book['situation'], 'book.situation')
            got = {k: v for k, v in got.items() if v is not None}
            if got:
                out['book'] = got
    return out


# ---------------------------------------------------------------- merging and checking

def _skeleton(index):
    return {'module_map_version': 1,
            'book': {'title': str(index.get('title') or 'Untitled')[:120] or 'Untitled',
                     'source_sha256': index['sha256'], 'start': None},
            'locations': {}, 'factions': {}, 'people': {}, 'encounters': {}, 'clues': {}, 'clocks': {},
            'endings': [], 'unresolved': []}


def _union(old, new, key):
    out = list(old)
    seen = {key(item) for item in out}
    for item in new:
        k = key(item)
        if k in seen:
            out = [item if key(o) == k else o for o in out]
        else:
            out.append(item)
            seen.add(k)
    return out


def _merge_entry(old, new):
    out = copy.deepcopy(old)
    for key, value in new.items():
        if key == 'connections':
            out[key] = _union(out.get(key) or [], value, lambda c: c['to'])
        elif key == 'found_at':
            out[key] = _union(out.get(key) or [], value, lambda f: (f['location'], f['how']))[:4]
        elif key in ('knows', 'known_by', 'moves') and isinstance(value, dict):
            merged = dict(out.get(key) or {})
            merged.update(value)
            out[key] = merged
        elif key == 'scene' and isinstance(value, dict):
            scene = dict(out.get('scene') or {})
            for part, items in value.items():
                if part == 'hooks':
                    scene[part] = _union(scene.get(part) or [], items, lambda h: h['id'])[:6]
                elif isinstance(items, list):
                    scene[part] = _union(scene.get(part) or [], items, lambda x: json.dumps(x, sort_keys=True))[:6]
                else:
                    scene[part] = items
            out['scene'] = scene
        elif key in ('traits', 'members', 'people', 'guard_words', 'leads_to') and isinstance(value, list):
            out[key] = _union(out.get(key) or [], value, lambda x: json.dumps(x, sort_keys=True))
            if key == 'traits':
                out[key] = out[key][:6]
            if key == 'guard_words':
                out[key] = out[key][:8]
        else:
            out[key] = copy.deepcopy(value)
    return out


def merge(base, frag):
    for section in ID_SECTIONS:
        for key, value in (frag.get(section) or {}).items():
            base[section][key] = _merge_entry(base[section][key], value) if key in base[section] else copy.deepcopy(value)
    for ending in frag.get('endings') or ():
        base['endings'] = _union(base['endings'], [ending], lambda e: e['id'])
    for item in frag.get('unresolved') or ():
        if item not in base['unresolved']:
            base['unresolved'].append(item)
    for key, value in (frag.get('book') or {}).items():
        base['book'][key] = value
    return base


def _settle(mp, notes):
    """Fill what one side of a pair implies: knows <-> known_by, found_by <-> reveals_connection,
    a move's needed clue is known by its mover. Caps lists the schema caps."""
    people, clues = mp['people'], mp['clues']
    for pid, person in people.items():
        faction = mp['factions'].get(person.get('faction') or '')
        if faction is not None and pid not in faction['members']:
            faction['members'].append(pid)
        for cid, band in (person.get('knows') or {}).items():
            if cid in clues:
                clues[cid].setdefault('known_by', {})
                clues[cid]['known_by'][pid] = band
        for mid, move in (person.get('moves') or {}).items():
            for cid in move.get('needs') or ():
                if cid not in (person.get('knows') or {}):
                    person.setdefault('knows', {})[cid] = 'knows'
                    notes.append('people.%s.knows: added %s (moves.%s needs it)' % (pid, cid, mid))
    for cid, clue in clues.items():
        for pid, band in list((clue.get('known_by') or {}).items()):
            if pid in people:
                people[pid].setdefault('knows', {})[cid] = people[pid].get('knows', {}).get(cid, band)
                clue['known_by'][pid] = people[pid]['knows'][cid]
    for lid, loc in mp['locations'].items():
        for conn in loc.get('connections') or ():
            cid = conn.get('found_by')
            if cid and cid in clues:
                conn['secret'] = True
                clues[cid].setdefault('reveals_connection', {'from': lid, 'to': conn['to']})
    for cid, clue in clues.items():
        rc = clue.get('reveals_connection')
        if rc and rc['from'] in mp['locations']:
            for conn in mp['locations'][rc['from']].get('connections') or ():
                if conn['to'] == rc['to'] and conn.get('secret') and not conn.get('found_by'):
                    conn['found_by'] = cid
    mp['endings'] = mp['endings'][:8]
    if len(mp['unresolved']) > 32:
        mp['unresolved'] = mp['unresolved'][:31] + ['(more gaps were noted than the Map keeps)']
    return mp


_SCHEMA = None


def _schema():
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads(SCHEMA_FILE.read_text(encoding='utf-8'))
    return _SCHEMA


def schema_problems(value, schema=None, root=None, path=''):
    """The draft-07 subset module_map.schema.json uses, with plain messages. For oneOf, the
    closest branch's problems are reported."""
    root = root or _schema()
    schema = schema if schema is not None else root
    if '$ref' in schema:
        node = root
        for part in schema['$ref'].lstrip('#/').split('/'):
            node = node[part]
        return schema_problems(value, node, root, path)
    where = path or 'map'
    if 'oneOf' in schema:
        results = [schema_problems(value, s, root, path) for s in schema['oneOf']]
        passing = [r for r in results if not r]
        if len(passing) == 1:
            return []
        if not passing:
            return min(results, key=len)
        return ['%s: matches more than one allowed shape' % where]
    kinds = {'object': dict, 'array': list, 'string': str, 'boolean': bool, 'null': type(None)}
    kind = schema.get('type')
    if kind == 'integer':
        if not (isinstance(value, int) and not isinstance(value, bool)):
            return ['%s: must be a whole number' % where]
    elif kind and not isinstance(value, kinds[kind]):
        return ['%s: must be %s' % (where, {'object': 'an object', 'array': 'a list', 'string': 'a string',
                                            'boolean': 'true or false', 'null': 'null'}[kind])]
    out = []
    if 'const' in schema and value != schema['const']:
        out.append('%s: must be %r' % (where, schema['const']))
    if 'enum' in schema and value not in schema['enum']:
        out.append('%s: %r is not one of %s' % (where, value, ', '.join(map(str, schema['enum']))))
    if isinstance(value, str):
        if len(value) < schema.get('minLength', 0):
            out.append('%s: too short (at least %d characters)' % (where, schema['minLength']))
        if len(value) > schema.get('maxLength', 10 ** 9):
            out.append('%s: too long (at most %d characters)' % (where, schema['maxLength']))
        if 'pattern' in schema and not re.search(schema['pattern'], value):
            out.append('%s: %r is not a valid id here' % (where, value))
    if isinstance(value, int) and not isinstance(value, bool):
        if value < schema.get('minimum', -10 ** 18) or value > schema.get('maximum', 10 ** 18):
            out.append('%s: %d is out of range' % (where, value))
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0):
            out.append('%s: needs at least %d item(s)' % (where, schema['minItems']))
        if len(value) > schema.get('maxItems', 10 ** 9):
            out.append('%s: at most %d items' % (where, schema['maxItems']))
        for i, item in enumerate(value):
            out += schema_problems(item, schema.get('items', {}), root, '%s[%d]' % (path, i))
    if isinstance(value, dict):
        if len(value) < schema.get('minProperties', 0):
            out.append('%s: needs at least %d entry' % (where, schema['minProperties']))
        for key in schema.get('required', ()):
            if key not in value:
                out.append('%s: missing %s' % (where, key))
        props = schema.get('properties', {})
        for key, item in value.items():
            sub = '%s.%s' % (path, key) if path else key
            if 'propertyNames' in schema:
                out += schema_problems(key, schema['propertyNames'], root, '%s.<%s>' % (path, key))
            if key in props:
                out += schema_problems(item, props[key], root, sub)
            elif schema.get('additionalProperties') is False:
                out.append('%s: unexpected %s' % (where, key))
            elif isinstance(schema.get('additionalProperties'), dict):
                out += schema_problems(item, schema['additionalProperties'], root, sub)
    return out


def _cond_refs(cond):
    kind, value = next(iter(cond.items()))
    if kind in ('any', 'all'):
        for item in value:
            for ref in _cond_refs(item):
                yield ref
    elif kind == 'said':
        for who in value['by']:
            yield 'people', who
    elif kind in ('clue_learned',):
        yield 'clues', value
    elif kind == 'person_damaged':
        yield 'people', value
    elif kind in ('attitude_at_most', 'person_status'):
        yield 'people', value['person']
    elif kind == 'clock_full':
        yield 'clocks', value
    elif kind == 'location_reached':
        yield 'locations', value


def check_map(mp):
    """(problems, pending): problems are wrong as written; pending are ids no batch has mapped yet."""
    problems, refs = [], []

    def ref(pool, key, where):
        refs.append((pool, key, where))
    if mp['book'].get('start'):
        ref('locations', mp['book']['start'], 'book.start')
    for lid, loc in mp['locations'].items():
        for i, conn in enumerate(loc.get('connections') or ()):
            ref('locations', conn['to'], 'locations.%s.connections[%d].to' % (lid, i))
            if conn.get('found_by'):
                ref('clues', conn['found_by'], 'locations.%s.connections[%d].found_by' % (lid, i))
            for who in conn.get('guarded_by') or ():
                ref('people', who, 'locations.%s.connections[%d].guarded_by' % (lid, i))
        scene = loc.get('scene') or {}
        for hook in scene.get('hooks') or ():
            ref('people', hook['by'], 'locations.%s.scene.hooks.%s.by' % (lid, hook['id']))
            person = mp['people'].get(hook['by'])
            if person and person['location'] != lid:
                problems.append('locations.%s.scene.hooks.%s.by: %s is at %s, not here; a hook is raised by '
                                'someone at this location' % (lid, hook['id'], hook['by'], person['location']))
            if hook['primary'] and 'said' not in json.dumps(hook['delivered_when']):
                problems.append('locations.%s.scene.hooks.%s: a primary hook is delivered by speech; use '
                                'delivered_when {"said": {"by": [...], "any": [...]}} or set primary false'
                                % (lid, hook['id']))
            for pool, key in _cond_refs(hook['delivered_when']):
                ref(pool, key, 'locations.%s.scene.hooks.%s.delivered_when' % (lid, hook['id']))
        for i, th in enumerate(scene.get('thresholds') or ()):
            if th.get('shift') and not th.get('trigger'):
                problems.append('locations.%s.scene.thresholds[%d]: a shift needs a trigger condition '
                                '(or drop the shift)' % (lid, i))
            for pool, key in _cond_refs(th['trigger']) if th.get('trigger') else ():
                ref(pool, key, 'locations.%s.scene.thresholds[%d].trigger' % (lid, i))
            for who in (th.get('shift') or {}).get('people') or ():
                ref('people', who, 'locations.%s.scene.thresholds[%d].shift' % (lid, i))
    woken = set()
    for eid, enc in mp['encounters'].items():
        ref('locations', enc['location'], 'encounters.%s.location' % eid)
        for who in enc['people']:
            ref('people', who, 'encounters.%s.people' % eid)
            person = mp['people'].get(who)
            if person and person['location'] != enc['location']:
                problems.append('encounters.%s.people: %s is placed at %s, not %s; fix one of them'
                                % (eid, who, person['location'], enc['location']))
            if enc['trigger']['on'] != 'none':
                woken.add(who)
        if enc.get('leader'):
            ref('people', enc['leader'], 'encounters.%s.leader' % eid)
        for proc in enc.get('on_combat_start') or ():
            ref('locations', proc['to'], 'encounters.%s.on_combat_start.to' % eid)
            if proc['person'] not in enc['people']:
                problems.append('encounters.%s.on_combat_start: %s runs to warn but is not in people'
                                % (eid, proc['person']))
        if enc['trigger']['on'] == 'none' and enc['starts_combat']:
            problems.append('encounters.%s: with trigger on "none" it cannot start combat; set starts_combat '
                            'false or give the trigger' % eid)
    for pid, person in mp['people'].items():
        ref('locations', person['location'], 'people.%s.location' % pid)
        if person.get('faction'):
            ref('factions', person['faction'], 'people.%s.faction' % pid)
        for cid in person.get('knows') or {}:
            ref('clues', cid, 'people.%s.knows' % pid)
        for mid, move in (person.get('moves') or {}).items():
            for cid in move.get('needs') or ():
                ref('clues', cid, 'people.%s.moves.%s.needs' % (pid, mid))
            if move.get('ticks'):
                ref('clocks', move['ticks'], 'people.%s.moves.%s.ticks' % (pid, mid))
        if person['hidden'] and pid not in woken:
            problems.append('people.%s: hidden, but no encounter wakes them. Add an encounter at %s with '
                            'trigger {"on": "enter"|"disturb", "src": ...}, or set hidden false'
                            % (pid, person['location']))
        if (person.get('morale') or {}).get('toward'):
            ref('locations', person['morale']['toward'], 'people.%s.morale.toward' % pid)
    for fid, fac in mp['factions'].items():
        for who in fac['members']:
            ref('people', who, 'factions.%s.members' % fid)
        for mid, move in (fac.get('moves') or {}).items():
            if move.get('ticks'):
                ref('clocks', move['ticks'], 'factions.%s.moves.%s.ticks' % (fid, mid))
        if isinstance(fac.get('acts_in'), list):
            for lid in fac['acts_in']:
                ref('locations', lid, 'factions.%s.acts_in' % fid)
    for cid, clue in mp['clues'].items():
        for where in clue.get('found_at') or ():
            ref('locations', where['location'], 'clues.%s.found_at' % cid)
        for who in clue.get('known_by') or {}:
            ref('people', who, 'clues.%s.known_by' % cid)
        if clue.get('concealed_by'):
            ref('people', clue['concealed_by']['person'], 'clues.%s.concealed_by' % cid)
        rc = clue.get('reveals_connection')
        if rc:
            ref('locations', rc['from'], 'clues.%s.reveals_connection.from' % cid)
            ref('locations', rc['to'], 'clues.%s.reveals_connection.to' % cid)
        for lid in clue.get('leads_to') or ():
            ref('locations', lid, 'clues.%s.leads_to' % cid)
    for kid, clock in mp['clocks'].items():
        if isinstance(clock['scope'], list):
            for lid in clock['scope']:
                ref('locations', lid, 'clocks.%s.scope' % kid)
        if clock.get('owner') and clock['owner'] not in mp['people'] and clock['owner'] not in mp['factions']:
            ref('people', clock['owner'], 'clocks.%s.owner' % kid)
    for ending in mp['endings']:
        for pool, key in _cond_refs(ending['when']):
            ref(pool, key, 'endings.%s.when' % ending['id'])
        for lid in ending.get('where') or ():
            ref('locations', lid, 'endings.%s.where' % ending['id'])
    pending = []
    for pool, key, where in refs:
        if key not in mp[pool]:
            pending.append({'ref': where, 'kind': pool[:-1], 'id': key})
    return problems, pending


def _touched(frag):
    """Ids this fragment adds or changes, as path prefixes."""
    out = set()
    for section in ID_SECTIONS:
        for key in frag.get(section) or {}:
            out.add('%s.%s' % (section, key))
    for ending in frag.get('endings') or ():
        out.add('endings')
    if frag.get('book'):
        out.add('book')
    return out


def _mine(problem, touched, frag):
    head = problem.split(':', 1)[0]
    if any(head == t or head.startswith(t + '.') or head.startswith(t + '[') for t in touched):
        return True
    ids = set()
    for section in ID_SECTIONS:
        ids |= set(frag.get(section) or {})
    return any(re.search(r'\b%s\b' % re.escape(i), problem) for i in ids)


def build_map(db, plan, index, overrides=None):
    """The Map from every accepted fragment, in plan order. overrides: {batch: fragment}."""
    paths = _paths(db)
    mp = _skeleton(index)
    notes = []
    for batch in plan['batches']:
        frag = (overrides or {}).get(batch['id'])
        if frag is None:
            frag = _read(paths['frags'] / ('%s.json' % batch['id']))
        if isinstance(frag, dict):
            merge(mp, frag)
    return _settle(mp, notes), notes


def _done(db, plan):
    frags = _paths(db)['frags']
    return [b['id'] for b in plan['batches'] if (frags / ('%s.json' % b['id'])).is_file()]


def _batch_of_offset(plan, offset):
    for batch in plan['batches']:
        if any(a <= offset < b for a, b in batch['ranges']):
            return batch['id']
    return None


def _batch_of_location(plan, index, lid):
    loc = (index.get('locations') or {}).get(lid)
    if isinstance(loc, dict) and isinstance(loc.get('offset'), int):
        return _batch_of_offset(plan, loc['offset'])
    for heading in plan.get('headings') or ():
        if heading['id'] == lid:
            return _batch_of_offset(plan, heading['offset'])
    return None


def play_ready(mp, index):
    """Play can start: the Map names a start, it is mapped, and so is every place it connects to."""
    start = mp['book'].get('start')
    if not start:
        return False, 'no start location yet (the opening batch sets book.start)', []
    if start not in mp['locations']:
        return False, 'the start %s is not mapped yet' % start, [start]
    missing = [c['to'] for c in mp['locations'][start].get('connections') or () if c['to'] not in mp['locations']]
    if missing:
        return False, 'places next to the start are not mapped yet: %s' % ', '.join(missing), missing
    if not mp['locations'][start].get('connections'):
        return True, 'the start is mapped (the book gives it no exits yet)', []
    return True, 'the start and every place next to it are mapped', []


def left_out(mp, lid):
    """A place the host named in unresolved (by its id) is deliberately not mapped."""
    # A whole id, not a substring: naming book-30 must not leave out book-3 (Codex review, 12-12).
    whole = re.compile(r'(?<![\w:-])%s(?![\w:-])' % re.escape(lid))
    return any(whole.search(str(note)) for note in mp.get('unresolved') or ())


def _place_name(index, text, lid):
    """A place as Kit says it at the table: 'the Loft' from '4. The Loft'."""
    loc = (index.get('locations') or {}).get(lid) or {}
    name = str(loc.get('name') or '').strip() or \
        (_heading_label(text, loc['offset']) if isinstance(loc.get('offset'), int) else '') or lid
    name = re.sub(r'^\s*[\w]{1,4}[.:)]\s+', '', name).strip() or name
    return 'the ' + name[4:] if name.lower().startswith('the ') else name


def read_ahead(db, lids):
    """Kit reads ahead (Brendon, 2026-12-12). Of the book places ``lids``, the ones play can reach
    that the Map does not cover yet, each with the batch that holds it and the command that reads
    it: [{location, name, batch, map_command}]. Empty for a book with no Map plan (the legacy
    opening), and for a place the host named in unresolved (left out on purpose)."""
    lids = [lid for lid in dict.fromkeys(lids or ()) if lid]
    if not lids or not (kit_adventure.folder_for(db) / PLAN_FILE).is_file():
        return []
    try:
        plan, index, text = load_plan(db)
        mp, _notes = build_map(db, plan, index)
    except (MapError, OSError, ValueError, KeyError):
        return []
    out = []
    for lid in lids:
        if lid in mp['locations'] or left_out(mp, lid):
            continue
        bid = _batch_of_location(plan, index, lid)
        out.append({'location': lid, 'name': _place_name(index, text, lid), 'batch': bid,
                    'map_command': ('python3 -m runtime.kit_agent adventure map-plan --db %s --batch %s'
                                    % (db, bid)) if bid else None})
    return out


def next_batch(plan, index, mp, done):
    """The opening, then what play reaches first: the start's neighbours, then outward from the
    start, then the rest in book order. Kit reads ahead (Brendon, 2026-12-12): an unmapped place
    play can reach reopens its batch even after a fragment was submitted for it, unless the host
    named it in unresolved, so a partly mapped batch is never silently closed."""
    todo = [b['id'] for b in plan['batches'] if b['id'] not in done]
    if 'open' in todo:
        return 'open'
    start = mp['book'].get('start')
    if start:
        seen, frontier = {start}, [start]
        while frontier:
            wanted = []
            for lid in frontier:
                if lid not in mp['locations']:
                    wanted.append(lid)
            for lid in wanted:
                bid = _batch_of_location(plan, index, lid)
                if bid in todo or (bid and not left_out(mp, lid)):
                    return bid
            nxt = []
            for lid in frontier:
                for conn in (mp['locations'].get(lid) or {}).get('connections') or ():
                    if conn['to'] not in seen:
                        seen.add(conn['to'])
                        nxt.append(conn['to'])
            frontier = nxt
        if not todo:
            return None
        # exits the text does not number: read on from the start, keyed areas first
        at = None
        loc = (index.get('locations') or {}).get(start) or {}
        if isinstance(loc.get('offset'), int):
            at = loc['offset']
        if at is not None:
            later = [b for b in plan['batches'] if b['id'] in todo and b['kind'] == 'areas' and b['ranges'][0][0] >= at]
            if later:
                return min(later, key=lambda b: b['ranges'][0][0])['id']
    return todo[0] if todo else None


def _known(mp):
    return {'locations': {k: v['name']['text'] for k, v in mp['locations'].items()},
            'people': {k: '%s (%s)' % (v['name'], v['location']) for k, v in mp['people'].items()},
            'clues': sorted(mp['clues']), 'clocks': sorted(mp['clocks']), 'factions': sorted(mp['factions']),
            'encounters': sorted(mp['encounters'])}


def _batch_view(plan, index, text, batch, mp, db):
    places = index.get('locations') or {}
    listed = []
    for lid in batch['locations']:
        loc = places.get(lid) or {}
        neighbours = sorted({c['to'] for c in loc.get('connections') or () if c.get('to')})
        listed.append({'id': lid, 'heading': _heading_label(text, loc.get('offset', 0)), 'page': loc.get('page'),
                       'index_exits': neighbours})
    parts = []
    for a, b in batch['ranges']:
        parts.append(text[a:b])
    view = {'id': batch['id'], 'kind': batch['kind'], 'pages': batch['pages'], 'ranges': batch['ranges'],
            'chars': batch['chars'], 'locations': listed,
            'text': '\n[...]\n'.join(parts)}
    heads = [h for h in plan.get('headings') or () if any(a <= h['offset'] < b for a, b in batch['ranges'])]
    if heads:
        view['headings'] = [{'id': h['id'], 'heading': h['heading'], 'page': h['page']} for h in heads[:60]]
    rooms = [k for k, v in places.items() if (v or {}).get('type') == 'room']
    if batch['id'] == 'open':
        view['start_guess'] = plan.get('start_guess')
        if len(rooms) < 3:
            view['book_headings'] = [{'id': h['id'], 'heading': h['heading'], 'page': h['page']}
                                     for h in (plan.get('headings') or ())[:80]]
            view['note'] = ('The index found few numbered places: a place gets the id of its heading '
                            '(book_headings), so later batches can name it before it is mapped.')
    if mp['locations'] or mp['people']:
        view['already_mapped'] = _known(mp)
        mapped_here = [lid for lid in batch['locations'] if lid in mp['locations']]
        missing = [lid for lid in batch['locations'] if lid not in mp['locations'] and not left_out(mp, lid)]
        if mapped_here and missing:
            view['still_unmapped'] = missing
            view['partly_mapped'] = ('Part of this batch is mapped already. Map the places in still_unmapped; '
                                     'what you send adds to the earlier fragment (an id sent again replaces it). '
                                     'Name a place in unresolved by its id to leave it out.')
    q = str(db)
    view['submit'] = 'python3 -m runtime.kit_agent adventure map-submit --db %s --batch %s --input-file frag.json' % (q, batch['id'])
    return view


def plan_view(db, batch=None, rebuild=False):
    plan, index, text = load_plan(db, rebuild=rebuild)
    mp, _notes = build_map(db, plan, index)
    done = _done(db, plan)
    upcoming = next_batch(plan, index, mp, done)
    show = batch or upcoming
    order = [b for b in plan['batches'] if b['id'] not in done]
    out = {'stage': 'map_plan', 'title': index.get('title'), 'chars': len(text), 'pages': len(index.get('pages') or []),
           'batches_total': len(plan['batches']), 'batches_done': len(done), 'next_batch': upcoming,
           'start_guess': plan.get('start_guess'),
           'batches': [{k: b[k] for k in ('id', 'kind', 'pages', 'chars', 'title')} for b in order[:SHOW_BATCHES]],
           'plan_file': str(_paths(db)['plan'])}
    if show:
        out['batch'] = _batch_view(plan, index, text, _batch(plan, show), mp, db)
        out['how'] = HOW
        out['example'] = EXAMPLE
    else:
        out['next'] = 'Every batch is mapped. Run map-status.'
    return out


def merge_fragments(earlier, new):
    out = copy.deepcopy(earlier)
    for key, value in new.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = dict(out[key], **value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def submit(db, bid, fragment):
    """Check one batch's fragment; merge it, or say exactly what to fix."""
    clock = time.perf_counter()
    plan, index, text = load_plan(db)
    batch = _batch(plan, bid)
    base, _notes = build_map(db, plan, index, overrides={bid: {}})
    ctx = _Ctx(text, batch, index, base, plan.get('headings'))
    frag = normalize(ctx, fragment)
    problems = list(ctx.errors)
    earlier = _read(_paths(db)['frags'] / ('%s.json' % bid))
    if earlier and not problems:
        # A batch mapped in parts (Kit reads ahead): this fragment adds to what is already mapped;
        # an id given again replaces its entry, a list given again replaces the list.
        frag = merge_fragments(earlier, frag)
    if bid == 'open' and not (frag.get('book') or {}).get('start') and not base['book'].get('start') and not problems:
        problems.append('book.start: say where play begins: a location id from this batch (start_guess is %s)'
                        % (plan.get('start_guess') or 'none'))
    candidate = None
    pending = []
    if not problems:
        candidate, settle_notes = build_map(db, plan, index, overrides={bid: frag})
        ctx.notes.extend(settle_notes)
        shaped = copy.deepcopy(candidate)
        if not shaped['book'].get('start'):
            shaped['book']['start'] = next(iter(shaped['locations']), 'x')
        if not shaped['locations']:
            shaped['locations'] = {'x': {'name': {'text': 'x', 'src': {'offset': 0, 'quote': 'placeholder'}},
                                         'connections': []}}
        touched = _touched(frag)
        for problem in schema_problems(shaped):
            if _mine(problem, touched, frag):
                problems.append(problem)
        wrong, pending = check_map(candidate)
        problems += [p for p in wrong if _mine(p, touched, frag)]
    ms = round((time.perf_counter() - clock) * 1000, 1)
    if problems:
        return {'stage': 'map_rejected', 'batch': bid, 'committed': False, 'problems': problems[:40],
                'more_problems': max(0, len(problems) - 40),
                'fix': 'Fix the named fields and submit the whole fragment again (same --batch). Nothing was merged.',
                'notes': ctx.notes[:20], 'ms': ms}
    paths = _paths(db)
    _write(paths['frags'] / ('%s.json' % bid), frag)
    _write(paths['map'], candidate)
    synced = sync_index(db, plan, index, text, candidate)
    index = _read(paths['folder'] / 'index.json') or index
    attached = attach(db, candidate)
    rooms = refresh_rooms(db) if attached.get('attached') else {}
    cached = _keep_in_prep_cache(db)
    done = _done(db, plan)
    upcoming = next_batch(plan, index, candidate, done)
    ready, why, _missing = play_ready(candidate, index)
    counts = {section: len(frag.get(section) or {}) for section in ID_SECTIONS}
    counts['endings'] = len(frag.get('endings') or [])
    q = str(db)
    return {'stage': 'map_accepted', 'batch': bid, 'committed': True, 'added': counts, 'rooms': rooms,
            'pending_refs': _pending_summary(pending, plan, index), 'notes': ctx.notes[:20],
            'can_play': ready, 'play': why, 'start': candidate['book'].get('start'),
            'start_command': _start_command(db, index, candidate) if ready else None,
            'next_batch': upcoming, 'batches_done': len(done), 'batches_total': len(plan['batches']),
            'next_command': ('python3 -m runtime.kit_agent adventure map-plan --db %s --batch %s' % (q, upcoming))
            if upcoming else 'python3 -m runtime.kit_agent adventure map-status --db %s' % q,
            'index_updated': synced, 'engine_map': attached, 'prep_cache_updated': cached, 'map': str(paths['map']),
            'ms': round((time.perf_counter() - clock) * 1000, 1)}


def _pending_summary(pending, plan, index):
    out = []
    seen = set()
    for item in pending:
        key = (item['kind'], item['id'])
        if key in seen:
            continue
        seen.add(key)
        row = '%s %s (from %s)' % (item['kind'], item['id'], item['ref'])
        if item['kind'] == 'location':
            bid = _batch_of_location(plan, index, item['id'])
            row += '; mapped by batch %s' % bid if bid else '; not an indexed place: map it where the book describes it'
        out.append(row)
    return out[:30]


def _start_command(db, index, mp):
    start = mp['book'].get('start')
    pick = next((s.get('pick') for s in index.get('starts') or () if s.get('id') == start), None)
    if not pick:
        return None
    return 'python3 -m runtime.kit_agent start --db %s --start %s --sheet <sheet.json>' % (db, pick)


def sync_index(db, plan, index, text, mp):
    """The Map feeds the compiler. A place the index missed (an unnumbered heading) becomes an
    index place, its text running from its heading to the next heading, so it compiles into a
    room like any keyed area. A mapped place's exits become the Map's checked connections
    (secret flags included) instead of the indexer's guesses. The Map's start becomes the
    book's start, so ``start --start <pick>`` opens where the book begins. Returns what changed."""
    path = kit_adventure.folder_for(db) / 'index.json'
    current = _read(path)
    if not isinstance(current, dict) or current.get('sha256') != index['sha256']:
        return {}
    places = current.setdefault('locations', {})
    starts = current.setdefault('starts', [])
    changed = {'places_added': [], 'exits_from_map': [], 'start': None}
    bounds = sorted(set([h['offset'] for h in plan.get('headings') or ()] +
                        [v['offset'] for v in places.values() if isinstance(v, dict) and isinstance(v.get('offset'), int)] +
                        [c['offset'] for c in current.get('chapters') or () if isinstance(c.get('offset'), int)] +
                        [loc['name']['src']['offset'] for loc in mp['locations'].values()] + [len(text)]))
    for lid, loc in mp['locations'].items():
        if lid in places and not places[lid].get('from_map'):
            continue
        at = loc['name']['src']['offset']
        line_end = text.find('\n', at)
        line_end = len(text) if line_end < 0 else line_end
        end = min([b for b in bounds if b > at] or [len(text)])
        if end <= line_end + 1:
            continue
        heading = text[at:line_end].strip().lstrip('> ').strip()
        name = re.sub(r'^[A-Z]?\d{1,3}[a-z]?\s*[.:]\s+', '', heading) or loc['name']['text']
        body = [line_end + 1, end]
        piece = text[body[0]:body[1]]
        old = places.get(lid) or {}
        if old.get('offset') == at and old.get('body') == body:
            continue
        places[lid] = {'bare': lid, 'name': name, 'heading': heading, 'offset': at, 'body': body,
                       'page': _page_of(current.get('pages') or [], at), 'chapter': None, 'site': 'map',
                       'type': 'room', 'key': lid, 'connections': [],
                       'creatures': kit_adventure._creatures(piece, body[0], current.get('stat_blocks') or {}),
                       'npcs': [], 'read_aloud': '\n> ' in '\n' + piece, 'from_map': True}
        if old.get('connections'):
            places[lid]['connections'] = old['connections']
        if not any(item.get('id') == lid for item in starts):
            starts.append({'pick': lid, 'line': 'Place %s (p. %d)' % (name, places[lid]['page']), 'id': lid,
                           'type': 'room', 'default': False})
        changed['places_added'].append(lid)
    for lid, loc in mp['locations'].items():
        if lid not in places or not loc.get('connections'):
            continue
        conns = [{'to': c['to'], 'offset': c['src']['offset'], 'quote': c['src']['quote'], 'secret': bool(c['secret']),
                  'explicit': True} for c in loc['connections'] if c['to'] in places and c['to'] != lid]
        if not conns:
            continue
        if places[lid].get('connections') != conns:
            places[lid].setdefault('index_connections', places[lid].get('connections') or [])
            places[lid]['connections'] = conns
            changed['exits_from_map'].append(lid)
    start = mp['book'].get('start')
    if start in places and current.get('start') != start:
        current['start'] = start
        for item in starts:
            item['default'] = item.get('id') == start
        changed['start'] = start
    if changed['places_added'] or changed['exits_from_map'] or changed['start']:
        _write(path, current)
    return {k: v for k, v in changed.items() if v}


def attachable(mp, drop=()):
    """The Map with every reference to something no batch has mapped yet left out (and the
    places in ``drop``), so the engine's loader (kit_module_map.install, which checks a whole Map)
    can take a partly mapped book. Pruned to a fixed point; map.json keeps everything."""
    doc = copy.deepcopy(mp)
    for item in drop:
        section, key = item if isinstance(item, tuple) else ('locations', item)
        if section == 'endings':
            doc['endings'] = [e for e in doc['endings'] if e['id'] != key]
        else:
            (doc.get(section) or {}).pop(key, None)
    for _ in range(6):
        locs, people, clues, clocks, factions = (doc['locations'], doc['people'], doc['clues'], doc['clocks'],
                                                 doc['factions'])
        before = json.dumps(doc, sort_keys=True)

        def cond_ok(cond):
            return all(key in doc[pool] for pool, key in _cond_refs(cond))
        for pid in [p for p, v in people.items() if v['location'] not in locs]:
            people.pop(pid)
        for eid, enc in list(doc['encounters'].items()):
            enc['people'] = [w for w in enc['people'] if w in people and people[w]['location'] == enc['location']]
            if enc['location'] not in locs or not enc['people']:
                doc['encounters'].pop(eid)
                continue
            if enc.get('leader') and enc['leader'] not in enc['people']:
                enc.pop('leader')
            procs = [x for x in enc.get('on_combat_start') or () if x['to'] in locs and x['person'] in enc['people']]
            if procs:
                enc['on_combat_start'] = procs
            else:
                enc.pop('on_combat_start', None)
        woken = {w for e in doc['encounters'].values() if e['trigger']['on'] != 'none' for w in e['people']}
        for pid in [p for p, v in people.items() if v['hidden'] and p not in woken]:
            people.pop(pid)
        for pid, person in people.items():
            if person.get('faction') and person['faction'] not in factions:
                person.pop('faction')
            if person.get('knows'):
                person['knows'] = {c: b for c, b in person['knows'].items() if c in clues}
                if not person['knows']:
                    person.pop('knows')
            if person.get('moves'):
                for mid, move in list(person['moves'].items()):
                    if any(c not in (person.get('knows') or {}) for c in move.get('needs') or ()):
                        person['moves'].pop(mid)
                    elif move.get('ticks') and move['ticks'] not in clocks:
                        move.pop('ticks')
                if not person['moves']:
                    person.pop('moves')
            morale = person.get('morale') or {}
            if morale.get('toward') and morale['toward'] not in locs:
                morale.pop('toward')
        for fid, fac in factions.items():
            fac['members'] = [m for m in fac['members'] if m in people]
            if isinstance(fac.get('acts_in'), list):
                fac['acts_in'] = [x for x in fac['acts_in'] if x in locs]
            for move in (fac.get('moves') or {}).values():
                if move.get('ticks') and move['ticks'] not in clocks:
                    move.pop('ticks')
        for cid, clue in clues.items():
            if clue.get('found_at'):
                clue['found_at'] = [f for f in clue['found_at'] if f['location'] in locs]
                if not clue['found_at']:
                    clue.pop('found_at')
            if clue.get('known_by'):
                clue['known_by'] = {w: b for w, b in clue['known_by'].items() if w in people}
                if not clue['known_by']:
                    clue.pop('known_by')
            if clue.get('concealed_by') and clue['concealed_by']['person'] not in people:
                clue.pop('concealed_by')
            rc = clue.get('reveals_connection')
            if rc and not any(c['to'] == rc['to'] for c in (locs.get(rc['from']) or {}).get('connections') or ()):
                clue.pop('reveals_connection')
            if clue.get('leads_to'):
                clue['leads_to'] = [x for x in clue['leads_to'] if x in locs]
        for kid, clock in clocks.items():
            if isinstance(clock['scope'], list):
                clock['scope'] = [x for x in clock['scope'] if x in locs] or 'book'
            if clock.get('owner') and clock['owner'] not in people and clock['owner'] not in factions:
                clock.pop('owner')
        for lid, loc in locs.items():
            conns = []
            for conn in loc.get('connections') or ():
                if conn['to'] not in locs:
                    continue
                if conn.get('found_by') and (conn['found_by'] not in clues or
                                             clues[conn['found_by']].get('reveals_connection') != {'from': lid, 'to': conn['to']}):
                    conn.pop('found_by')
                if conn.get('guarded_by'):
                    conn['guarded_by'] = [w for w in conn['guarded_by'] if w in people]
                    if not conn['guarded_by']:
                        conn.pop('guarded_by')
                conns.append(conn)
            loc['connections'] = conns
            scene = loc.get('scene') or {}
            if scene.get('hooks'):
                scene['hooks'] = [h for h in scene['hooks'] if (people.get(h['by']) or {}).get('location') == lid and
                                  cond_ok(h['delivered_when'])]
                if not scene['hooks']:
                    scene.pop('hooks')
            for th in scene.get('thresholds') or ():
                if th.get('trigger') and not cond_ok(th['trigger']):
                    th.pop('trigger')
                if th.get('shift'):
                    th['shift']['people'] = [w for w in th['shift']['people'] if w in people]
                    if not th['shift']['people'] or not th.get('trigger'):
                        th.pop('shift')
        doc['endings'] = [e for e in doc['endings'] if cond_ok(e['when'])]
        for ending in doc['endings']:
            if ending.get('where'):
                ending['where'] = [x for x in ending['where'] if x in locs]
        if json.dumps(doc, sort_keys=True) == before:
            break
    return doc


def attach(db, mp):
    """Hand the Map to the engine's loader (kit_module_map.install -> <db>.adventure/module_map.json),
    so prepared rooms carry it with no host step. A place that does not project or mount is left
    out and named; the rest attaches."""
    try:
        from . import kit_module_map
    except ImportError:
        return {'attached': False, 'why': 'this runtime has no Module Map loader (kit_module_map)'}
    if not mp['book'].get('start') or mp['book']['start'] not in mp['locations']:
        return {'attached': False, 'why': 'not until the start location is mapped'}
    dropped, problems = [], []
    for _ in range(4):
        doc = attachable(mp, dropped)
        if doc['book']['start'] not in doc['locations']:
            return {'attached': False, 'why': 'the start location does not project', 'problems': problems[:12]}
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')  # compiler RoomWarnings are not the map host's to fix
                kit_module_map.install(db, doc)
            out = {'attached': True, 'module_map': str(kit_module_map.map_path(db)),
                   'locations': len(doc['locations'])}
            if dropped:
                out['left_out'] = ['%s.%s' % item if isinstance(item, tuple) else item for item in dropped]
                out['problems'] = problems[:12]
            return out
        except kit_module_map.MapError as exc:
            problems = list(exc.problems)
            bad = set()
            for problem in problems:
                match = re.match(r'(?:schema: )?(?:\$\.)?(locations?|people|encounters|clues|clocks|factions|endings)'
                                 r'[ .]([^:. \[]+)', problem)
                if not match:
                    continue
                section = 'locations' if match.group(1).startswith('location') else match.group(1)
                if match.group(2) in (doc.get(section) or {}) or section == 'endings':
                    bad.add((section, match.group(2)))
            bad.discard(('locations', doc['book']['start']))
            if not bad:
                return {'attached': False, 'why': 'the loader refused the Map', 'problems': problems[:12]}
            dropped += sorted(bad)
    return {'attached': False, 'why': 'the loader refused the Map', 'problems': problems[:12]}


def refresh_rooms(db):
    """At the table: Kit just read ahead (a Map change), so the rooms she runs carry what she read,
    including the one the PC is standing in. Every compiled room of this book is compiled again from
    the new Map; a game in progress on this save reloads its current room in place (progress kept,
    state_context.Runtime.reload_room). A prepared turn still waiting is left alone: the room reloads
    after it, at the next Map change or arrival."""
    out = {'recompiled': [], 'reloaded': False}
    try:
        index = _read(kit_adventure.folder_for(db) / 'index.json') or {}
        sha = index.get('sha256')
        folder = kit_adventure.folder_for(db) / 'rooms' / str(sha)
        if not sha or not folder.is_dir():
            return out
        for prov in sorted(folder.glob('*.provenance.json')):
            key = (_read(prov) or {}).get('location')
            if not key:
                continue
            try:
                kit_adventure.compile_location(db, key, neighbours=False, source_sha=sha)
                out['recompiled'].append(key)
            except kit_adventure.IngestError as exc:
                out.setdefault('not_recompiled', {})[key] = [str(p) for p in (getattr(exc, 'problems', None) or [exc])][:3]
        session = Path(str(db))
        if not session.is_file():
            return out
        import sqlite3
        with sqlite3.connect(str(session)) as probe:
            has = probe.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='source'").fetchone()
            row = probe.execute('SELECT body FROM source WHERE id=1').fetchone() if has else None
        if not row:
            return out
        live = json.loads(row[0])
        current = ((live.get('_module_map') or {}).get('location'))
        if not current:
            return out
        from .state_context import Runtime, InvalidChange
        runtime = Runtime(str(session))
        path = kit_adventure.room_file(db, current, sha)
        if not path.is_file():
            return out
        fresh = _read(path)
        try:
            out['reloaded'] = runtime.reload_room(fresh, room_path=path) is not None
        except InvalidChange as exc:
            out['reload_skipped'] = str(exc)
        finally:
            runtime.db.close()
    except (OSError, ValueError) as exc:
        out['error'] = str(exc)
    return out


def _keep_in_prep_cache(db):
    """A book prepared with ``adventure prepare`` keeps its Map in the per-book preparation cache
    too, so the next ``adventure prepare`` of the same PDF (a new save) restores the Map, the
    engine's module_map.json and the Map-fed index with no host step."""
    from . import kit_prep
    meta = kit_adventure.folder_for(db) / kit_prep.META
    if not meta.is_file():
        return False
    stage = (_read(meta) or {}).get('stage') or 'indexed'
    try:
        return bool(kit_prep.save(db, stage))
    except (OSError, ValueError):
        return False


def status(db):
    plan, index, text = load_plan(db)
    mp, _notes = build_map(db, plan, index)
    done = _done(db, plan)
    upcoming = next_batch(plan, index, mp, done)
    ready, why, missing = play_ready(mp, index)
    _problems, pending = check_map(mp)
    indexed = [k for k, v in (index.get('locations') or {}).items() if (v or {}).get('type') == 'room']
    q = str(db)
    return {'stage': 'map_status', 'title': mp['book']['title'], 'map': str(_paths(db)['map']),
            'batches_done': done, 'batches_total': len(plan['batches']), 'next_batch': upcoming,
            'start': mp['book'].get('start'), 'can_play': ready, 'play': why,
            'needed_for_play': [{'location': m, 'batch': _batch_of_location(plan, index, m)} for m in missing],
            'start_command': _start_command(db, index, mp) if ready else None,
            'mapped': {section: len(mp[section]) for section in ID_SECTIONS},
            'endings': len(mp['endings']), 'unresolved': len(mp['unresolved']),
            'indexed_places_unmapped': sorted(k for k in indexed if k not in mp['locations'])[:40],
            'pending_refs': _pending_summary(pending, plan, index),
            'next_command': ('python3 -m runtime.kit_agent adventure map-plan --db %s --batch %s' % (q, upcoming))
            if upcoming else None}


# ---------------------------------------------------------------- CLI (kit_adventure.main hands these over)

def cli(action, args):
    try:
        if action == 'map-plan':
            result = plan_view(args.db, batch=args.batch, rebuild=getattr(args, 'rebuild', False))
        elif action == 'map-status':
            result = status(args.db)
        else:
            if not args.batch or not args.input_file:
                raise MapError('map-submit needs --batch ID and --input-file frag.json')
            try:
                fragment = json.loads(Path(args.input_file).read_text(encoding='utf-8'))
            except ValueError as exc:
                result = {'stage': 'map_rejected', 'batch': args.batch, 'committed': False,
                          'problems': ['fragment: not valid JSON (%s)' % exc],
                          'fix': 'Write one JSON object and submit again.'}
                print(json.dumps(result, ensure_ascii=False))
                return 2
            result = submit(args.db, args.batch, fragment)
    except (MapError, kit_adventure.IngestError, OSError) as exc:
        print(json.dumps({'stage': 'map_error', 'error': str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, **({'indent': 2} if getattr(args, 'pretty', False) else {})))
    return 2 if result.get('stage') == 'map_rejected' else 0
