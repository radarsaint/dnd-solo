"""Kit-first loop, step 3 (docs/rebuild/KIT_FIRST_LOOP.md): the Python reads her answer and shows
her its picture.

At the table: Kit said the player went down the stair; did the tools put him there?
What a good DM does: glances at her screen to see it caught up, and fixes it if it did not.
Who owns it: Kit; the tools read back what they recorded, and follow her correction.
"""
import json
import tempfile
import unittest
from pathlib import Path

from runtime import kit_agent
from runtime.kit_agent import KitChatBridge, RoomAdjudicator
from runtime.state_context import Runtime
from test_kit_agent import FIXTURE


class TheToolsReadBackHerLastTurn(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runtime = Runtime(Path(temp.name) / 'kit.sqlite')
        self.addCleanup(self.runtime.close)
        self.runtime.initialize(json.loads(FIXTURE.read_text()), 'area_06c')
        self.bridge = KitChatBridge(self.runtime, RoomAdjudicator(perception=0, insight=0, roll=lambda: 10))

    def play(self, line, turn_id, said='Kit: The room waits.'):
        packet = self.bridge.prepare(line, turn_id, one_pass=True)
        self.bridge.complete(turn_id, {'decision': {'note': 'test turn'}, 'performance': {
            'segments': [{'speaker': 'Kit', 'text': said.split(': ', 1)[1]}]}})
        return packet

    def test_no_readback_before_her_first_turn(self):
        self.assertIsNone(kit_agent.last_turn_readback(self.runtime))

    def test_a_quiet_turn_reads_back_where_he_still_is(self):
        self.play('I wait and listen.', 't1')
        line = kit_agent.last_turn_readback(self.runtime)
        self.assertIn('Last turn, your tools recorded', line)
        self.assertIn('they are still in', line)
        packet = self.bridge.prepare('I keep waiting.', 't2', one_pass=True)
        self.assertIn(line, packet['first_try'][:2])  # right after his words, before anything else

    def test_a_roll_she_calls_is_read_back(self):
        self.bridge.prepare('I search the card table.', 't1', one_pass=True)
        roll = {'skill': 'investigation', 'mode': 'normal', 'cause': {'kind': 'item', 'ref': 'none', 'roots': []}}
        self.bridge.complete('t1', {'decision': {'note': 'a search', 'roll_call': roll}, 'performance': {
            'segments': [{'speaker': 'Kit', 'text': 'Roll me Investigation.'}]}})
        self.assertIn('investigation roll is waiting on them', kit_agent.last_turn_readback(self.runtime))

    def test_a_roll_the_tools_resolved_after_her_turn_is_read_back_as_spent(self):
        # Book A bench: her prepared outcome for a failed search was used, and nothing told her the
        # roll was spent; a stray later number read to her as the roll she was owed.
        self.bridge.prepare('I search the card table.', 't1', one_pass=True)
        roll = {'skill': 'investigation', 'mode': 'normal', 'dc': 15,
                'cause': {'kind': 'item', 'ref': 'none', 'roots': []},
                'outcomes': {'pass': 'Kit: Under the table you find a scratch in the wood.',
                             'fail': 'Kit: You find nothing under the table.'}}
        self.bridge.complete('t1', {'decision': {'note': 'a search', 'roll_call': roll}, 'performance': {
            'segments': [{'speaker': 'Kit', 'text': 'Roll me Investigation.'}]}})
        rolled = self.bridge.prepare('6', 't2', one_pass=True)
        self.bridge.complete('t2', {'decision': {'note': 'his roll'}, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'You find nothing under the table.'}]}})
        line = kit_agent.last_turn_readback(self.runtime)
        self.assertIn('they rolled investigation for 6 against DC 15 and failed, so that roll is spent', line)
        self.assertNotIn('waiting on them', line)

if __name__ == '__main__':
    unittest.main()
