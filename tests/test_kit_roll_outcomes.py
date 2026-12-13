"""Kit tells the roll. A check Kit calls can carry roll_call.outcomes: her own line for a pass and
for a fail, written when she calls it. The roll still settles in one light commit with no model
call, and the player hears Kit's line, not an engine report (a purchased-book playtest: calming a
frightened creature with Animal Handling came back as "The animal handling check doesn't turn
anything up."). Her lines face the same secrecy as her narration when she writes them.
Watchroom fixture, dice pinned."""
import unittest

from runtime.state_context import InvalidChange
from test_kit_watchroom_stalls import Stalls

PASS = 'The ledger pages are dog-eared at one place, and the warden keeps glancing back at it.'
FAIL = 'Nothing on the table stands out from the clutter of wax stubs and ink.'


class KitTellsTheRoll(Stalls):
    def call(self, outcomes, turn='call'):
        packet = self.bridge.prepare('Can I make a check?', turn, one_pass=True)
        roll_call = {'skill': 'investigation', 'mode': 'normal', 'target': 'none', 'dc': 12,
                     'cause': {'kind': 'position', 'ref': 'none', 'roots': []}}
        if outcomes is not None:
            roll_call['outcomes'] = outcomes
        plan = self.plan_for(packet, move='ruling', table_presence='brief', roll_call=roll_call)
        plan['public_brief'].update(reply_to='Can I make a check', scope='call')
        self.bridge.complete(turn, {'decision': plan, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'Give me an Investigation check.', 'reacts_to': 'Can I make a check'}]}})

    def test_a_failed_roll_is_told_in_kits_line(self):
        self.call({'pass': PASS, 'fail': FAIL})
        answered = self.bridge.prepare('8', one_pass=True)
        self.assertEqual(answered['stage'], 'prepared_committed')
        self.assertEqual(answered['check_outcome'], {'result': 'fail'})
        self.assertTrue(answered['spoken'].startswith(f'Kit: {FAIL}'), answered['spoken'])
        self.assertNotIn("doesn't turn anything up", answered['spoken'])

    def test_a_passed_roll_is_told_in_kits_line(self):
        self.call({'pass': PASS, 'fail': FAIL})
        answered = self.bridge.prepare('18', one_pass=True)
        self.assertEqual(answered['check_outcome'], {'result': 'pass'})
        self.assertTrue(answered['spoken'].startswith(f'Kit: {PASS}'), answered['spoken'])

    def test_a_pass_that_names_no_secret_is_only_her_line(self):
        # A long purchased-book run: the engine tacked the room's first find row onto passed
        # rolls, past the secrets gate; two different skills returned the same hidden fact.
        self.call({'pass': PASS, 'fail': FAIL})
        answered = self.bridge.prepare('18', one_pass=True)
        self.assertEqual(answered['spoken'].split('\n')[0], f'Kit: {PASS}')

    def test_without_outcomes_the_roll_comes_back_to_her(self):
        # No stand-in: with no lines prepared, the roll is a turn Kit narrates, never an engine
        # report ("The investigation check comes up." plus a room fact) in front of the screen.
        self.call(None)
        self.assertIsNone(self.runtime.load()[1].get('prepared_roll'))
        answered = self.bridge.prepare('8', one_pass=True)
        self.assertNotEqual(answered.get('stage'), 'prepared_committed')
        self.assertNotIn("doesn't turn anything up", str(answered.get('spoken') or ''))
        self.assertNotIn('check comes up', str(answered.get('spoken') or ''))

    def test_outcomes_need_both_lines(self):
        with self.assertRaises(InvalidChange):
            self.call({'pass': PASS, 'fail': ''})
        self.assertIsNone(self.runtime.load()[1].get('pending_check'))

    def test_an_outcome_line_faces_the_secrecy_checks(self):
        # An engine label in a line spoken later is refused now, as in her narration.
        with self.assertRaises(InvalidChange):
            self.call({'pass': PASS, 'fail': 'Table talk to Kit: nothing.'})
        self.assertIsNone(self.runtime.load()[1].get('pending_check'))


if __name__ == '__main__':
    unittest.main()
