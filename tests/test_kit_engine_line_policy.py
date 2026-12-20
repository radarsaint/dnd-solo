"""The engine-line policy after Nagatha's e3fc5a7 playtest (5 of 17 turns became engine text over
small style misses; the opening came out as 'The newcomer arrives: Dark hallway.'; a table-talk
turn echoed the question and never answered it).

- Style (floors, sentence length, voice, handoffs) is advice since the slim turn contract
  (runtime/kit_decision.py): it commits with notes. A narration that fails on mechanics or shape
  (rules no procedure backs, an unknown speaker) keeps ONE retry; the engine line commits on the
  second failure.
- A secrecy failure (hidden information) or an agency failure (acting for the player) keeps one
  retry too, and the rejection names the words (Brendon, 2026-12-12). The rejected narration never
  reached the player: a DM who almost let something slip catches themselves and says it again.
  Book A: the miller was asked, "They speak to the room." committed at once, Aldous never answered.
- Every validator is classified (kit_agent.VALIDATOR_KINDS); the PR body lists them.
- The room opening and table talk get a real fallback, built from public state only.

Synthetic roadcamp room (tests/fixtures/rooms), a variant with no arrival line and a hidden fact,
hidden exit and hidden actor; the 06c fixture BridgeCase for the existing NIK_REPLY style miss.
NPC d20s pinned."""
import copy
import inspect
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runtime import kit_agent
from runtime.state_context import InvalidChange
from runtime.kit_agent import KitAgent, KitChatBridge, PerformanceRejected, RoomAdjudicator
from runtime.state_context import Runtime
from test_kit_agent import MIRROR, RecordingModel
from test_kit_combat_checkpoints import CAMP, NIK, without_shield
from test_kit_hardening import NIK_GREETING, NIK_REPLY, BridgeCase
from test_kit_open_ask import HIT
from kit_policy import RULES_MISS, MALFORMED_ROLL_CALL, assert_advised

BROKEN = {'segments': [{'speaker': 'Nobody', 'text': 'Words.'}]}  # a shape miss: style
LEAKY = {'segments': [{'speaker': 'Narrator', 'text': 'The doppelganger smiles.'},
                      {'speaker': 'Dealer', 'text': 'Sit.'}]}  # names a private fact: secrecy
PUSHY = {'segments': [{'speaker': 'Narrator', 'text': 'You decide to sit down at the table.'},
                      {'speaker': 'Dealer', 'text': 'Sit.'}]}  # decides for the player: agency


class ValidatorKinds(unittest.TestCase):
    def test_every_validator_is_classified(self):
        called = set()
        for fn in (kit_agent.check_speech, kit_agent.checked_record):
            for module, name in re.findall(r'\b(?:(kit_\w+)\.)?(check_\w+)', inspect.getsource(fn)):
                called.add((module, name))
        called -= {('', 'check_variant'), ('', 'check_speech'), ('', 'check_secrecy_and_agency_first')}
        kinds = kit_agent.VALIDATOR_KINDS
        missing = sorted(f'{module}.{name}' for module, name in called
                         if f'{module}.{name}' not in kinds and name not in kinds)
        self.assertEqual(missing, [], 'every validator a narration faces has a kind')
        self.assertLessEqual(set(kit_agent.VALIDATOR_KINDS.values()), {'style', 'secrecy', 'agency', 'mechanics'})

    def test_the_secrecy_and_agency_validators(self):
        kinds = kit_agent.VALIDATOR_KINDS
        for name in ('check_public_content', 'check_paraphrased_leaks', 'check_public_numbers',
                     'check_hidden_actors', 'check_hidden_facts', 'check_threshold_contents'):
            self.assertEqual(kinds[name], 'secrecy', name)
        # W1 audit: these were filed as secrecy and cost turns at once.
        self.assertEqual(kinds['kit_reveal.check_spoken'], 'style')
        self.assertEqual(kinds['check_sealed'], 'mechanics')
        for name in ('check_claimed_numbers', 'check_detail_performance'):
            self.assertEqual(kinds[name], 'mechanics', name)
        for name in ('check_player_agency', 'check_player_identity'):
            self.assertEqual(kinds[name], 'agency', name)
        for name in ('check_scope', 'check_padding', 'check_voice_style', 'check_voice_presence'):
            self.assertEqual(kinds[name], 'style', name)


