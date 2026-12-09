"""The stdlib PDF reader on the repo's original fixture books (tests/fixtures/books, synthetic, no
published text): what it marks as read-aloud and how it decodes punctuation (#247, Book A speedrun).

A DM sidebar is a shaded box too. Book A's "What Aldous Knows" sidebar was read as boxed read-aloud,
so the Mill Yard opening spoke the miller's secret bargain to the player; Book B's "Finishing the
Adventure" sidebar was read-aloud the same way. WinAnsi curly quotes and dashes came out as C1
control characters ("Please\u0097they").
"""
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from runtime import kit_adventure, kit_pdf, kit_rooms

BOOKS = Path(__file__).resolve().parent / 'fixtures' / 'books'
_TEXT = {}


def text_of(name):
    if name not in _TEXT:
        _TEXT[name] = kit_pdf.extract((BOOKS / name).read_bytes())['text']
    return _TEXT[name]


def boxed(name):
    return [line[2:] for line in text_of(name).split('\n') if line.startswith('> ')]


class SidebarsAreNotReadAloud(unittest.TestCase):
    def test_book_a_sidebars_stay_dm_text(self):
        lines = boxed('book_a_millrace_hollow.pdf')
        for title in ('What Aldous Knows', 'The Alarm Bell', 'Running This Adventure for One Character',
                      'Finishing the Adventure'):
            self.assertFalse([line for line in lines if line.startswith(title)], title)
        self.assertFalse([line for line in lines if 'bargain' in line], 'the sidebar body is not boxed either')

    def test_book_a_read_aloud_stays_boxed(self):
        lines = boxed('book_a_millrace_hollow.pdf')
        self.assertTrue(lines[0].startswith('The lane ends in a rutted yard'), lines[:2])
        self.assertTrue(any('they took my girl' in line for line in lines))
        self.assertTrue(any(line.startswith('Two millstones') for line in lines))

    def test_book_b_sidebars_stay_dm_text(self):
        lines = boxed('book_b_starglass_of_hollin_spur.pdf')
        for title in ('Finishing the Adventure', 'Tower Features', 'Raising the Alarm'):
            self.assertFalse([line for line in lines if line.startswith(title)], title)
        self.assertFalse([line for line in lines if 'adventure ends in failure' in line])

    def test_a_box_that_opens_on_prose_is_read_aloud(self):
        chunks = [{'x': 72, 'y': 700, 'text': 'You stand at the edge of a', 'size': 10},
                  {'x': 72, 'y': 686, 'text': 'dark wood.', 'size': 10},
                  {'x': 72, 'y': 600, 'text': 'Raising the Alarm', 'size': 11},
                  {'x': 72, 'y': 586, 'text': 'If a goblin blows its horn, the alarm sounds.', 'size': 10}]
        kit_pdf.mark_boxes(chunks, [(60, 680, 400, 712), (60, 580, 400, 612)], 612 * 792)
        self.assertEqual([c['boxed'] for c in chunks], [True, True, False, False])

    def test_title_lines(self):
        for text in ('What Aldous Knows', 'The Alarm Bell', 'Running This Adventure for One Character'):
            self.assertTrue(kit_pdf._title_line(text), text)
        for text in ('The lane ends in a rutted yard before a tall timber mill. Its great wheel',
                     'You stand at the edge of a', '“Please,” he says.', 'Come in. Sit down.'):
            self.assertFalse(kit_pdf._title_line(text), text)


class Punctuation(unittest.TestCase):
    def test_winansi_quotes_and_dashes_decode(self):
        for name in ('book_a_millrace_hollow.pdf', 'book_b_starglass_of_hollin_spur.pdf',
                     'book_c_tithe_for_the_grey_lady.pdf'):
            self.assertIsNone(re.search('[\u0080-\u009f]', text_of(name)), name)
        self.assertIn('Please—they took my girl.”', text_of('book_a_millrace_hollow.pdf'))


class OpeningKeepsTheSecret(unittest.TestCase):
    """End to end: the compiled Mill Yard shows the player nothing from the sidebar."""

    def test_mill_yard_visible_facts_hold_no_sidebar_text(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        db = Path(tmp) / 'kit.sqlite'
        text = text_of('book_a_millrace_hollow.pdf')
        start = 'book-1'  # "1. Mill Yard", where play opens (the Map's start)
        kit_adventure.import_adventure(db, text=text)
        kit_adventure.compile_location(db, start, neighbours=False)
        room = kit_rooms.load_room(str(kit_adventure.room_file(db, start)))
        visible = ' '.join(f.get('text') or '' for f in room['facts'].values() if f.get('visible'))
        self.assertIn('rutted yard', visible)
        for secret in ('What Aldous Knows', 'bargain', 'forty silver', 'Corva'):
            self.assertNotIn(secret, visible)


if __name__ == '__main__':
    unittest.main()
