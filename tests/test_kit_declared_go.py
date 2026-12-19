"""Kit names the move: go (docs/rebuild/KIT_NAMES_THE_MOVE.md).

The engine stops reading travel out of English. Out of a fight, a turn with a known way out
offers ``go``. Kit declares the exit however the player put it, the engine checks it and moves
him, and her declaration replaces the router's read. Synthetic: the carcass room (hall, stair).
"""
import unittest
from unittest import mock

from runtime import kit_acts
from runtime.kit_agent import KitChatBridge, PendingRuling, RoomAdjudicator, mains_if_undeclared
from runtime.state_context import InvalidChange
from test_kit_combat_acts_slice2 import plan_for
from test_kit_monster_initiative import Room

# Nothing the router knows: no exit word, no travel verb it reads.
UNREAD = 'I make for the landing above.'
SAID = {'segments': [{'speaker': 'Kit', 'text': 'You take the steps two at a time.'}]}


def bridge_her_turn_without_go(test, bridge, line, turn):
    """Out of a fight, words main cannot read reach Kit with go offered; a decision without go is
    her turn as she told it: it commits and the PC stays (free play, 2026-12-18: the fallback never
    overrides her out of a fight). Returns the committed result."""
    packet = bridge.prepare(line, turn, one_pass=True)
    test.assertIn('go', packet['input']['private']['acts'])
    area = bridge.runtime.load()[1].get('area')
    plan = plan_for(packet)
    plan.pop('go', None)
    result = bridge.complete(turn, {'decision': plan, 'performance': {'segments': [
        {'speaker': 'Narrator', 'text': 'You hold.'}]}})
    test.assertIn('You hold.', result['spoken'])
    test.assertEqual(bridge.runtime.load()[1].get('area'), area)
    return result


# A test whose subject is main's refusal itself, not the go offer: hold the offer back.
no_go_offer = mock.patch.object(RoomAdjudicator, '_go_instead', return_value=None)


def refused_unless_kit_goes(test, runtime, resolve, line):
    """Words main refuses, with a way out of here: the turn offers go and carries main's refusal,
    word for word, as its fallback. Nothing moves and nothing commits from the words alone."""
    revision, _ = runtime.load()
    with mock.patch.object(RoomAdjudicator, '_go_instead', return_value=None), \
            test.assertRaises(PendingRuling) as caught:
        resolve(runtime, line)
    result = resolve(runtime, line)
    test.assertEqual(result.offers['go']['fallback']['message'], str(caught.exception))
    test.assertFalse([event for event in result.events if event.get('type') == 'move'])
    test.assertEqual(runtime.load()[0], revision)


def bridge_turn(test, action, go=None, turn_id='g1'):
    room = Room(test)
    bridge = KitChatBridge(room.runtime, room.adjudicator)
    packet = bridge.prepare(action, turn_id, one_pass=True)
    extra = {'go': go} if go is not None else {}
    return room, packet, bridge.complete(turn_id, {'decision': plan_for(packet, **extra), 'performance': SAID})


class GoIsOffered(unittest.TestCase):
    def test_a_turn_with_a_known_way_out_offers_go(self):
        room = Room(self)
        result = room.adjudicator.resolve('I look around.', *room.runtime.load())
        self.assertEqual(result.offers['go']['exits'], {'stair': 'A stair climbs out of the hall.'})
        self.assertIsNone(result.offers['go']['hint'])

    def test_the_routers_read_is_only_a_hint(self):
        room = Room(self)
        result = room.adjudicator.resolve('I take the stair up.', *room.runtime.load())
        self.assertEqual(result.offers['go']['hint'], 'stair')

    def test_words_the_router_cannot_read_are_offered_not_refused(self):
        room = Room(self)
        result = room.adjudicator.resolve(UNREAD, *room.runtime.load())
        self.assertIn('stair', result.offers['go']['exits'])
        self.assertFalse(any(e.get('type') == 'move' for e in result.events), 'nothing moves from the words')

    def test_no_go_in_a_fight(self):
        room = Room(self)
        room.act('I roll the carcass over.', handles={'target': 'carcass', 'act': 'roll'})
        self.assertTrue(room.state.get('combat'))
        result = room.adjudicator.resolve('I look around.', *room.runtime.load())
        self.assertNotIn('go', result.offers or {})


class GoDeclared(unittest.TestCase):
    def test_her_declaration_moves_him_where_the_router_could_not(self):
        room, packet, done = bridge_turn(self, UNREAD, go={'exit': 'stair', 'how': 'climb'})
        self.assertEqual(packet['input']['private']['acts']['go']['exits'], {'stair': 'A stair climbs out of the hall.'})
        self.assertEqual(room.state['area'], 'stair')
        self.assertEqual(done['spoken'], 'Kit: You take the steps two at a time.')

    def test_none_keeps_him_here_and_leaves_the_engines_answer(self):
        room, _packet, _done = bridge_turn(self, 'I look up the stair.', go={'exit': 'none'})
        self.assertEqual(room.state['area'], 'hall')

    def test_an_exit_not_offered_is_refused(self):
        with self.assertRaises(InvalidChange):
            kit_acts.check_go({'exit': 'trapdoor'}, {'exits': {'stair': 'A stair.'}})
        with self.assertRaises(InvalidChange):
            kit_acts.check_go({'exit': 'stair', 'how': 'burrow'}, {'exits': {'stair': 'A stair.'}})
        self.assertEqual(kit_acts.check_go({'exit': 'stair', 'how': 'fly'}, {'exits': {'stair': 'A stair.'}}),
                         {'exit': 'stair', 'how': 'fly'})

    def test_left_undeclared_the_dead_end_is_the_engines(self):
        body = {'acts': {'go': {'exits': {'stair': 'A stair.'}, 'fallback': {'message': 'No ruling.', 'attempt': True}}}}
        self.assertIsNotNone(mains_if_undeclared(body, {}))
        self.assertIsNone(mains_if_undeclared(body, {'go': {'exit': 'stair'}}))


if __name__ == '__main__':
    unittest.main()
