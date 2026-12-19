"""The player's sheet beside Kit's words (docs/rebuild/KIT_RULES_THE_TURN.md, her toolset row 6).

At the table: the player learned his HP, spell slots and conditions only when Kit recited them.
What a good DM does: lets the player glance at his own sheet, and keeps her words for the story.
Who owns it: the tools. After each committed turn the result carries ``sheet``, one plain line
read from the state the turn left; the host shows it beside ``spoken``, never inside it.

Real turns through prepare and complete; every die pinned; original fixtures only (the roadcamp,
the carcass room, the crypt, the watchroom)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit_tells import complete_telling
from runtime import kit_card, kit_lifecycle, kit_rooms
from runtime.kit_agent import KitChatBridge, RoomAdjudicator
from runtime.state_context import Runtime
from test_kit_agent import RecordingModel
from test_kit_combat_checkpoints import CAST, DECLINE, OPEN, SHIELD, Camp, shield_only
from test_kit_monster_initiative import ROLL, Room as CarcassRoom
from test_kit_review97b import Room as CryptRoom, crypt, open_tomb
from test_kit_watchroom_stalls import Stalls


def voiced(bridge, turn_id, text):
    """Kit voices the window the fight opened (her own words, ending on a question)."""
    return bridge.complete(turn_id, {'decision': {'window': 'voiced'},
                                     'performance': {'segments': [{'speaker': 'Kit', 'text': text}]}})


def her_turn(bridge, packet, text):
    """Kit's ordinary turn: her plan and her words, through the real complete."""
    plan = RecordingModel().plan(packet['input']['private'])
    plan.update(move='world_description', table_presence='brief', focus_actor='none')
    plan['improv_read'].update(actor_ref='none', actor_basis='none')
    plan['public_brief'].update(reply_to='none', scope='feature')
    return complete_telling(bridge, packet['turn_id'], {'decision': plan, 'performance': {
        'segments': [{'speaker': 'Kit', 'text': text}]}})


class BesideHerWords(unittest.TestCase):
    def assertBeside(self, result):
        """The sheet rides beside spoken and never inside it."""
        self.assertIn('sheet', result, result)
        self.assertNotIn(result['sheet'], result['spoken'])
        self.assertNotIn('HP ', result['spoken'])
        self.assertNotIn('spell slots', result['spoken'])

    def test_hp_after_a_bite_lands_in_the_fight(self):
        room = CarcassRoom(self, npc_roll=lambda: 1, roll=lambda: 12, sheet=shield_only())
        bridge = KitChatBridge(room.runtime, room.adjudicator)
        room.act('I roll the carcass over.', ROLL)
        bridge.prepare('Initiative 1', 'i', one_pass=True)
        first = voiced(bridge, 'i', 'The carcass heaves and a long body bites at your shin. Shield?')
        self.assertBeside(first)
        self.assertTrue(first['sheet'].startswith('Nik: HP 32/32'), first['sheet'])
        bridge.prepare('No.', 'n', one_pass=True)
        bridge.complete('n', {'decision': {'react': {'choice': DECLINE['react']}}, 'performance': {'segments': []}})
        after = voiced(bridge, 'n', 'Teeth sink in and something burns in the wound. Roll a Constitution save: !save con?')
        self.assertBeside(after)
        self.assertEqual(room.state['combat']['pc_damage'], 4)
        self.assertTrue(after['sheet'].startswith('Nik: HP 28/32 · '), after['sheet'])

    def test_a_spell_slot_spent_on_shield_shows_on_his_sheet(self):
        camp = Camp(self)
        bridge = KitChatBridge(camp.runtime, camp.adjudicator)
        bridge.prepare(OPEN, 'h1', one_pass=True)
        before = voiced(bridge, 'h1', 'The captain\'s blade comes for your ribs. Shield, or Chronal Shift?')
        self.assertIn('spell slots left: 1st 4/4, 2nd 3/3, 3rd 2/2', before['sheet'])
        bridge.prepare(CAST, 'h2', one_pass=True)
        packet = bridge.complete('h2', {'decision': {'react': {'choice': SHIELD['react'], 'cast_in_avrae': True}},
                                        'performance': {'segments': []}})
        self.assertEqual(packet['stage'], 'one_pass')
        after = her_turn(bridge, packet, 'The blade skids off your shimmering ward. What do you do?')
        self.assertBeside(after)
        self.assertEqual(camp.state['pc_resources']['slots']['1']['used'], 1)
        self.assertEqual(after['sheet'], 'Nik: HP 32/32 · spell slots left: 1st 3/4, 2nd 3/3, 3rd 2/2 · chronal shift 2/2')

    def test_a_condition_shows_on_his_sheet(self):
        room = CryptRoom(self, sheet='wren', roll=lambda: 15)  # the ghoul's claws hit
        open_tomb(room)
        room.act('Initiative 1')
        bridge = KitChatBridge(room.runtime, room.adjudicator)
        bridge.prepare('Con save 3', 's', one_pass=True)
        result = voiced(bridge, 's', 'A three. Your limbs lock as the cold spreads from the claw marks. '
                                     'Try that Constitution save again at the end of your turn: !save con?')
        self.assertBeside(result)
        self.assertEqual(room.state['pc_conditions'], ['paralyzed'])
        self.assertEqual(result['sheet'], 'Wren: HP 14/21 · paralyzed')

    def test_no_sheet_means_no_sheet_line(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runtime = Runtime(Path(folder.name) / 'kit.sqlite')
        self.addCleanup(runtime.close)
        source = crypt()
        with mock.patch('runtime.state_context.secrets.token_hex', return_value=f'{7:032x}'):
            runtime.initialize(kit_rooms.check_room(source), source['starting_area'])
        bridge = KitChatBridge(runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 1, source=runtime.source()))
        packet = bridge.prepare('I look around.', 'l', one_pass=True)
        result = her_turn(bridge, packet, 'Dust, cold stone and a long quiet. Where do you look first?')
        self.assertIsNotNone(result.get('revision'), result)
        self.assertNotIn('sheet', result)
        self.assertIsNone(kit_card.sheet_line(runtime.load()[1]))


class OutOfCombatAndStatus(Stalls):
    def test_an_ordinary_turn_carries_his_sheet_and_status_shows_it_too(self):
        self.go_in()
        packet = self.bridge.prepare('I look around the room.', 'l', one_pass=True)
        result = her_turn(self.bridge, packet, 'Lamplight, a ledger, a humming warden. What do you do?')
        self.assertTrue(result['sheet'].startswith('Nik: HP 32/32 · spell slots left: 1st 4/4'), result['sheet'])
        self.assertNotIn(result['sheet'], result['spoken'])
        status = kit_lifecycle.status(self.runtime.path)
        self.assertEqual(status['sheet'], result['sheet'])


class TheLine(unittest.TestCase):
    def test_down_and_dying_reads_plainly(self):
        state = {'player_sheet': {'name': 'Nik', 'hp': 20}, 'player_character': {'name': 'Nik'},
                 'combat': {'pc_damage': 20, 'pc_down': True, 'death_saves': {'successes': 1, 'failures': 2}}}
        self.assertEqual(kit_card.sheet_line(state), 'Nik: HP 0/20 · down, death saves: 1 success, 2 failures')


if __name__ == '__main__':
    unittest.main()
