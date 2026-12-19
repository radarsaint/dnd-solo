"""Path counts: measure before fixing. Every player line records which path in prepare answered
it, and a committed Kit turn records whose voice reached the player. tools/kit_paths.py reads the
counts from saved games without reading any spoken text. Synthetic carcass room; dice pinned."""
import sys
import unittest
from pathlib import Path

from runtime.kit_agent import KitChatBridge, PerformanceRejected
from test_kit_agent import RecordingModel
from test_kit_monster_initiative import Room

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kit_paths  # noqa: E402


class PathCounts(unittest.TestCase):
    def turn(self, narration):
        room = Room(self)
        bridge = KitChatBridge(room.runtime, room.adjudicator)
        packet = bridge.prepare('I pry the claw open.', 't1', one_pass=True)
        plan = RecordingModel().plan(packet['input']['private'])
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        plan.update(move='world_description', focus_actor='none', handles={'target': 'claw', 'act': 'pry'})
        for key in ('objective', 'visible_cue', 'player_opening'):
            plan['public_brief'].pop(key, None)
        plan['public_brief']['scope'] = 'call'
        speech = {'segments': [{'speaker': 'Narrator', 'text': narration}]}
        for _ in range(2):  # an untold result comes back to her once; the same lines again stand
            try:
                bridge.complete('t1', {'decision': plan, 'performance': speech})
                break
            except PerformanceRejected as shown:
                self.assertTrue(shown.untold, shown)
        return room, room.runtime.kit_timing('t1')

    def test_a_staged_turn_records_kit_its_kind_and_her_voice(self):
        _, timing = self.turn('The stiff grey limb shifts under your hands and the carcass rocks with it. '
                              'Two giant centipedes boil out from under it, mandibles clicking. Roll initiative.')
        self.assertEqual(timing['answered_by'], 'kit')
        self.assertTrue(timing['kind'])
        self.assertEqual(timing['voice'], 'kit')

    def test_an_outcome_she_left_untold_twice_is_counted_not_said_for_her(self):
        _, timing = self.turn('You kneel by the grey claw. Roll initiative.')
        self.assertEqual(timing['voice'], 'kit_untold')

    def test_an_act_kit_rules_on_is_not_recorded_as_speech(self):
        # One voice / honest notes: prying a claw is an act, not the PC speaking to the room.
        room, _ = self.turn('The stiff grey limb shifts under your hands and the carcass rocks with it. '
                            'Two giant centipedes boil out from under it, mandibles clicking. Roll initiative.')
        event = room.runtime.recent_kit_turns(1)[0]['public_event']
        self.assertNotIn('speak to the room', event)
        self.assertIn("They act; what happens is Kit's call.", event)

    def test_the_tool_counts_a_save_without_reading_its_text(self):
        room, _ = self.turn('You kneel by the grey claw. Roll initiative.')
        save = next(Path(row[2]) for row in room.runtime.db.execute('PRAGMA database_list') if row[2])
        totals = kit_paths.counts([save])
        self.assertEqual((totals['games'], totals['answered_by']['kit'], totals['voice']['kit_untold']),
                         (1, 1, 1))
        self.assertIn('answered_by:', kit_paths.report(totals))


if __name__ == '__main__':
    unittest.main()
