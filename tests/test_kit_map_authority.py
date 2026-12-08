"""Source authority on the ordinary whole-book Map route, not legacy interpretation."""
import copy
import json
import unittest
from unittest.mock import patch
from runtime import kit_situation, kit_skim, kit_scene_contract
from runtime.kit_agent import KitChatBridge
from test_kit_module_map import Book, ev


class MapAuthority(Book):
    def test_map_turn_bypasses_legacy_reading_and_does_not_disclose_hidden_actor(self):
        self.play('4')
        before = copy.deepcopy(self.runtime.load())
        self.assertNotIn('Sluice Eel', json.dumps(self.runtime.player_view()))
        self.assertNotIn('brannoc_vey', self.runtime.load()[1]['actors'])
        with patch.object(kit_situation, 'request', side_effect=AssertionError('legacy request')):
            packet = KitChatBridge(self.runtime).prepare('I look around.', one_pass=True)
        self.assertEqual(packet['stage'], 'one_pass')
        self.assertEqual(self.runtime.load(), before)

    def test_committed_map_discovery_survives_revisit_and_restart(self):
        self.play('4')
        self.commit(ev('actor_status', actor='sluice_eel', status='alive', reveal=True))
        self.assertIn('Sluice Eel', json.dumps(self.runtime.player_view()))
        # The ordinary bridge path avoids asserting discovery of a secret ladder.
        for way in ['way_1', 'way_4', 'way_4', 'way_1']:
            self.commit(ev('move', exit=way))
        self.assertTrue(self.runtime.load()[1]['actors']['sluice_eel']['visible'])
        from runtime.state_context import Runtime
        path = self.runtime.path
        self.runtime.close()
        self.runtime = Runtime(path)
        self.assertIn('Sluice Eel', json.dumps(self.runtime.player_view()))

    def test_opening_reading_cannot_replace_map_identity_or_inventory(self):
        path = self.rooms['2']
        before = copy.deepcopy(self.room('2')['actors'])
        kit_skim._stamp_beat(path, {'source_verified': True, 'place_noun': 'yard',
                                  'people': [{'id': 'outsider', 'name': 'Remote ruler',
                                              'kind': 'person', 'hidden': False}]})
        self.assertEqual(self.room('2')['actors'], before)

    def test_legacy_event_cannot_bypass_map_authority(self):
        from runtime.state_context import InvalidChange
        self.play('4')
        before = copy.deepcopy(self.runtime.load())
        with self.assertRaisesRegex(InvalidChange, 'Module Map owns'):
            self.runtime.commit('legacy-injection', before[0],
                                [{'type': 'source_situation', 'reading': {}, 'action': '',
                                  'entry': True, 'evidence': 'Host interpretation.'}])
        self.assertEqual(self.runtime.load(), before)

    def test_map_actor_exact_id_correction_does_not_touch_similar_actor(self):
        actors = self.room('2')['actors']
        before = copy.deepcopy(actors['thug_2'])
        people = [{'id': 'thug_1', 'name': actors['thug_1']['name'], 'kind': 'creature',
                   'source_name': 'First Guard', 'identity_evidence': [], 'hidden': False}]
        result, _, bound = kit_scene_contract.bind_people(actors, people, 'here', True)
        self.assertEqual(bound, {'thug_1': ['thug_1']})
        self.assertEqual(result['thug_2'], before)


if __name__ == '__main__':
    unittest.main()
