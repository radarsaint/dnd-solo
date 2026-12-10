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
    def bridge(self):
        session = str(Path(self.tmp) / 'go.sqlite')
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms['1'])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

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


class Inward(unittest.TestCase):
    ROOM = {'starting_area': 'here', 'areas': {'here': {}, 'door': {'outside': True}},
            'exits': {'w': {'areas': ['here', 'door']}}}

    def test_an_open_way_leads_in_and_a_secret_one_does_not(self):
        self.assertEqual(kit_rooms.inward(self.ROOM, 'door'), 'here')
        secret = {**self.ROOM, 'exits': {'w': {'areas': ['here', 'door'], 'secret': True}}}
        self.assertEqual(kit_rooms.inward(secret, 'door'), 'door')
        self.assertEqual(kit_rooms.inward(self.ROOM, 'here'), 'here')


if __name__ == '__main__':
    unittest.main()
