"""Kit's intentions across a room boundary: open threads and plan beats (kit_rooms.carry_intentions).

A thread is a hint the player heard: leaving the room does not pay it off, so it goes on unless
it names a secret of the room left. A plan beat goes on when its owner and roots stand in the room
arrived in; a beat rooted in the room left (its facts, hooks, actors) stays and comes back with a
return. What travels is moved, not copied, so a thread paid off elsewhere does not come back.
Synthetic rooms and the synthetic Map book only.
"""
import unittest

from runtime import kit_plan
from tests.test_kit_campaign_carry import Carry
from test_kit_module_map import Book, ev


def beat(bid, who, roots):
    return {'id': bid, 'who': who, 'toward': f'{bid} goal', 'when': 'soon', 'why': f'{bid} why',
            'roots': roots}


class PlainRooms(Carry):
    """Hand-authored room files linked by room_link (no Module Map)."""

    def test_a_thread_goes_on_into_the_next_room_file(self):
        self.commit(self.runtime, ev('open_threads', plant=[
            {'id': 'drip', 'hint': 'Far below, a steady drip stops, then starts again.'}], close=[],
            turn_id='t'))
        watch = self.runtime.source()['id']
        self.to_carcass()
        state = self.runtime.load()[1]
        self.assertIn('drip', state.get('open_threads') or {})
        left = state['rooms'][watch]['state']
        self.assertNotIn('drip', left.get('open_threads') or {})   # moved, not copied

    def test_a_beat_rooted_in_the_room_left_stays_there_and_comes_back(self):
        fact = next(iter(self.runtime.source()['facts']))
        self.commit(self.runtime, ev('kit_plan', beats=[beat('here', 'kit', [fact])]))
        watch = self.runtime.source()['id']
        self.to_carcass()
        state = self.runtime.load()[1]
        self.assertEqual(kit_plan.current(state), [])
        left = state['rooms'][watch]['state']
        self.assertEqual([b['id'] for b in kit_plan.current(left)], ['here'])
        self.play(self.runtime, 'I go back up the stair.')
        self.assertEqual(self.runtime.source()['id'], watch)
        self.assertEqual([b['id'] for b in kit_plan.current(self.runtime.load()[1])], ['here'])


class MapBook(Book):
    """Module Map rooms of one book: agenda agents span the book; each room has its own facts."""

    def test_a_thread_paid_off_elsewhere_does_not_come_back(self):
        self.play('1')
        self.commit(ev('open_threads', plant=[
            {'id': 'wheel', 'hint': 'The wheel squeals now and then, as if something jams it.'},
            {'id': 'paymaster', 'hint': "The miller's sister pays him; he flinched at the mill."}],
            close=[], turn_id='t'))
        state = self.commit(ev('move', exit='way_2'))
        self.assertIn('wheel', state['open_threads'])
        self.commit(ev('open_threads', plant=[], close=['wheel'], turn_id='u'))   # paid off in the yard
        self.commit(ev('move', exit='way_1'))
        state = self.commit(ev('move', exit='way_1'))   # back to the bridge
        self.assertEqual(self.runtime.source()['id'], self.room('1')['id'])
        self.assertNotIn('wheel', state.get('open_threads') or {})
        self.assertIn('paymaster', state['open_threads'])   # the room's own secret thread is back

    def test_a_book_wide_beat_travels_and_a_room_beat_stays(self):
        self.play('1')
        self.commit(ev('kit_plan', beats=[
            beat('gang', 'mill_gang', ['mill_gang:hurry_loading']),   # an agenda that spans the book
            beat('toll', 'brannoc_vey', ['brannoc_vey:ask_toll']),    # he is not in the yard
            beat('fact', 'kit', ['dm_1']),                            # room 1's dm_1, not room 2's
        ]))
        state = self.commit(ev('move', exit='way_2'))
        self.assertEqual([b['id'] for b in kit_plan.current(state)], ['gang'])
        left = state['rooms'][self.room('1')['id']]['state']
        self.assertEqual(sorted(b['id'] for b in kit_plan.current(left)), ['fact', 'toll'])
        self.commit(ev('move', exit='way_1'))
        state = self.commit(ev('move', exit='way_1'))
        self.assertEqual(sorted(b['id'] for b in kit_plan.current(state)), ['fact', 'gang', 'toll'])


class Rule(unittest.TestCase):
    def test_fact_and_hook_roots_are_local_to_their_room(self):
        left = {'facts': {'dm_1': {}}}
        here = {'facts': {'dm_1': {}}, 'actors': {}}
        go, stay = kit_plan.travelling([beat('a', 'kit', ['dm_1']), beat('b', 'kit', ['hook:x'])],
                                       left, here, {})
        self.assertEqual((go, [b['id'] for b in stay]), ([], ['a', 'b']))

    def test_an_owner_missing_here_keeps_the_beat_home(self):
        go, stay = kit_plan.travelling([beat('a', 'nobody', ['x'])], {}, {'actors': {}}, {})
        self.assertEqual((go, [b['id'] for b in stay]), ([], ['a']))


def load_tests(loader, tests, pattern):
    """Only this file's tests: the fixture classes' own tests run in their own modules."""
    suite = unittest.TestSuite()
    for cls in (PlainRooms, MapBook, Rule):
        for name in sorted(vars(cls)):
            if name.startswith('test'):
                suite.addTest(cls(name))
    return suite


if __name__ == '__main__':
    unittest.main()
