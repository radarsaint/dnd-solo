"""The slim turn contract (runtime/kit_decision.py, W2-SLIM). Box 5: a small narration job.

1. Every decision key is optional: `{}` with a plain narration commits on each fixture room.
2. Every o.json example in docs/PLAY_CARD.md is accepted by the engine as written.
3. Hard refusals stay for secrecy, agency and mechanics, and a decision refusal names its field.
4. W1 audit regression: carved serpents with "jaws open" in a room with a sealed carcass commit.
5. The opening packet stays inside its budget.

Synthetic fixture rooms only."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from runtime import kit_agent
from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
from runtime.state_context import InvalidChange, Runtime
from kit_policy import MALFORMED_ROLL_CALL

ROOT = Path(__file__).resolve().parents[1]
ROOMS = ROOT / 'tests' / 'fixtures' / 'rooms'
NIK = ROOT / 'tests' / 'fixtures' / 'characters' / 'nik.json'
NARRATION = {'segments': [
    {'speaker': 'Narrator', 'text': 'Cold air moves through the place, and the light is poor.'},
    {'speaker': 'Kit', 'text': 'Where do you look first?'}]}


def card_examples():
    card = (ROOT / 'docs' / 'PLAY_CARD.md').read_text(encoding='utf-8')
    blocks = re.findall(r'```json\n(.*?)\n```', card, re.S)
    return [json.loads(block) for block in blocks if '"decision"' in block]


class Room:
    def __init__(self, test, name):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        self.started = start_session(Path(folder.name) / 'kit.sqlite', str(NIK), room=str(ROOMS / name),
                                     manifests=True)
        self.runtime = Runtime(Path(folder.name) / 'kit.sqlite')
        test.addCleanup(self.runtime.close)
        self.bridge = KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10),
                                    manifests=True)
        self.turn_id = self.started['prepared']['turn_id']

    def complete(self, output):
        return self.bridge.complete(self.turn_id, json.loads(json.dumps(output)))


class EveryKeyIsOptional(unittest.TestCase):
    def test_an_empty_decision_commits_on_every_fixture_room(self):
        for name in ('carcass.json', 'roadcamp.json', 'watchroom.json'):
            with self.subTest(room=name):
                result = Room(self, name).complete({'decision': {}, 'performance': NARRATION})
                self.assertIn('Cold air moves', result['spoken'])
                self.assertFalse(result.get('engine_line'))

    def test_the_engine_fills_the_bookkeeping(self):
        room = Room(self, 'carcass.json')
        room.complete({'decision': {'note': 'A quiet entry; let the carcass speak.'}, 'performance': NARRATION})
        trace = room.runtime.committed_kit_turn(room.turn_id)['trace']
        for key in ('goal', 'appraisal', 'move', 'public_brief', 'focus_actor', 'table_presence', 'tone',
                    'player_note', 'player_mood', 'turn_mode', 'improv_read', 'observed_event'):
            self.assertIn(key, trace, key)
        self.assertEqual(trace['improv_read']['kit_choice'], 'A quiet entry; let the carcass speak.')
        self.assertEqual((trace['move'], trace['public_brief']['scope']), ('world_description', 'feature'))


class ThePlayCardExamplesAreAccepted(unittest.TestCase):
    def test_every_example_commits_as_written(self):
        examples = card_examples()
        self.assertGreaterEqual(len(examples), 2)
        for index, example in enumerate(examples):
            for name in ('carcass.json', 'roadcamp.json', 'watchroom.json'):
                with self.subTest(example=index, room=name):
                    result = Room(self, name).complete(example)
                    self.assertTrue(result['spoken'])
                    self.assertFalse(result.get('engine_line'))


class HardChecksStay(unittest.TestCase):
    def test_a_hidden_fact_is_still_refused(self):
        room = Room(self, 'carcass.json')
        leak = {'segments': [{'speaker': 'Narrator',
                              'text': "A milky glass orb is clenched in the basilisk's claw."}]}
        with self.assertRaises(InvalidChange):
            room.complete({'decision': {}, 'performance': leak})  # one retry, naming her words
        with self.assertRaises(InvalidChange):  # nothing of hers left without the leak: no words leave
            room.complete({'decision': {}, 'performance': leak})
        self.assertNotIn('orb', json.dumps(room.runtime.recent_kit_turns()).casefold())

    def test_acting_for_the_player_is_still_refused(self):
        room = Room(self, 'carcass.json')
        pushy = {'segments': [{'speaker': 'Narrator', 'text': 'You decide to search the carcass at once.'}]}
        with self.assertRaises(InvalidChange):
            room.complete({'decision': {}, 'performance': pushy})
        with self.assertRaises(InvalidChange) as again:  # her only line acts for him: no words leave
            room.complete({'decision': {}, 'performance': pushy})
        self.assertIn('Player agency', str(again.exception))

    def test_a_decision_refusal_names_its_field_not_the_narration(self):
        room = Room(self, 'carcass.json')
        with self.assertRaises(InvalidChange) as caught:
            room.complete({'decision': {'roll_call': dict(MALFORMED_ROLL_CALL)}, 'performance': NARRATION})
        message = str(caught.exception)
        self.assertIn('Fix: change decision.roll_call', message)
        self.assertNotIn('rewrite only performance.segments', message)


class SealedFalsePositive(unittest.TestCase):
    """W1 audit, carcass turn 2: a short clause about the carved serpents ("Jaws open.") was read as
    the sealed carcass opening, filed as secrecy, and the turn became the engine line."""

    def test_carved_jaws_open_commits(self):
        room = Room(self, 'carcass.json')
        speech = {'segments': [
            {'speaker': 'Narrator', 'text': 'A basilisk lies dead across the flagstones, its hide split. '
                                            'Carved serpents coil up every pillar. Jaws open.'},
            {'speaker': 'Kit', 'text': 'Where do you look first?'}]}
        result = room.complete({'decision': {}, 'performance': speech})
        self.assertFalse(result.get('engine_line'))
        self.assertIn('Jaws open.', result['spoken'])

    def test_the_carcass_itself_opening_is_still_refused_as_mechanics(self):
        sealed = kit_agent.sealed_terms(*self._source_state())
        with self.assertRaises(InvalidChange) as caught:
            kit_agent.check_sealed('Narrator: The carcass is pried open.', sealed)
        self.assertEqual(caught.exception.kinds, {'mechanics'})
        with self.assertRaises(InvalidChange) as caught:
            kit_agent.check_sealed('Narrator: Inside, an orb glows.', sealed)
        self.assertEqual(caught.exception.kinds, {'secrecy'})

    def _source_state(self):
        room = Room(self, 'carcass.json')
        return room.runtime.source(), room.runtime.load()[1]


class PacketBudget(unittest.TestCase):
    def test_the_opening_packet_is_under_50_kb(self):
        # Raised from 30 KB (Brendon, 2026-12-13) to make room for Kit's card
        # (docs/rebuild/KIT_RULES_THE_TURN.md); later turns keep their own, tighter budget.
        for name in ('carcass.json', 'roadcamp.json', 'watchroom.json'):
            with self.subTest(room=name):
                packet = Room(self, name).started['prepared']
                size = len(json.dumps(packet, ensure_ascii=False, separators=(',', ':')).encode())
                self.assertLess(size, 50000)


if __name__ == '__main__':
    unittest.main()
