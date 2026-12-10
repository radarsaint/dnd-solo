"""Adventure PDF readers behind one interface.

Kit does not hand-build PDF layout analysis when a proven library exists. The first
reader is pdfplumber (MIT licence, built on pdfminer.six): it hands back every word with
its position and font, and this module only decides reading order from those positions
(full-width bands in place, a two-column band left column then right column) and marks
italic or boxed prose as read-aloud (``> ``), the same text contract as the stdlib reader.

When pdfplumber is not installed, or fails on a file, the stdlib text-layer reader
(``runtime/kit_pdf.py``) and the host tools in ``kit_adventure`` still run. Nothing here
imports a third-party package at module load.

Extending (co-writer ingest for other book layouts): subclass ``PdfReader``, give it a
``name``, ``available()`` and ``read(path, max_pages)`` returning text (form feed between
pages) or ``None``, then ``register(MyReader(), first=True)``. ``read_with_readers`` tries
registered readers in order and returns the first usable text with the reader's name.
"""
import re
import warnings

from . import kit_pdf

# A word straddling the gutter on this share of lines or fewer still counts as a gutter.
GUTTER_CROSS_MAX = 0.1
# Gutter search window (fraction of page width).
GUTTER_WINDOW = (0.33, 0.67)
# Gap (points) that splits two words. pdfplumber's default (3) glues tightly set words.
X_TOLERANCE = 1.5


class PdfReader(object):
    """One way to turn a PDF into Kit's text contract."""
    name = 'reader'

    def available(self):
        return True

    def read(self, path, max_pages=None):
        raise NotImplementedError


def _plumber():
    """pdfplumber, imported quietly (an old interpreter's deprecation warning from its
    crypto dependency must not reach the host's stderr, which carries JSON)."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        import pdfplumber
    return pdfplumber


def _face(fontname):
    """The typeface without its subset tag ('ABCDEF+Bookmania-Regular' -> 'Bookmania-Regular')."""
    return (fontname or '').split('+')[-1]


def _italic(fontname):
    return bool(re.search(r'italic|oblique', fontname or '', re.I))


def _gutter(chunks, width):
    """x of the column gutter, or None for a single-column page."""
    if len(chunks) < 6:
        return None
    lo, hi = int(width * GUTTER_WINDOW[0]), int(width * GUTTER_WINDOW[1])
    counts = [(x, sum(1 for c in chunks if c['x'] < x < c['x'] + c['w'])) for x in range(lo, hi + 1, 2)]
    if not counts:
        return None
    best_cross = min(n for _x, n in counts)
    # The middle of the widest run of least-crossed x is the gutter, not its ragged edge.
    spans, cur = [], []
    for x, n in counts:
        if n == best_cross:
            cur.append(x)
        elif cur:
            spans.append(cur)
            cur = []
    if cur:
        spans.append(cur)
    widest = max(spans, key=len)
    best = widest[len(widest) // 2]
    lines = kit_pdf._cluster(chunks)
    left = sum(1 for line in lines if any(c['x'] + c['w'] <= best for c in line))
    right = sum(1 for line in lines if any(c['x'] >= best for c in line))
    if left < 3 or right < 3:
        return None
    if best_cross > max(2, GUTTER_CROSS_MAX * len(lines)):
        return None
    return best


# A heading is set larger than the body text (the body size is the one that sets the most
# characters). Font size, not wording, is what marks a heading in any layout or language.
HEADING_SIZE_RATIO = 1.15
HEADING_MAX_CHARS = 120
# A vertical gap wider than this many line heights ends a paragraph.
PARAGRAPH_GAP = 1.6


def _style(chunk):
    """A text run's paragraph style as the typesetter set it: font face and size."""
    return (chunk.get('font') or '', round(chunk.get('size') or 0, 1))


def body_style(pages):
    """The style that sets the most characters in the book: the body text."""
    counts = {}
    for page in pages:
        for c in page['chunks']:
            key = _style(c)
            counts[key] = counts.get(key, 0) + len(c.get('text') or '')
    return max(counts, key=counts.get) if counts else ('', 0)


