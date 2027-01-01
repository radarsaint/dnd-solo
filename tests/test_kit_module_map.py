"""The Module Map overlay and the world across rooms (runtime/kit_module_map.py; W2-WORLD).

Synthetic fixture only: tests/fixtures/module_map/millrace.* is original example text written
for the Module Map contract (docs/rebuild/MODULE_MAP.md), not a published book.
"""
import copy
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from runtime import kit_adventure, kit_claims, kit_lifecycle, kit_module_map, kit_rooms, kit_skim, kit_situation
from runtime.state_context import InvalidChange, Runtime
from kit_tells import she_goes

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests' / 'fixtures' / 'module_map'
MAP = FIXTURE / 'millrace.map.json'
SOURCE = (FIXTURE / 'millrace.source.txt').read_text(encoding='utf-8')
SHEET = ROOT / 'tests' / 'fixtures' / 'characters' / 'nik.json'


def ev(kind, **fields):
    return dict(type=kind, evidence='test', **fields)


class Book(unittest.TestCase):
    """A prepared book with its Map attached, and a play session on it."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Path(self.tmp) / 'kit.sqlite'
        kit_adventure.import_adventure(self.db, text=SOURCE)
        kit_adventure.compile_location(self.db, '1', neighbours=False)  # compiled before the Map
        self.report = kit_module_map.install(self.db, MAP)
        self.rooms = {}
        for loc in '1234':
            path = kit_adventure.room_file(self.db, loc)
            if not path.is_file():
                kit_adventure.compile_location(self.db, loc, neighbours=False)  # compiled after
            self.rooms[loc] = path
        self.runtime = None

    def tearDown(self):
        if self.runtime is not None:
            self.runtime.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def room(self, loc):
        return kit_rooms.load_room(str(self.rooms[loc]))  # the loader's own mount check

    def play(self, loc='1'):
        self.runtime = Runtime(str(Path(self.tmp) / 'play.sqlite'))
        self.runtime.initialize(self.room(loc), 'here', room_path=str(self.rooms[loc]))
        return self.runtime

    def commit(self, *events):
        revision, _ = self.runtime.load()
        self.runtime.commit('t%d' % revision, revision, list(events))
        return self.runtime.load()[1]


class ExitChoice(Book):
    """Which exit a travel line means, on Map rooms (#247): the most specific words win, a word of
    the place the PC stands in names none of its exits, and the Map's checked connection sentence
    (\"A door leads into the mill at area 3.\") names its exit. Never a wrong-location commit."""

    def taken(self, loc, action):
        from runtime.kit_agent import PendingRuling, RoomAdjudicator
        self.plays = getattr(self, 'plays', 0) + 1
        runtime = Runtime(str(Path(self.tmp) / ('exit%d.sqlite' % self.plays)))
        self.addCleanup(runtime.close)
        runtime.initialize(self.room(loc), 'here', room_path=str(self.rooms[loc]))
        state = runtime.load()[1]
        adjudicator = RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10, source=runtime.source())
        try:
            return adjudicator._exit_taken(action, state)
        except PendingRuling as exc:
            return 'ask: %s' % exc

    def test_the_door_into_the_mill_is_the_grinding_floor_not_the_mill_bridge(self):
        self.assertEqual(self.taken('2', 'I go through the door into the mill.'), 'way_3')

    def test_the_way_back_is_still_named_by_its_own_words(self):
        for action in ('I go back across the bridge.', 'I head out the gate.', 'I go to Mill Bridge.'):
            self.assertEqual(self.taken('2', action), 'way_1', action)

    def test_destination_names_still_work(self):
        self.assertEqual(self.taken('2', 'I go to Grinding Floor.'), 'way_3')
        self.assertEqual(self.taken('1', 'I go to Mill Yard.'), 'way_2')

    def test_the_map_connection_sentence_names_the_exit(self):
        room = self.room('2')
        self.assertIn('door', room['exits']['way_3']['aliases'])
        self.assertNotIn('door', room['exits']['way_1']['aliases'])


class Overlay(Book):
    def test_the_map_checks_clean_and_a_moved_quote_is_refused(self):
        doc = json.loads(MAP.read_text(encoding='utf-8'))
        self.assertEqual(kit_module_map.check(doc, SOURCE), [])
        bad = copy.deepcopy(doc)
        bad['people']['brannoc_vey']['presence']['offset'] += 3
        self.assertTrue(any('not at its offset' in p for p in kit_module_map.check(bad, SOURCE)))
        bad = copy.deepcopy(doc)
        bad['book']['source_sha256'] = '0' * 64
        self.assertTrue(kit_module_map.check(bad, SOURCE))

    def test_every_room_carries_the_map_and_mounts(self):
        self.assertEqual(self.report['overlaid'], ['1'])  # compiled before: overlaid in place
        for loc in '1234':
            room = self.room(loc)
            self.assertEqual(room['_module_map']['location'], loc)
        one = self.room('1')
        keeper = one['actors']['brannoc_vey']
        self.assertEqual(keeper['immediate_goal'], 'turn back anyone who asks about the abbey grain')
        self.assertEqual(keeper['goal_authority'], 'source')
        self.assertIn('ask_toll', one['agenda']['agents']['brannoc_vey']['moves'])
        self.assertEqual(one['story']['here']['hooks'][0]['id'], 'toll')
        self.assertIn('sister_pays_brannoc', one['claims'])

    def test_a_book_trigger_starts_a_fight_and_is_never_deferred(self):
        yard = self.room('2')
        (trigger,) = yard['triggers']
        self.assertEqual(trigger['id'], 'cart_fight')
        self.assertTrue(trigger['starts_combat'])
        self.assertNotIn('_deferred', trigger)
        self.assertEqual(trigger['actors'], ['thug_1', 'thug_2'])
        self.assertEqual(yard['_timed_procedures'][0]['kind'], 'warn_and_return')
        self.assertEqual(self.room('3')['claims']['trapdoor_to_cellar']['reveals_exit'], 'way_4')

    def test_a_map_pinned_to_another_source_is_not_used(self):
        self.assertIsNotNone(kit_module_map.load_for(self.db, self.room('1')['_module_map']['source_sha256']))
        self.assertIsNone(kit_module_map.load_for(self.db, 'f' * 64))

    def test_a_bad_map_is_refused_and_nothing_is_written(self):
        doc = json.loads(MAP.read_text(encoding='utf-8'))
        doc['people']['thug']['location'] = '9'
        path = kit_module_map.map_path(self.db)
        before = path.read_text(encoding='utf-8')
        with self.assertRaises(kit_module_map.MapError) as caught:
            kit_module_map.install(self.db, doc)
        self.assertTrue(any("unknown location '9'" in p for p in caught.exception.problems))
        self.assertEqual(path.read_text(encoding='utf-8'), before)

    def test_the_cli_attaches_a_map(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = kit_adventure.main(['map', '--db', str(self.db), '--module-map', str(MAP)])
        self.assertEqual(code, 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result['stage'], 'module_map_attached')
        self.assertEqual(sorted(result['recompiled']), ['1', '2', '3', '4'])  # re-attach: compiled fresh
        self.assertIn('_module_map', self.room('2'))

    def test_map_rooms_skip_the_situation_reading_and_the_skim_prune(self):
        runtime = self.play('2')
        self.assertIsNone(kit_situation.prepare(runtime, 'I look around.', 'turn-1'))
        path = Path(self.tmp) / 'stamped.json'
        path.write_text(json.dumps(self.room('2')), encoding='utf-8')
        kit_skim._stamp_beat(str(path), {'place_noun': 'yard', 'people': [], 'source_verified': True})
        stamped = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(stamped['actors'], self.room('2')['actors'])
        self.assertEqual(stamped['triggers'], self.room('2')['triggers'])
        self.assertEqual(stamped['_opening_place'], 'yard')


class CompatibilityChecker(unittest.TestCase):
    def test_checks_the_actual_runtime_and_projects_the_fixture(self):
        cmd = [sys.executable, str(ROOT / 'docs/rebuild/module_map_check.py'),
               str(MAP), str(FIXTURE / 'millrace.source.txt')]
        checked = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stderr + checked.stdout)
        self.assertEqual(json.loads(checked.stdout)['status'], 'valid')
        projected = subprocess.run(cmd + ['--project', str(ROOT)], cwd=ROOT,
                                   capture_output=True, text=True)
        self.assertEqual(projected.returncode, 0, projected.stderr + projected.stdout)
        self.assertEqual(json.loads(projected.stdout)['locations'], ['1', '2', '3', '4'])


class WorldAcrossRooms(Book):
    """E1: the book's live state follows the player; each room sees only what it carries."""

    def test_clocks_attitudes_and_threads_cross_rooms_and_come_back(self):
        self.play('1')
        self.commit(ev('agenda_turn', acted=['mill_gang'], ticks={'barge_departure': 2}),
                    ev('attitude_shift', cause='a kind word', shifts=[
                        {'actor': 'brannoc_vey', 'from': 'indifferent', 'to': 'friendly'}]),
                    ev('open_threads', plant=[
                        {'id': 'wheel', 'hint': 'The wheel squeals now and then, as if something jams it.'},
                        {'id': 'paymaster', 'hint': "The miller's sister pays him; he flinched at the mill."}],
                       close=[], turn_id='t'))
        state = self.commit(ev('move', exit='way_2'))  # into the yard: another room file
        self.assertEqual(self.runtime.source()['id'], self.room('2')['id'])
        self.assertEqual(state['agenda']['clocks']['barge_departure'], 2)
        self.assertNotIn('brannoc_vey', state.get('attitudes') or {})  # not in this room
        self.assertEqual(state['book']['attitudes']['brannoc_vey']['level'], 'friendly')
        self.assertIn('wheel', state['open_threads'])
        self.assertNotIn('paymaster', state['open_threads'])  # names an unrevealed secret of room 1
        self.commit(ev('move', exit='way_1'))  # into the yard proper
        state = self.commit(ev('agenda_turn', acted=['mill_gang'], ticks={'barge_departure': 1}))
        state = self.commit(ev('move', exit='way_1'))  # back to the bridge
        self.assertEqual(self.runtime.source()['id'], self.room('1')['id'])
        self.assertEqual(state['attitudes']['brannoc_vey']['level'], 'friendly')
        self.assertEqual(state['agenda']['clocks']['barge_departure'], 3)  # not room 1's old 2
        self.assertEqual(set(state['open_threads']), {'wheel', 'paymaster'})
        self.assertEqual(state['book']['visited'], ['1', '2'])

    def test_a_learned_claim_reaches_only_rooms_that_carry_it(self):
        self.play('1')
        self.commit(ev('claim_learned', claim='sister_pays_brannoc'))
        state = self.commit(ev('move', exit='way_2'))
        self.assertNotIn('sister_pays_brannoc', (state.get('claims') or {}).get('learned') or ())
        self.assertIn('sister_pays_brannoc', state['book']['learned'])
        self.commit(ev('move', exit='way_1'))
        state = self.commit(ev('move', exit='way_3'))  # the grinding floor carries the claim
        self.assertIn('sister_pays_brannoc', state['claims']['learned'])


class SecretWays(Book):
    """E2: learning a claim that reveals an exit makes the way known, and it can be taken."""

    def test_finding_the_trapdoor_opens_the_way_down(self):
        self.play('3')
        _, state = self.runtime.load()
        self.assertNotIn('way_4', state['known_exits'])
        events = kit_claims.learned_events(self.runtime.source(), state, 'trapdoor_to_cellar', 'test')
        self.assertEqual([e['type'] for e in events], ['secret_revealed'])  # the one reveal (kit_secrets)
        state = self.commit(*events)
        self.assertIn('way_4', state['known_exits'])
        self.commit(ev('move', exit='way_4'))
        self.assertEqual(self.runtime.source()['id'], self.room('4')['id'])

    def test_finding_it_teaches_the_players_words_not_the_dms(self):
        # truth quotes DM prose ("drops to area 4"); the fact the PC learns is learned_text
        self.play('3')
        source = self.runtime.source()
        claim = source['claims']['trapdoor_to_cellar']
        said = source['facts'][claim['fact']]['text']
        self.assertEqual(said, claim['learned_text'])
        self.assertNotIn('area 4', said)

    def test_a_claim_with_no_way_reveals_nothing_more(self):
        self.play('2')
        _, state = self.runtime.load()
        events = kit_claims.learned_events(self.runtime.source(), state, 'abbey_grain_in_cart', 'test')
        self.assertEqual([e['type'] for e in events], ['secret_revealed'])
        before = list(state['known_exits'])
        self.assertEqual(self.commit(*events)['known_exits'], before)


class ToldTruths(Book):
    """E6: an actor who knows a claim and tells it as the truth: the player has learned it."""

    def items(self, speaker, stance, claim='sister_pays_brannoc'):
        return [{'claim': claim, 'about': 'x:y/z', 'truth': 't', 'roots': [speaker], 'holder': speaker,
                 'speaker': speaker, 'stance': stance, 'version': 'He says who pays him.', 'why': 'He hates the work.'}]

    def test_a_truth_from_a_knower_is_learned_and_a_lie_is_not(self):
        self.play('1')
        source, (_, state) = self.runtime.source(), self.runtime.load()
        packet = kit_claims.claims_here(source, state, None)
        told = kit_claims.said_events(self.items('brannoc_vey', 'truth'), 'turn', packet, state, source)
        self.assertEqual([e['type'] for e in told], ['claim_said', 'secret_revealed'])
        self.assertEqual((told[1]['cause'], told[1]['by']), ('told', 'brannoc_vey'))
        lied = kit_claims.said_events(self.items('brannoc_vey', 'lie'), 'turn', packet, state, source)
        self.assertEqual([e['type'] for e in lied], ['claim_said'])
        state = self.commit(*told)
        self.assertIn('sister_pays_brannoc', state['claims']['learned'])
        fact = source['claims']['sister_pays_brannoc'].get('fact')
        if fact and source['facts'][fact]['area'] == state['area']:
            self.assertIn(fact, state['known_facts'])  # its fact here is revealed with it

    def test_someone_who_only_guesses_teaches_nothing(self):
        self.play('2')
        source, (_, state) = self.runtime.source(), self.runtime.load()
        packet = kit_claims.claims_here(source, state, None)
        self.assertEqual(packet['claims']['abbey_grain_in_cart']['npc_bands']['mastiff'], 'close')
        said = kit_claims.said_events(self.items('mastiff', 'truth', 'abbey_grain_in_cart'), 'turn', packet,
                                      state, source)
        self.assertEqual([e['type'] for e in said], ['claim_said'])


class Endings(Book):
    """E3: the book's ending is detected over session state; the packet and status say so."""

    def test_the_clock_filling_ends_the_module(self):
        self.play('1')
        state = self.commit(ev('agenda_turn', acted=['mill_gang'], ticks={'barge_departure': 5}))
        self.assertIsNone(state['book']['ending'])
        self.assertIsNone(kit_module_map.packet_view(self.runtime.source(), state))
        self.assertEqual(kit_lifecycle.status(str(self.runtime.path))['module']['status'], 'in_progress')
        state = self.commit(ev('agenda_turn', acted=['mill_gang'], ticks={'barge_departure': 1}))
        self.assertEqual(state['book']['ending']['id'], 'barge_gone')
        view = kit_module_map.packet_view(self.runtime.source(), state)
        self.assertTrue(view['complete'])
        self.assertIn('If it leaves, the abbey grain is lost.', view['rule'])
        module = kit_lifecycle.status(str(self.runtime.path))['module']
        self.assertEqual((module['status'], module['ending'], module['kind']), ('complete', 'barge_gone', 'failure'))

    def test_book_conditions_hold_over_the_whole_session(self):
        self.play('1')
        source = self.runtime.source()
        _, state = self.runtime.load()
        holds = lambda cond, s: kit_module_map.holds(cond, source, s)
        self.assertTrue(holds({'location_reached': '1'}, state))
        self.assertFalse(holds({'location_reached': '4'}, state))
        state = dict(state, book=dict(state.get('book') or {}, learned=['trapdoor_to_cellar'], visited=['1', '4']))
        self.assertTrue(holds({'clue_learned': 'trapdoor_to_cellar'}, state))
        self.assertTrue(holds({'all': [{'location_reached': '4'}, {'clue_learned': 'trapdoor_to_cellar'}]}, state))
        self.assertFalse(holds({'judged': 'If the characters return the grain to the abbey'}, state))
        self.assertFalse(holds({'any': [{'judged': 'x'}, {'location_reached': '3'}]}, state))


class JudgedEndings(Book):
    """An ending whose condition is Kit's call (judged) is reached only by Kit declaring it in
    decision.module_ending; the engine never detects one. Book A's only success ending is judged."""

    def _bridge(self):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = str(Path(self.tmp) / 'judged.sqlite')
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms['1'])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

    def _complete(self, bridge, turn_id, decision):
        return bridge.complete(turn_id, {'decision': decision, 'performance': {'segments': [
            {'speaker': 'Narrator', 'text': 'The abbot counts the sacks and nods.'}]}})

    def _status(self):
        return kit_lifecycle.status(str(self.runtime.path))['module']

    def test_the_packet_offers_the_judged_endings_and_kit_declares_one(self):
        from runtime.kit_agent import PerformanceRejected
        bridge = self._bridge()
        packet = bridge.prepare('I tell Brannoc the grain is going back to the abbey.', one_pass=True)
        module = packet['input']['private']['module']
        self.assertFalse(module['complete'])
        self.assertEqual([e['id'] for e in module['judged_endings']], ['grain_returned'])  # barge_gone is a clock
        # Book A run 7 (2026-12-18): it sat in the module block with no word on her card.
        self.assertIn('declare module_ending {"id": "grain_returned"', '\n'.join(packet['first_try']))
        refused = ({'id': 'barge_gone', 'why': 'The barge has gone downstream now.'},  # detected, not judged
                   {'id': 'grain_returned', 'why': 'ok'},  # no reason in play
                   {'id': 'grain_returned'})
        for decl in refused:
            with self.subTest(decl=decl), self.assertRaises(PerformanceRejected):
                self._complete(bridge, packet['turn_id'], {'module_ending': decl})
            self.assertEqual(self._status()['status'], 'in_progress')
        self._complete(bridge, packet['turn_id'], {'module_ending': {
            'id': 'grain_returned', 'why': 'The PC delivered the abbey grain to the abbot this turn.'}})
        module = self._status()
        self.assertEqual((module['status'], module['ending'], module['kind']), ('complete', 'grain_returned', 'success'))
        state = self.runtime.load()[1]
        self.assertTrue(state['book']['ending']['judged'])
        # The next packet says the adventure is over and offers nothing more to declare.
        packet = bridge.prepare('I look around the yard.', one_pass=True)
        module = packet['input']['private']['module']
        self.assertTrue(module['complete'])
        self.assertNotIn('judged_endings', module)
        self.assertNotIn('declare module_ending', '\n'.join(packet['first_try']))
        with self.assertRaises(PerformanceRejected):
            self._complete(bridge, packet['turn_id'], {'module_ending': {
                'id': 'grain_returned', 'why': 'Again, the grain is back home now.'}})

    def test_a_book_whose_map_names_no_ending_is_hers_to_end(self):
        # 2026-12-31: three free games played a starter to its end; the map listed no endings, so
        # nothing could record it finished. A DM always knows when the story is over.
        source = {'_module_map': {'source_sha256': 'x', 'location': 'here', 'book': {'endings': []}}}
        offer = kit_module_map.judged_offer(source, {})
        self.assertEqual([e['id'] for e in offer], ['story_complete'])
        decl = {'id': 'story_complete', 'why': 'The lost heir is home and the quest giver has what she asked for.'}
        kit_module_map.check_module_ending(decl, source, {})
        state = {}
        kit_module_map.apply_ending(source, state, kit_module_map.ending_event(decl, 't9'))
        self.assertEqual(kit_module_map.status_view(state)['status'], 'complete')
        self.assertEqual(kit_module_map.judged_offer(source, state), [])
        # A book that lists its endings keeps them: no generic one beside them.
        listed = {'_module_map': {'source_sha256': 'y', 'book': {'endings': [
            {'id': 'won', 'kind': 'success', 'text': 'Won.', 'when': {'judged': 'they won'}}]}}}
        self.assertEqual([e['id'] for e in kit_module_map.judged_offer(listed, {})], ['won'])

    def test_no_declaration_no_ending(self):
        bridge = self._bridge()
        packet = bridge.prepare('I tell Brannoc the grain is going back to the abbey.', one_pass=True)
        self._complete(bridge, packet['turn_id'], {})
        self.assertEqual(self._status()['status'], 'in_progress')

    def test_a_detected_ending_latched_first_stands(self):
        self.play('1')
        state = self.commit(ev('agenda_turn', acted=['mill_gang'], ticks={'barge_departure': 6}))
        self.assertEqual(state['book']['ending']['id'], 'barge_gone')
        self.assertEqual(kit_module_map.judged_offer(self.runtime.source(), state), [])
        state = self.commit(ev('module_ending', ending='grain_returned'))  # a raw event cannot overwrite it
        self.assertEqual(state['book']['ending']['id'], 'barge_gone')

    def test_the_event_names_a_judged_ending_of_this_book(self):
        from runtime.state_context import InvalidChange
        self.play('1')
        for name in ('barge_gone', 'no_such_ending'):
            with self.subTest(name=name), self.assertRaises(InvalidChange):
                self.commit(ev('module_ending', ending=name))

    def test_needs_judgment_reads_nested_conditions(self):
        needs = kit_module_map._needs_judgment
        self.assertTrue(needs({'judged': 'x'}))
        self.assertTrue(needs({'any': [{'location_reached': '3'}, {'all': [{'said': {'text': 'y'}}]}]}))
        self.assertFalse(needs({'clock_full': 'barge_departure'}))
        self.assertFalse(needs({'all': [{'location_reached': '4'}, {'clue_learned': 'k'}]}))


