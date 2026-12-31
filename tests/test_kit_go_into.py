"""Kit's go says where the PC stops: into: true puts him inside the place he reaches, not on
its doorstep (kit_acts go). A purchased-book playtest: Kit narrated the PC walking into a
tunnel; the engine left him at the threshold, where nothing inside could be seen."""

import json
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
        # The tools read "I go in." as a move: it reaches her as a flag, in plain words.
        self.assertIn("The tools read the player's words as leaving here", card)
        self.assertIn('left unanswered, it changes nothing', card)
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



class GoIsAlwaysHers(GoInto):
    """A purchased starter adventure, 2026-12-20 (three games, two refusals each): the player set off up the trail and
    added "Kit, what does the forest look like?". The tools read the whole message as table talk and
    left go off her screen, so her move was refused ("No exit is offered") and the character stayed
    behind her words for turns."""

    def test_play_with_an_aside_to_kit_offers_go_and_she_moves_him(self):
        bridge = self.bridge()
        start = self.runtime.source()['id']
        packet = bridge.prepare('"Thanks for everything!" I wave and head off toward the mill yard. Kit, what does '
                                'the road look like as I go?', one_pass=True)
        offer = packet['input']['private']['acts']['go']
        bridge.complete(packet['turn_id'], {'decision': {'go': {'exit': next(iter(offer['exits'])), 'how': 'walk'}},
                                            'performance': SAID})
        self.assertNotEqual(self.runtime.source()['id'], start)


    def test_a_turn_read_as_table_talk_still_offers_go_and_she_moves_him(self):
        """A purchased starter adventure, 2026-12-30: "Yes, Captain, I'll go" in a message with questions
        in it was read as a question to the DM. That route skipped the offers, so her go was never on
        her screen and the move she narrated was refused."""
        for table_talk in (True, False):
            with self.subTest(table_talk=table_talk):
                self.setUp()
                bridge = self.bridge()
                start = self.runtime.source()['id']
                said = ('Can I use my bonus action to grab my pack first? Then I head off toward the mill yard.'
                        if not table_talk else 'Fine, I will go. What do you think, Kit?')
                packet = bridge.prepare(said, one_pass=True, table_talk=table_talk)
                self.assertTrue(packet.get('table_talk'), 'this turn is read as talk to Kit')
                offer = packet['input']['private']['acts']['go']
                bridge.complete(packet['turn_id'], {'decision': {'go': {'exit': next(iter(offer['exits'])), 'how': 'walk'}},
                                                    'performance': SAID})
                self.assertNotEqual(self.runtime.source()['id'], start)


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

    def test_left_unanswered_he_stays_and_nothing_is_refused(self):
        bridge = self.bridge()
        start = self.runtime.source()['id']
        packet = bridge.prepare('I head for the mill yard.', one_pass=True)
        card = '\n'.join(packet['first_try'])
        self.assertIn("Flag 1. The tools read the player's words as leaving here.", card)
        self.assertIn('Ignore this: the tools misread the player', card)
        self.assertEqual(packet['input']['private']['flags'][0]['letters']['a'], {'go': {'exit': packet['input']['private']['acts']['go']['hint']}})
        bridge.complete(packet['turn_id'], {'decision': {}, 'performance': SAID})
        self.assertEqual(self.runtime.source()['id'], start)

    def flagged(self, answer):
        bridge = self.bridge()
        start = self.runtime.source()['id']
        packet = bridge.prepare('I head for the mill yard.', one_pass=True)
        from runtime import kit_flags
        flag = kit_flags.build(packet['input']['private']['acts'])[0]
        if callable(answer):
            answer = answer(flag)
        bridge.complete(packet['turn_id'], {'decision': {'flags': {flag['id']: answer}}, 'performance': SAID})
        return start, flag, self.runtime.committed_kit_turn(packet['turn_id'])

    def test_her_letter_moves_him(self):
        start, flag, _ = self.flagged('a')
        self.assertTrue(flag['options'][0]['label'].startswith('They '))
        self.assertNotEqual(self.runtime.source()['id'], start)

    def test_a_misread_goes_on_the_list(self):
        start, flag, record = self.flagged(lambda flag: {
            'pick': next(o['key'] for o in flag['options'] if o.get('ignore') == 'misread'),
            'why': 'He was only pointing.'})
        self.assertEqual(self.runtime.source()['id'], start)
        self.assertEqual(record['flags'][0]['ignore'], 'misread')
        self.assertEqual(record['flags'][0]['why'], 'He was only pointing.')
        # The list we read later.
        import contextlib, io
        from tools import kit_misreads
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            kit_misreads.main([str(self.runtime.path)])
        self.assertIn('1 misread marked.', out.getvalue())
        self.assertIn('Kit: He was only pointing.', out.getvalue())

    def test_unclear_words_she_asks_and_he_stays(self):
        def ask(flag):
            return next(o['key'] for o in flag['options'] if 'ask them what they mean' in o['label'])
        bridge = self.bridge()
        start = self.runtime.source()['id']
        packet = bridge.prepare('I head for the mill yard.', one_pass=True)
        from runtime import kit_flags
        letter = ask(kit_flags.build(packet['input']['private']['acts'])[0])
        bridge.complete(packet['turn_id'], {
            'decision': {'flags': {'1': letter},
                         'ask_player': {'about': 'where he heads', 'question': 'Now, or once you have looked around here?'}},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'Now, or once you have looked around here?'}]}})
        self.assertEqual(self.runtime.source()['id'], start)
        self.assertTrue(self.runtime.committed_kit_turn(packet['turn_id'])['flags'][0]['asked'])

    def slipped(self, answer):
        """Her flag answer slips: the turn commits, he stays, and her notes say what slipped."""
        bridge = self.bridge()
        start = self.runtime.source()['id']
        packet = bridge.prepare('I head for the mill yard.', one_pass=True)
        from runtime import kit_flags
        flag = kit_flags.build(packet['input']['private']['acts'])[0]
        result = bridge.complete(packet['turn_id'], {'decision': {'flags': {flag['id']: answer(flag)}},
                                                     'performance': SAID})
        self.assertEqual(self.runtime.source()['id'], start)
        return ' '.join(result.get('notes') or [])

    def test_unclear_without_a_question_is_a_note_and_he_stays(self):
        notes = self.slipped(lambda flag: next(o['key'] for o in flag['options'] if o.get('ask')))
        self.assertIn('there was no ask_player, so it counts as unanswered', notes)

    def test_a_letter_that_is_not_there_is_a_note_naming_which_are(self):
        notes = self.slipped(lambda flag: 'z')
        self.assertIn("has no option 'z' (the options were a,", notes)

if __name__ == '__main__':
    unittest.main()
