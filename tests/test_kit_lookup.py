"""Kit's look-ups (her toolset, T2; docs/rebuild/KIT_RULES_THE_TURN.md).

At the table: mid-turn, a DM flips to the module, the sheet, a stat block or her notes.
What a good DM does: checks before she commits, so what she says is right.
Who owns it: Kit asks; the tools answer at once, privately, and nothing commits. A name search
never names a hidden thing; she learns one only by asking for its handle. Synthetic crypt."""
import unittest

from runtime.state_context import InvalidChange
from test_kit_pending_rulings import crypt_bridge


class SheLooksThingsUp(unittest.TestCase):
    def ask(self, *queries):
        runtime, bridge = crypt_bridge(self, start='nave')
        bridge.prepare('I look around the nave.', 'q', one_pass=True)
        before = runtime.load()[0]
        told = bridge.complete('q', {'decision': {'look_up': list(queries)}, 'performance': {'segments': []}})
        self.assertEqual(told['stage'], 'looked_up')
        self.assertFalse(told['committed'])
        self.assertEqual(runtime.load()[0], before)
        self.assertIsNotNone(runtime.pending_kit_turn('q'), 'her turn still waits')
        return told['for_kit_only']

    def test_the_book_on_a_thing_she_can_name(self):
        told = self.ask('the sarcophagus')['the sarcophagus']
        self.assertIn('A stone sarcophagus stands in the middle of the nave', told)
        self.assertIn('A closer look: The wax seal is cracked', told)
        self.assertIn('Something is inside it', told)
        self.assertNotIn('amulet', told.casefold())

    def test_the_book_on_a_place(self):
        told = self.ask('the nave')['the nave']
        self.assertTrue(told.startswith('Crypt nave.'), told)
        self.assertIn('What anyone there can see:', told)
        self.assertNotIn('ghoul', told.casefold())

    def test_the_whole_sheet(self):
        told = self.ask('sheet')['sheet']
        self.assertIn('Nik', told)
        self.assertIn('Right now: HP 32/32', told)
        self.assertIn('Skill bonuses:', told)
        self.assertIn('arcana +10', told)

    def test_a_hidden_creatures_numbers_only_by_its_handle(self):
        told = self.ask('stats: hidden 1', 'ghoul', 'stats: ghoul')
        self.assertIn('Armor Class 12', told['stats: hidden 1'])
        self.assertIn('Claws: +4 to hit, 7 slashing damage; a DC 10 CON save or be paralyzed', told['stats: hidden 1'])
        self.assertNotIn('ghoul', told['ghoul'].casefold())
        self.assertNotIn('ghoul', told['stats: ghoul'].casefold().replace('"ghoul"', ''))

    def test_a_hidden_thing_she_names_points_to_its_handle_without_saying_what_it_is(self):
        told = self.ask('amulet')['amulet']
        self.assertIn('not something the player has found', told)
        self.assertRegex(told, r'hidden \d')

    def test_what_she_has_said_and_her_notebook(self):
        told = self.ask('said: nave', 'notebook')
        self.assertIn('not told the player anything', told['said: nave'])
        self.assertIn('no matching entries', told['notebook'])

    def test_nothing_found_says_what_works(self):
        told = self.ask('the moon')['the moon']
        self.assertIn('Nothing in the book matches "the moon"', told)
        self.assertIn('What you can look up:', told)

    def test_too_many_at_once_is_refused_plainly(self):
        runtime, bridge = crypt_bridge(self, start='nave')
        bridge.prepare('I look around the nave.', 'r', one_pass=True)
        with self.assertRaisesRegex(InvalidChange, 'up to twelve things'):
            bridge.complete('r', {'decision': {'look_up': ['sheet'] * 13}, 'performance': {'segments': []}})


class WhatSheSaid(unittest.TestCase):
    def test_said_finds_her_earlier_lines(self):
        from test_kit_agent import RecordingModel
        runtime, bridge = crypt_bridge(self, start='nave')
        packet = bridge.prepare('I look around the nave.', 'a', one_pass=True)
        plan = RecordingModel().plan(packet['input']['private'])
        bridge.complete('a', {'decision': plan, 'performance': {'segments': [
            {'speaker': 'Narrator', 'text': 'Dust hangs over the sarcophagus. What do you do?'}]}})
        bridge.prepare('I wait.', 'b', one_pass=True)
        told = bridge.complete('b', {'decision': {'look_up': ['said: sarcophagus']}, 'performance': {'segments': []}})
        self.assertIn('Dust hangs over the sarcophagus', told['for_kit_only']['said: sarcophagus'])


if __name__ == '__main__':
    unittest.main()