class WorldResponseOn(Book):
    """E5: in a Map room world response is offered with no flag, and no situation stage runs."""

    def test_map_rooms_offer_world_response_by_default(self):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = str(Path(self.tmp) / 'session.sqlite')
        opened = start_session(session, str(SHEET), room=str(self.rooms['1']))
        self.assertTrue(opened.get('committed'))
        self.runtime = Runtime(session)
        for flag in (False, True):
            bridge = KitChatBridge(self.runtime, RoomAdjudicator(), world_response=flag)
            packet = bridge.prepare('I walk up to the toll booth.', one_pass=True)
            self.assertEqual(packet['stage'], 'one_pass')  # no situation_required stage
            offered = packet['input']['private']['world_response']['actors']
            self.assertEqual(offered['brannoc_vey']['goal_authority'], 'source')
            bridge.abandon(packet['turn_id'])


class MapRoomTurns(Book):
    """#247 at the host boundary: a search in a Map room with nothing hidden is an ordinary turn,
    not a stalling fork, and crossing a named way is travel."""

    def _bridge(self, loc, roll=10):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = str(Path(self.tmp) / ('t%s.sqlite' % loc))
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms[loc])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: roll, npc_roll=lambda: 10))

    def _turn(self, bridge, action):
        packet = bridge.prepare(action, one_pass=True)
        self.assertEqual(packet.get('stage'), 'one_pass', packet)
        body = json.loads(self.runtime.db.execute('SELECT body FROM kit_pending WHERE turn_id=?',
                                                  (packet['turn_id'],)).fetchone()[0])
        bridge.complete(packet['turn_id'], {'decision': she_goes(packet), 'performance': {'segments': [
            {'speaker': 'Narrator', 'text': 'You do it.'}]}})
        return [e['type'] for e in body.get('events') or ()], self.runtime.load()[1]

    def test_searching_where_nothing_is_hidden_is_a_turn_not_a_fork(self):
        bridge = self._bridge('1', roll=1)
        for action in ('I search the toll booth.', 'I search the bridge.'):
            events, state = self._turn(bridge, action)
            self.assertNotIn('claim_learned', events)
            self.assertNotIn('reveal_exit', events)
            self.assertEqual(self.runtime.source()['id'], self.room('1')['id'])

    def test_crossing_to_a_named_place_travels_there(self):
        for action in ('I cross the bridge to the mill yard.', 'I walk across the bridge.',
                       'I make my way to the mill yard.'):
            with self.subTest(action=action):
                if self.runtime is not None:
                    self.runtime.close()
                self.setUp()
                events, _ = self._turn(self._bridge('1'), action)
                self.assertIn('move', events)
                self.assertEqual(self.runtime.source()['id'], self.room('2')['id'])

    def test_crossing_without_a_way_stays_put(self):
        bridge = self._bridge('1')
        from runtime.kit_agent import PendingRuling
        for action in ('I cross my arms and wait.', 'I load my crossbow.'):
            try:
                events, _ = self._turn(bridge, action)
            except PendingRuling:
                events = []  # refused for a ruling: no turn, and certainly no travel
            self.assertNotIn('move', events)
            self.assertEqual(self.runtime.source()['id'], self.room('1')['id'])

    def test_the_move_classifier_reads_crossing_as_movement(self):
        from runtime import kit_moves
        self.assertEqual(kit_moves.classify('I cross the bridge to the mill yard.'), 'move')
        self.assertEqual(kit_moves.classify('I walk across the bridge.'), 'move')
        self.assertNotEqual(kit_moves.classify('I cross my arms and wait.'), 'move')
        self.assertNotEqual(kit_moves.classify('I load my crossbow.'), 'move')


