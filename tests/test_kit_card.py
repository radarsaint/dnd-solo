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
        self.assertIn('He must hear, in your words: It hits you for 6 slashing.', lines)

    def test_nothing_settled_is_hers_to_rule(self):
        lines = kit_card.lines({}, {}, {'kind': 'kit_ruling'}, {'accepted_public_event': 'How are you doing that?'})
        self.assertTrue(any(line.startswith('Nothing is settled yet: you rule it.') for line in lines))
        self.assertFalse(any(line.startswith('He must hear') for line in lines))
        self.assertIn('Your tools\' read, a hint only: "How are you doing that?" Use it, ask him something '
                      'better, or rule.', lines)

    def test_a_roll_result_says_what_it_means_for_her(self):
        lines = kit_card.lines({}, {}, {'kind': 'called_check'}, {'check_outcome': {'result': 'pass'}})
        self.assertTrue(any('The roll is in, a pass' in line and 'DC stays behind your screen' in line
                            for line in lines))

    def test_a_hidden_creature_never_goes_on_the_card(self):
        # The packet keeps the unseen out of her view (tests/test_kit_monster_initiative).
        source = {'actors': {'goblin_a': {'name': 'Goblin'}}}
        state = {'actors': {'goblin_a': {'conditions': ['hidden']}}}
        self.assertNotIn('Goblin', ' '.join(kit_card.lines(source, state, {'kind': 'observe'}, {})))

    def test_the_craft_has_its_reason(self):
        lines = kit_card.lines({}, {}, {'kind': 'social'}, {}, 'talk')
        self.assertTrue(any(line.startswith('A good DM here: the person answers in their own voice') for line in lines))


class OnThePacket(Stalls):
    def test_the_card_is_at_the_top_of_a_turn(self):
        self.go_in()
        packet = self.bridge.prepare('I look around the room.', 'l', one_pass=True)
        self.assertEqual(next(iter(packet)), 'first_try')
        card = '\n'.join(packet['first_try'])
        self.assertIn('Where things stand: ', card)
        self.assertIn('A good DM here: what anyone would notice lands without a roll', card)
        # Her eyes only: the card is never the public half of the packet.
        self.assertNotIn('Where things stand', json.dumps(packet['input'].get('public') or {}))


if __name__ == '__main__':
    unittest.main()
