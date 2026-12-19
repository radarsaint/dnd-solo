"""A pending ruling never crashes a turn (Nagatha's #97 re-review, p2b.py: 'I peer down the
stair into the hall.' fell through every route to the physical-ruling refusal and raised out of
the bridge). Two halves: a look or listen with no physical verb is never a physical ruling, in
any room; and the bridge has one host-safe entry, try_prepare, that turns any pending ruling
into a structured result (the CLI uses it). Rooms: the from-scratch crypt fixture and the
carcass room. No model; dice pinned."""
import json
import tempfile
import unittest

from test_kit_agent import RecordingModel
from pathlib import Path
from unittest import mock

from runtime import kit_rooms
from runtime.kit_agent import UNSUPPORTED_RULING, KitChatBridge, PendingRuling, RoomAdjudicator
from runtime.state_context import Runtime
from test_kit_monster_initiative import Room
from test_kit_declared_go import no_go_offer

ROOT = Path(__file__).resolve().parents[1]
CRYPT = ROOT / 'tests' / 'fixtures' / 'rooms' / 'crypt.json'
NIK = ROOT / 'tests' / 'fixtures' / 'characters' / 'nik.json'


def crypt_bridge(test, start='vestibule'):
    temp = tempfile.TemporaryDirectory()
    test.addCleanup(temp.cleanup)
    runtime = Runtime(Path(temp.name) / 'kit.sqlite')
    test.addCleanup(runtime.close)
    with mock.patch('runtime.state_context.secrets.token_hex', return_value=f'{7:032x}'):
        runtime.initialize(kit_rooms.check_room(json.loads(CRYPT.read_text())), start)
    runtime.set_player_sheet(json.loads(NIK.read_text()))
    return runtime, KitChatBridge(runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 1,
                                                           source=runtime.source()))


LOOKS = ('I peer down the arch into the nave.', 'I peer through the low arch.',
         'I listen at the arch.', 'I peer into the dark.', 'I listen.', 'I peer ahead.',
         'I listen down the passage for voices.')


class LooksAreNotPhysicalRulings(unittest.TestCase):
    def test_p2b_stair_peer_in_the_carcass_room(self):
        room = Room(self, start='stair')
        packet = KitChatBridge(room.runtime, room.adjudicator).prepare(
            'I peer down the stair into the hall.', 'a', one_pass=True)
        self.assertEqual(room.runtime.load()[1]['area'], 'stair')  # a look, not a move
        self.assertNotIn(UNSUPPORTED_RULING, json.dumps(packet))

    def test_looks_and_listens_in_a_from_scratch_crypt(self):
        for start in ('vestibule', 'nave'):
            for i, line in enumerate(LOOKS):
                with self.subTest(start=start, line=line):
                    runtime, bridge = crypt_bridge(self, start)
                    try:
                        bridge.prepare(line, f't{i}', one_pass=True)
                    except PendingRuling as exc:
                        self.fail(f'{line!r} from {start} raised a pending ruling: {exc}')
                    self.assertEqual(runtime.load()[1]['area'], start)


class TryPrepareNeverRaises(unittest.TestCase):
    @no_go_offer  # the subject is try_prepare's conversion of main's refusal
    def test_an_attempt_the_tools_cannot_settle_is_hers_to_rule(self, _):
        # Before: a canned refusal, recorded as a refused attempt. Now the DM rules it
        # (docs/rebuild/KIT_RULES_THE_TURN.md); the tools' line is a hint on her card.
        runtime, bridge = crypt_bridge(self)
        before = runtime.load()[0]
        out = bridge.try_prepare('I steal everything in the crypt.', 'j', one_pass=True)
        self.assertEqual(out['stage'], 'one_pass')
        self.assertEqual(out['turn_id'], 'j')
        self.assertNotIn('spoken', out)
        self.assertEqual(runtime.load()[0], before, 'nothing commits before she answers')
        card = '\n'.join(out['first_try'])
        self.assertIn('Nothing is decided yet: what happens is your call.', card)
        self.assertIn('This is only a suggestion', card)
        # Her ruling commits through the real complete: the turn never hangs on it.
        plan = RecordingModel().plan(out['input']['private'])
        plan.update(move='ruling', table_presence='brief', focus_actor='none')
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        plan['public_brief'].update(reply_to='none', scope='feature')
        done = bridge.complete('j', {'decision': plan, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'Everything? The crypt holds more stone than loot. What do you actually reach for?'}]}})
        self.assertTrue(done.get('committed') or done.get('revision'), done)
        self.assertGreater(runtime.load()[0], before)

    def test_a_clarifying_question_is_her_turn(self):
        # Out of a fight, what the tools cannot read is Kit's to ask in her own voice or to rule
        # past (free play, 2026-12-18), never the tools' question sent to the player.
        runtime, bridge = crypt_bridge(self)
        out = bridge.try_prepare('I roll initiative: 14.', 'i', one_pass=True)
        self.assertEqual(out['stage'], 'one_pass')
        self.assertEqual(out['turn_id'], 'i')

    def test_an_ordinary_turn_passes_through(self):
        runtime, bridge = crypt_bridge(self)
        out = bridge.try_prepare('I look around the room.', 'o', one_pass=True)
        self.assertNotEqual(out.get('stage'), 'pending_ruling')
        self.assertEqual(out['turn_id'], 'o')


if __name__ == '__main__':
    unittest.main()