class ArrivingInALocation(Book):
    """Book A rerun step 4 ("go into the mill and study the flour"): on the turn that crosses a
    Module Map way, Kit's private context is the room arrived in, not the room left, and a check
    she calls on the way in survives the room swap, so the player's bare roll answers it."""

    def _bridge(self, fresh=False):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = Path(self.tmp) / 'arrive.sqlite'
        if fresh and session.exists():
            session.unlink()
        session = str(session)
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms['1'])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

    def test_the_room_left_is_not_kits_context_on_the_way_out(self):
        bridge = self._bridge()
        packet = bridge.prepare('I stay here and look around.', one_pass=True)
        self.assertIn('sister pays Brannoc', json.dumps(packet['input']['private'], ensure_ascii=False))
        bridge.abandon(packet['turn_id'])
        packet = bridge.prepare('I go to the mill yard.', one_pass=True)
        private = packet['input']['private']
        self.assertEqual(private['dm_context']['source_id'], self.room('2')['id'])
        self.assertIn('Mill Yard', json.dumps(private['story_brief'], ensure_ascii=False))
        # Codex review of #272: the whole private packet, not only dm_context. Nothing of the
        # room left is in any block except the public dialogue history the player already heard.
        for key, block in private.items():
            if key == 'dialogue_history':
                continue
            text = json.dumps(block, ensure_ascii=False)
            for word in ('sister pays', 'Brannoc', 'toll', 'mill_gang'):
                self.assertNotIn(word, text, key)
        # What commits events this turn is left out: those events land in the room left.
        for key in ('agenda_here', 'claims_here'):
            self.assertNotIn(key, private)

    def test_a_check_called_on_the_way_in_crosses_and_the_roll_answers_it(self):
        bridge = self._bridge()
        packet = bridge.prepare('I go to the mill yard and study the cart.', one_pass=True)
        bridge.complete(packet['turn_id'], {'decision': {**she_goes(packet), 'roll_call': {
            'skill': 'Perception', 'mode': 'normal', 'target': 'none', 'dc': 12,  # a target number settles it in one call
            'cause': {'kind': 'normal', 'ref': 'cart', 'roots': []},
            'outcomes': {'pass': 'The cart has been moved recently.', 'fail': 'The cart tells you nothing.'}}},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'Roll me Perception.'}]}})
        self.assertEqual(self.runtime.source()['id'], self.room('2')['id'])
        _, state = self.runtime.load()
        self.assertEqual((state.get('pending_check') or {}).get('skill'), 'perception')
        self.assertTrue(state.get('prepared_roll'))
        from kit_tells import answer_roll
        packet, _ = answer_roll(bridge, '17')  # was PendingRuling: the call was archived with room 1
        self.assertIn('that passes', '\n'.join(packet['first_try']))
        self.assertIsNone(self.runtime.load()[1].get('pending_check'))

    def test_an_answered_check_is_not_left_behind_in_the_room_left(self):
        # Codex review of #272 (P2): the crossed check was copied, so the archived room kept a twin
        # that came back on return and let a second roll answer it again.
        bridge = self._bridge()
        packet = bridge.prepare('I go to the mill yard and study the cart.', one_pass=True)
        bridge.complete(packet['turn_id'], {'decision': {**she_goes(packet), 'roll_call': {
            'skill': 'Perception', 'mode': 'normal', 'target': 'none', 'dc': 12,  # a target number settles it in one call
            'cause': {'kind': 'normal', 'ref': 'cart', 'roots': []},
            'outcomes': {'pass': 'The cart has been moved recently.', 'fail': 'The cart tells you nothing.'}}},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'Roll me Perception.'}]}})
        from kit_tells import answer_roll
        answer_roll(bridge, '17')
        self.assertIsNone(self.runtime.load()[1].get('pending_check'))
        for line in ('I go into the mill yard.', 'I go back to the toll bridge.'):  # doorstep model
            packet = bridge.prepare(line, one_pass=True)
            bridge.complete(packet['turn_id'], {'decision': she_goes(packet), 'performance': {'segments': [
                {'speaker': 'Narrator', 'text': 'You walk on.'}]}})
        self.assertEqual(self.runtime.source()['id'], self.room('1')['id'])
        _, state = self.runtime.load()
        self.assertIsNone(state.get('pending_check'))
        self.assertIsNone(state.get('prepared_roll'))

    def test_the_room_aheads_leak_guards_apply_on_the_way_in(self):
        # Codex review of #272 (P1): the room ahead's private facts are in Kit's context on the
        # crossing turn, so its literal leak guard applies; two words slip the three-word guard.
        path = self.rooms['2']
        room = json.loads(path.read_text(encoding='utf-8'))
        room['leak_phrases'] = {'phrases': ['false bottom']}
        path.write_text(json.dumps(room), encoding='utf-8')
        for line, leaks in (('You cross the plank bridge into the yard, where a mastiff on a long chain '
                             'watches the gate.', False),
                            ('You cross the plank bridge into the yard. The cart there has a false bottom, '
                             'plain as day.', True)):
            with self.subTest(leaks=leaks):
                if self.runtime is not None:
                    self.runtime.close()
                    self.runtime = None
                bridge = self._bridge(fresh=True)
                packet = bridge.prepare('I go to the mill yard.', one_pass=True)
                output = {'decision': she_goes(packet), 'performance': {'segments': [{'speaker': 'Narrator', 'text': line}]}}
                if leaks:
                    with self.assertRaises(InvalidChange):
                        bridge.complete(packet['turn_id'], output)  # one retry, naming her words
                result = bridge.complete(packet['turn_id'], output)
                spoken = self.runtime.recent_kit_turns(limit=1)[0]['spoken']
                if leaks:
                    self.assertEqual(result.get('rejection_kinds'), ['secrecy'], result.get('last_rejection'))
                    self.assertTrue(result.get('said_less'), result)
                    self.assertNotIn('false bottom', spoken)
                    self.assertIn('plank bridge', spoken)
                else:
                    self.assertFalse(result.get('rejection_kinds'), result.get('last_rejection'))
                    self.assertIn('mastiff', spoken)

    def test_a_target_in_the_room_left_does_not_cross(self):
        bridge = self._bridge()
        packet = bridge.prepare('I go to the mill yard and study the cart.', one_pass=True)
        # dm_3 is the toll bridge's secret in room 1; the call is checked against the room
        # arrived in, so it is not aimed at room 1's fact.
        result = bridge.complete(packet['turn_id'], {'decision': {**she_goes(packet), 'roll_call': {
            'skill': 'Perception', 'mode': 'normal', 'target': 'dm_3',
            'cause': {'kind': 'normal', 'ref': 'cart', 'roots': []},
            'outcomes': {'pass': 'The cart has been moved recently.', 'fail': 'The cart tells you nothing.'}}},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'Roll me Perception.'}]}})
        self.assertTrue([n for n in result.get('notes') or () if 'roll_call.target' in n], result.get('notes'))
        self.assertEqual(self.runtime.load()[1]['pending_check']['target'], 'none')


