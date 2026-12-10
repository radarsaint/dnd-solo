"""A check the book asks for before a moment ("make a Perception check... tell me the total").

The roll resolves against the book's DC; the moment then arrives either way (the trigger fires,
its people show, its held read-aloud becomes known). It is not a combat flag: nobody attacks.
Synthetic: the carcass fixture with an arrival trigger. No book text.
"""
import unittest

from runtime import kit_triggers
from runtime.state_context import InvalidChange
from test_kit_monster_initiative import Room, carcass


def arrival(dc=10):
    source = carcass()
    source['facts']['skitter'] = {'area': 'hall', 'visible': False,
                                  'text': 'Something skitters out from behind the pillars.'}
    source['triggers'] = [{'id': 'arrival', 'on': {'enter': 'hall'}, 'actors': ['centipede_a', 'centipede_b'],
                           'starts_combat': False, 'check': {'skill': 'perception', 'dc': dc},
                           'reveals': ['skitter']}]
    return source


class BookCheckBeforeTheMoment(unittest.TestCase):
    def test_a_bare_number_answers_the_books_check_and_the_moment_arrives(self):
        room = Room(self, source=arrival(dc=10))
        result = room.act('14.')
        self.assertIn('Perception 14: success.', result.public_event)
        state = room.state
        self.assertIn('arrival', state['triggers_fired'])
        self.assertIn('skitter', state['known_facts'])
        self.assertNotEqual(state['actors']['centipede_a']['status'], 'hidden')
        self.assertFalse((state.get('combat') or {}).get('status'), 'a check is not a fight')

    def test_a_failed_check_still_brings_the_moment(self):
        room = Room(self, source=arrival(dc=15))
        result = room.act('I got a 9')
        self.assertIn('Perception 9: failure.', result.public_event)
        self.assertIn('arrival', room.state['triggers_fired'])
        self.assertIn('skitter', room.state['known_facts'])

    def test_another_act_first_calls_the_check_and_the_roll_answers_it(self):
        room = Room(self, source=arrival(dc=10))
        result = room.act('I look around.')
        self.assertIn('Roll Perception.', result.public_event)
        pending = room.state['pending_check']
        self.assertEqual((pending['skill'], pending['check_trigger'], pending['dc']), ('perception', 'arrival', 10))
        self.assertNotIn('skitter', room.state['known_facts'])
        result = room.act('12')
        self.assertIn('Perception 12: success.', result.public_event)
        self.assertIn('skitter', room.state['known_facts'])
        self.assertFalse(room.state.get('pending_check'))


class BookCheckShape(unittest.TestCase):
    def test_check_is_a_skill_and_a_dc(self):
        source = arrival()
        source['triggers'][0]['check'] = {'skill': 'perception'}
        with self.assertRaises(InvalidChange):
            kit_triggers.compile_triggers(source)
        source['triggers'][0]['check'] = {'skill': 'juggling', 'dc': 10}
        with self.assertRaises(InvalidChange):
            kit_triggers.compile_triggers(source)

    def test_rolls_that_answer_it(self):
        for said, total in (('14.', 14), ('I got a 14', 14), ('Perception 12', 12)):
            self.assertEqual(kit_triggers.check_roll(said, 'perception'), total, said)
        self.assertIsNone(kit_triggers.check_roll('I walk toward the pillars.', 'perception'))


if __name__ == '__main__':
    unittest.main()
