"""Flags (runtime/kit_flags.py) at the table, on the millrace fixture.

Book A rerun, 2026-12-15: the tools still acted without putting it to Kit. A move made while reading
the rest of the player's words was never flagged; every way into another room landed him at its
door with no say from her; and a roll the tools called came back to her as a line she had to say.
"""

import json
import unittest

from test_kit_secrets_reveals import Variant

from runtime import kit_flags
from runtime.kit_agent import RoomAdjudicator

SAID = {'segments': [{'speaker': 'Kit', 'text': 'Flour lies over every board like a light snow.'}]}


def where(runtime):
    revision, state = runtime.load()
    return runtime.source()['id'], state.get('area')


class AMoveWithMoreWordsIsFlagged(Variant):

    def packet(self):
        bridge = self.bridge('2')
        return bridge, bridge.prepare('I go into the grinding floor and study the flour on the floor.', one_pass=True)

    def test_the_move_reaches_her_as_a_flag_with_door_or_inside(self):
        _, packet = self.packet()
        acts = packet['input']['private']['acts']
        self.assertEqual(acts['go']['hint'], 'way_3')
        card = '\n'.join(packet['first_try'])
        self.assertIn('They go to the Grinding Floor and stop at the way in', card)
        self.assertIn('They go on into the Grinding Floor.', card)

    def pick(self, label, roll=False):
        bridge, packet = self.packet()
        flag = kit_flags.build(packet['input']['private']['acts'])[0]
        letter = next(o['key'] for o in flag['options'] if o['label'].startswith(label))
        decision = {'flags': {flag['id']: letter}}
        if roll:
            decision['roll_call'] = {'skill': 'Investigation', 'mode': 'normal', 'target': 'none', 'dc': 10,
                                     'cause': {'kind': 'normal', 'ref': 'none', 'roots': []},
                                     'outcomes': {'pass': 'Boot shapes under the dust.', 'fail': 'Only flour.'}}
        bridge.complete(packet['turn_id'], {'decision': decision, 'performance': SAID})
        return bridge

    def test_inside_takes_him_inside(self):
        self.pick('They go on into')
        self.assertEqual(where(self.runtime), ('adv-14f9a2c7-3', 'here'))

    def test_from_the_way_in_he_goes_inside_not_out(self):
        # Book A rerun (2026-12-15): stepping from the way in into the place read "You slip out
        # through the way to <a room beyond it>": the way in's exit is named from inside.
        self.pick('They go to the Grinding Floor and stop')
        state = self.runtime.load()[1]
        tools = RoomAdjudicator()
        tools.source = self.runtime.source()
        self.assertEqual(tools._exit_text('way_2', state, 'go'), 'You go into Grinding Floor.')
        self.assertEqual(tools._exit_text('way_2', state, 'unseen'), 'You go into Grinding Floor unnoticed.')

    def test_the_door_stops_him_at_the_door(self):
        self.pick('They go to the Grinding Floor and stop')
        room, area = where(self.runtime)
        self.assertEqual(room, 'adv-14f9a2c7-3')
        self.assertNotEqual(area, 'here')

    def test_inside_and_a_roll_in_one_turn(self):
        bridge = self.pick('They go on into', roll=True)
        self.assertEqual(where(self.runtime), ('adv-14f9a2c7-3', 'here'))
        from kit_tells import answer_roll
        _, answered = answer_roll(bridge, '14')
        self.assertIn('Boot shapes under the dust.', answered.get('spoken') or '')


