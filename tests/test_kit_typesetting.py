"""The reader learns a book's typesetting from the book itself (runtime/kit_readers.py).

Synthetic chunks and pages only: no book text. These run without pdfplumber, since the
style and box logic works on plain dicts the reader builds.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from runtime import kit_adventure, kit_readers, kit_rolls  # noqa: E402

BODY = ('Serif', 9.0)
CREAM = (0.15, 0.0, 0.0, 0.05)
GREY = (0.22, 0.13, 0.22, 0.0)


def chunk(text, x, y, font='Serif', size=9.0):
    return {'text': text, 'x': x, 'y': y, 'w': len(text) * size * 0.45, 'size': size, 'font': font}


def page(chunks, rects=(), fills=(), width=612, height=792):
    return {'chunks': list(chunks), 'rects': list(rects), 'fills': list(fills),
            'width': width, 'height': height}


class StylesFromTheBook(unittest.TestCase):
    def test_body_style_is_the_style_with_the_most_characters(self):
        pages = [page([chunk('A long line of ordinary body text here.', 40, 600),
                       chunk('Head', 40, 640, font='Display', size=15)])]
        self.assertEqual(kit_readers.body_style(pages), BODY)

    def test_furniture_is_a_style_seen_only_in_the_margins_on_several_pages(self):
        pages = [page([chunk('Body text on page %d of the book.' % n, 40, 400),
                       chunk('Footer %d' % n, 40, 15, font='Tiny', size=5)]) for n in range(3)]
        furniture = kit_readers.drop_furniture(pages)
        self.assertEqual(furniture, {('Tiny', 5.0)})
        self.assertTrue(all(len(p['chunks']) == 1 for p in pages))

    def test_a_margin_style_on_two_pages_only_is_kept(self):
        pages = [page([chunk('Footer %d' % n, 40, 15, font='Tiny', size=5)]) for n in range(2)]
        self.assertEqual(kit_readers.drop_furniture(pages), set())


class ParagraphsAndHeadings(unittest.TestCase):
    def test_lines_of_one_paragraph_rejoin_and_a_line_end_hyphen_closes(self):
        groups = [('L0', [chunk('The cave is wide and com-', 40, 700)]),
                  ('L0', [chunk('plete with snow.', 40, 689)])]
        self.assertEqual(kit_readers._lines_out(groups, 9.0), ['The cave is wide and complete with snow.'])

    def test_a_paragraph_gap_and_a_bold_run_in_head_start_new_paragraphs(self):
        groups = [('L0', [chunk('First paragraph ends here.', 40, 700)]),
                  ('L0', [chunk('Second after a gap.', 40, 670)]),
                  ('L0', [chunk('Run-In Head.', 40, 659, font='Serif-Bold'), chunk('Its text.', 100, 659)])]
        out = kit_readers._lines_out(groups, 9.0)
        self.assertEqual(out, ['First paragraph ends here.', '', 'Second after a gap.', 'Run-In Head. Its text.'])

    def test_a_heading_set_over_two_lines_is_one_heading_set_off_by_blank_lines(self):
        groups = [('full', [chunk('Encounter 1:', 40, 720, font='Display', size=15)]),
                  ('full', [chunk('A Small Dragon', 40, 703, font='Display', size=15)]),
                  ('L0', [chunk('Body follows the heading.', 40, 680)])]
        self.assertEqual(kit_readers._lines_out(groups, 9.0),
                         ['Encounter 1: A Small Dragon', '', 'Body follows the heading.'])

    def test_columns_and_read_aloud_state_never_rejoin(self):
        boxed = chunk('You see a cave.', 40, 689)
        boxed['boxed'] = True
        groups = [('L0', [chunk('Read the following:', 40, 700)]), ('L0', [boxed]),
                  ('R0', [chunk('Other column text.', 320, 700)])]
        out = kit_readers._lines_out(groups, 9.0)
        self.assertEqual(out, ['Read the following:', '> You see a cave.', '', 'Other column text.'])


def _cued_page():
    """Three boxes: a cued read-aloud box and an uncued DM box in the same fill, and a DM
    sidebar in another fill. All set in the body face."""
    chunks = [chunk('When they arrive, read the', 40, 520), chunk('following:', 40, 509),
              chunk('You see a cave opening ahead.', 44, 480),
              chunk('Five creatures hide in the cave.', 44, 380),
              chunk('Use these notes in combat.', 330, 480)]
    rects = [(36, 470, 294, 495), (36, 370, 294, 395), (318, 470, 576, 495)]
    return page(chunks, rects, [CREAM, CREAM, GREY])


class ReadAloudFromTheAuthorsCues(unittest.TestCase):
    def test_the_cued_fill_is_learned_and_only_cued_boxes_in_it_are_read_aloud(self):
        pages = [_cued_page()]
        spoken = kit_readers.read_aloud_fills(pages)
        self.assertEqual(set(spoken), {CREAM})
        p = pages[0]
        self.assertEqual(p['cued'], {0})
        kit_readers.mark_read_aloud_boxes(p['chunks'], p['rects'], 612 * 792, BODY, p['fills'], spoken, p['cued'])
        boxed = [c['text'] for c in p['chunks'] if c.get('boxed')]
        self.assertEqual(boxed, ['You see a cave opening ahead.'])

    def test_a_cue_at_the_foot_of_the_previous_page_counts(self):
        before = page([chunk('Then read the following:', 330, 80)])
        after = page([chunk('You stand in a cold hall.', 44, 700)], [(36, 690, 294, 715)], [CREAM])
        spoken = kit_readers.read_aloud_fills([before, after])
        self.assertEqual(set(spoken), {CREAM})
        self.assertEqual(after['cued'], {0})

    def test_no_cue_anywhere_falls_back_to_the_body_face_rule(self):
        p = page([chunk('You see a cave opening ahead.', 44, 480),
                  chunk('Sidebar rules set in a sans face.', 330, 480, font='Sans', size=8)],
                 [(36, 470, 294, 495), (318, 470, 576, 495)], [CREAM, GREY])
        self.assertIsNone(kit_readers.read_aloud_fills([p]))
        kit_readers.mark_read_aloud_boxes(p['chunks'], p['rects'], 612 * 792, BODY, p['fills'], None)
        self.assertEqual([c['text'] for c in p['chunks'] if c.get('boxed')], ['You see a cave opening ahead.'])


DICE_BLOCK = ('Frost Mites\n\nArmor Class 11\nHit Points 9 (2d6 + 2)\nSpeed 30 ft.\n\n'
              'Actions\n\nClaws. Melee Weapon Attack: +3 to hit, reach 5 ft., one target. '
              'Hit: 1d8 + 1 slashing damage.\n\n'
              'Armor Class 15\nHit Points 40\n')


class DiceOnlyStatBlocks(unittest.TestCase):
    def test_a_dice_only_attack_gets_the_5e_average(self):
        self.assertEqual(kit_adventure._dice_average('Hit: 1d6 slashing damage'), None)  # no attack head
        line = 'Bite. Melee Weapon Attack: +4 to hit, reach 5 ft., one target. Hit: 2d4 + 1 piercing damage'
        self.assertEqual(kit_adventure._dice_average(line), 6)

    def test_the_block_ends_at_its_last_attack_not_the_next_creature(self):
        start, end = kit_adventure.stat_block_span(DICE_BLOCK, {'offset': 0})
        self.assertIn('slashing damage.', DICE_BLOCK[start:end])
        self.assertNotIn('Armor Class 15', DICE_BLOCK[start:end])
        stats, _prov, problems = kit_adventure.parse_stat_block(DICE_BLOCK, {'offset': 0})
        self.assertEqual(problems, [])
        self.assertEqual((stats['ac'], stats['hp']), (11, 9))
        self.assertEqual(stats['attacks'][0], {'name': 'claws', 'to_hit': 3, 'damage': 5, 'type': 'slashing'})


class SourceMarkedByTheReader(unittest.TestCase):
    def test_reader_marked_text_skips_the_read_aloud_guessers(self):
        text = 'The Cave\n\nYou explain that they hear a noise.\n\n> You see a cave.\n'
        self.assertNotIn('> You explain', kit_adventure.prepare_source(text, boxes_read=True))


class LayoutReaderInstallHint(unittest.TestCase):
    def test_hint_only_when_the_layout_reader_is_missing(self):
        class Missing(object):
            name = 'pdfplumber'

            def available(self):
                return False
        saved = kit_readers.READERS
        try:
            kit_readers.READERS = [Missing()]
            hint = kit_readers.install_hint()
            self.assertEqual(hint['missing'], 'pdfplumber')
            self.assertIn('-m pip install -r', hint['install_command'])
            self.assertIn('requirements.txt', hint['install_command'])
            kit_readers.READERS = []
            self.assertIsNotNone(kit_readers.install_hint())
        finally:
            kit_readers.READERS = saved
        if kit_readers.available_readers():
            self.assertIsNone(kit_readers.install_hint())


class InitiativeAnswers(unittest.TestCase):
    def test_bare_and_phrased_numbers_answer_initiative(self):
        for said, total in (('17', 17), ('I rolled a 17.', 17), ('I rolled a 17 for initiative.', 17),
                            ('Initiative 12', 12)):
            self.assertEqual(kit_rolls.initiative_answer(said), total, said)

    def test_a_number_in_an_unrelated_line_is_not_initiative(self):
        self.assertIsNone(kit_rolls.initiative_answer('I take 3 steps back toward the door.'))


if __name__ == '__main__':
    unittest.main()
