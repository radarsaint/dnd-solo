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
        self.assertIn('Tell the player these results in your own words, numbers included: It hits you for 6 slashing.', lines)

    def test_nothing_settled_is_hers_to_rule(self):
        lines = kit_card.lines({}, {}, {'kind': 'kit_ruling'}, {'accepted_public_event': 'How are you doing that?'})
        self.assertTrue(any(line.startswith('Nothing is decided yet: you decide what happens.') for line in lines))
        self.assertFalse(any(line.startswith('Tell the player these results') for line in lines))
        self.assertIn('Your notes suggest saying: "How are you doing that?" This is only a suggestion. Use it, '
                      'ask the player something better, or just decide.', lines)

    def test_a_roll_result_says_what_it_means_for_her(self):
        lines = kit_card.lines({}, {}, {'kind': 'called_check'}, {'check_outcome': {'result': 'pass'}})
        self.assertTrue(any('the roll passed' in line and 'Never say the target number (DC).' in line
                            for line in lines))

    def test_she_is_told_that_something_is_hidden_never_what(self):
        # Brendon, 2026-12-13: she sees THAT there are hidden things; WHAT waits for the roll.
        source = {'actors': {'goblin_a': {'name': 'Goblin'}},
                  'facts': {'loose_stone': {'area': 'hall', 'text': 'A loose stone hides a key.'},
                            'mural': {'area': 'hall', 'text': 'A mural.', 'visible': True}}}
        state = {'area': 'hall', 'actors': {'goblin_a': {'conditions': ['hidden']}}}
        card = ' '.join(kit_card.lines(source, state, {'kind': 'observe'}, {}))
        self.assertIn('Something here is hidden: one creature the player has not noticed and one thing the '
                      'player has not found. You are not told what yet.', card)
        for name in ('Goblin', 'goblin', 'stone', 'key'):
            self.assertNotIn(name, card)

    def test_nothing_hidden_says_nothing(self):
        state = {'area': 'hall', 'actors': {'goblin_a': {}}}
        self.assertFalse(any('hidden' in line for line in kit_card.lines({}, state, {'kind': 'observe'}, {})))

    def test_the_craft_has_its_reason(self):
        lines = kit_card.lines({}, {}, {'kind': 'social'}, {}, 'talk')
        self.assertTrue(any(line.startswith('How a good DM handles this: The person answers in their own voice') for line in lines))


class OnThePacket(Stalls):
    def test_the_card_is_at_the_top_of_a_turn(self):
        self.go_in()
        packet = self.bridge.prepare('I look around the room.', 'l', one_pass=True)
        self.assertEqual(next(iter(packet)), 'first_try')
        card = '\n'.join(packet['first_try'])
        self.assertIn('The player\'s character right now: ', card)
        self.assertIn('How a good DM handles this: If anyone would notice it just by being here', card)
        # Her eyes only: the card is never the public half of the packet.
        self.assertNotIn('Where things stand', json.dumps(packet['input'].get('public') or {}))


if __name__ == '__main__':
    unittest.main()
