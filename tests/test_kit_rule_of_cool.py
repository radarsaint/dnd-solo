"""A natural 20 is the best moment at any table (Brendon, 2026-12-30: "make a bigger deal about it ...
rule of cool"). The ledger keeps DCs, totals and modifiers off the table; it never refuses a natural
20 or a natural 1, and her screen marks a natural 20 as a moment to make big."""

import unittest

from runtime import kit_dice, kit_guards
from runtime.kit_agent import NATURAL_20_LINE
from runtime.state_context import InvalidChange
from test_kit_go_into import GoInto


def said(text):
    return [{'speaker': 'Narrator', 'text': text}]


class TheLedgerLetsTheMomentThrough(unittest.TestCase):
    def test_a_natural_20_and_a_natural_1_can_be_said(self):
        kit_guards.check_public_numbers(said('Natural 20! The arrow takes the candle flame clean out.'))
        kit_guards.check_public_numbers(said('A nat 1. Your boot finds the one loose stone.'))

    def test_the_numbers_themselves_still_stay_in_the_ledger(self):
        for line in ('That is a DC 15 check.', 'Roll 1d20+4 for it.', 'Roll a d20 + 5.', 'It does 2d6.'):
            with self.subTest(line=line), self.assertRaises(InvalidChange):
                kit_guards.check_public_numbers(said(line))


    def test_naming_the_die_is_how_a_dm_teaches_the_roll(self):
        # kf3: refused once in every game; the die is not the math.
        kit_guards.check_public_numbers(said('Roll a d20 for Perception and tell me the total.'))
        kit_guards.check_public_numbers(said("Grab a d20: that's your Stealth roll."))


class HerDiceSayIt(unittest.TestCase):
    def test_her_own_d20_names_a_natural_20(self):
        told = kit_dice.roll({'dice': '1d20+3', 'for': "the wolf's bite"}, die=lambda sides: 20)
        self.assertIn('(a natural 20!)', told[0]['in_words'])

    def test_a_middling_face_says_nothing_extra(self):
        told = kit_dice.roll({'dice': '1d20+3'}, die=lambda sides: 11)
        self.assertNotIn('natural', told[0]['in_words'])


class HerScreenMarksTheMoment(GoInto):
    def test_a_natural_20_reported_by_the_player_reaches_her_card(self):
        bridge = self.bridge()
        packet = bridge.prepare('Nat 20! I vault the fence and land running.', one_pass=True)
        self.assertIn(NATURAL_20_LINE, packet['first_try'])

    def test_an_ordinary_line_does_not(self):
        bridge = self.bridge()
        packet = bridge.prepare('I vault the fence.', one_pass=True)
        self.assertNotIn(NATURAL_20_LINE, packet['first_try'])
