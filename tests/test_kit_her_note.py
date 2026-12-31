"""Her private note is hers (a purchased starter adventure, 2026-12-30): three games drew 18 nags for
a note over 200 characters, and a note over 320 was dropped whole. One such note was where she flagged
a desync for Brendon. Up to 600 characters it stands as written; past that the first 600 are kept."""

import unittest

from runtime import kit_decision


def filled(note):
    plan = {'note': note}
    notes = kit_decision.fill(plan, 'observe', 'I look around.', False, None)
    return plan, ' '.join(map(str, notes or ()))


class HerNoteIsHers(unittest.TestCase):
    def test_a_long_working_note_stands_with_no_nag(self):
        note = 'Desync: the tools still hold the fight open though my words ended it. Flagging it. ' * 5
        plan, said = filled(note)
        self.assertEqual(plan['note'], note)
        self.assertNotIn('note', said.lower())

    def test_past_the_limit_the_first_part_is_kept_never_the_whole_dropped(self):
        plan, said = filled('A thought worth keeping. ' * 40)
        self.assertTrue(plan['note'].startswith('A thought worth keeping.'))
        self.assertLessEqual(len(plan['note']), kit_decision.NOTE_MAX_CHARS + 1)
        self.assertIn('kept the first', said)
