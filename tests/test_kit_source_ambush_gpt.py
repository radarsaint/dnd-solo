"""Regression: source-authored ambush timing, not a universal failed-check fight.

Original synthetic source only. No published adventure text or answer keys.
"""
import copy
import tempfile
import unittest
from pathlib import Path

from runtime import kit_adventure, kit_scene_contract, kit_skim
from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
from runtime.state_context import Runtime

from test_kit_agent import RecordingModel
from test_kit_scene_contract_gpt import FICTION, ENCOUNTER, LOW_SHEET as SHEET, SCENE
from kit_tells import complete_telling

CONDITION = 'If the bandits go unnoticed, they spring from their hiding place and attack.'


class SourceAuthoredAmbush(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / 'kit.sqlite'
        self.runtime = None

    def _scene(self, conditional):
        scene = copy.deepcopy(SCENE)
        if conditional:
            scene['pressures'][0].update(quote=CONDITION, status='conditional',
                                         activation='failed_notice')
        return scene

    def _room(self, conditional):
        text = ('1. The Road\n> ' + FICTION + '\n' + ENCOUNTER + '\n' +
                (CONDITION + '\n' if conditional else '') +
                '2. The Tower\n> A bell rings at a distant tower.\n')
        kit_adventure.ingest_adventure(self.db, text=text)
        response = kit_skim.accept(self.db, {'burst': FICTION, 'source_quote': FICTION,
            'page_start': 1, 'page_end': 1, 'alt_starts': [],
            'design_start_name': 'The Road', 'scene': self._scene(conditional)})
        self.assertEqual(response.get('stage'), 'skim_accepted', response)
        start_session(str(self.db), str(SHEET))
        self.runtime = Runtime(str(self.db))
        self.addCleanup(self.runtime.close)
        self.bridge = KitChatBridge(self.runtime, RoomAdjudicator())
        self.bridge.prepare('Yes.')
        return response

    def _called_roll(self, total):
        revision, _state = self.runtime.load()
        self.runtime.commit('source-check-%s' % revision, revision, [{
            'type': 'pending_check', 'check': {'skill': 'perception', 'ability': 'wis',
                'target': 'none', 'called_turn': 'opening', 'action': 'I look around.'},
            'evidence': 'Player was called for notice and has not rolled yet.'}])
        return self.bridge.prepare(str(total), one_pass=True)

    def _comes_to_kit(self, prepared):
        """The bound roll is Kit's turn to tell: no Python line, nothing committed yet."""
        self.assertEqual(prepared['stage'], 'one_pass', prepared)
        self.assertFalse(prepared.get('spoken'), prepared)
        self.assertFalse(prepared.get('committed'), prepared)
        card = '\n'.join(prepared['first_try'])
        public = prepared['input']['private']['accepted_public_event']
        self.assertNotIn('DC', card)
        self.assertNotIn('DC', public)
        state = self.runtime.load()[1]
        self.assertTrue(state.get('pending_check'), 'the call clears only with her turn')
        self.assertFalse(state.get('combat'))
        self.assertFalse(state.get('triggers_fired'))
        return card, public

    def _kit_tells(self, prepared, reply_to, segments):
        """Kit's own decision and words through the real complete."""
        plan = RecordingModel().plan(prepared['input']['private'])
        plan.update(move='world_description', table_presence='brief', focus_actor='none')
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        plan['public_brief'].update(reply_to=reply_to, scope='feature')
        done = complete_telling(self.bridge, prepared['turn_id'],
                                    {'decision': plan, 'performance': {'segments': segments}})
        self.assertTrue(done.get('revision'), done)
        self.assertFalse(self.runtime.load()[1].get('pending_check'))
        return done.get('spoken') or ''

    def test_low_roll_starts_only_source_conditional_native_fight(self):
        self._room(True)
        self.assertEqual(self.runtime.source()['_opening_pressures'][0]['actors'],
                         ['bandit_1', 'bandit_2'])
        result = self._called_roll(4)
        card, _public = self._comes_to_kit(result)
        self.assertIn('Bandit 1, Bandit 2 break from hiding', card)
        spoken = self._kit_tells(result, '4', [
            {'speaker': 'Narrator', 'text': 'Two shapes rise from the brush, blades already out.'},
            {'speaker': 'Kit', 'text': 'They caught you flat-footed. Roll initiative.'}])
        self.assertIn('Roll initiative', spoken)
        self.assertNotIn('DC', spoken)
        state = self.runtime.load()[1]
        self.assertEqual(state['combat']['status'], 'awaiting_initiative')
        self.assertEqual(state['combat']['surprised'], ['pc'])
        self.assertEqual(len(state['triggers_fired']), 1)
        self.assertTrue(all(state['actors'][key]['status'] == 'alive'
                            for key in ('bandit_1', 'bandit_2')))

    def test_low_roll_with_no_authored_attack_does_not_force_combat(self):
        self._room(False)
        result = self._called_roll(4)
        card, public = self._comes_to_kit(result)
        self.assertNotIn('initiative', card.casefold())
        self.assertNotIn('initiative', public.casefold())
        spoken = self._kit_tells(result, '4', [
            {'speaker': 'Narrator', 'text': 'Wind moves through the brush. Nothing stirs that you can see.'},
            {'speaker': 'Kit', 'text': 'What do you do?'}])
        self.assertNotIn('initiative', spoken.casefold())
        self.assertFalse(self.runtime.load()[1].get('combat'))
        self.assertFalse(self.runtime.load()[1].get('triggers_fired'))

    def test_high_roll_notices_both_before_source_trigger(self):
        self._room(True)
        result = self._called_roll(18)
        card, public = self._comes_to_kit(result)
        self.assertIn('Bandit 1', card)
        self.assertIn('Bandit 2', card)
        self.assertNotIn('initiative', card.casefold())
        self.assertNotIn('initiative', public.casefold())
        spoken = self._kit_tells(result, '18', [
            {'speaker': 'Narrator', 'text': 'Eighteen. Two bandits crouch in the brush beside the road, '
                                            'and neither has seen that you spotted them.'},
            {'speaker': 'Kit', 'text': 'What do you do?'}])
        # The pass revealed them: she names what was spotted (the save decides, not the opening notes).
        self.assertIn('Two bandits crouch', spoken)
        self.assertNotIn('initiative', spoken.casefold())
        state = self.runtime.load()[1]
        self.assertFalse(state.get('combat'))
        self.assertFalse(state.get('triggers_fired'))
        self.assertTrue(all(state['actors'][key]['status'] == 'alive'
                            for key in ('bandit_1', 'bandit_2')), 'the pass revealed them')

    def test_speaking_to_hidden_people_does_not_ask_to_repeat_quoted_words(self):
        self._room(True)
        prepared = self.bridge.prepare('I call out to whoever is hiding, "Come out and talk!"',
                                       one_pass=True)
        self.assertEqual(prepared['stage'], 'one_pass', prepared)
        public = prepared['input']['private']['accepted_public_event']
        self.assertIn('call out', public)
        self.assertNotIn('What do you say?', public)
        state = self.runtime.load()[1]
        self.assertFalse(state.get('combat'))
        self.assertEqual(state['actors']['bandit_1']['status'], 'hidden')
        self.assertEqual(state['actors']['bandit_2']['status'], 'hidden')

    def test_unsupported_failed_notice_activation_is_refused(self):
        bad = copy.deepcopy(SCENE)
        bad['pressures'][0]['activation'] = 'failed_notice'
        problems = kit_scene_contract.validate(bad, FICTION + '\n' + ENCOUNTER, FICTION)
        self.assertTrue(any('failed notice needs' in p for p in problems), problems)


if __name__ == '__main__':
    unittest.main()