class StyleKeepsOneRetry(BridgeCase):
    def test_a_style_miss_commits_with_a_note(self):
        self.staged(NIK_GREETING, 'style', reply_to='Whats going on here?')
        result = self.bridge.finish('style', NIK_REPLY)
        self.assertFalse(result.get('engine_line'))
        assert_advised(self, 'Exchange scope', result)

    def test_a_mechanics_miss_is_retried_once_then_her_lines_stand(self):
        self.staged(NIK_GREETING, 'style', reply_to='Whats going on here?')
        with self.assertRaises(PerformanceRejected) as caught:
            self.bridge.finish('style', RULES_MISS)
        message = str(caught.exception)
        self.assertIn('Undeclared procedure', message)
        self.assertIsNone(self.runtime.latest_kit_turn_id(), 'nothing committed: one retry')
        self.assertTrue(caught.exception.guidance['engine_line_next'])
        note = message.index(kit_agent.ENGINE_LINE_NOTE)
        self.assertRegex(message[:note], r'[.!?] $', 'a full stop before the note')
        result = self.bridge.finish('style', RULES_MISS)
        # The exit rule: no words leave that are not hers. Her lines stand, the miss is logged.
        self.assertTrue(result['let_stand'], result)
        self.assertNotIn('engine_line', result)
        self.assertIn(RULES_MISS['segments'][0]['text'], result['spoken'])
        self.assertIn('Undeclared procedure', result['last_rejection'])
        self.assertEqual(result['rejected_attempts'], 2)

    def test_secrecy_is_retried_once_naming_the_words(self):
        self.staged('I take a seat.', 'secret')
        with self.assertRaises(PerformanceRejected) as caught:
            self.bridge.finish('secret', LEAKY)
        self.assertIn('private fact', str(caught.exception))
        self.assertIn('your words: "doppelganger"', str(caught.exception))
        self.assertIsNone(self.runtime.latest_kit_turn_id(), 'nothing committed: one retry')
        result = self.bridge.finish('secret', LEAKY)
        # One voice: her line stands without the sentence that slips; no engine stand-in.
        self.assertTrue(result['said_less'], result)
        self.assertFalse(result.get('engine_line'))
        self.assertEqual((result['cut_sentences'], result['rejected_attempts']), (1, 2))
        self.assertNotIn('doppelganger', result['spoken'].casefold())
        self.assertIn('Dealer: Sit.', result['spoken'])

    def test_a_secrecy_retry_said_again_without_the_words_commits_hers(self):
        self.staged('I take a seat.', 'fixed')
        with self.assertRaises(PerformanceRejected):
            self.bridge.finish('fixed', LEAKY)
        result = self.bridge.finish('fixed', {'segments': [{'speaker': 'Narrator', 'text': 'The dealer smiles.'},
                                                          {'speaker': 'Dealer', 'text': 'Sit.'}]})
        self.assertFalse(result.get('engine_line'), result)
        self.assertIn('The dealer smiles.', result['spoken'])

    def test_agency_is_retried_once_naming_the_words(self):
        self.staged('I take a seat.', 'pushy')
        with self.assertRaises(PerformanceRejected) as caught:
            self.bridge.finish('pushy', PUSHY)
        self.assertIn('Player agency', str(caught.exception))
        self.assertIn('("you decide', str(caught.exception).casefold())
        result = self.bridge.finish('pushy', PUSHY)
        self.assertTrue(result['said_less'], result)
        self.assertIn('Player agency', result['last_rejection'])
        self.assertNotIn('you decide', result['spoken'].casefold())

    def test_a_style_miss_then_a_secrecy_failure_commits(self):
        self.staged(NIK_GREETING, 'mixed', reply_to='Whats going on here?')
        with self.assertRaises(PerformanceRejected):
            self.bridge.finish('mixed', RULES_MISS)
        result = self.bridge.finish('mixed', LEAKY)
        self.assertTrue(result['said_less'], result)
        self.assertNotIn('doppelganger', result['spoken'].casefold())

    def test_nothing_of_hers_left_means_no_words_leave(self):
        # The exit rule closes the old gap: the engine never speaks in her place. Every line slips,
        # so it comes back to her, and the guidance moves to abandon and prepare again.
        self.staged('I take a seat.', 'bare')
        alone = {'segments': [{'speaker': 'Narrator', 'text': 'The doppelganger smiles.'}]}
        for _ in range(kit_agent.ABANDON_SUGGEST_AFTER - 1):
            with self.assertRaises(PerformanceRejected):
                self.bridge.finish('bare', alone)
        with self.assertRaises(PerformanceRejected) as caught:
            self.bridge.finish('bare', alone)
        self.assertEqual(caught.exception.guidance['next_step'], 'abandon_and_prepare_again')
        self.assertIsNone(self.runtime.latest_kit_turn_id(), 'nothing committed, nothing said for her')
        self.bridge.finish('bare', {'segments': [{'speaker': 'Dealer', 'text': 'Sit.'}]})  # her clean line still lands

    def test_the_api_turn_retries_a_style_miss(self):
        class Broken(RecordingModel):
            def plan(inner, payload):
                return {**super().plan(payload), 'move': 'npc_reply', 'table_presence': 'quiet'}

            def perform(inner, payload, performance_variant='current'):
                return BROKEN

        # A speaker who is not here cannot stand as written, and the engine no longer speaks in her
        # place: after her one retry the turn fails loudly and commits nothing (the exit rule).
        with self.assertRaises(InvalidChange):
            KitAgent(self.runtime, Broken(), self.adjudicator).turn('I take a seat.', 'api-style')
        timing = self.runtime.kit_timing('api-style')
        self.assertEqual(timing['model_calls'], 1 + 2, 'one plan, a narration and its one retry')
        self.assertFalse(timing.get('engine_line'))
        self.assertIsNone(self.runtime.latest_kit_turn_id())


