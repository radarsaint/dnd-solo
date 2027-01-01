"""Any book a player hands Kit, in whatever form it comes: EPUB, Word (.docx), HTML, or plain
text, as well as PDF (Brendon: "any input format"; the Mad Mage test book is a doc on purpose).

At the table a DM reads the book she was given. A PDF goes to the layout readers
(``kit_readers``, ``kit_pdf``). Every other form is read here into the same text contract:
a heading on its own line, a paragraph per line, a table row as cells joined by " | ", a form
feed between pages, and ``> `` before read-aloud.

Read-aloud is marked only where the format itself says a passage is set apart for the players
(an HTML ``blockquote`` or ``aside``, a Word quote style). A box or a colour is never guessed
into read-aloud: a DM sidebar marked as read-aloud would put the DM's notes in the player's ears.
A book with no marked read-aloud is a book the host narrates from the scene (kit_skim.host_opens).

A document has no pages, so pages are made: a new page starts at a heading once the page holds
PAGE_CHARS characters, or at any paragraph past twice that. Stdlib only; Python 3.8.
"""
import html
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

PAGE_CHARS = 3500  # about one printed adventure page

_BLOCK = {'p', 'div', 'li', 'dt', 'dd', 'pre', 'figcaption', 'caption', 'section', 'article'}
_HEAD = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
_SKIP = {'script', 'style', 'head', 'title', 'nav'}
_SPOKEN = {'blockquote', 'aside'}


def kind_of(path):
    """'pdf', 'epub', 'docx', 'html', 'text' or 'unknown', from the file's own bytes (never its name)."""
    path = Path(path)
    with path.open('rb') as f:
        head = f.read(512)
    if head.startswith(b'%PDF'):
        return 'pdf'
    if head.startswith(b'PK'):
        try:
            with zipfile.ZipFile(str(path)) as z:
                names = set(z.namelist())
                if 'mimetype' in names and z.read('mimetype').strip() == b'application/epub+zip':
                    return 'epub'
                if 'word/document.xml' in names:
                    return 'docx'
                if 'META-INF/container.xml' in names:
                    return 'epub'
        except zipfile.BadZipFile:
            return 'unknown'
        return 'unknown'
    if b'\x00' in head:
        return 'unknown'  # binary, and not a form Kit knows: never read as text
    low = head.lstrip(b'\xef\xbb\xbf \t\r\n').lower()
    if low.startswith((b'<!doctype html', b'<html', b'<?xml')) or b'<body' in low:
        return 'html'
    return 'text'


class _Lines(HTMLParser):
    """HTML into (kind, text) lines: kind is 'head', 'body', 'spoken' or 'row'."""

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.lines, self.buf, self.skip, self.spoken, self.head = [], [], 0, 0, None
        self.row, self.cell = None, None

    def flush(self):
        text = re.sub(r'\s+', ' ', ''.join(self.buf)).strip()
        self.buf = []
        if not text:
            return
        if self.cell is not None:
            self.cell.append(text)
            return
        kind = 'head' if self.head else 'spoken' if self.spoken else 'body'
        self.lines.append((kind, text))

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        elif tag in _HEAD:
            self.flush()
            self.head = tag
        elif tag in _SPOKEN:
            self.flush()
            self.spoken += 1
        elif tag == 'tr':
            self.flush()
            self.row = []
        elif tag in ('td', 'th'):
            self.flush()
            self.cell = []
        elif tag == 'br':
            self.buf.append(' ')
        elif tag in _BLOCK:
            self.flush()

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _HEAD:
            self.flush()
            self.head = None
        elif tag in _SPOKEN:
            self.flush()
            self.spoken = max(0, self.spoken - 1)
        elif tag in ('td', 'th'):
            self.flush()
            if self.row is not None:
                self.row.append(' '.join(self.cell or ()))
            self.cell = None
        elif tag == 'tr':
            self.flush()
            cells = [c for c in (self.row or ()) if c]
            if cells:
                self.lines.append(('row', ' | '.join(cells)))
            self.row = None
        elif tag in _BLOCK:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)

    def close(self):
        HTMLParser.close(self)
        self.flush()
        return self.lines


