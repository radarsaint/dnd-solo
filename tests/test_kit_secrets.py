"""Secrets: one record, one gate, one reveal (runtime/kit_secrets.py; SECRETS-DESIGN T4-T9, T18).

Brendon's rules: the game and Kit both understand what a secret is, they agree on each secret's
gate, and revealing one changes the game state for both. Synthetic millrace fixture only
(tests/fixtures/module_map/millrace.*), original text written for the Module Map contract.
"""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from runtime import kit_adventure, kit_claims, kit_module_map, kit_secrets
from runtime.state_context import InvalidChange, Runtime
from tests.test_kit_module_map import MAP, SHEET, SOURCE, Book, ev

TRAPDOOR = 'Under the loose floorboards: a trapdoor, and the roar of water below.'


def exit_to(source, loc):
    """The exit of a Map room that leads to location ``loc``."""
    for key, edge in source['exits'].items():
        for area in edge['areas']:
            link = (source['areas'].get(area) or {}).get('room_link') or {}
            if (link.get('adventure') or {}).get('location') == loc:
                return key
    raise AssertionError('no exit to %s' % loc)


class Gate(Book):
    """One gate decides: the status table Kit sees and the reveal the engine accepts agree."""

    def test_a_secret_is_earnable_where_its_route_is_open_and_sealed_elsewhere(self):
        self.play('3')
        source, state = self.runtime.source(), self.runtime.load()[1]
        self.assertEqual(kit_secrets.status('trapdoor_to_cellar', source, state), 'earnable')
        row = kit_secrets.packet_view(source, state)['here']['trapdoor_to_cellar']
        self.assertEqual(row['status'], 'earnable')
        self.assertIn('investigation', row['routes'][0]['skills'])
        self.assertEqual(row['player_text'], TRAPDOOR)

    def test_the_same_secret_is_sealed_where_no_route_is_open(self):
        self.play('1')
        source, state = self.runtime.source(), self.runtime.load()[1]
        self.assertEqual(kit_secrets.status('trapdoor_to_cellar', source, state), 'sealed')

    def test_a_reveal_where_no_route_is_open_is_refused_with_the_routes(self):
        self.play('1')
        source, state = self.runtime.source(), self.runtime.load()[1]
        with self.assertRaises(ValueError) as caught:
            kit_secrets.reveal_events(source, state, 'trapdoor_to_cellar', 'check', 'test',
                                      skill='investigation')
        self.assertIn('at 3', str(caught.exception))
        self.assertEqual(self.runtime.load()[1].get('book', {}).get('learned', []), [])

    def test_the_reducer_refuses_an_unknown_secret(self):
        self.play('3')
        with self.assertRaises(InvalidChange):
            self.commit(ev('secret_revealed', secret='no_such_thing', cause='check', learners=['pc']))


class Reveal(Book):
    """A reveal changes the game for both: learned book-wide, its way open, its fact known."""

    def test_a_reveal_opens_the_way_and_the_table_says_earned(self):
        self.play('3')
        source, state = self.runtime.source(), self.runtime.load()[1]
        self.assertNotIn('way_4', state['known_exits'])
        events = kit_secrets.reveal_events(source, state, 'trapdoor_to_cellar', 'check', 'test',
                                           skill='investigation')
        state = self.commit(*events)
        self.assertIn('way_4', state['known_exits'])
        self.assertIn('trapdoor_to_cellar', state['book']['learned'])
        self.assertEqual(kit_secrets.status('trapdoor_to_cellar', source, state), 'earned')
        self.assertEqual(kit_secrets.reveal_events(source, state, 'trapdoor_to_cellar', 'check', 'again',
                                                   skill='investigation'), [])
        self.commit(ev('move', exit='way_4'))
        self.assertEqual(self.runtime.source()['id'], self.room('4')['id'])

    def test_the_engines_own_paths_use_the_one_reveal(self):
        self.play('3')
        events = kit_claims.learned_events(self.runtime.source(), self.runtime.load()[1],
                                           'trapdoor_to_cellar', 'test')
        self.assertEqual([e['type'] for e in events], ['secret_revealed'])


