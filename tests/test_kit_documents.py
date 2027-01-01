"""Kit prepares from any source a player hands her (runtime/kit_documents.py; Brendon,
2027-01-01: "kit's ingest is supposed to be robust enough to prepare from any source").

Every book here is original text written for this test, built in the test itself.
"""
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from runtime import kit_adventure, kit_documents

ROOMS = [('1. Gate Hall', 'A cold hall. Two goblins dice by the door.'),
         ('2. Well Room', 'A dry well drops into the dark.'),
         ('2a. Well Bottom', 'Bones and a rusted key lie here.')]
LEVEL_TWO = [('1. Fungus Cave', 'Pale caps glow along the walls.'),
             ('2. Rope Bridge', 'A bridge sways over a chasm.')]


def _xhtml(rooms, spoken=None, extra=''):
    body = ''.join('<h3>%s</h3><p>%s</p>' % (h, p) for h, p in rooms)
    if spoken:
        body = '<blockquote><p>%s</p></blockquote>' % spoken + body
    return ('<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head>'
            '<title>t</title><style>.c1{color:#fff}</style></head><body>%s%s</body></html>' % (body, extra))


def write_epub(path, rooms, **kw):
    with zipfile.ZipFile(str(path), 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:'
                   'xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/package.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr('OEBPS/package.opf', '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" '
                   'version="3.0"><manifest><item href="nav.xhtml" id="toc" media-type="application/xhtml+xml" '
                   'properties="nav"/><item href="book.xhtml" id="main" media-type="application/xhtml+xml"/>'
                   '</manifest><spine><itemref idref="toc"/><itemref idref="main"/></spine></package>')
        z.writestr('OEBPS/nav.xhtml', '<html><body><nav><ol><li>1. Gate Hall</li><li>9. Nowhere</li></ol></nav></body></html>')
        z.writestr('OEBPS/book.xhtml', _xhtml(rooms, **kw))


def write_docx(path, rooms):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    paras = ''.join('<w:p><w:pPr><w:pStyle w:val="Heading3"/></w:pPr><w:r><w:t>%s</w:t></w:r></w:p>'
                    '<w:p><w:r><w:t>%s</w:t></w:r></w:p>' % (h, p) for h, p in rooms)
    quote = '<w:p><w:pPr><w:pStyle w:val="Quote"/></w:pPr><w:r><w:t>You smell smoke.</w:t></w:r></w:p>'
    table = ('<w:tbl><w:tr><w:tc><w:p><w:r><w:t>d6</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Rat</w:t>'
             '</w:r></w:p></w:tc></w:tr></w:tbl>')
    with zipfile.ZipFile(str(path), 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('word/document.xml', '<?xml version="1.0"?><w:document %s><w:body>%s%s%s</w:body></w:document>'
                   % (w, quote, paras, table))


class AnyForm(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_each_form_is_known_by_its_bytes_not_its_name(self):
        write_epub(self.tmp / 'a.bin', ROOMS)
        write_docx(self.tmp / 'b.bin', ROOMS)
        (self.tmp / 'c.bin').write_text('<!DOCTYPE html><html><body><h3>1. Gate Hall</h3></body></html>', encoding='utf-8')
        (self.tmp / 'd.pdf').write_text('1. Gate Hall\nA cold hall.\n', encoding='utf-8')
        self.assertEqual([kit_documents.kind_of(self.tmp / n) for n in ('a.bin', 'b.bin', 'c.bin', 'd.pdf')],
                         ['epub', 'docx', 'html', 'text'])

    def test_an_epub_reads_headings_rooms_and_only_marked_read_aloud(self):
        write_epub(self.tmp / 'book.epub', ROOMS, spoken='You hear water dripping.',
                   extra='<div style="border:1px solid"><p>DM only: the key opens room 9.</p></div>'
                         '<table><tr><td>d6</td><td>Rat</td></tr></table>')
        text, how = kit_documents.read_document(self.tmp / 'book.epub')
        self.assertEqual(how, 'epub')
        self.assertIn('> You hear water dripping.', text)
        self.assertIn('\n2a. Well Bottom\n', text)
        self.assertIn('d6 | Rat', text)
        self.assertNotIn('> DM only', text)        # a bordered box is never guessed into read-aloud
        self.assertNotIn('9. Nowhere', text)       # the navigation list is not the book

    def test_a_word_document_reads_its_heading_and_quote_styles(self):
        write_docx(self.tmp / 'book.docx', ROOMS)
        text, how = kit_documents.read_document(self.tmp / 'book.docx')
        self.assertEqual(how, 'docx')
        self.assertIn('> You smell smoke.', text)
        self.assertIn('\n1. Gate Hall\n', text)
        self.assertIn('d6 | Rat', text)

    def test_a_long_document_is_cut_into_pages_at_headings(self):
        rooms = [('%d. Room %d' % (i, i), 'Dust and quiet. ' * 60) for i in range(1, 30)]
        write_epub(self.tmp / 'long.epub', rooms)
        text, _ = kit_documents.read_document(self.tmp / 'long.epub')
        pages = text.split('\f')
        self.assertGreater(len(pages), 5)
        self.assertTrue(all(p.lstrip().split('\n')[0].split('.')[0].isdigit() for p in pages[1:]))

    def test_an_epub_prepares_and_indexes_like_a_pdf(self):
        write_epub(self.tmp / 'book.epub', ROOMS)
        db = self.tmp / 'kit.sqlite'
        kit_adventure.import_adventure(db, text=kit_adventure.read_pdf(self.tmp / 'book.epub')[0])
        index = kit_adventure._load(db)[0]
        self.assertEqual(sorted(index['locations']), ['1', '2', '2a'])


class NumbersThatStartAgain(unittest.TestCase):
    """A megadungeon numbers its rooms again on every level. With no level headings in the text,
    room "1." heard again is a new place: a new section, never the first room twice."""

    def test_a_repeated_room_number_opens_a_new_section(self):
        text = ''.join('%s\n%s\n\n' % room for room in ROOMS + LEVEL_TWO)
        index = kit_adventure.build_index(text)
        self.assertEqual(sorted(index['locations']),
                         ['section_1-1', 'section_1-2', 'section_1-2a', 'section_2-1', 'section_2-2'])

    def test_a_book_that_never_repeats_is_unchanged(self):
        index = kit_adventure.build_index(''.join('%s\n%s\n\n' % room for room in ROOMS))
        self.assertEqual(sorted(index['locations']), ['1', '2', '2a'])


if __name__ == '__main__':
    unittest.main()
