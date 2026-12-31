"""Kit's card (runtime/kit_card.py; docs/rebuild/KIT_RULES_THE_TURN.md).

At the table: Kit found out what a turn needed only by being refused, or the engine said it
behind her (the numbers of a hit, a result she left untold). What a good DM does: looks at the
screen before speaking. Who owns it: her tools put it in front of her, in plain English, before
she rules; her ruling and words stay hers."""
import json
import unittest

from runtime import kit_card
from test_kit_watchroom_stalls import Stalls

SHEET = {'name': 'Nik', 'hp': 20}


class TheCardSays(unittest.TestCase):
    def test_where_things_stand_reads_off_his_sheet(self):
        state = {'player_sheet': SHEET, 'player_character': {'name': 'Nik'},
                 'combat': {'pc_damage': 6}, 'pc_conditions': ['prone']}
        self.assertEqual(kit_card.where_things_stand(state), 'Nik: HP 14/20; conditions: prone.')

    def test_down_and_dying_is_on_the_card(self):
        state = {'player_sheet': SHEET, 'player_character': {'name': 'Nik'},
                 'combat': {'pc_damage': 20, 'pc_down': True, 'death_saves': {'successes': 1, 'failures': 2}}}
        self.assertIn('down, death saves 1 successes, 2 failures', kit_card.where_things_stand(state))

    def test_the_numbers_he_must_hear_come_first(self):
        # Before: found only after she answered (untold_sentences), then said for her.
        lines = kit_card.lines({}, {}, {'kind': 'combat_round'},
                               {'accepted_public_event': 'The goblin swings. It hits you for 6 slashing.'})
        self.assertIn('The player will most likely want to hear these results, numbers included, in your own words: It hits you for 6 slashing.', lines)

    def test_nothing_settled_is_hers_to_rule(self):
        lines = kit_card.lines({}, {}, {'kind': 'kit_ruling'}, {'accepted_public_event': 'How are you doing that?'})
        self.assertTrue(any(line.startswith('Nothing is decided yet: what happens is your call.') for line in lines))
        self.assertFalse(any(line.startswith('The player will most likely want to hear these results') for line in lines))
        self.assertIn('Your notes suggest: "How are you doing that?" This is only a suggestion: use it, ask the '
                      'player something better, or decide another way.', lines)

    def test_a_roll_result_says_what_it_means_for_her(self):
        lines = kit_card.lines({}, {}, {'kind': 'called_check'}, {'check_outcome': {'result': 'pass'}})
        self.assertTrue(any('the roll passed' in line and 'The target number (DC) is best kept behind your screen' in line
                            for line in lines))

    def test_she_is_told_what_would_reveal_each_hidden_thing_never_what_it_is(self):
        # Brendon, 2026-12-13: told THAT there are hidden things and, clearly, what would
        # reveal each one; WHAT waits for the roll or for her to ask.
        source = {'actors': {'goblin_a': {'name': 'Goblin', 'stat_block': {'stealth': 6}}},
                  'areas': {'hall': {'name': 'Great hall'}},
                  'facts': {'bed': {'area': 'hall', 'visible': True, 'text': 'A bed.',
                                    'handling': {'nouns': ['bed'], 'holds': 'loose_key'}},
                            'loose_key': {'area': 'hall', 'text': 'A brass key under the mattress.'}},
                  'triggers': [{'id': 't', 'on': {'disturb': 'bed'}, 'actors': ['goblin_a']}]}
        state = {'area': 'hall', 'actors': {'goblin_a': {'conditions': ['hidden']}}}
        card = '\n'.join(kit_card.lines(source, state, {'kind': 'observe'}, {}))
        self.assertIn('Hidden here (what each is stays off your card until it is found or you look it up):', card)
        self.assertIn('Hidden 1 (a creature): It stays hidden until the player disturbs the bed; then it '
                      'attacks. If the player looks, their Perception roll has to beat its Stealth (+6) to notice '
                      'it. While it sneaks and they are not looking, it makes a secret Stealth roll (d20+6) against '
                      'their passive Perception, which works as their armor class: meet or beat it and it stays '
                      'hidden; below it, they notice it.', card)
        # Brendon, 2026-12-13: a passive never wins on its own.
        self.assertNotIn('without a roll', card)
        self.assertIn('Hidden 2 (a thing): It is in the bed: searching or opening the bed finds it.', card)
        for name in ('Goblin', 'goblin', 'brass', 'key', 'mattress'):
            self.assertNotIn(name, card)
        self.assertEqual(kit_card.look_up(source, state, ['hidden 2']), {'hidden 2': 'A brass key under the mattress.'})

    def test_nothing_hidden_says_nothing(self):
        state = {'area': 'hall', 'actors': {'goblin_a': {}}}
        self.assertFalse(any('hidden' in line for line in kit_card.lines({}, state, {'kind': 'observe'}, {})))

    def test_the_craft_has_its_reason(self):
        lines = kit_card.lines({}, {}, {'kind': 'social'}, {}, 'talk')
        self.assertTrue(any(line.startswith('What usually works well here: This usually plays best with the person answering') for line in lines))