def room(test, arrival=False):
    """The roadcamp room; without its arrival line, with a hidden fact, a secret exit and a hidden actor."""
    source = json.loads(CAMP.read_text())
    if not arrival:
        source['areas']['camp'].pop('arrival', None)
    source['facts']['cache'] = {'area': 'camp', 'visible': False,
                                'text': 'A strongbox of stolen silver is buried under the wagon.'}
    source['exits']['gully'] = {'name': 'the gully', 'areas': ['camp', 'road'], 'secret': True,
                                'labels': {'camp': 'A hidden gully path behind the rocks.', 'road': 'A gully.'}}
    source['actors']['lookout'] = {**copy.deepcopy(source['actors']['cutthroat_b']), 'name': 'Hidden lookout',
                                   'visible': False}
    temp = tempfile.TemporaryDirectory()
    test.addCleanup(temp.cleanup)
    runtime = Runtime(Path(temp.name) / 'kit.sqlite')
    test.addCleanup(runtime.close)
    with mock.patch('runtime.state_context.secrets.token_hex', return_value='7' * 32):
        runtime.initialize(source, 'camp')
    runtime.set_player_sheet(without_shield(NIK))
    return runtime, RoomAdjudicator(roll=lambda: 2, source=runtime.source())


# A mechanics miss (rules no procedure backs): one retry, then the engine line.
CAMP_FLAT = {'segments': [{'speaker': 'Narrator', 'text': 'The rules are simple: highest card takes the pot.'}]}


