"""Free play (2026-12-18): a fresh host as Kit against a player who goes off the path.

At the table: the player answers a roll Kit asked for in her own words; she rules what he finds.
What a good DM does: she asked for it, so her ruling is the turn, whatever the player typed.
Who owns it: Kit. The tools record her ruling; they never drop it for their own fallback, and a
secret she reveals is the thing revealed, not one sentence of the book's text about it.
"""
import unittest

from runtime import kit_agent, kit_secrets


def _offer(field='combat_acts'):
    return {'acts': {field: {'fallback': {'message': 'This needs the DM\'s call. No turn was committed.',
                                          'attempt': True}}}}


class HerRulingStandsOutOfAFight(unittest.TestCase):
    def test_out_of_a_fight_the_fallback_never_overrides_her(self):
        plan = {'player_move': {'kind': 'look'}, 'reveals': [{'secret': 's', 'how': 'judged', 'why': 'a b c d'}]}
        self.assertIsNone(kit_agent.mains_if_undeclared(_offer(), plan, in_fight=False))

    def test_even_with_nothing_declared_out_of_a_fight(self):
        self.assertIsNone(kit_agent.mains_if_undeclared(_offer(), {'player_move': {'kind': 'look'}},
                                                        in_fight=False))

    def test_in_a_fight_an_undeclared_message_is_still_mains(self):
        exc = kit_agent.mains_if_undeclared(_offer(), {'player_move': {'kind': 'look'}}, in_fight=True)
        self.assertIsInstance(exc, kit_agent.PendingRuling)


def _source():
    return {
        '_module_map': {'book': {'secrets': {'bright_ring': {}, 'loose_stone': {}}}},
        'claims': {'bright_ring': {'fact': 'f2'}, 'loose_stone': {'fact': 'f5'}},
        'facts': {
            'f1': {'area': 'hall', 'visible': False, 'text': 'A brass ring hangs from the warden\u2019s belt.'},
            'f2': {'area': 'hall', 'visible': False, 'text': 'The brass ring on the warden\u2019s belt is newly polished.'},
            'f3': {'area': 'hall', 'visible': False, 'text': 'The warden fears the reeve.'},
            'f4': {'area': 'yard', 'visible': False, 'text': 'A brass ring lies on a belt in the mud.'},
            'f5': {'area': 'hall', 'visible': False, 'text': 'A loose stone hides a brass ring on a belt.'},
            'f6': {'area': 'hall', 'visible': True, 'text': 'A brass ring and belt hang on a peg, in plain view.'},
        },
    }


class ARevealRevealsTheThing(unittest.TestCase):
    def test_a_sibling_line_about_the_same_thing_belongs_to_the_secret(self):
        owners = kit_secrets.fact_owners(_source())
        self.assertEqual(owners.get('f1'), 'bright_ring')

    def test_unrelated_lines_other_places_and_other_secrets_are_not_taken(self):
        owners = kit_secrets.fact_owners(_source())
        self.assertNotIn('f3', owners)                 # a different subject
        self.assertNotIn('f4', owners)                 # another place
        self.assertEqual(owners.get('f5'), 'loose_stone')  # another secret's own fact stays its own
        self.assertNotIn('f6', owners)                 # not hidden

    def test_her_reveal_frees_its_sibling_lines(self):
        source = _source()
        item = {'secret': 'bright_ring', 'how': 'judged', 'why': 'he searched the hall carefully'}
        real = kit_secrets.reveal_events
        kit_secrets.reveal_events = lambda *a, **k: [{'type': 'secret_revealed'}]
        try:
            freed = kit_secrets.facts_revealed(source, {}, [item])
        finally:
            kit_secrets.reveal_events = real
        self.assertEqual(sorted(freed), ['f1', 'f2'])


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