class TheToolsRollIsAFlag(Variant):
    LINE = 'I creep down the stair, shutter my lantern and listen before I show myself.'

    def packet(self):
        # As in real play: the engine has no dice of its own for the player, so it calls the roll.
        from runtime.kit_agent import RoomAdjudicator, KitChatBridge, RoomAdjudicator
        self.bridge('3')
        bridge = KitChatBridge(self.runtime, RoomAdjudicator())
        packet = bridge.prepare(self.LINE, one_pass=True)
        self.assertEqual(packet['input']['public'].get('action_kind'), 'check_called')
        return bridge, packet

    def test_unanswered_no_roll_is_called_and_her_words_stand(self):
        bridge, packet = self.packet()
        card = '\n'.join(packet['first_try'])
        self.assertIn('The tools think this needs a Stealth roll from the player.', card)
        line = 'There is no stair yet. Where do you look?'
        result = bridge.complete(packet['turn_id'], {'decision': {},
                                                    'performance': {'segments': [{'speaker': 'Kit', 'text': line}]}})
        self.assertIn(line, result.get('spoken') or '')
        self.assertFalse(self.runtime.load()[1].get('pending_check'))
        record = self.runtime.committed_kit_turn(packet['turn_id'])
        self.assertEqual(record['declared']['no_roll'], {'events': 1})

    def test_a_roll_she_called_with_no_target_number_comes_back_to_her(self):
        # Book A rerun (2026-12-15): Persuasion 10 against no DC settled itself as a fail.
        bridge, packet = self.packet()
        bridge.complete(packet['turn_id'], {'decision': {'flags': {'1': 'a'}},
                                            'performance': {'segments': [{'speaker': 'Kit',
                                                                          'text': 'Roll Stealth for it.'}]}})
        answered = bridge.prepare('10', one_pass=True)
        self.assertEqual(answered.get('stage'), 'one_pass', answered)
        self.assertIn('what the roll finds is your call', json.dumps(answered, ensure_ascii=False))

    def test_unanswered_but_she_called_it_in_her_words_the_roll_stands(self):
        bridge, packet = self.packet()
        bridge.complete(packet['turn_id'], {'decision': {},
                                            'performance': {'segments': [{'speaker': 'Kit',
                                                                          'text': 'Give me a Stealth roll for that.'}]}})
        self.assertEqual(self.runtime.load()[1]['pending_check']['skill'], 'stealth')

    def test_her_roll_call_stands_whatever_she_made_of_the_rest_of_the_tools_line(self):
        """A purchased starter, 2026-12-20: the tools' line was their summary and a roll call ("They
        speak to the room. ... Roll Perception."). Her words call the roll when they tell the
        sentence that calls it; the summary is hers to tell or leave."""
        from runtime.kit_agent import _no_roll_unless_she_keeps
        _, packet = self.packet()
        body = {'acts': packet['input']['private']['acts'], 'action': self.LINE, 'events': [],
                'public_event': 'They speak to the room. Roll Stealth for it.'}
        kept = _no_roll_unless_she_keeps(body, {}, 'Shutter that lantern. Give me a Stealth roll.')
        self.assertFalse(kept.get('no_roll'))
        dropped = _no_roll_unless_she_keeps(body, {}, 'The stair creaks under you. Where do you look?')
        self.assertTrue(dropped.get('no_roll'))

    def test_no_roll_needed_and_they_go_on_is_one_ruling(self):
        """A purchased starter adventure, 2026-12-30: "no roll needed" on the tools' roll flag and a go
        in the same turn were refused at commit as a changed event, six times running, however she
        rewrote her words. The move she named replaces the no-roll beat."""
        bridge, packet = self.packet()
        flag = kit_flags.build(packet['input']['private']['acts'])[0]
        start = where(self.runtime)
        exit_key = next(iter(packet['input']['private']['acts']['go']['exits']))
        bridge.complete(packet['turn_id'], {'decision': {'flags': {flag['id']: 'b'},
                                                         'go': {'exit': exit_key, 'how': 'walk'}},
                                            'performance': SAID})
        self.assertNotEqual(where(self.runtime), start)
        self.assertFalse(self.runtime.load()[1].get('pending_check'))

    def test_call_it_keeps_the_roll(self):
        bridge, packet = self.packet()
        flag = kit_flags.build(packet['input']['private']['acts'])[0]
        bridge.complete(packet['turn_id'], {'decision': {'flags': {flag['id']: 'a'}},
                                            'performance': {'segments': [{'speaker': 'Kit',
                                                                          'text': 'Roll Stealth for it.'}]}})
        self.assertEqual(self.runtime.load()[1]['pending_check']['skill'], 'stealth')


class ASlipAnsweringAFlagIsANote(unittest.TestCase):
    """Book A bench, 2026-12-19: "There is no flag 2 this turn" sent her turn back. The flags are
    the tools' questions to her; a slip in answering one is a note, never her turn sent back."""
    FLAG = {'id': '1', 'about': 'roll', 'options': [{'key': 'a', 'label': 'Call it', 'keep': True},
                                                   {'key': 'b', 'label': 'Ask', 'ask': True}],
            'silence': {'no_roll': True}}

    def test_an_unknown_flag_or_option_is_set_aside_with_a_note(self):
        plan = {'flags': {'2': 'a', '1': 'z'}}
        chosen = kit_flags.apply(plan, [self.FLAG])
        slips = ' '.join(item.get('slip') or '' for item in chosen)
        self.assertIn('There was no flag 2 this turn', slips)
        self.assertIn("Flag 1 has no option 'z'", slips)
        self.assertEqual(plan.get('no_roll'), True)  # flag 1 counts as unanswered: its silence

    def test_ask_without_a_question_counts_as_unanswered(self):
        chosen = kit_flags.apply({'flags': {'1': 'b'}}, [self.FLAG])
        self.assertIn('there was no ask_player', chosen[0]['slip'])
        self.assertIsNone(chosen[0]['pick'])

    def test_flags_that_are_not_an_object_are_set_aside(self):
        self.assertIn('flags is an object', kit_flags.apply({'flags': ['a']}, [self.FLAG])[0]['slip'])