class TheRoomHoldsWhatTheBookSays(unittest.TestCase):
    """Brendon, 2027-01-01: "the room and clues should match what's true, not be an at most
    listing. There are definitely more monsters or NPCs in certain rooms." A Map with fourteen
    thugs, eleven clues in one place and a knower of nine secrets loads every one of them."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Path(self.tmp) / 'kit.sqlite'
        m = json.loads(MAP.read_text(encoding='utf-8'))
        m['people']['thug']['count'] = 14
        base = m['clues']['sister_pays_brannoc']
        for i in range(10):
            m['clues']['sister_pays_brannoc_%d' % i] = copy.deepcopy(base)
            for who, how in base['known_by'].items():
                m['people'][who]['knows']['sister_pays_brannoc_%d' % i] = how
        self.map = Path(self.tmp) / 'big.map.json'
        self.map.write_text(json.dumps(m), encoding='utf-8')
        kit_adventure.import_adventure(self.db, text=SOURCE)
        kit_module_map.install(self.db, self.map)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def room(self, loc):
        path = kit_adventure.room_file(self.db, loc)
        if not path.is_file():
            kit_adventure.compile_location(self.db, loc, neighbours=False)
        return json.loads(path.read_text(encoding='utf-8'))

    def test_every_thug_the_book_puts_here_is_here(self):
        thugs = [k for k in self.room('2')['actors'] if k.startswith('thug_')]
        self.assertEqual(len(thugs), 14)

    def test_every_clue_in_a_place_is_a_claim_there(self):
        claims = self.room('1').get('claims') or {}
        self.assertEqual(len([c for c in claims if c.startswith('sister_pays_brannoc')]), 11)

    def test_a_knower_keeps_every_secret(self):
        ilsa = self.room('3')['actors']['ilsa_marrow']
        self.assertEqual(len(ilsa['secrets']), 14)


class VisibleActorsAreNotSealed(Book):
    """#246: a sealed feature's trigger may name actors the PC already sees (room 2's cart wakes
    the thugs standing in the yard). Addressing or describing them is not a peek inside it."""

    def _bridge(self, loc):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = str(Path(self.tmp) / ('s%s.sqlite' % loc))
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms[loc])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

    def _say(self, bridge, action, text):
        packet = bridge.prepare(action, one_pass=True)
        self.assertEqual(packet.get('stage'), 'one_pass', packet)
        return bridge.complete(packet['turn_id'], {'decision': {}, 'performance': {'segments': [
            {'speaker': 'Narrator', 'text': text}, {'speaker': 'Kit', 'text': 'What do you do next?'}]}})

    def test_the_visible_thugs_can_be_addressed(self):
        done = self._say(self._bridge('2'), 'I ask the thugs about the cart.',
                         'The thugs turn their attention toward you.')
        self.assertFalse(done.get('engine_line'), done)
        self.assertNotIn('secrecy', done.get('rejection_kinds') or (), done)
        self.assertIn('The thugs turn their attention toward you.', done['spoken'])

    def test_sealed_terms_keep_only_unseen_actors(self):
        from runtime import kit_agent
        runtime = self.play('2')
        state = runtime.load()[1]
        sealed = kit_agent.sealed_terms(runtime.source(), state)
        self.assertTrue(sealed, 'room 2 has a watched feature')
        visible = {w for key, actor in state['actors'].items()
                   for w in kit_agent._word_list(actor.get('name') or '')
                   if actor.get('visible') is not False and actor.get('status') == 'alive'}
        for feature, terms in sealed.items():
            self.assertFalse(visible & set(terms['contents']), (feature, terms['contents']))

    def test_a_hidden_trigger_actor_stays_sealed(self):
        from runtime import kit_agent
        runtime = self.play('2')
        state = runtime.load()[1]
        source = runtime.source()
        feature = next(iter(kit_agent.sealed_terms(source, state)))
        from runtime import kit_triggers
        trigger = next(t for t in kit_triggers.pending(source, state) if t['on'].get('disturb') == feature)
        key = trigger['actors'][0]
        for actor in (source['actors'][key], state['actors'][key]):
            actor['status'], actor['visible'], actor['name'] = 'hidden', False, 'Lurking Ratcatcher'
        terms = kit_agent.sealed_terms(source, state)[feature]
        self.assertIn('ratcatcher', terms['contents'])
        with self.assertRaises(kit_agent.InvalidChange):
            kit_agent.check_sealed('Narrator: A ratcatcher crouches behind the wheel.', {feature: terms})


class RollTotalsAreNotStarts(Book):
    """#247 (Codex's Book A speedrun): the index offers each area number as a start pick, so a roll
    total typed mid-game ("6") came back as "use start 6" instead of answering the called roll."""

    def test_a_number_is_a_start_pick_only_before_play(self):
        from runtime import kit_skim
        from runtime.kit_agent import start_session
        runtime = Runtime(str(self.db))
        self.assertEqual(kit_skim.named_start(runtime, '3')['stage'], 'use_start')  # nothing played yet
        runtime.close()
        self.assertTrue(start_session(str(self.db), str(SHEET), room=str(self.rooms['1'])).get('committed'))
        self.runtime = Runtime(str(self.db))
        for line in ('3', '4', 'Room 2', 'Chapter 1: The Millrace Toll'):
            self.assertIsNone(kit_skim.named_start(self.runtime, line), line)

    def test_a_number_after_a_move_is_still_a_turn(self):
        # Book A table test (2026-12-15): she moved him into a new room and called a roll; the
        # new room had no turns yet, so his "6" came back as "use start 6".
        from runtime import kit_skim
        from runtime.kit_agent import start_session
        self.assertTrue(start_session(str(self.db), str(SHEET), room=str(self.rooms['1'])).get('committed'))
        self.runtime = Runtime(str(self.db))
        fresh = {'room': {'id': 'next-room', 'turns_in': {}}}
        for played in ({'campaign_log': [{'rooms': [{'areas': ['Mill Yard']}]}]},
                       {'pending_check': {'skill': 'investigation', 'dc': 10}}):
            state = {**fresh, **played}
            self.runtime.load = lambda state=state: (1, state)
            self.assertIsNone(kit_skim.named_start(self.runtime, '3'), played)
        self.runtime.load = lambda: (1, fresh)
        self.assertTrue(kit_skim._played(self.runtime) is False)


if __name__ == '__main__':
    unittest.main()