class AcrossRooms(unittest.TestCase):
    """T7: a secret learned in one room file opens its way in another, though that room holds no
    claim for it (a clue found on the mill floor... here moved to the yard, area 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        doc = json.loads(MAP.read_text(encoding='utf-8'))
        clue = doc['clues']['trapdoor_to_cellar']
        clue['found_at'][0]['location'] = '2'  # found in the yard; the way is between 3 and 4
        clue['known_by'] = {}
        mapped = Path(self.tmp) / 'moved.map.json'
        mapped.write_text(json.dumps(doc), encoding='utf-8')
        self.db = Path(self.tmp) / 'kit.sqlite'
        kit_adventure.import_adventure(self.db, text=SOURCE)
        kit_module_map.install(self.db, mapped)
        self.rooms = {}
        for loc in '1234':
            path = kit_adventure.room_file(self.db, loc)
            if not path.is_file():
                kit_adventure.compile_location(self.db, loc, neighbours=False)
            self.rooms[loc] = path
        from runtime import kit_rooms
        self.runtime = Runtime(str(Path(self.tmp) / 'play.sqlite'))
        self.addCleanup(self.runtime.close)
        self.runtime.initialize(kit_rooms.load_room(str(self.rooms['2'])), 'here', room_path=str(self.rooms['2']))

    def commit(self, *events):
        revision, _ = self.runtime.load()
        self.runtime.commit('t%d' % revision, revision, list(events))
        return self.runtime.load()[1]

    def test_learned_in_the_yard_the_trapdoor_is_open_on_the_mill_floor(self):
        source, state = self.runtime.source(), self.runtime.load()[1]
        self.assertNotIn('trapdoor_to_cellar', (self.runtime.source().get('claims') or {}).keys() - {'trapdoor_to_cellar'})
        self.commit(*kit_secrets.reveal_events(source, state, 'trapdoor_to_cellar', 'check', 'test',
                                               skill='investigation'))
        state = self.commit(ev('move', exit=exit_to(self.runtime.source(), '3')))
        floor = self.runtime.source()
        self.assertNotIn('trapdoor_to_cellar', floor.get('claims') or {})
        self.assertIn(exit_to(floor, '4'), state['known_exits'])


class KitsRoll(Book):
    """T4-T6: Kit's roll_call names the secret; the player's passing roll reveals it, speaks its
    player words and opens its way. A fail, or a roll with no secret, reveals nothing."""

    def bridge(self):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = str(Path(self.tmp) / 'roll.sqlite')
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms['3'])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

    def call(self, bridge, secret='trapdoor_to_cellar'):
        packet = bridge.prepare('Can I make a check?', one_pass=True)
        call = {'skill': 'investigation', 'mode': 'normal', 'target': 'none', 'dc': 12,
                'cause': {'kind': 'position', 'ref': 'none', 'roots': []},
                'outcomes': {'pass': 'One board gives under your palm.', 'fail': 'The boards are just boards.'}}
        if secret:
            call['secret'] = secret
        bridge.complete(packet['turn_id'], {'decision': {'roll_call': call}, 'performance': {
            'segments': [{'speaker': 'Kit', 'text': 'Give me an Investigation check.'}]}})
        return packet

    def ledger_types(self):
        return [json.loads(row[0]).get('type') for row in
                self.runtime.db.execute('SELECT body FROM ledger ORDER BY seq').fetchall()]

    def test_kit_sees_the_secret_in_her_packet(self):
        bridge = self.bridge()
        packet = bridge.prepare('I look around the mill floor.', one_pass=True)
        secrets = packet['input']['private']['secrets']
        self.assertEqual(secrets['here']['trapdoor_to_cellar']['status'], 'earnable')
        self.assertIn('roll_call.secret', secrets['rule'])

    def test_a_passed_roll_reveals_its_secret_and_opens_the_way(self):
        bridge = self.bridge()
        self.call(bridge)
        from kit_tells import answer_roll
        packet, answered = answer_roll(bridge, '18')  # Kit-first loop: she confirms the tools' reading
        self.assertIn('that passes', '\n'.join(packet['first_try']))
        self.assertIn('One board gives', answered['spoken'])
        self.assertIn(TRAPDOOR, answered['spoken'])
        state = self.runtime.load()[1]
        self.assertIn('trapdoor_to_cellar', state['book']['learned'])
        self.assertIn('way_4', state['known_exits'])
        self.assertIn('secret_revealed', self.ledger_types())

    def tells_the_watcher(self, bridge, total):
        packet = bridge.prepare(total, one_pass=True)
        return packet, {'decision': {'roll_answer': 'roll'}, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'One board gives under your palm. Above you, the sister keeps watch from the stair.'}]}}

    def test_what_a_passed_roll_finds_she_may_tell_and_it_is_found(self):
        # Book A bench, 2026-12-20: a Perception 18 on the miller saw the key on his belt, and the
        # tools refused her telling it, because the key is its own hidden fact beside the secret.
        # A passed d20 earns what she says it finds; the tools record it as found.
        bridge = self.bridge()
        self.call(bridge)
        packet, said = self.tells_the_watcher(bridge, '18')
        done = bridge.complete(packet['turn_id'], said)
        self.assertIn('sister keeps watch', done['spoken'])
        self.assertIn('dm_1', self.runtime.load()[1]['known_facts'])

    def test_a_thing_on_stage_no_secret_owns_is_hers_to_tell_without_a_roll(self):
        # kf5, 2026-12-31: things plainly on stage were sent back as "still hidden". With no roll
        # pending, a hidden fact no secret owns is hers to tell; the tools record it as found.
        bridge = self.bridge()
        packet = bridge.prepare('I look up at the stair.', one_pass=True)
        done = bridge.complete(packet['turn_id'], {'decision': {}, 'performance': {'segments': [
            {'speaker': 'Kit', 'text': 'Above you, the sister keeps watch from the stair. What do you do?'}]}})
        self.assertIn('sister keeps watch', done['spoken'])
        self.assertIn('dm_1', self.runtime.load()[1]['known_facts'])

    def test_what_a_failed_roll_did_not_find_stays_hidden(self):
        from runtime.kit_agent import PerformanceRejected
        bridge = self.bridge()
        self.call(bridge)
        packet, said = self.tells_the_watcher(bridge, '4')
        with self.assertRaisesRegex(PerformanceRejected, 'still hidden'):
            bridge.complete(packet['turn_id'], said)
        self.assertNotIn('dm_1', self.runtime.load()[1]['known_facts'])

    def test_a_failed_roll_reveals_nothing(self):
        bridge = self.bridge()
        self.call(bridge)
        from kit_tells import answer_roll
        _, answered = answer_roll(bridge, '4')
        self.assertNotIn(TRAPDOOR, answered['spoken'])
        state = self.runtime.load()[1]
        self.assertNotIn('trapdoor_to_cellar', (state.get('book') or {}).get('learned') or [])
        self.assertNotIn('way_4', state['known_exits'])
        self.assertNotIn('secret_revealed', self.ledger_types())

    def bridge_at(self, loc):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = str(Path(self.tmp) / ('at%s.sqlite' % loc))
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms[loc])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

    def test_a_reveal_by_the_handle_on_her_card_reveals_what_it_names(self):
        # Free play, 2026-12-31: the player read a posted notice; Kit looked up "hidden 5", ruled it
        # plain to anyone who reads it, and revealed "hidden 5". Her card names hidden things only by
        # handle, and the reveal took only the secret's inner id, which she is never shown: six
        # tries, no turn. The handle she was given now reveals what it names.
        bridge = self.bridge_at('3')
        packet = bridge.prepare('I pry up the loose floorboards.', one_pass=True)
        done = bridge.complete(packet['turn_id'], {'decision': {'reveals': [
            {'secret': 'hidden 2', 'how': 'judged', 'why': 'She pried the loose boards up with her own hands.'}]},
            'performance': {'segments': [{'speaker': 'Narrator', 'text': TRAPDOOR}]}})
        self.assertIn(TRAPDOOR, done['spoken'])
        state = self.runtime.load()[1]
        self.assertIn('trapdoor_to_cellar', state['book']['learned'])
        self.assertIn('way_4', state['known_exits'])

    def test_a_hidden_creature_she_rules_into_view_by_its_handle_is_seen(self):
        # Free play, 2026-12-31: a goblin broke cover as the player ran past; Kit revealed its
        # handle with her reason and was told it "is not one of the book's secrets". A hidden
        # creature she rules into view is seen: the observed reveal, with her why as the evidence.
        from runtime import state_context
        bridge = self.bridge_at('4')
        packet = bridge.prepare('I wade into the water.', one_pass=True)
        done = bridge.complete(packet['turn_id'], {'decision': {'reveals': [
            {'secret': 'hidden 1', 'how': 'judged', 'why': 'It strikes at anyone who wades in, and she waded in.'}]},
            'performance': {'segments': [{'speaker': 'Narrator', 'text': 'A sluice eel surges out from under the barge.'}]}})
        self.assertIn('sluice eel', done['spoken'])
        source, state = self.runtime.source(), self.runtime.load()[1]
        eel = {**(source['actors'].get('sluice_eel') or {}), **state['actors']['sluice_eel']}
        self.assertFalse(state_context.unperceived(eel))

    def test_a_secret_sealed_from_here_is_dropped_from_the_call(self):
        bridge = self.bridge()
        self.call(bridge, secret='abbey_grain_in_cart')  # found in the yard, not here
        self.assertNotIn('secret', self.runtime.load()[1]['pending_check'])


if __name__ == '__main__':
    unittest.main()
