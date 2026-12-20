"""Nagatha's clean-host review of #129: a fresh host's opening still took seven attempts, because
each rejection named one problem and some messages named neither the field nor its shape.

Under the slim turn contract (runtime/kit_decision.py):

1. Bookkeeping never rejects. A malformed actor basis, player note, mirror or an unknown key is
   filled or set aside, and the accepted turn's notes name the field (with an example where the
   check has one). Keys left out are filled by the engine.
2. What the engine acts on is still refused, and every such problem comes back in one rejection
   whose Fix: names the decision fields, so a decision with several problems is fixed in one
   correction.

Watchroom fixture only (synthetic). Dice pinned; no model."""
import copy

from runtime import kit_agent
from kit_policy import MALFORMED_ROLL_CALL, assert_advised
from test_kit_opening_friction import OpeningFriction
from test_kit_watchroom_stalls import landing


class BookkeepingComesBackAsNotes(OpeningFriction):
    def accepted(self, mutate):
        turn, plan = self.opening()
        mutate(plan)
        result = self.bridge.complete(turn, {'decision': plan, 'performance': landing()})
        self.assertIn('spoken', result)
        self.assertFalse(result.get('engine_line'))
        return result, self.runtime.committed_kit_turn(turn)['trace']

    def test_a_made_up_actor_basis_is_set_by_the_engine(self):
        def mutate(plan):
            plan['improv_read']['actor_basis'] = 'made_up_basis'
        _, trace = self.accepted(mutate)
        self.assertEqual(trace['improv_read']['actor_basis'], 'none')

    def test_missing_keys_are_filled(self):
        def mutate(plan):
            del plan['tone'], plan['player_mood']
        _, trace = self.accepted(mutate)
        self.assertEqual(trace['player_mood'], {'read': 'neutral', 'cue': 'none'})
        self.assertIn(trace['tone'], ('plain',))

    def test_an_unknown_decision_key_is_ignored_with_a_note(self):
        def mutate(plan):
            plan['mood_guess'] = 'calm'
        result, trace = self.accepted(mutate)
        assert_advised(self, 'Ignored decision keys.*mood_guess', result)
        self.assertNotIn('mood_guess', trace)

    def test_player_note_problems_are_notes_and_the_note_is_dropped(self):
        for note, expected in (
                ({'note': 'x ' * 200, 'evidence_turns': ['this_turn'], 'replaces': 'none'},
                 'A player note must be 1–300 characters'),
                ({'note': 'Tests NPCs with direct questions.', 'evidence_turns': ['T99'], 'replaces': 'none'},
                 "player_note must cite.*'T99'.*\"this_turn\""),
                ({'note': 'Tests NPCs with direct questions.', 'evidence_turns': ['this_turn'], 'replaces': 'n9'},
                 "replaces an unknown note.*'n9'.*\"replaces\": \"none\"")):
            with self.subTest(expected=expected[:30]):
                self.setUp()
                result, trace = self.accepted(lambda plan: plan.__setitem__('player_note', note))
                assert_advised(self, expected, result)
                self.assertEqual(trace['player_note'], {'note': 'none', 'evidence_turns': [], 'replaces': 'none'})

    def test_mirror_how_is_a_note(self):
        def mutate(plan):
            plan['public_brief']['mirror'] = 'steady energy, standard, dry humor: ok'
        result, _ = self.accepted(mutate)
        assert_advised(self, 'mirror must say', result)


class EveryProblemAtOnce(OpeningFriction):
    def broken(self, plan):
        bad = copy.deepcopy(plan)
        bad['roll_call'] = dict(MALFORMED_ROLL_CALL)
        bad['pc_state'] = {'held': 'staff', 'equipped': [], 'active': [], 'why': 'He said he holds it up.'}
        bad['public_brief']['kit_focus'] = 'Make the scene feel tense and interesting.'  # advice only
        return bad

    def test_one_rejection_names_every_problem_and_its_field(self):
        turn, plan = self.opening()
        message = self.reject(turn, self.broken(plan))
        self.assertIn('2 problems', message)
        self.assertIn('roll_call needs skill, mode', message)
        self.assertIn('pc_state held lists', message)
        self.assertIn('Fix: change decision.pc_state and decision.roll_call as the reason says', message)
        self.assertNotIn('kit_focus', message)  # bookkeeping is never part of a rejection

    def test_a_multi_error_decision_is_fixed_in_one_correction(self):
        turn, plan = self.opening()
        bad = self.broken(plan)
        self.reject(turn, bad)
        corrected = copy.deepcopy(bad)
        del corrected['roll_call'], corrected['pc_state']  # the Fix: says change or leave them out
        result = self.bridge.complete(turn, {'decision': corrected, 'performance': landing()})
        self.assertIn('spoken', result)
        assert_advised(self, 'kit_focus is too generic', result)
        self.assertEqual(self.bridge.guidance(turn)['rejected_attempts'], 1)

    def test_one_problem_reads_as_before(self):
        turn, plan = self.opening()
        plan['roll_call'] = dict(MALFORMED_ROLL_CALL)
        message = self.reject(turn, plan)
        self.assertNotIn('problems', message)
        self.assertIn('roll_call needs skill, mode', message)
        self.assertIn('Fix: change decision.roll_call', message)


class HostRetryNote(OpeningFriction):
    def test_the_note_keeps_both_branches_wording(self):
        note = kit_agent.HOST_RETRY_NOTE
        self.assertIn('correcting the fields the message names', note)  # #129
        self.assertIn('lists every problem at once', note)
        self.assertIn('names your words that failed', note)  # one voice: one retry, words named
        self.assertIn('without the sentences that slipped (said_less)', note)
        self.assertIn("the engine's own line (engine_line)", note)  # #127, now only the floor
        self.assertNotIn('--degraded', note)


if __name__ == '__main__':
    import unittest
    unittest.main()