def body_size(pages):
    """The font size that sets the most characters in the book (0 when there is no text)."""
    return body_style(pages)[1]


# A style seen in the page margins on this many pages, and almost only there, is page
# furniture: running heads, footers, page numbers.
FURNITURE_PAGES = 3
FURNITURE_SHARE = 0.9


def drop_furniture(pages):
    """Drop running heads and footers by their style, not their wording: a face and size the
    book uses (almost) only in the top or bottom margin, on several pages."""
    inside, margin, pages_seen = {}, {}, {}
    for number, page in enumerate(pages):
        height = page['height'] or 792
        for c in page['chunks']:
            key = _style(c)
            n = len(c.get('text') or '')
            if kit_pdf._zone(c['y'], height):
                margin[key] = margin.get(key, 0) + n
                pages_seen.setdefault(key, set()).add(number)
            else:
                inside[key] = inside.get(key, 0) + n
    furniture = {key for key, n in margin.items()
                 if len(pages_seen[key]) >= FURNITURE_PAGES
                 and n >= FURNITURE_SHARE * (n + inside.get(key, 0))}
    for page in pages:
        height = page['height'] or 792
        page['chunks'] = [c for c in page['chunks']
                          if not (_style(c) in furniture and kit_pdf._zone(c['y'], height))]
    return furniture


def _fill_key(color):
    """A box fill as a comparable key (colour components rounded), or None."""
    if isinstance(color, (list, tuple)):
        try:
            return tuple(round(float(v), 2) for v in color)
        except (TypeError, ValueError):
            return None
    if isinstance(color, (int, float)):
        return (round(float(color), 2),)
    return None


# How a book announces boxed text to be read to the players.
_READ_CUE = re.compile(r'\bread(?:s)?\s+(?:the\s+following|aloud|or\s+paraphrase)|\bcontinue\s+reading\b'
                       r'|\bboxed\s+text\b', re.I)


def _line_text(line):
    return ' '.join(c['text'] for c in sorted(line, key=lambda c: c['x']))


def _band(chunks, x_min=None, x_max=None):
    """Lines made only of the chunks between x_min and x_max: one column, so a line never
    mixes words from the column beside it."""
    picked = [c for c in chunks if (x_min is None or c['x'] >= x_min) and (x_max is None or c['x'] < x_max)]
    return kit_pdf._cluster(picked) if picked else []


def _foot(lines):
    """The last two lines of a column (lowest on the page), top one first."""
    return sorted(lines, key=lambda ln: min(c['y'] for c in ln))[:2][::-1]


def _cued(page, index, prev_tail=()):
    """True when the author's read-aloud cue ("read the following:") comes right before box
    ``index`` in reading order: the two lines above it in its own column (a cue often wraps);
    for a box at the top of a column, the foot of the column before it; at the top of the
    page, the foot of the page before."""
    x0, y0, x1, y1 = page['rects'][index]
    column = _band(page['chunks'], x0 - 12, x1 + 12)
    above = [ln for ln in column if min(c['y'] for c in ln) > y1 + 1]
    if above:
        words = ' '.join(_line_text(ln) for ln in _foot(above))
    else:
        before = _foot(_band(page['chunks'], None, x0 - 12))
        words = ' '.join(_line_text(ln) for ln in before) if before else ' '.join(prev_tail)
    return bool(_READ_CUE.search(words))


