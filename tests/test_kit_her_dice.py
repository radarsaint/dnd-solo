"""Dice Kit rolls herself (decision.roll; runtime/kit_dice.py; her toolset row 3).

At the table: a DM decides when a roll matters and rolls it (a goblin's Stealth, a random
encounter, whether the rope holds); Kit had no way to roll. What a good DM does: rolls
honestly behind the screen and decides what it means. Who owns it: Kit decides to roll and
what follows; the tools roll honestly, log it, and commit nothing."""
import random
import unittest

from runtime import kit_dice
from runtime.kit_agent import KitChatBridge, RoomAdjudicator
from runtime.state_context import InvalidChange


def seeded(seed):
    """The same honest dice every run: a seeded source the adjudicator takes, like roll=/npc_roll=."""
    source = random.Random(seed)
    return lambda sides: source.randint(1, sides)


def dice_bridge(test, seed=13):
    from test_kit_pending_rulings import crypt_bridge
    runtime, bridge = crypt_bridge(test, start='nave')
    return runtime, KitChatBridge(runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 1,
                                                           kit_dice=seeded(seed), source=runtime.source()))


class TheDice(unittest.TestCase):
    def test_totals_are_the_dice_plus_the_bonus(self):
        expect = random.Random(5)
        first, second = expect.randint(1, 20), expect.randint(1, 20)
        told = kit_dice.roll([{'dice': '2d20kh1+3', 'for': 'a stealthy thing'}], seeded(5))
        self.assertEqual(told[0]['rolled'], [first, second])
        self.assertEqual(told[0]['kept'], [max(first, second)])
        self.assertEqual(told[0]['total'], max(first, second) + 3)
        self.assertTrue(told[0]['in_words'].startswith('For a stealthy thing: 2d20kh1+3 rolled'))

    def test_bad_dice_are_refused_plainly(self):
        for bad in ('1d20+', 'roll a d20', '50d6', '1d1', '2d20kh3', ''):
            with self.assertRaisesRegex(InvalidChange, 'What works: how many dice'):
                kit_dice.roll([{'dice': bad}], seeded(1))
        self.assertEqual(len(kit_dice.roll([{'dice': 'd6'}] * 10, seeded(1))), 10)   # a pack, attack and damage
        with self.assertRaisesRegex(InvalidChange, 'that asks for 13 rolls at once'):
            kit_dice.roll([{'dice': 'd6'}] * 13, seeded(1))


class SheRolls(unittest.TestCase):
    """decision.roll on a real turn: she is told, nothing commits, she sends her turn again."""

    def test_she_rolls_nothing_commits_and_the_turn_then_completes(self):
        runtime, bridge = dice_bridge(self, seed=13)
        bridge.prepare('I look around the nave.', 'd', one_pass=True)
        before = runtime.load()[0]
        expect = random.Random(13)
        stealth, encounter = expect.randint(1, 20), expect.randint(1, 6)
        told = bridge.complete('d', {'decision': {'roll': [{'dice': '1d20+2', 'for': "the goblins' Stealth"},
                                                           {'dice': 'd6', 'for': 'a wandering monster'}]},
                                     'performance': {'segments': [{'speaker': 'Narrator', 'text': 'x'}]}})
        self.assertEqual(told['stage'], 'rolled')
        self.assertFalse(told['committed'])
        rolls = told['for_kit_only']['rolls']
        self.assertEqual([r['rolled'] for r in rolls], [[stealth], [encounter]])
        self.assertEqual([r['total'] for r in rolls], [stealth + 2, encounter])
        self.assertEqual(rolls[0]['in_words'],
                         f"For the goblins' Stealth: 1d20+2 rolled {stealth}, plus 2: total {stealth + 2}.")
        self.assertIn('without roll', told['next_step'])
        self.assertEqual(runtime.load()[0], before, 'nothing committed')
        self.assertIsNotNone(runtime.pending_kit_turn('d'), 'her turn still waits')
        # Logged for a later review, beside the turn's timing, never in the ledger.
        self.assertEqual(runtime.kit_timing('d')['her_rolls'],
                         [{'for': "the goblins' Stealth", 'dice': '1d20+2', 'rolled': [stealth], 'modifier': 2,
                           'total': stealth + 2},
                          {'for': 'a wandering monster', 'dice': 'd6', 'rolled': [encounter], 'modifier': 0,
                           'total': encounter}])
        done = bridge.complete('d', {'decision': {},
                                     'performance': {'segments': [{'speaker': 'Narrator',
                                                                   'text': 'Dust hangs in the still air of the nave.'}]}})
        self.assertNotEqual(done.get('stage'), 'rolled')
        self.assertFalse(done.get('engine_line'), 'her own line stood')
        self.assertIn('d', runtime.committed_kit_turn_ids(), 'the turn completed')
        self.assertIn('Dust hangs in the still air', str(done))
        self.assertGreater(runtime.load()[0], before)

    def test_bad_dice_on_a_turn_are_refused_and_nothing_is_logged(self):
        runtime, bridge = dice_bridge(self)
        bridge.prepare('I look around the nave.', 'e', one_pass=True)
        with self.assertRaisesRegex(InvalidChange, r'"1d20\+\+2" is not dice the tools can read\. What works'):
            bridge.complete('e', {'decision': {'roll': [{'dice': '1d20++2', 'for': 'x'}]},
                                  'performance': {'segments': []}})
        self.assertNotIn('her_rolls', runtime.kit_timing('e') or {})
        self.assertIsNotNone(runtime.pending_kit_turn('e'), 'her turn still waits')

    def test_she_can_look_up_and_roll_at_once(self):
        runtime, bridge = dice_bridge(self)
        bridge.prepare('I look around the nave.', 'f', one_pass=True)
        told = bridge.complete('f', {'decision': {'look_up': ['hidden 1'], 'roll': [{'dice': '1d20+1'}]},
                                     'performance': {'segments': []}})
        self.assertEqual(told['stage'], 'looked_up_and_rolled')
        self.assertIn('ghoul', told['for_kit_only']['hidden 1'].casefold())
        self.assertEqual(len(told['for_kit_only']['rolls']), 1)
        self.assertIsNotNone(runtime.pending_kit_turn('f'))


if __name__ == '__main__':
    unittest.main()
