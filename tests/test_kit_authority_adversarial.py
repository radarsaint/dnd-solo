"""Adversarial source-authority, explicit admission, and old-snapshot regressions."""
import copy
import unittest
from unittest.mock import patch

import test_kit_situation_inventory as inventory
import test_kit_later_situation as later
from runtime import kit_situation
from runtime.state_context import Runtime, InvalidChange


class AdversarialAuthority(unittest.TestCase):
    quote = later.LaterSituation.quote
    reading = later.LaterSituation.reading
    output = later.LaterSituation.output

    def start(self, sentence):
        with patch.object(inventory, 'CAPTIVE', sentence):
            inventory.Inventory.setUp(self)
        reading = self.reading()
        evidence = self.quote(self.packet['input'], sentence)
        reading['additions'] = {'mara': {
            'name': 'Mara', 'kind': 'person', 'presence': 'present',
            'goal': '', 'basis': 'unknown', 'evidence': [evidence],
            'visibility': 'visible', 'visibility_evidence': [evidence],
        }}
        return reading

    def test_quotation_of_a_rumor_does_not_install_an_actor(self):
        reading = self.start('A rumor says that Mara stands here.')
        self.bridge.complete(self.packet['turn_id'], self.output(reading))
        self.assertNotIn('mara', self.runtime.source()['actors'])
        self.assertNotIn('mara', self.runtime.load()[1]['actors'])

    def test_painted_presence_does_not_install_an_actor(self):
        reading = self.start('Mara stands here only in a painting.')
        self.bridge.complete(self.packet['turn_id'], self.output(reading))
        self.assertNotIn('mara', self.runtime.source()['actors'])
        self.assertNotIn('mara', self.runtime.load()[1]['actors'])

    def test_previously_admitted_actor_is_not_reclassified_during_load(self):
        reading = self.start('Mara lies unconscious on the floor.')
        # The pre-repair projection admitted every validated addition. Reproduce
        # that accepted snapshot rather than editing the immutable state tables.
        original = kit_situation.apply_event
        def legacy_apply(runtime, state, source, event):
            original(runtime, state, source, event)
            state['situation_identity'].pop('admission_version', None)
            state['situation_identity'].pop('admitted_actors', None)
            projected = kit_situation.project(kit_situation.raw_source(runtime),
                                              state['source_situation'], admitted=None)
            state['actors'] = copy.deepcopy(projected['actors'])
            source.clear()
            source.update(projected)
        with patch.object(kit_situation, 'apply_event', side_effect=legacy_apply):
            self.bridge.complete(self.packet['turn_id'], self.output(reading))
            before = copy.deepcopy(self.runtime.source()['actors']['mara'])
        path = self.runtime.path
        self.runtime.close()
        self.runtime = Runtime(path)
        self.addCleanup(self.runtime.close)
        self.assertEqual(self.runtime.source()['actors'].get('mara'), before)
        self.assertEqual(set(self.runtime.source()['actors']), set(self.runtime.load()[1]['actors']))

    def test_resolved_name_cannot_duplicate_a_corrected_existing_actor(self):
        sentence = 'Mara is Goblin 1, also called First Guard.'
        reading = self.start(sentence)
        claim = self.quote(self.packet['input'], sentence)
        reading['actors']['goblin_1'].update(source_name='First Guard', identity_evidence=[claim])
        reading['additions']['mara'].update(source_name='First Guard', identity_evidence=[claim])
        self.bridge.complete(self.packet['turn_id'], self.output(reading))
        before = copy.deepcopy(self.runtime.load())
        with self.assertRaisesRegex(InvalidChange, 'identity'):
            kit_situation.admit(self.runtime, ['mara'])
        self.assertEqual(self.runtime.load(), before)

    def test_old_private_proposal_does_not_gain_admission_during_load(self):
        reading = self.start('A rumor says that Mara stands here.')
        original = kit_situation.apply_event
        def legacy_proposal(runtime, state, source, event):
            original(runtime, state, source, event)
            state['situation_identity'].pop('admission_version', None)
            state['situation_identity'].pop('admitted_actors', None)
            # The old prototype stored private additions in its reading but
            # intentionally left them out of the accepted native inventory.
        with patch.object(kit_situation, 'apply_event', side_effect=legacy_proposal):
            self.bridge.complete(self.packet['turn_id'], self.output(reading))
        self.assertNotIn('mara', self.runtime.load()[1]['actors'])
        path = self.runtime.path
        self.runtime.close()
        self.runtime = Runtime(path)
        self.addCleanup(self.runtime.close)
        self.assertNotIn('mara', self.runtime.source()['actors'])
        self.assertIn('mara', self.runtime.source()['_proposed_actors'])
        self.assertNotIn('mara', self.runtime.load()[1]['actors'])

    def test_admission_after_narrated_opening_is_refused_without_player_turn(self):
        reading = self.start('Mara lies unconscious on the floor.')
        self.bridge.complete(self.packet['turn_id'], self.output(reading))
        self.runtime.commit('opening', self.runtime.load()[0],
                            [{'type': 'beat', 'tags': ['scene_entry'], 'evidence': 'Narrated opening.'}])
        before = copy.deepcopy(self.runtime.load())
        self.assertTrue(before[1]['room']['opened'])
        self.assertFalse(before[1]['room']['turns_in'])
        with self.assertRaisesRegex(InvalidChange, 'narration/play'):
            kit_situation.admit(self.runtime, ['mara'])
        self.assertEqual(self.runtime.load(), before)

    def test_changed_source_refuses_admission_atomically(self):
        reading = self.start('Mara lies unconscious on the floor.')
        self.bridge.complete(self.packet['turn_id'], self.output(reading))
        changed = copy.deepcopy(kit_situation.request(self.runtime))
        changed['request_hash'] = 'changed-source'
        before = copy.deepcopy(self.runtime.load())
        turns = self.runtime.db.execute('SELECT COUNT(*) FROM turns').fetchone()[0]
        with patch.object(kit_situation, 'request', return_value=changed):
            with self.assertRaisesRegex(InvalidChange, 'source changed'):
                kit_situation.admit(self.runtime, ['mara'])
        self.assertEqual(self.runtime.load(), before)
        self.assertEqual(self.runtime.db.execute('SELECT COUNT(*) FROM turns').fetchone()[0], turns)


if __name__ == '__main__':
    unittest.main()