def _html_lines(markup):
    parser = _Lines()
    parser.feed(markup)
    return parser.close()


def _epub_lines(path):
    with zipfile.ZipFile(str(path)) as z:
        names = z.namelist()
        order = []
        try:
            container = ElementTree.fromstring(z.read('META-INF/container.xml'))
            opf_path = next(e.get('full-path') for e in container.iter() if e.tag.endswith('rootfile'))
            opf = ElementTree.fromstring(z.read(opf_path))
            base = posixpath.dirname(opf_path)
            items = {e.get('id'): e for e in opf.iter() if e.tag.endswith('}item')}
            for ref in (e for e in opf.iter() if e.tag.endswith('}itemref')):
                item = items.get(ref.get('idref'))
                if item is not None and 'nav' not in (item.get('properties') or '').split():
                    order.append(posixpath.normpath(posixpath.join(base, item.get('href'))))
        except (KeyError, StopIteration, ElementTree.ParseError):
            order = []
        if not order:  # no readable spine: every page of text in the file's own order
            order = [n for n in names if n.lower().endswith(('.xhtml', '.html', '.htm'))
                     and not n.lower().endswith('nav.xhtml')]
        lines = []
        for name in order:
            if name in names:
                lines += _html_lines(z.read(name).decode('utf-8', 'replace'))
        return lines


_W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def _docx_lines(path):
    with zipfile.ZipFile(str(path)) as z:
        root = ElementTree.fromstring(z.read('word/document.xml'))
    body = root.find(_W + 'body')
    lines = []

    def para(p):
        text = re.sub(r'\s+', ' ', ''.join(
            (t.text or '') if t.tag == _W + 't' else ' ' for t in p.iter()
            if t.tag in (_W + 't', _W + 'tab', _W + 'br'))).strip()
        style = p.find('%spPr/%spStyle' % (_W, _W))
        name = (style.get(_W + 'val') if style is not None else '') or ''
        return text, name

    for block in (body if body is not None else ()):
        if block.tag == _W + 'p':
            text, style = para(block)
            if text:
                kind = ('head' if re.match(r'(?i)heading\s*\d|title$', style)
                        else 'spoken' if re.search(r'(?i)quote', style) else 'body')
                lines.append((kind, text))
        elif block.tag == _W + 'tbl':
            for row in block.iter(_W + 'tr'):
                cells = [' '.join(t for t, _ in (para(p) for p in cell.iter(_W + 'p')) if t)
                         for cell in row.iter(_W + 'tc')]
                cells = [c for c in cells if c]
                if cells:
                    lines.append(('row', ' | '.join(cells)))
    return lines


def _text_lines(path):
    data = Path(path).read_bytes()
    for codec in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            text = data.decode(codec)
            break
        except UnicodeDecodeError:
            continue
    # Plain text is already Kit's contract (its own "> " lines and form feeds stand).
    return text.replace('\r\n', '\n').replace('\r', '\n')


def to_text(lines):
    """(kind, text) lines into Kit's text contract, with made pages."""
    pages, page, size = [], [], 0
    for kind, text in lines:
        text = html.unescape(text).replace('\f', ' ')
        if page and (size >= 2 * PAGE_CHARS or (kind == 'head' and size >= PAGE_CHARS)):
            pages.append(page)
            page, size = [], 0
        if kind == 'head' and page and page[-1] != '':
            page.append('')
        page.append('> ' + text if kind == 'spoken' else text)
        if kind == 'head':
            page.append('')
        size += len(text) + 1
    if page:
        pages.append(page)
    return '\f'.join('\n'.join(p).strip('\n') + '\n' for p in pages)


def read_document(path):
    """``(text, reader_name)`` for a book that is not a PDF. None for a PDF or a form Kit cannot read."""
    kind = kind_of(path)
    if kind == 'epub':
        return to_text(_epub_lines(path)), 'epub'
    if kind == 'docx':
        return to_text(_docx_lines(path)), 'docx'
    if kind == 'html':
        return to_text(_html_lines(Path(path).read_bytes().decode('utf-8', 'replace'))), 'html'
    if kind == 'text':
        return _text_lines(path), 'text'
    return None
