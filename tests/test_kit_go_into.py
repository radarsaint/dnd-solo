"""Kit's go says where the PC stops: into: true puts him inside the place he reaches, not on
its doorstep (kit_acts go). A purchased-book playtest: Kit narrated the PC walking into a
tunnel; the engine left him at the threshold, where nothing inside could be seen."""

import unittest
from pathlib import Path

from runtime import kit_rooms
from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
from runtime.state_context import Runtime
from test_kit_module_map import SHEET, Book

SAID = {'segments': [{'speaker': 'Kit', 'text': 'You walk on.'}]}


class GoInto(Book):
    def bridge(self, manifests=False):
        session = str(Path(self.tmp) / 'go.sqlite')
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms['1'])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10),
                             manifests=manifests)

    def go(self, into):
        bridge = self.bridge()
        packet = bridge.prepare('I head for the mill yard.', one_pass=True)
        offer = packet['input']['private']['acts']['go']
        way = offer.get('hint') or next(iter(offer['exits']))
        decl = {'exit': way, 'how': 'walk', **({'into': True} if into else {})}
        bridge.complete(packet['turn_id'], {'decision': {'go': decl}, 'performance': SAID})
        self.assertEqual(self.runtime.source()['id'], self.room('2')['id'])
        return self.runtime.load()[1]['area']

    def test_into_puts_the_pc_inside(self):
        self.assertEqual(self.go(into=True), self.room('2')['starting_area'])

    def test_without_into_the_doorstep_stands(self):
        area = self.go(into=False)
        self.assertNotEqual(area, self.room('2')['starting_area'])
        self.assertTrue(self.room('2')['areas'][area].get('outside'))


    def test_at_the_threshold_the_way_in_says_so_and_takes_him_in(self):
        # Book A long run: at a landing's threshold the only exit read "The way back to <the
        # landing>"; Kit took it for leaving and asked four turns running instead of going in.
        area = self.go(into=False)
        bridge = KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))
        packet = bridge.prepare('I go in.', one_pass=True)
        offer = packet['input']['private']['acts']['go']
        start = self.room('2')['starting_area']
        name = self.room('2')['areas'][start].get('name') or start
        way_in = [key for key, label in offer['exits'].items() if label.startswith('Into ')]
        self.assertEqual(len(way_in), 1, offer['exits'])
        self.assertIn(name, offer['exits'][way_in[0]])
        bridge.complete(packet['turn_id'], {'decision': {'go': {'exit': way_in[0], 'how': 'walk'}},
                                            'performance': SAID})
        state = self.runtime.load()[1]
        self.assertNotEqual(area, start)
        self.assertEqual(state['area'], start)

    def test_the_rule_teaches_the_threshold(self):
        bridge = self.bridge(manifests=True)
        first = bridge.prepare('I head for the mill yard.', 'travel', one_pass=True)
        session = first['session_manifest']
        rule = session['body']['act_rules']['go']
        for words in ('{"exit": "<a listed exit>"', 'threshold', 'Into ...', '"into": true'):
            self.assertIn(words, rule)
        exit_id = first['input']['private']['acts']['go']['hint']
        bridge.complete('travel', {'decision': {'go': {'exit': exit_id}}, 'performance': SAID})
        next_packet = bridge.prepare('I go in.', 'inside', one_pass=True)
        self.assertEqual(next_packet['session_manifest'], {'hash': session['hash'], 'cached': True})
        card = '\n'.join(next_packet['first_try'])
        # The tools read "I go in." as a move: whether he goes is hers to say, in plain words.
        self.assertIn("The tools read the player's words as leaving here", card)
        self.assertIn('Whether he goes is yours to say', card)
        self.assertNotIn(rule, card)
        self.assertEqual(bridge.rehydrate('inside')['session_manifest'], session)


class Inward(unittest.TestCase):
    ROOM = {'starting_area': 'here', 'areas': {'here': {}, 'door': {'outside': True}},
            'exits': {'w': {'areas': ['here', 'door']}}}

    def test_an_open_way_leads_in_and_a_secret_one_does_not(self):
        self.assertEqual(kit_rooms.inward(self.ROOM, 'door'), 'here')
        secret = {**self.ROOM, 'exits': {'w': {'areas': ['here', 'door'], 'secret': True}}}
        self.assertEqual(kit_rooms.inward(secret, 'door'), 'door')
        self.assertEqual(kit_rooms.inward(self.ROOM, 'here'), 'here')



class TheMoveIsHers(GoInto):
    """Book A table test (2026-12-15): "I step out" read as leaving, she left go out, her words kept
    him where he was, and the engine moved him anyway. A read move is now her question to answer."""

    def test_none_keeps_him_where_he_is(self):
        bridge = self.bridge()
        start = self.runtime.source()['id']
        packet = bridge.prepare('I head for the mill yard.', one_pass=True)
        self.assertTrue(packet['input']['private']['acts']['go'].get('hint'))
        bridge.complete(packet['turn_id'], {'decision': {'go': {'exit': 'none'}},
                                            'performance': {'segments': [{'speaker': 'Kit', 'text':
                                                'The mill yard is a fair walk yet. Before you go, is there anything here you want first?'}]}})
        self.assertEqual(self.runtime.source()['id'], start)

    def test_left_out_it_comes_back_to_her(self):
        from runtime.state_context import InvalidChange
        bridge = self.bridge()
        start = self.runtime.source()['id']
        packet = bridge.prepare('I head for the mill yard.', one_pass=True)
        with self.assertRaises(InvalidChange) as caught:
            bridge.complete(packet['turn_id'], {'decision': {}, 'performance': SAID})
        self.assertIn('say whether he goes', str(caught.exception))
        self.assertEqual(self.runtime.source()['id'], start)


if __name__ == '__main__':
    unittest.main()