def read_aloud_fills(pages):
    """Learn how this book marks read-aloud, from the book itself.

    Each text-bearing box is checked for the author's own cue right above it. Returns
    ``{fill: cue_share}`` for the fills the author cues (a fill cued at least half as often as
    the most-cued one), or ``None`` when the book cues no box at all. Sets ``page['cued']``,
    the box indexes on that page that carry a cue."""
    seen, cued = {}, {}
    prev_tail = ()
    for page in pages:
        fills = page.get('fills') or []
        page['cued'] = set()
        tail = prev_tail
        half = (page.get('width') or 0) / 2.0
        prev_tail = tuple(_line_text(ln) for ln in (_foot(_band(page['chunks'], half - 12, None))
                                                    or _foot(_band(page['chunks']))))
        for index, (x0, y0, x1, y1) in enumerate(page['rects']):
            fill = fills[index] if index < len(fills) else None
            if fill is None:
                continue
            if not any((x0 - 3) <= c['x'] <= (x1 + 3) and (y0 - 3) <= c['y'] <= (y1 + 3) for c in page['chunks']):
                continue
            seen[fill] = seen.get(fill, 0) + 1
            if _cued(page, index, tail):
                cued[fill] = cued.get(fill, 0) + 1
                page['cued'].add(index)
    if not cued:
        return None
    top = max(cued.values())
    return {fill: n / float(seen[fill]) for fill, n in cued.items() if n * 2 >= top}


def mark_read_aloud_boxes(chunks, rects, area, body, fills=None, spoken_fills=None, cued=None):
    """Boxed read-aloud, by the book's own conventions.

    With ``spoken_fills`` (``read_aloud_fills``): a box in any other fill is not read-aloud; in
    a fill the author cues consistently (half its boxes or more), only a cued box is (the same
    fill can hold a rules sidebar, as one official starter adventure's does); in a fill cued only now and
    then, the fill decides. With no cue anywhere in the book, a box set mostly in a face other
    than the body's (a DM sidebar, a stat block) is not spoken. The title-line rule applies
    first (``kit_pdf.mark_boxes``)."""
    kit_pdf.mark_boxes(chunks, rects, area)
    boxes = {}
    for c in chunks:
        if c.get('boxed'):
            boxes.setdefault(kit_pdf._box_of(c, rects, area), []).append(c)
    for index, members in boxes.items():
        if spoken_fills is not None:
            fill = fills[index] if fills and index is not None and index < len(fills) else None
            share = spoken_fills.get(fill)
            spoken = share is not None and (share < 0.5 or index in (cued or ()))
        elif body and body[0]:
            total = sum(len(c['text']) for c in members) or 1
            spoken = sum(len(c['text']) for c in members if _style(c)[0] == body[0]) * 2 >= total
        else:
            spoken = True
        if not spoken:
            for c in members:
                c['boxed'] = False


def _lines_out(groups, body):
    """Joined lines with blank lines where the book breaks: around a heading, at a paragraph
    gap, and between columns. A blank line is what ends a read-aloud cue and a heading's
    run of prose downstream, so a box or a heading never swallows the text after it."""
    out = []
    prev = None
    for column, group in groups:
        text = kit_pdf._join(group)
        if not text:
            continue
        size = max(c.get('size') or 0 for c in group)
        style = _style(max(group, key=lambda c: c.get('size') or 0))
        y = sum(c['y'] for c in group) / len(group)
        heading = bool(body) and size >= body * HEADING_SIZE_RATIO and len(text) <= HEADING_MAX_CHARS
        if prev is not None:
            p_column, p_y, p_size, p_heading, p_style = prev
            gap = p_y - y
            # One heading set over two lines ("Encounter 1:" / "A Not-So-Fearsome Dragon")
            # is one heading.
            if (heading and p_heading and style == p_style and out and out[-1]
                    and gap <= PARAGRAPH_GAP * max(p_size, size, 1)
                    and len(out[-1]) + len(text) < HEADING_MAX_CHARS):
                out[-1] = out[-1] + ' ' + text
                prev = (column, y, size, heading, style)
                continue
            if (heading or p_heading or column != p_column
                    or gap > PARAGRAPH_GAP * max(p_size, size, 1)):
                if out and out[-1]:
                    out.append('')
            elif out and out[-1] and not _bold_lead(group) and _continues(out[-1], text):
                # Typeset lines of one paragraph are one paragraph: rejoin them, undoing the
                # hyphen a word was broken with at the line end ("un-" / "der").
                out[-1] = _rejoin(out[-1], text)
                prev = (column, y, size, heading, style)
                continue
        out.append(text)
        prev = (column, y, size, heading, style)
    return out