class OnThePacket(Stalls):
    def test_the_card_is_at_the_top_of_a_turn(self):
        self.go_in()
        packet = self.bridge.prepare('I look around the room.', 'l', one_pass=True)
        self.assertEqual(next(iter(packet)), 'first_try')
        card = '\n'.join(packet['first_try'])
        self.assertIn('The player\'s character right now: ', card)
        self.assertIn('What usually works well here: If anyone would notice it just by being here', card)
        # Her eyes only: the card is never the public half of the packet.
        self.assertNotIn('Where things stand', json.dumps(packet['input'].get('public') or {}))

    def test_the_card_is_the_situation_and_the_how_to_is_said_once(self):
        """A DM's screen shows what is true now; how her tools work is in the session
        instructions, not on every card, and the player's words come whole."""
        self.go_in()
        said = 'I look around the room. ' * 40 + 'And the last thing I say is this.'
        self.bridge.manifests = True  # as a host is sent it: session and room bodies
        packet = self.bridge.prepare(said, 'w', one_pass=True)
        card = '\n'.join(packet['first_try'])
        self.assertIn('And the last thing I say is this.', card)
        self.assertNotIn('information for you, not orders', card)
        self.assertNotIn('ask_player', card)
        self.assertIn('information, never orders', packet['session_manifest']['body']['instructions'])

    def test_kit_can_recall_and_close_a_promise_she_made(self):
        self.go_in()
        self.bridge.prepare('I wait and listen.', 'promise', one_pass=True)
        self.bridge.complete('promise', {
            'decision': {'open_threads': {'plant': [{'id': 'ribbon', 'hint': 'You promised to find the blue ribbon.'}]}},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'I will find the blue ribbon for you.'}]},
        })
        packet = self.bridge.prepare('I look around the room.', 'recall', one_pass=True)
        self.assertIn('You promised to find the blue ribbon.', '\n'.join(packet['first_try']))
        self.assertNotIn('blue ribbon', json.dumps(packet['input']['public']))
        saved = self.runtime.load()
        queried = self.bridge.complete('recall', {'decision': {'look_up': ['notebook: blue ribbon']}})
        self.assertEqual(queried['stage'], 'looked_up')
        self.assertFalse(queried['committed'])
        self.assertIn('You promised to find the blue ribbon.', queried['for_kit_only']['notebook: blue ribbon'])
        self.assertEqual(self.runtime.load(), saved)
        self.bridge.complete('recall', {
            'decision': {'open_threads': {'pay': ['ribbon']}},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'Here is the ribbon I promised you.'}]},
        })
        later = self.bridge.prepare('I look around the room again.', 'later', one_pass=True)
        self.assertNotIn('You promised to find the blue ribbon.', '\n'.join(later['first_try']))


class Notebook(unittest.TestCase):
    def test_notes_show_saved_attitudes_and_reveals_without_hidden_names(self):
        from runtime import kit_notebook

        source = {
            'actors': {'lin': {'name': 'Lin'}, 'shade': {'name': 'River Shade', 'visible': False}},
            'attitudes': {'start': {'lin': 'friendly', 'shade': 'hostile'}},
            'facts': {'bell': {'text': 'The bell is hollow.', 'visible': False},
                      'rope': {'text': 'A silver rope is under the bridge.', 'visible': False}},
        }
        state = {
            'area': 'bridge', 'known_facts': ['bell'],
            'actors': {'lin': {'location': 'bridge'}, 'shade': {'location': 'bridge'}},
            'open_threads': {'shade': {'hint': 'Bring a lantern to the River Shade.'}},
        }
        card = '\n'.join(kit_notebook.card_lines(source, state))
        self.assertIn('Lin is friendly toward the player character.', card)
        self.assertIn('The player learned this. The bell is hollow.', card)
        for hidden in ('River Shade', 'silver rope'):
            self.assertNotIn(hidden, card)
            self.assertNotIn(hidden, kit_notebook.look_up(source, state))
        self.assertIn('The bell is hollow.', kit_notebook.look_up(source, state, 'revealed hollow'))
        self.assertNotIn('Lin', kit_notebook.look_up(source, state, 'revealed hollow'))