def twice(test, bridge, turn_id, plan):
    """A mechanics miss gets its one retry; on the second, her lines stand (the exit rule)."""
    with test.assertRaises(PerformanceRejected) as caught:
        bridge.complete(turn_id, {'decision': plan, 'performance': CAMP_FLAT})
    test.assertEqual(caught.exception.guidance['rejected_attempts'], 1)
    return bridge.complete(turn_id, {'decision': plan, 'performance': CAMP_FLAT})
HIDDEN = ('strongbox', 'silver', 'gully', 'lookout')


class OpeningFallback(unittest.TestCase):
    def opened(self, arrival=False):
        runtime, adjudicator = room(self, arrival)
        bridge = KitChatBridge(runtime, adjudicator)
        prepared = bridge.prepare(opening=True, one_pass=True, turn_id='open')
        plan = RecordingModel().plan(prepared['input']['private'])
        plan.update(move='world_description', table_presence='quiet', focus_actor='none')
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        plan['public_brief'].update(scope='feature', reply_to='none', mirror=MIRROR)
        result = twice(self, bridge, 'open', plan)
        self.assertTrue(result['let_stand'], result)
        return result

    def test_a_failed_opening_is_her_line_not_the_engines_room_frame(self):
        # The exit rule (docs/rebuild/KIT_RULES_THE_TURN.md): the engine's own room frame no longer
        # speaks for her after a failed opening; her lines stand, the miss logged.
        for arrival in (False, True):
            with self.subTest(arrival=arrival):
                spoken = self.opened(arrival)['spoken']
                self.assertEqual(spoken, 'Narrator: ' + CAMP_FLAT['segments'][0]['text'])
                for engine in ('Roadside camp', 'road runs on', 'A stranger walks into the firelight'):
                    self.assertNotIn(engine.casefold(), spoken.casefold(), engine)
                for hidden in HIDDEN:
                    self.assertNotIn(hidden, spoken.casefold(), hidden)


class TableTalkFallback(unittest.TestCase):
    def talk(self, question, mid_ask=False):
        runtime, adjudicator = room(self)
        if mid_ask:
            revision, state = runtime.load()
            result = adjudicator.resolve(HIT, revision, state)
            runtime.commit(f't{revision}', revision, list(result.events))
        bridge = KitChatBridge(runtime, adjudicator)
        prepared = bridge.prepare(question, 'talk', one_pass=True, table_talk=not mid_ask)
        plan = RecordingModel().plan(prepared['input']['private'])
        plan.update(move='world_description', table_presence='brief', focus_actor='none')
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        result = twice(self, bridge, 'talk', plan)
        self.assertTrue(result['let_stand'], result)
        return result['spoken']

    def test_a_failed_table_talk_turn_is_her_line_not_the_engines_answer(self):
        # The engine's answers (table_talk_answer) no longer speak for her; they stay as functions
        # a tool can offer her. Her lines stand, the miss logged, nothing hidden said.
        for question, mid_ask, engine in (('How many exits does this place have?', False, 'one way out'),
                                          ("Who's here with me?", False, 'wagon-side cutthroat'),
                                          ('Wait, before I roll: how many are still standing?', True,
                                           'still waits for its damage roll')):
            with self.subTest(question=question):
                spoken = self.talk(question, mid_ask)
                self.assertEqual(spoken, 'Narrator: ' + CAMP_FLAT['segments'][0]['text'])
                self.assertNotIn(engine, spoken.casefold())
                for hidden in HIDDEN:
                    self.assertNotIn(hidden, spoken.casefold(), hidden)

if __name__ == '__main__':
    unittest.main()