_LIST_ITEM = re.compile(r'^(?:>\s*)?(?:[•▪●*–-]\s|\d{1,2}[.)]\s)')
_STAT_LINE = re.compile(r'^(?:>\s*)?(?:armor|armour)\s+class\b|^(?:>\s*)?hit\s+points\b|^(?:>\s*)?speed\s+\d'
                        r'|^(?:>\s*)?(?:str|dex|con|int|wis|cha)\b', re.I)


def _bold_lead(group):
    """A line that opens in bold ("Information the Characters Know. ...") starts a run-in
    paragraph: the typesetter's bold, not the wording, says so."""
    first = min(group, key=lambda c: c['x'])
    return bool(re.search(r'bold|black|heavy', first.get('font') or '', re.I))


def _continues(before, line):
    """True when ``line`` carries on the paragraph ``before`` ended: same read-aloud state, not a
    list item, run-in heading ("Claws. ..."), stat line or table row."""
    if before.startswith('>') != line.startswith('>'):
        return False
    if '|' in before or '|' in line or _LIST_ITEM.match(line) or _STAT_LINE.match(line) or _STAT_LINE.match(before):
        return False
    return True


def _rejoin(before, line):
    tail = line[1:].lstrip() if line.startswith('>') else line
    if re.search(r'[A-Za-z]-$', before) and tail[:1].islower():
        return before[:-1] + tail
    return before + ' ' + tail


def order_page(chunks, width, body=0):
    """Lines of one page in reading order.

    A line with a word across the gutter is full width and stays where it is. Between
    full-width lines, the left column is read top to bottom, then the right column.
    With ``body`` (the book's body font size), headings and paragraph breaks come out
    with a blank line around them.
    """
    gutter = _gutter(chunks, width)
    lines = kit_pdf._cluster(chunks)
    if gutter is None:
        return _lines_out([('full', line) for line in lines], body)
    groups, left, right = [], [], []
    band = [0]

    def flush():
        groups.extend(('L%d' % band[0], group) for group in kit_pdf._cluster(left))
        groups.extend(('R%d' % band[0], group) for group in kit_pdf._cluster(right))
        del left[:], right[:]
        band[0] += 1

    for line in lines:
        if any(c['x'] < gutter < c['x'] + c['w'] for c in line):
            flush()
            groups.append(('full', line))
            continue
        for c in line:
            (left if c['x'] + c['w'] <= gutter else right).append(c)
    flush()
    return _lines_out(groups, body)


# Words closer than this (times the type size) on one baseline are one run of text.
RUN_GAP = 0.9


def runs(words):
    """Words -> runs: neighbouring words on one baseline joined, so a gutter (a wide gap)
    splits two columns while a full-width line stays one run across the middle."""
    out = []
    for line in kit_pdf._cluster(words):
        line = sorted(line, key=lambda c: c['x'])
        cur = dict(line[0])
        for word in line[1:]:
            gap = word['x'] - (cur['x'] + cur['w'])
            if (gap <= max(4.0, cur['size'] * RUN_GAP) and word['italic'] == cur['italic']
                    and abs(word['size'] - cur['size']) < 0.5):
                cur['text'] += ' ' + word['text']
                cur['w'] = word['x'] + word['w'] - cur['x']
            else:
                out.append(cur)
                cur = dict(word)
        out.append(cur)
    return out


