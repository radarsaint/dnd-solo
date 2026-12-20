"""Rejection-causing bugs from the PR 145 playtests (/workspace/kit2 logs), fixed in the latency
PR: a refused attempt no longer clears Kit's called check; an Avrae roll (with its header line or
with words in front) answers that check; simple moves are not "the DM's call"; mixed messages and
questions keep their action; out-of-combat spells and rituals resolve; resubmitting the identical
decision after a performance rejection is not "already fixed". Watchroom fixture, dice pinned."""
import unittest

from runtime import kit_agent
from runtime.kit_agent import PendingRuling
from test_kit_watchroom_stalls import Stalls
from test_kit_declared_go import bridge_her_turn_without_go, refused_unless_kit_goes


class CalledCheck(Stalls):
    def call(self, skill='investigation', target='none', turn='call'):
        packet = self.bridge.prepare('Can I make a check?', turn, one_pass=True)
        plan = self.plan_for(packet, move='ruling', table_presence='brief',
                             roll_call={'skill': skill, 'mode': 'normal', 'target': target,
                                        'cause': {'kind': 'position', 'ref': 'none', 'roots': []}})
        plan['public_brief'].update(reply_to='Can I make a check', scope='call')
        self.bridge.complete(turn, {'decision': plan, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'Give me an Investigation check.', 'reacts_to': 'Can I make a check'}]}})
        self.assertEqual(self.runtime.load()[1]['pending_check']['skill'], skill)

    def test_avrae_header_answers_the_called_check(self):
        self.call()
        result = self.resolve(self.runtime, 'Nik makes an Investigation check! 1d20 (1) + 7 = 8')
        self.assertEqual(result.kind, 'called_check')
        self.assertIn('8', result.public_event)

    def test_a_roll_with_words_in_front_answers_the_called_check(self):
        self.call()
        for line in ('Deal, 2d20kh1 (4, 5) + 4 = 9',
                     'I search the throne for seams. Investigation 1d20 (1) + 7 = 8'):
            with self.subTest(line):
                self.assertEqual(self.resolve(self.runtime, line).kind, 'called_check')

    def test_an_unlabelled_roll_inside_a_long_message_is_not_taken_as_the_answer(self):
        self.call()
        line = 'I would rather talk to the warden first and see what he wants, 1d20 (4) + 4 = 8?'
        self.assertNotEqual(self.resolve(self.runtime, line).kind, 'called_check')

    def test_her_turn_on_what_he_did_instead_closes_the_called_check(self):
        # He ignored the roll and did something else; she ruled on that. The old ask is over, so a
        # later bare number never answers a roll nobody remembers (free play, 2026-12-18).
        self.call()
        bridge_her_turn_without_go(self, self.bridge, 'I steal everything in the room.', 'smash')
        self.assertNotIn('pending_check', self.runtime.load()[1])


class SimpleActs(Stalls):
    def test_simple_moves_are_not_the_dms_call(self):
        for line in ('I hold up a light at the doorway.', 'I sweep the cobwebs off the table with my staff.',
                     'I crouch by the table.', 'I tap the chest with my staff.'):
            with self.subTest(line):
                result = self.resolve(self.runtime, line)
                self.assertEqual(result.kind, 'observe')
                self.assertIn('simple_act', result.events[0]['tags'])

    def test_hop_on_in_goes_in(self):
        self.assertEqual(self.resolve(self.runtime, 'Hop on in.').kind, 'exit')

    def test_a_risky_act_is_kits_ruling_not_a_refusal(self):
        # #150 retest 2b: an attempt on a thing in the room is an ordinary turn Kit rules.
        self.assertEqual(self.resolve(self.runtime, 'I smash the chest.').kind, 'kit_ruling')
        refused_unless_kit_goes(self, self.runtime, self.resolve, 'I steal everything in the room.')


class KitRulingIsKitsTurn(Stalls):
    """A purchased-book playtest: the engine's prompt for a ruling ("How are you doing that, and what are you
    using?") was printed above Kit's narration of the act. The engine decided nothing: the
    turn is hers."""

    def test_the_prompt_is_not_printed_over_kits_narration(self):
        packet = self.bridge.prepare('I smash the chest.', 'smash', one_pass=True)
        self.assertEqual(packet['input']['public']['action_kind'], 'kit_ruling')
        text = 'You bring your heel down on the lid. The wood groans but holds.'
        result = self.bridge.complete('smash', {'decision': self.plan_for(packet), 'performance': {'segments': [
            {'speaker': 'Kit', 'text': text}]}})
        self.assertNotIn('How are you doing that', result['spoken'])
        self.assertTrue(result['spoken'].startswith(f'Kit: {text}'), result['spoken'])


class QuotedSpeechIsInTheScene(Stalls):
    """A purchased-book playtest: '"What does the book say, Captain?"' was filed as table talk
    to Kit, and the captain's answer was refused because no NPC heard it. Words in quotation
    marks are the PC speaking in the scene, however they are phrased."""

    def test_a_quoted_question_to_someone_present_is_not_table_talk(self):
        self.go_in()
        for i, line in enumerate(('"What does the book say, warden?"',
                                  '“Do I need a pass to go down, warden?”')):
            with self.subTest(line):
                packet = self.bridge.prepare(line, f'q{i}', one_pass=True)
                public = packet['input']['public']
                self.assertFalse(public['accepted_public_event'].startswith(kit_agent.TABLE_TALK_PREFIX), public)
                self.assertIn('story_brief', packet['input']['private'])
                self.bridge.abandon(f'q{i}')

    def test_an_unquoted_rules_question_is_still_table_talk(self):
        packet = self.bridge.prepare('Do I need to roll for that?', 'r', one_pass=True)
        self.assertTrue(packet['input']['public']['accepted_public_event'].startswith(kit_agent.TABLE_TALK_PREFIX))