class SheReadsAhead(Variant):
    """Book A rerun (2026-12-15): the player walked toward the landing and she could not read it.
    A DM turns the page before the party gets there; what is to be found there stays hidden."""

    def test_a_place_one_way_on_is_hers_to_read(self):
        from runtime import kit_lookup, kit_rooms, kit_secrets
        bridge = self.bridge('2')
        bridge.prepare('I look around the yard.', one_pass=True)
        answer = kit_lookup.look_up(self.runtime, self.runtime.source(), self.runtime.load()[1],
                                    ['Grinding Floor'])['Grinding Floor']
        self.assertIn('This is a place ahead of the player', answer)
        self.assertIn('hidden thing', answer)
        ahead = kit_rooms.load_room(self.rooms['3'])
        for secret in kit_secrets.table(ahead).values():
            if secret.get('player_text'):
                self.assertNotIn(secret['player_text'], answer)


class TouchIsNotAFeeling(unittest.TestCase):
    """Book A rerun (2026-12-15): "You feel under the stern seat" came back as deciding his feelings."""

    def test_feeling_for_something_is_touch(self):
        from runtime.kit_guards import check_player_agency
        from runtime.state_context import InvalidChange
        for line in ('You feel under the stern seat for the plug.', 'You felt along the wall.',
                     'You feel cold water over your boots.'):
            check_player_agency([{'speaker': 'Narrator', 'text': line}])
        from runtime.kit_guards import check_inner_life
        for line in ('You feel under the stern seat for the plug.', 'You felt along the wall.'):
            check_inner_life([{'speaker': 'Narrator', 'text': line}])
        for line in ('You feel afraid.', 'You feel relieved.', 'You feel the weight of every stare.'):
            with self.assertRaises(InvalidChange):   # a note now (check_inner_life), still caught
                check_inner_life([{'speaker': 'Narrator', 'text': line}])


class AWalkHomeIsOneMove(Variant):
    """Book A rerun (2026-12-15): Kit walked the player and Wren home in one telling ("up the stair,
    through the mill, into the yard"), and the tools moved him one place, so the ending never came.
    A DM tells a walk back through known places as one beat; the world follows her words."""

    def go(self, bridge, line, decision):
        packet = bridge.prepare(line, one_pass=True)
        done = bridge.complete(packet['turn_id'], {'decision': decision, 'performance': {'segments': [
            {'speaker': 'Narrator', 'text': 'You go on.'}]}})
        return packet, done

    def walk_to_the_floor(self):
        bridge = self.bridge('1')
        self.go(bridge, 'I go to the mill yard.', {'go': {'exit': 'way_2', 'into': True}})
        self.assertEqual(where(self.runtime), ('adv-14f9a2c7-2', 'here'))
        self.go(bridge, 'I go into the grinding floor.', {'go': {'exit': 'way_3', 'into': True}})
        self.assertEqual(where(self.runtime), ('adv-14f9a2c7-3', 'here'))
        return bridge

    def test_where_he_started_is_a_place_he_can_walk_back_to(self):
        bridge = self.walk_to_the_floor()
        packet = bridge.prepare('I head all the way back the way I came.', one_pass=True)
        places = (packet['input']['private']['acts'].get('go') or {}).get('places') or {}
        self.assertIn('adv-14f9a2c7-1', places, packet['input']['private']['acts'])
        self.assertIn('through Mill Yard', places['adv-14f9a2c7-1'])
        self.assertNotIn('adv-14f9a2c7-2', places)  # one way on is an exit, offered as one

    def test_words_the_tools_cannot_read_still_offer_the_walk(self):
        # Book A rerun: "I bring Wren out into the mill yard to her father" was unread, and that go
        # offer listed exits only.
        bridge = self.walk_to_the_floor()
        packet = bridge.prepare('I take her home.', one_pass=True)
        go = packet['input']['private']['acts'].get('go') or {}
        self.assertIn('adv-14f9a2c7-1', go.get('places') or {}, go)

    def test_go_to_walks_him_all_the_way(self):
        bridge = self.walk_to_the_floor()
        packet, done = self.go(bridge, 'I head all the way back the way I came.', {'go': {'to': 'adv-14f9a2c7-1'}})
        self.assertNotEqual(done.get('stage'), 'rejected', done)
        self.assertEqual(where(self.runtime), ('adv-14f9a2c7-1', 'here'))

    def test_a_place_he_has_not_been_is_not_offered(self):
        bridge = self.bridge('2')
        packet = bridge.prepare('I go into the grinding floor.', one_pass=True)
        self.assertNotIn('places', packet['input']['private']['acts'].get('go') or {})


if __name__ == '__main__':
    unittest.main()