class PdfplumberReader(PdfReader):
    name = 'pdfplumber'

    def available(self):
        try:
            _plumber()
        except Exception:
            return False
        return True

    def read(self, path, max_pages=None):
        try:
            pdfplumber = _plumber()
        except Exception:
            return None
        pages = []
        try:
            with pdfplumber.open(str(path)) as pdf:
                for index, page in enumerate(pdf.pages):
                    if max_pages and index >= int(max_pages):
                        break
                    height = float(page.height)
                    # Fake-bold headings print every glyph twice ("CCoonncclluussiioonn");
                    # pdfplumber's own dedupe drops the overprint.
                    if hasattr(page, 'dedupe_chars'):
                        page = page.dedupe_chars()
                    chunks = []
                    for word in page.extract_words(x_tolerance=X_TOLERANCE, extra_attrs=['fontname', 'size']):
                        chunks.append({
                            'text': word['text'],
                            'x': float(word['x0']),
                            'w': float(word['x1']) - float(word['x0']),
                            'y': height - float(word['bottom']),
                            'size': float(word.get('size') or 11),
                            'italic': _italic(word.get('fontname')),
                            'font': _face(word.get('fontname')),
                        })
                    rects = []
                    fills = []
                    for rect in page.rects:
                        if rect.get('fill'):
                            rects.append((float(rect['x0']), height - float(rect['bottom']),
                                          float(rect['x1']), height - float(rect['top'])))
                            fills.append(_fill_key(rect.get('non_stroking_color')))
                    pages.append({'chunks': runs(chunks) if chunks else [], 'rects': rects, 'fills': fills,
                                  'width': float(page.width), 'height': height})
        except Exception:
            return None
        if not pages:
            return None
        drop_furniture(pages)
        style = body_style(pages)
        # The wording-based margin rule (repeated text, page numbers) must not take a heading:
        # an encounter title set at the top of its page ("Encounter 1:" / "Encounter 3:") reads
        # as repeated once digits are folded. Heading-size type is judged by its style above.
        floor = style[1] * HEADING_SIZE_RATIO if style[1] else None
        held = []
        for page in pages:
            keep = [c for c in page['chunks'] if floor and (c.get('size') or 0) >= floor]
            held.append(keep)
            page['chunks'] = [c for c in page['chunks'] if not (floor and (c.get('size') or 0) >= floor)]
        kit_pdf._drop_margins(pages)
        for page, keep in zip(pages, held):
            page['chunks'] = page['chunks'] + keep
        spoken = read_aloud_fills(pages)
        bodies = []
        for page in pages:
            area = page['width'] * page['height']
            mark_read_aloud_boxes(page['chunks'], page['rects'], area, style, page.get('fills'), spoken,
                                  page.get('cued'))
            bodies.append('\n'.join(order_page(page['chunks'], page['width'], style[1])))
        return '\f'.join(bodies)


READERS = [PdfplumberReader()]


def register(reader, first=False):
    """Add a reader. ``first`` puts it ahead of the others."""
    if first:
        READERS.insert(0, reader)
    else:
        READERS.append(reader)
    return reader


# Bump when a reader's output changes, so prep caches made by the old output are not reused.
READER_REVISION = 4  # 4: read-aloud learned from the book's cued box fill; paragraphs reflowed


def cache_tag():
    """Which reader would read a book now, as a cache key part ('pdfplumber-r1', 'stdlib-r1')."""
    names = available_readers()
    return '%s-r%d' % (names[0] if names else 'stdlib', READER_REVISION)


def available_readers():
    return [r.name for r in READERS if r.available()]


def install_hint():
    """None when the layout reader is installed. Otherwise what the host runs so published PDFs
    (two columns, boxed read-aloud, sidebars) are read in order: the stdlib fallback reads
    such books badly, so a host should install it before preparing a PDF."""
    if available_readers():
        return None
    import sys
    from pathlib import Path
    requirements = Path(__file__).resolve().parents[1] / 'requirements.txt'
    return {'missing': 'pdfplumber',
            'install_command': '"%s" -m pip install -r "%s"' % (sys.executable, requirements),
            'why': 'This PDF was read without the layout reader. Published books (two columns, '
                   'boxed read-aloud, sidebars) need it. Install it, then run prepare again: '
                   'the book is read fresh.'}


def read_with_readers(path, max_pages=None, names=None):
    """``(text, name)`` from the first registered reader that yields usable text, else
    ``(None, None)``. A reader that raises is skipped (the caller's fallback runs)."""
    for reader in READERS:
        if names and reader.name not in names:
            continue
        try:
            if not reader.available():
                continue
            text = reader.read(path, max_pages=max_pages)
        except Exception:
            continue
        if text and kit_pdf.text_usable(text):
            return text, reader.name
    return None, None