class MixedMessages(Stalls):
    def test_talk_act_and_question_keep_the_act(self):
        for line in ('Matching set, never good. I back up to the door and look over the chest. Does it look trapped?',
                     'I look over the chest and the ledger. Do either look valuable?'):
            with self.subTest(line):
                result = self.resolve(self.runtime, line)
                self.assertEqual(result.kind, 'observe')
                self.assertNotIn('You declare', result.public_event)

    def test_a_simple_act_with_a_question(self):
        result = self.resolve(self.runtime, 'I tap the chest. Is it hollow?')
        self.assertIn('simple_act', result.events[0]['tags'])

    def test_a_check_question_with_an_act_is_still_a_check_request(self):
        self.assertEqual(self.resolve(self.runtime, 'Hmm. I crouch by the table. Could I roll Perception?').kind,
                         'check_request')

    def test_a_bare_question_and_speech_stay_speech(self):
        for line in ("What's on the table?", 'I ask the warden what he is guarding. "Long night?"'):
            with self.subTest(line):
                self.assertEqual(self.resolve(self.runtime, line).kind, 'social')


class Spells(Stalls):
    def test_detect_magic_as_a_ritual_is_cast_and_takes_ten_minutes(self):
        result = self.resolve(self.runtime, 'I sit by the door and cast Detect Magic as a ritual.')
        self.assertEqual(result.kind, 'spell_cast')
        self.assertIn('ritual', result.events[0]['tags'])
        time = [e for e in result.events if e['type'] == 'advance_time']
        self.assertEqual(time[0]['seconds'], 600)
        before = self.runtime.load()[1]['elapsed_seconds']
        revision, _ = self.runtime.load()
        self.runtime.commit('ritual', revision, list(result.events))
        self.assertEqual(self.runtime.load()[1]['elapsed_seconds'], before + 600)

    def test_a_plain_spell_out_of_combat_takes_no_extra_time(self):
        result = self.resolve(self.runtime, 'I cast light on my staff.')
        self.assertEqual(result.kind, 'spell_cast')
        self.assertFalse([e for e in result.events if e['type'] == 'advance_time'])


class ResubmitSameDecision(Stalls):
    def test_the_identical_decision_resubmitted_after_a_performance_rejection_commits(self):
        import copy
        from runtime.state_context import InvalidChange, encode
        packet = self.bridge.prepare('Can I make a check?', 'r', one_pass=True)
        plan = self.plan_for(packet, move='ruling', table_presence='brief')
        plan['public_brief'].update(reply_to='Can I make a check', scope='call')
        plan.pop('observed_event', None)
        plan.pop('detail', None)  # what a host leaves out; the engine fills both in
        sent = copy.deepcopy(plan)
        from kit_policy import RULES_MISS
        with self.assertRaises(InvalidChange):  # a mechanics miss: the decision is saved, the narration is not
            self.bridge.complete('r', {'decision': plan, 'performance': RULES_MISS})
        stored = self.runtime.pending_kit_turn('r')['plan']
        self.assertNotEqual(encode(stored), encode(sent))  # the engine filled things in
        result = self.bridge.complete('r', {'decision': copy.deepcopy(sent), 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'No roll needed: you hear him humming plainly from here.',
             'reacts_to': 'Can I make a check'}]}})
        self.assertTrue(result['spoken'])

    def test_her_retry_stands_and_a_garbled_field_is_set_aside(self):
        from runtime.state_context import InvalidChange
        from kit_policy import RULES_MISS
        packet = self.bridge.prepare('Can I make a check?', 'c', one_pass=True)
        plan = self.plan_for(packet, move='ruling', table_presence='brief')
        plan['public_brief'].update(reply_to='Can I make a check', scope='call')
        with self.assertRaises(InvalidChange):
            self.bridge.complete('c', {'decision': dict(plan), 'performance': RULES_MISS})
        # Kit-first loop: her retry stands whole (#129's second rejection never returns: a garbled
        # bookkeeping field is set aside with a note).
        result = self.bridge.complete('c', {'decision': {**plan, 'claims': [{'about': 'x'}]}, 'performance': {
            'segments': [{'speaker': 'Kit', 'text': 'No roll needed.', 'reacts_to': 'Can I make a check'}]}})
        self.assertRegex(' '.join(result.get('notes') or []), 'claims .*your turn counts')
        self.assertNotIn('claims', self.runtime.committed_kit_turn('c')['trace'])

    def test_a_reveal_she_withdraws_on_the_retry_is_gone(self):
        # Book A bench, 2026-12-19: the tools refused her reveal, she took it back, and the reveal
        # from her first send was carried into every retry: five refusals, then a hang.
        from runtime.state_context import InvalidChange
        packet = self.bridge.prepare('I search the room.', 'r', one_pass=True)
        plan = self.plan_for(packet, move='ruling', table_presence='brief')
        plan['public_brief'].update(reply_to='I search the room', scope='call')
        speech = {'segments': [{'speaker': 'Kit', 'text': 'Nothing turns up.', 'reacts_to': 'I search the room'}]}
        with self.assertRaises(InvalidChange):
            self.bridge.complete('r', {'decision': {**plan, 'reveals': [{'secret': 'no_such', 'how': 'found'}]},
                                       'performance': speech})
        result = self.bridge.complete('r', {'decision': plan, 'performance': speech})
        self.assertTrue(result['spoken'])
        self.assertNotIn('reveals', self.runtime.committed_kit_turn('r')['trace'])


if __name__ == '__main__':
    unittest.main()
