"""Read-aloud that describes a trigger's moment is held until the trigger fires.

Synthetic rooms only: no book text.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from runtime import kit_module_map, kit_triggers  # noqa: E402
from runtime.state_context import InvalidChange  # noqa: E402


def _room():
    facts = {'seen_1': {'area': 'here', 'visible': True, 'text': 'A cave mouth opens ahead.'},
             'seen_2': {'area': 'here', 'visible': True, 'text': 'Suddenly the frost begins to move.'},
             'seen_3': {'area': 'here', 'visible': True, 'text': 'Small ice creatures attack!'},
             'dm_1': {'area': 'here', 'visible': False, 'text': 'Five creatures wait here.'}}
    prov = {'fields': {'facts.seen_1': {'offset': 100, 'quote': 'A cave mouth opens ahead.'},
                       'facts.seen_2': {'offset': 200, 'quote': 'Suddenly the frost begins to move.'},
                       'facts.seen_3': {'offset': 240, 'quote': 'Small ice creatures attack!'},
                       'facts.dm_1': {'offset': 300, 'quote': 'Five creatures wait here.'}}}
    return {'facts': facts, 'areas': {'here': {}},
            'actors': {'mite_1': {'name': 'mite', 'status': 'hidden', 'visible': False}}}, prov


class HeldReadAloud(unittest.TestCase):
    def test_read_aloud_from_the_trigger_sentence_on_is_held(self):
        room, prov = _room()
        held = kit_module_map.Projector.held_read_aloud(room, prov, {'offset': 200, 'quote': 'Suddenly'})
        self.assertEqual(held, ['seen_2', 'seen_3'])
        self.assertTrue(room['facts']['seen_1']['visible'])
        self.assertFalse(room['facts']['seen_2']['visible'])
        self.assertFalse(room['facts']['seen_3']['visible'])

    def test_no_trigger_sentence_holds_nothing(self):
        room, prov = _room()
        self.assertEqual(kit_module_map.Projector.held_read_aloud(room, prov, None), [])
        self.assertTrue(all(f['visible'] for k, f in room['facts'].items() if k.startswith('seen')))

    def test_firing_the_trigger_makes_the_held_read_aloud_known(self):
        room, prov = _room()
        held = kit_module_map.Projector.held_read_aloud(room, prov, {'offset': 200, 'quote': 'Suddenly'})
        room['triggers'] = [{'id': 'ambush', 'on': {'enter': 'here'}, 'actors': ['mite_1'], 'reveals': held}]
        kit_triggers.compile_triggers(room)
        state = {'actors': {'mite_1': {'status': 'hidden', 'visible': False}}, 'known_facts': []}
        kit_triggers.apply_event(state, room, {'trigger': 'ambush'})
        self.assertEqual(state['known_facts'], ['seen_2', 'seen_3'])
        self.assertEqual(state['triggers_fired'], ['ambush'])

    def test_reveals_must_name_room_facts(self):
        room, _prov = _room()
        room['triggers'] = [{'id': 'ambush', 'on': {'enter': 'here'}, 'actors': ['mite_1'], 'reveals': ['nope']}]
        with self.assertRaises(InvalidChange):
            kit_triggers.compile_triggers(room)


class PlaceFromTheReadAloud(unittest.TestCase):
    def test_the_place_word_used_most_names_the_area(self):
        from runtime import kit_opening
        text = 'Following the forest trails, you see a cave opening. The cave entrance is wide.'
        self.assertEqual(kit_opening.main_place(text), 'cave')
        self.assertEqual(kit_opening.main_place('A quiet trail. The trail bends.'), 'trail')
        self.assertEqual(kit_opening.main_place('Frost glitters everywhere.'), '')


if __name__ == '__main__':
    unittest.main()
