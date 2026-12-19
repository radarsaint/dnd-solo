"""Who travels with the party (runtime/kit_with_party.py). A purchased-book playtest: Kit said a
creature attached itself to the PC once fed (the book says it follows), and it was gone from the
next room. Kit declares with_party; the follower then goes where the PC goes, into the next room
and back, and leaving is declared the same way."""
import json
import unittest
from pathlib import Path

from runtime import kit_with_party
from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
from runtime.state_context import InvalidChange, Runtime
from test_kit_module_map import SHEET, Book

SAID = {'segments': [{'speaker': 'Kit', 'text': 'He shoulders his pack and falls in beside you.'}]}


class TravelsWithTheParty(Book):
    def bridge(self):
        session = str(Path(self.tmp) / 'party.sqlite')
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms['1'])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

    def turn(self, bridge, line, decision=None):
        packet = bridge.prepare(line, one_pass=True)
        decision = dict(decision or {})
        hint = ((packet['input']['private'].get('acts') or {}).get('go') or {}).get('hint')
        if hint and 'go' not in decision:
            decision['go'] = {'exit': hint}  # Kit confirms the move the tools read: it is hers to say
        bridge.complete(packet['turn_id'], {'decision': decision, 'performance': SAID})
        return packet

    def here(self):
        view = self.runtime.player_view()
        return [actor['name'] for actor in view['actors']]

    def joined(self, bridge):
        self.turn(bridge, 'I ask Brannoc to come along.', {'with_party': {'joins': ['brannoc_vey']}})
        self.assertIn('brannoc_vey', kit_with_party.travelling(self.runtime.load()[1]))

    def test_a_follower_is_present_in_the_next_room(self):
        bridge = self.bridge()
        name = self.room('1')['actors']['brannoc_vey']['name']
        self.joined(bridge)
        self.turn(bridge, 'I go to the mill yard.')
        self.assertEqual(self.runtime.source()['id'], self.room('2')['id'])
        self.assertIn(name, self.here())
        packet = bridge.prepare('I look around.', one_pass=True)
        present = [p['actor'] for p in packet['input']['private']['story_brief']['present']]
        self.assertIn('brannoc_vey', present)  # Kit's brief knows who he is in the new room

    def test_the_room_left_does_not_keep_a_twin(self):
        bridge = self.bridge()
        name = self.room('1')['actors']['brannoc_vey']['name']
        self.joined(bridge)
        self.turn(bridge, 'I go to the mill yard.')
        self.turn(bridge, 'I go into the mill yard.')  # doorstep model, as in test_kit_module_map
        self.turn(bridge, 'I go back to the toll bridge.')
        self.assertEqual(self.runtime.source()['id'], self.room('1')['id'])
        self.assertEqual(self.here().count(name), 1)

    def test_a_leaver_stays_where_they_left(self):
        bridge = self.bridge()
        name = self.room('1')['actors']['brannoc_vey']['name']
        self.joined(bridge)
        self.turn(bridge, 'I go to the mill yard.')
        self.turn(bridge, 'I tell Brannoc to wait here.', {'with_party': {'leaves': ['brannoc_vey']}})
        self.assertNotIn('brannoc_vey', kit_with_party.travelling(self.runtime.load()[1]))
        self.turn(bridge, 'I go into the mill yard.')
        self.assertNotIn(name, self.here())  # he waits at the doorstep
        self.turn(bridge, 'I go back to the toll bridge.')
        self.assertEqual(self.runtime.source()['id'], self.room('1')['id'])
        self.assertNotIn(name, self.here())
        self.turn(bridge, 'I go to Mill Bridge.')  # in from its doorstep
        self.turn(bridge, 'I go to the mill yard.')  # back where he stayed: room 2 still knows him
        self.assertEqual(self.runtime.source()['id'], self.room('2')['id'])
        self.assertIn('brannoc_vey', self.runtime.source()['actors'])
        bridge.prepare('I look around.', one_pass=True)

    def test_kits_call_on_an_unread_act_stands(self):
        # A purchased-book playtest: the engine could not read the act and offered go with its
        # refusal as the fallback; Kit made the call (with_party) and left go out. Her call stands.
        bridge = self.bridge()
        packet = bridge.prepare('I steal everything in the room.', one_pass=True)
        self.assertTrue(bridge.runtime.pending_kit_turn(packet['turn_id'])['body']['acts']['go'].get('tools_read'))
        bridge.complete(packet['turn_id'], {'decision': {'with_party': {'joins': ['brannoc_vey']}},
                                            'performance': SAID})
        self.assertIn('brannoc_vey', kit_with_party.travelling(self.runtime.load()[1]))

    def test_only_someone_here_and_seen_can_join(self):
        bridge = self.bridge()
        packet = bridge.prepare('I ask the thug to come along.', one_pass=True)
        with self.assertRaises(InvalidChange):
            bridge.complete(packet['turn_id'], {'decision': {'with_party': {'joins': ['thug_1']}},
                                                'performance': SAID})
        self.assertFalse(kit_with_party.travelling(self.runtime.load()[1]))


class FollowsInsideARoom(unittest.TestCase):
    def test_a_move_inside_a_room_takes_the_follower(self):
        state = {'area': 'b', 'actors': {'dog': {'location': 'a'}}, 'with_party': {'dog': {'card': {}}}}
        kit_with_party.follow_move(state)
        self.assertEqual(state['actors']['dog']['location'], 'b')



class BlowsMissTheParty(unittest.TestCase):
    """A purchased-book playtest: 'I cut at the nearest one' in an ambush chose the creature
    travelling with the PC, which is not in the fight, and the turn crashed."""

    def test_an_unnamed_blow_never_lands_on_a_traveller_or_companion(self):
        from runtime import kit_combat
        state = {'with_party': {'dog': {'card': {}, 'from_room': 'r1'}}, 'party': {'ally': {}}}
        for line in ('I cut at the nearest one.', 'I hit him.'):
            self.assertEqual(kit_combat._default_target(line, {}, state, ['dog', 'ally', 'foe']), 'foe', line)
        self.assertIsNone(kit_combat._default_target('I cut at the nearest one.', {}, state, ['dog']))


    def test_kit_is_not_offered_a_traveller_with_no_place_in_the_fight(self):
        from runtime import kit_combat_acts
        source = {'combat': {'actors': {'foe': {'ac': 10, 'hp': 5}}}}
        state = {'area': 'here', 'combat': {'status': 'running'}, 'with_party': {'dog': {}},
                 'actors': {k: {'location': 'here', 'status': 'alive', 'visible': True} for k in ('dog', 'foe')}}
        self.assertEqual(kit_combat_acts.offer(source, state)['targets'], ['foe'])


if __name__ == '__main__':
    unittest.main()
