"""Kit tells the roll. A check Kit calls can carry roll_call.outcomes: her own line for a pass and
for a fail, written when she calls it. Kit-first loop: the player's number is the tools' reading,
shown on her screen with her prepared line; her roll_answer rules it and the player hears Kit's
line, not an engine report (a purchased-book playtest: calming a
frightened creature with Animal Handling came back as "The animal handling check doesn't turn
anything up."). Her lines face the same secrecy as her narration when she writes them.
Watchroom fixture, dice pinned."""
import json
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

    def answer(self, total, line, roll_answer=None):
        """He types the number; the tools read it on her screen; she answers and tells it."""
        packet = self.bridge.prepare(total, one_pass=True)
        self.assertNotIn('spoken', packet)  # nothing reaches the player before Kit
        reading = next(l for l in packet['first_try'] if l.startswith('They typed'))
        plan = self.plan_for(packet, move='ruling', table_presence='brief')
        plan['public_brief'].update(reply_to=total, scope='call')
        if roll_answer:
            plan['roll_answer'] = roll_answer
        done = self.bridge.complete(packet['turn_id'], {'decision': plan, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': line, 'reacts_to': total}]}})
        return reading, done

    def test_a_failed_roll_is_told_in_kits_line(self):
        self.call({'pass': PASS, 'fail': FAIL})
        reading, done = self.answer('8', FAIL)
        self.assertIn('Against DC 12 that fails; your prepared line for it: "%s"' % FAIL, reading)
        self.assertTrue(done['spoken'].startswith(f'Kit: {FAIL}'), done['spoken'])
        self.assertNotIn("doesn't turn anything up", done['spoken'])
        self.assertIsNone(self.runtime.load()[1].get('pending_check'))  # the roll is spent

    def test_a_passed_roll_is_told_in_kits_line(self):
        self.call({'pass': PASS, 'fail': FAIL})
        reading, done = self.answer('18', PASS, roll_answer='roll')
        self.assertIn('that passes', reading)
        self.assertTrue(done['spoken'].startswith(f'Kit: {PASS}'), done['spoken'])

    def test_a_pass_that_names_no_secret_is_only_her_line(self):
        # A long purchased-book run: the engine tacked the room's first find row onto passed
        # rolls, past the secrets gate; two different skills returned the same hidden fact.
        self.call({'pass': PASS, 'fail': FAIL})
        _, done = self.answer('18', PASS)
        self.assertEqual(done['spoken'].split('\n')[0], f'Kit: {PASS}')
        self.assertFalse(self.runtime.load()[1].get('claims', {}).get('learned'))

    def test_not_a_roll_keeps_the_check_waiting(self):
        # Book A bench, 2026-12-19: a stray number became a ruling without her. Now it is hers.
        self.call({'pass': PASS, 'fail': FAIL})
        _, done = self.answer('12', 'Hold that thought: roll the Investigation when you are ready.',
                              roll_answer='not_a_roll')
        self.assertEqual(self.runtime.load()[1]['pending_check']['skill'], 'investigation')
        self.assertTrue(self.runtime.load()[1].get('prepared_roll'))

    def test_a_number_inside_other_words_is_not_taken_as_a_roll_unless_she_says(self):
        self.call({'pass': PASS, 'fail': FAIL})
        reading, _ = self.answer('I count 12 candles on the shelf', 'Twelve, and one burnt to the nub.')
        self.assertIn('not sure', reading)
        self.assertEqual(self.runtime.load()[1]['pending_check']['skill'], 'investigation')

    def test_without_outcomes_the_roll_comes_back_to_her(self):
        # No stand-in: with no lines prepared, the roll is a turn Kit narrates, never an engine
        # report ("The investigation check comes up." plus a room fact) in front of the screen.
        self.call(None)
        self.assertIsNone(self.runtime.load()[1].get('prepared_roll'))
        answered = self.bridge.prepare('8', one_pass=True)
        self.assertNotIn('spoken', answered)
        self.assertNotIn("doesn't turn anything up", str(answered.get('spoken') or ''))
        self.assertNotIn('check comes up', str(answered.get('spoken') or ''))

    def test_outcomes_need_both_lines(self):
        with self.assertRaises(InvalidChange):
            self.call({'pass': PASS, 'fail': ''})
        self.assertIsNone(self.runtime.load()[1].get('pending_check'))

    def test_an_outcome_line_is_her_note_and_her_telling_faces_the_checks(self):
        # Kit-first loop: her prepared lines are notes the tools show her with his number; they
        # never reach the player, so the call stands. What she says on the roll faces the checks.
        self.call({'pass': PASS, 'fail': 'Table talk to Kit: nothing.'})
        self.assertTrue(self.runtime.load()[1].get('pending_check'))
        packet = self.bridge.prepare('4', one_pass=True)
        with self.assertRaises(InvalidChange):
            self.bridge.complete(packet['turn_id'], {'decision': {'roll_answer': 'roll'}, 'performance': {
                'segments': [{'speaker': 'Kit', 'text': 'Table talk to Kit: nothing.'}]}})


    def test_a_cause_the_tools_read_as_not_in_force_is_a_note_and_her_call_stands(self):
        # Book A bench, 2026-12-20: Kit gave Stealth disadvantage for worn chain mail; the sheet
        # listed it only as gear, so the tools refused the call ("not held or equipped"). Whether
        # a cause is in force is the tools' reading; her ruling stands with the note.
        packet = self.bridge.prepare('Can I make a check?', 'call', one_pass=True)
        roll_call = {'skill': 'stealth', 'mode': 'disadvantage', 'target': 'none', 'dc': 12,
                     'cause': {'kind': 'item', 'ref': 'chain mail', 'roots': []}}
        plan = self.plan_for(packet, move='ruling', table_presence='brief', roll_call=roll_call)
        plan['public_brief'].update(reply_to='Can I make a check', scope='call')
        done = self.bridge.complete('call', {'decision': plan, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'Stealth, at disadvantage in that mail.', 'reacts_to': 'Can I make a check'}]}})
        self.assertIn('not held or equipped', json.dumps(done))
        self.assertEqual(self.runtime.load()[1]['pending_check']['skill'], 'stealth')  # the call stands

if __name__ == '__main__':
    unittest.main()