class ReviewAt79196b5(unittest.TestCase):
    """Nagatha's #127 review at 79196b5: (1) table talk that is no question gets the engine's own
    line, and an answer keeps to the topic asked; (2) only performance rejections count toward the
    style retry; (3) secrecy and agency run before style, so a mixed failure commits at once; the
    'of: An' capitalisation."""

    def test_a_correction_or_an_odd_question_is_her_line_not_the_engines(self):
        for words in ('No wait, that 5 was for the captain', "What's your favourite colour?"):
            with self.subTest(words=words):
                spoken = TableTalkFallback.talk(self, words, mid_ask=words.startswith('No wait'))
                self.assertEqual(spoken, 'Narrator: ' + CAMP_FLAT['segments'][0]['text'])
                self.assertNotEqual(spoken, kit_agent.TABLE_TALK_HANDOFF)

    def test_a_big_pack_is_grouped_by_its_wound_state(self):
        wounds = {f'Giant rat {n}': 'unhurt' for n in range(1, 11)}
        wounds['Giant rat 4'] = 'hurt'
        view = {'fight': {'status': 'running', 'wounds': wounds}}
        answer = kit_agent.table_talk_answer(view, 'How many are still standing?')
        self.assertEqual(answer.count('unhurt'), 1, answer)
        self.assertIn('Ten still standing', answer)
        self.assertIn('hurt: Giant rat 4', answer)

    def test_an_exit_line_after_a_colon_is_not_capitalised(self):
        view = {'exits': [{'description': 'An iron door stands shut.'}, {'description': 'The road runs on.'}]}
        answer = kit_agent.table_talk_answer(view, 'How many exits are there?')
        self.assertIn('Two ways out that you know of: an iron door stands shut; the road runs on.', answer)

    def test_a_decision_rejection_does_not_spend_the_style_retry(self):
        runtime, adjudicator = room(self)
        bridge = KitChatBridge(runtime, adjudicator)
        prepared = bridge.prepare(opening=True, one_pass=True, turn_id='open')
        plan = RecordingModel().plan(prepared['input']['private'])
        with self.assertRaises(PerformanceRejected) as caught:  # a roll call no die can be rolled for
            bridge.complete('open', {'decision': {**plan, 'roll_call': dict(MALFORMED_ROLL_CALL)},
                                     'performance': CAMP_FLAT})
        self.assertFalse(caught.exception.guidance['engine_line_next'])
        self.assertIn('Fix: change decision.roll_call', str(caught.exception))
        plan.update(move='world_description', table_presence='quiet', focus_actor='none')
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        plan['public_brief'].update(scope='feature', reply_to='none', mirror=MIRROR)
        with self.assertRaises(PerformanceRejected) as caught:
            bridge.complete('open', {'decision': plan, 'performance': CAMP_FLAT})
        self.assertTrue(caught.exception.guidance['engine_line_next'])
        result = bridge.complete('open', {'decision': plan, 'performance': CAMP_FLAT})
        self.assertTrue(result['let_stand'], result)
        self.assertEqual(result['rejected_attempts'], 3, 'all rejections are still counted')


class SecrecyBeforeStyle(BridgeCase):
    def test_a_leak_in_a_malformed_narration_is_named_as_a_leak(self):
        self.staged('I take a seat.', 'mixed')
        leak = {'segments': [{'speaker': 'Nobody', 'text': 'The doppelganger smiles.'}]}
        with self.assertRaises(PerformanceRejected) as caught:
            self.bridge.finish('mixed', leak)
        self.assertIn('private fact', str(caught.exception))
        with self.assertRaises(PerformanceRejected) as again:  # nothing of hers can go out
            self.bridge.finish('mixed', leak)
        self.assertIn('private fact', str(again.exception))
        self.assertIsNone(self.runtime.latest_kit_turn_id())

    def test_acting_for_the_player_in_a_narration_missing_its_move_is_named_as_agency(self):
        self.staged('I take a seat.', 'pushy')
        pushy = {'segments': [{'speaker': 'Narrator', 'text': 'You decide to sit down at the table.'}]}
        with self.assertRaises(PerformanceRejected) as caught:
            self.bridge.finish('pushy', pushy)
        self.assertIn('Player agency', str(caught.exception))
        with self.assertRaises(PerformanceRejected) as again:  # her only line acts for him
            self.bridge.finish('pushy', pushy)
        self.assertIn('Player agency', str(again.exception))
        self.assertIsNone(self.runtime.latest_kit_turn_id())
