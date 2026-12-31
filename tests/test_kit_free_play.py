"""Free play (2026-12-18): a fresh host as Kit against a player who goes off the path.

At the table: the player answers a roll Kit asked for in her own words; she rules what he finds.
What a good DM does: she asked for it, so her ruling is the turn, whatever the player typed.
Who owns it: Kit. The tools record her ruling; they never drop it for their own fallback
(docs/rebuild/KIT_FIRST_LOOP.md; tests/test_kit_combat_acts_nodecl.py covers a fight).
"""
import unittest


class ALongParagraphIsPlay(unittest.TestCase):
    """A player who writes a long in-character paragraph is heard, not refused."""

    def test_a_long_message_reaches_her(self):
        import json
        import tempfile
        from pathlib import Path
        from test_kit_agent import FIXTURE
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator
        from runtime.state_context import Runtime
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        runtime = Runtime(Path(temp.name) / 'kit.sqlite')
        self.addCleanup(runtime.close)
        runtime.initialize(json.loads(FIXTURE.read_text()), 'area_06c')
        bridge = KitChatBridge(runtime, RoomAdjudicator(perception=0, insight=0, roll=lambda: 20))
        line = ('I lean on the doorframe and tell the whole story of my road here, slowly. ' * 30).strip()
        self.assertGreater(len(line), 1000)
        packet = bridge.prepare(line, 'long', one_pass=True)
        self.assertEqual(packet.get('turn_id'), 'long')


class AWayThatWontLoadIsHers(unittest.TestCase):
    """At the table: the player walked toward the next place, its page would not load, and the
    screen told him "I can't run that room yet" fifteen times. A DM with a missing page keeps
    him in the world and says so herself; the host still sees what broke."""

    def test_the_turn_is_hers_and_the_fault_goes_to_the_host(self):
        import json
        import tempfile
        from pathlib import Path
        from runtime import kit_rooms
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator
        from runtime.state_context import Runtime
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        watch = kit_rooms.read_room('tests/fixtures/rooms/watchroom.json')
        watch['areas']['stair_down']['room_link'] = {'room': str(Path(temp.name) / 'missing.json'), 'area': 'gate'}
        runtime = Runtime(Path(temp.name) / 'kit.sqlite')
        self.addCleanup(runtime.close)
        runtime.initialize(watch, watch['starting_area'])
        bridge = KitChatBridge(runtime, RoomAdjudicator(perception=0, insight=0, roll=lambda: 10))
        revision = runtime.load()[0]
        packet = bridge.prepare('I head down the stair.', 'stair', one_pass=True)
        self.assertEqual(packet.get('turn_id'), 'stair')  # her turn, not a pending ruling
        self.assertEqual(packet['host_error']['error'], 'room_unmountable')
        said = json.dumps(packet, ensure_ascii=False)
        self.assertIn('cannot load the place the stair down leads to', said)
        self.assertEqual(runtime.load()[0], revision)  # he has not moved

if __name__ == '__main__':
    unittest.main()