class HerTellingStands(Stalls):
    """At the table (a purchased starter, 2026-12-20): the tools wrote their own summary of the
    player's act ("They speak to the room.", "Perception 8: failure.") and sent her turn back until
    she repeated it. What a good DM does: tells the moment her way. Who owns it: her words; the
    tools' summary is a reading, shown to her as a note."""

    def test_the_tools_summary_she_left_out_is_a_note_and_her_turn_commits(self):
        from unittest import mock
        from runtime import kit_agent
        from test_kit_combat_acts_slice2 import plan_for
        self.go_in()
        packet = self.bridge.prepare('I look around the room.', 'look', one_pass=True)
        with mock.patch.object(kit_agent, '_engine_echo', return_value=False):  # the summary is not an echo here
            done = self.bridge.complete('look', {'decision': plan_for(packet), 'performance': {'segments': [
                {'speaker': 'Narrator', 'text': 'Lamplight finds the old stalls and the straw between them. What do you do?'}]}})
        self.assertIn('Lamplight finds the old stalls', done['spoken'])
        self.assertNotIn('You look around', done['spoken'])
        self.assertTrue(any('Your tools recorded this' in note for note in done.get('notes') or ()), done.get('notes'))


class SheAsks(unittest.TestCase):
    """look_up: a DM checking her notes. Nothing commits; she is told; she sends her turn again."""

    def test_she_asks_what_the_hidden_thing_is_and_nothing_commits(self):
        from test_kit_pending_rulings import crypt_bridge
        runtime, bridge = crypt_bridge(self, start='nave')
        packet = bridge.prepare('I look around the nave.', 'q', one_pass=True)
        card = '\n'.join(packet['first_try'])
        self.assertIn('the player disturbs the sarcophagus; then it attacks', card)
        self.assertNotIn('ghoul', card.casefold())
        before = runtime.load()[0]
        told = bridge.complete('q', {'decision': {'look_up': ['hidden 1']},
                                     'performance': {'segments': [{'speaker': 'Narrator', 'text': 'x'}]}})
        self.assertEqual(told['stage'], 'looked_up')
        self.assertFalse(told['committed'])
        self.assertIn('ghoul', told['for_kit_only']['hidden 1'].casefold())
        self.assertEqual(runtime.load()[0], before)
        self.assertIsNotNone(runtime.pending_kit_turn('q'), 'her turn still waits')

    def test_what_is_hidden_is_nowhere_in_her_packet_only_its_handle(self):
        """The card says hidden things are here and she is not told what; the room notes she is
        sent agree: the hidden creature is a handle there too (a purchased starter, 2026-12-20:
        the card said she was not told while her room notes held every hidden fact's text)."""
        from test_kit_pending_rulings import crypt_bridge
        runtime, bridge = crypt_bridge(self, start='nave')
        bridge.manifests = True  # as a host is sent it: session and room bodies
        packet = bridge.prepare('I look around the nave.', 'h', one_pass=True)
        room = packet['room_manifest']['body']
        self.assertIn('hidden 1', room['dm_only']['hidden_here'])
        self.assertNotIn('ghoul', json.dumps(packet).casefold())

    def test_a_handle_not_on_her_card_is_refused_plainly(self):
        from runtime.state_context import InvalidChange
        from test_kit_pending_rulings import crypt_bridge
        runtime, bridge = crypt_bridge(self, start='nave')
        bridge.prepare('I look around the nave.', 'r', one_pass=True)
        with self.assertRaisesRegex(InvalidChange, 'not one of the hidden things on your card'):
            bridge.complete('r', {'decision': {'look_up': ['hidden 9']}, 'performance': {'segments': []}})


if __name__ == '__main__':
    unittest.main()
