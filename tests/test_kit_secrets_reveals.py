"""Secrets part 2: every way a secret is earned goes through the one gate (runtime/kit_secrets.py).

- A perceivable clue is there to be seen: earnable where it is, earned when shown (S2), never
  learned before the player hears it.
- Kit declares a reveal by id (decision.reveals): found (a notice route), told (by someone present
  who knows it) or judged (her ruling, with why). A hidden secret is never "found"; a reveal from no
  open route is refused with the routes, and nothing commits.
- record takes secrets through the same gate.
- When a secret an ending needs is still unearned after several turns here, the packet says so.
- Speedrun reports count judged reveals apart from what the engine earned.

Synthetic millrace fixture only (tests/fixtures/module_map/millrace.*), varied per test.
"""
import json
import shutil
import tempfile
import unittest

from kit_tells import complete_telling
from pathlib import Path

from runtime import kit_adventure, kit_claims, kit_module_map, kit_rooms, kit_secrets
from runtime.state_context import InvalidChange, Runtime
from tests.test_kit_module_map import MAP, SHEET, SOURCE, ev

TRAPDOOR = 'trapdoor_to_cellar'
CART = 'abbey_grain_in_cart'


def perceivable_cart(doc):
    doc['clues'][CART]['exposure'] = 'perceivable'


def trapdoor_needed(doc):
    doc['endings'].append({'id': 'found_the_way_down', 'kind': 'success', 'when': {'clue_learned': TRAPDOOR},
                           'text': dict(doc['endings'][0]['text'])})


class Variant(unittest.TestCase):
    """The millrace book with its Map changed by ``mutate``, and a session started in ``loc``."""
    mutate = staticmethod(lambda doc: None)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        doc = json.loads(MAP.read_text(encoding='utf-8'))
        self.mutate(doc)
        mapped = Path(self.tmp) / 'variant.map.json'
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
        self.runtime = None

    def tearDown(self):
        if self.runtime is not None:
            self.runtime.close()

    def play(self, loc):
        self.runtime = Runtime(str(Path(self.tmp) / 'play.sqlite'))
        self.runtime.initialize(kit_rooms.load_room(str(self.rooms[loc])), 'here', room_path=str(self.rooms[loc]))
        return self.runtime.source(), self.runtime.load()[1]

    def bridge(self, loc):
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        session = str(Path(self.tmp) / 'session.sqlite')
        self.assertTrue(start_session(session, str(SHEET), room=str(self.rooms[loc])).get('committed'))
        self.runtime = Runtime(session)
        return KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10))

    def commit(self, *events):
        revision, _ = self.runtime.load()
        self.runtime.commit('t%d' % revision, revision, list(events))
        return self.runtime.load()[1]

    def reveals(self):
        return [json.loads(row[0]) for row in self.runtime.db.execute('SELECT body FROM ledger ORDER BY seq')
                if json.loads(row[0]).get('type') == 'secret_revealed']

    def say(self, bridge, decision, line='I look the cart over.'):
        packet = bridge.prepare(line, one_pass=True)
        return complete_telling(bridge, packet['turn_id'], {'decision': decision, 'performance': {
            'segments': [{'speaker': 'Narrator', 'text': 'The cart sits in the yard.'}]}})


class PerceivableIsEarnedWhenShown(Variant):
    mutate = staticmethod(perceivable_cart)

    def test_it_is_earnable_on_arrival_not_learned(self):
        source, state = self.play('2')
        self.assertEqual(kit_secrets.status(CART, source, state), 'earnable')
        self.assertIn({'route': 'notice'}, kit_secrets.routes(kit_secrets.table(source)[CART], source, state))
        packet = kit_claims.claims_here(source, state, None)
        self.assertEqual(packet['claims'][CART]['pc_band'], 'earnable')
        self.assertNotIn(CART, (state.get('claims') or {}).get('learned') or [])

    def test_the_narrator_showing_it_delivers_it(self):
        source, state = self.play('2')
        packet = kit_claims.claims_here(source, state, None)
        items = [{'claim': CART, 'about': 'x:y/z', 'truth': 't', 'roots': ['thug'], 'holder': 'thug',
                  'speaker': 'narrator', 'stance': 'truth', 'version': 'The cart rides high.', 'why': 'It is there.'}]
        kit_claims.check_claims(items, packet, source, state)  # the narrator may say what is there to be seen
        events = kit_claims.said_events(items, 'turn', packet, state, source)
        self.assertEqual([(e['type'], e.get('cause')) for e in events], [('secret_revealed', 'found')])
        state = self.commit(*events)
        self.assertEqual(kit_secrets.status(CART, source, state), 'earned')

    def test_kit_declares_it_found(self):
        bridge = self.bridge('2')
        self.say(bridge, {'reveals': [{'secret': CART, 'how': 'found'}]})
        self.assertEqual([(e['secret'], e['cause']) for e in self.reveals()], [(CART, 'found')])


class TheGateHolds(Variant):
    def test_a_hidden_secret_is_never_found_by_declaration(self):
        bridge = self.bridge('3')
        with self.assertRaises(InvalidChange):
            self.say(bridge, {'reveals': [{'secret': TRAPDOOR, 'how': 'found'}]}, 'I study the floor.')
        # The gate itself, named (here the stand-in's telling slips first and comes back to her).
        source, state = self.runtime.source(), self.runtime.load()[1]
        self.assertIn('open routes here', kit_secrets.refusal(TRAPDOOR, source, state) or '')
        self.assertEqual(self.reveals(), [])
        self.assertNotIn('way_4', self.runtime.load()[1]['known_exits'])

    def test_told_by_someone_present_who_knows_it(self):
        bridge = self.bridge('3')
        self.say(bridge, {'reveals': [{'secret': TRAPDOOR, 'how': 'told', 'by': 'ilsa_marrow'}]},
                 'I ask Ilsa what is under the boards.')
        self.assertEqual([(e['cause'], e['by']) for e in self.reveals()], [('told', 'ilsa_marrow')])
        self.assertIn('way_4', self.runtime.load()[1]['known_exits'])

    def test_told_by_someone_who_is_not_here_is_refused(self):
        bridge = self.bridge('3')
        with self.assertRaises(InvalidChange) as caught:
            self.say(bridge, {'reveals': [{'secret': TRAPDOOR, 'how': 'told', 'by': 'brannoc_vey'}]})
        self.assertIn('told by ilsa_marrow', str(caught.exception))
        self.assertEqual(self.reveals(), [])


class Judged(Variant):
    """The host has room to rule; the ruling is tagged as hers, with why, and stays in scope."""

    def test_a_judged_reveal_opens_the_way_and_records_why(self):
        bridge = self.bridge('3')
        why = 'The player pried up every loose board in the room.'
        self.say(bridge, {'reveals': [{'secret': TRAPDOOR, 'how': 'judged', 'why': why}]}, 'I pry up the boards.')
        self.assertEqual([(e['cause'], e['why']) for e in self.reveals()], [('judged', why)])
        self.assertIn('way_4', self.runtime.load()[1]['known_exits'])

    def test_a_judged_reveal_needs_why(self):
        bridge = self.bridge('3')
        with self.assertRaises(InvalidChange) as caught:
            self.say(bridge, {'reveals': [{'secret': TRAPDOOR, 'how': 'judged'}]})
        self.assertIn('says why', str(caught.exception))
        self.assertEqual(self.reveals(), [])

    def test_a_judged_reveal_stays_in_scope(self):
        bridge = self.bridge('1')  # the toll bridge: nothing here leads to the trapdoor
        with self.assertRaises(InvalidChange) as caught:
            self.say(bridge, {'reveals': [{'secret': TRAPDOOR, 'how': 'judged',
                                           'why': 'The player guessed there was a cellar.'}]})
        self.assertIn('sealed from here', str(caught.exception))
        self.assertEqual(self.reveals(), [])


class SheSaysWhatSheReveals(Variant):
    """Book A table test (2026-12-15): the player passed her roll, she ruled it found the thing and
    told it, and the hidden-fact check refused her words in the very turn that revealed them."""

    FACT = 'A rusted iron ring lies set flush among the boards, oiled bright at the hinge.'

    def find(self):
        # Wording no one can see yet, so the hidden-fact guard holds it word for word.
        path = self.rooms['3']
        room = json.loads(path.read_text(encoding='utf-8'))
        room['facts'][room['claims'][TRAPDOOR]['fact']]['text'] = self.FACT
        path.write_text(json.dumps(room), encoding='utf-8')
        bridge = self.bridge('3')
        fact = self.FACT
        # A line the engine reads as no search: whether it is found is hers to rule.
        return bridge, bridge.prepare('I stand still and listen to the room.', one_pass=True), fact

    def test_her_reveal_lets_her_say_it_in_the_same_turn(self):
        bridge, packet, fact = self.find()
        why = 'He stood still long enough to hear the water under the boards.'
        result = bridge.complete(packet['turn_id'], {
            'decision': {'reveals': [{'secret': TRAPDOOR, 'how': 'judged', 'why': why}]},
            'performance': {'segments': [{'speaker': 'Narrator', 'text': fact}]}})
        self.assertIn(fact, result['spoken'])
        self.assertEqual([e['cause'] for e in self.reveals()], ['judged'])

    def test_without_it_the_refusal_names_the_secret_and_the_way(self):
        bridge, packet, fact = self.find()
        with self.assertRaises(InvalidChange) as caught:
            bridge.complete(packet['turn_id'], {'decision': {}, 'performance': {
                'segments': [{'speaker': 'Narrator', 'text': fact}]}})
        said = str(caught.exception)
        self.assertIn('the secret "%s"' % TRAPDOOR, said)
        self.assertIn('reveals', said)
        self.assertIn('roll_call.secret', said)


class HerCardSeparatesFindsFromNotes(Variant):
    """Book A table test (2026-12-15): the mill yard's card listed 29 "hidden things", the book's DM
    notes among them (who the miller is, a sidebar heading, a plain exit), while the real secret
    and how to find it were off the card. Hidden things are what can be found; notes are notes."""

    def test_hidden_things_are_findable_and_the_notes_are_counted(self):
        from runtime import kit_card, kit_lookup
        source, state = self.play('3')
        hidden = kit_card.hidden_things(source, state)
        owners = kit_secrets.fact_owners(source)
        for handle, kind, key, how in hidden:
            if kind == 'thing':
                self.assertTrue(key in owners or kit_card._findable(source, source.get('triggers') or [], key), key)
        trapdoor = [h for h in hidden if h[2] == source['claims'][TRAPDOOR]['fact']]
        self.assertEqual(len(trapdoor), 1)
        self.assertNotIn(TRAPDOOR, trapdoor[0][3])  # her card says that, not what
        told = kit_card.look_up(source, state, [trapdoor[0][0]])[trapdoor[0][0]]
        self.assertIn('roll_call.secret "%s"' % TRAPDOOR, told)  # her own look-up says what
        notes = kit_card.book_notes(source, state)
        if notes:
            self.assertNotIn('no notes', kit_lookup.look_up(self.runtime, source, state, ['notes'])['notes'])


class ABareTotalAnswersHerCall(Variant):
    """Book A table test (2026-12-15): she called Perception with no target number and the player's
    "18" reached her card as plain chat."""

    def test_the_card_says_the_total_answers_her_call(self):
        bridge = self.bridge('3')
        packet = bridge.prepare('I look the room over carefully.', one_pass=True)
        bridge.complete(packet['turn_id'], {'decision': {'roll_call': {
            'skill': 'Perception', 'mode': 'normal', 'target': 'none',
            'cause': {'kind': 'normal', 'ref': 'none', 'roots': []}}},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'Roll me Perception.'}]}})
        answered = bridge.prepare('18', one_pass=True)
        card = '\n'.join(answered.get('first_try') or ())
        # The fixture's book route finds the trapdoor on this roll; either way her card names the
        # total as the answer to her call.
        self.assertIn('Perception 18', card)
        self.assertIn('the roll you called', card)


class SneakingIsHersToJudge(Variant):
    """Book A table test (2026-12-15): "You move without a sound" read as settled, and the standing
    roll's line was an order ("never call it again")."""

    def card(self, empty=False):
        if empty:
            path = self.rooms['3']
            room = json.loads(path.read_text(encoding='utf-8'))
            for spec in (room.get('actors') or {}).values():
                spec['status'] = 'fled'  # still in the book, gone from here
            path.write_text(json.dumps(room), encoding='utf-8')
        packet = self.bridge('3').prepare('I creep quietly along the wall.', one_pass=True)
        return '\n'.join(packet.get('first_try') or ())

    def test_a_standing_roll_is_information(self):
        card = self.card()
        self.assertIn("The tools have the character's Stealth at", card)
        self.assertIn('whether it still holds is yours to judge', card)
        self.assertNotIn('never call it', card)

    def test_nobody_placed_here_leaves_the_roll_hers(self):
        card = self.card(empty=True)
        self.assertIn('nobody here is placed to notice them', card)
        self.assertIn('a Stealth roll is yours to call', card)


class RecordTakesSecrets(Variant):
    def record(self, beat):
        from runtime.kit_agent import record_hand_beat
        self.runtime.close()
        self.runtime = None
        try:
            return record_hand_beat(str(self.db_path), beat)
        finally:
            self.runtime = Runtime(str(self.db_path))

    def setUp(self):
        super().setUp()
        self.play('3')
        self.db_path = Path(self.tmp) / 'play.sqlite'

    def test_a_hand_ruling_reveals_through_the_gate(self):
        self.record({'happened': 'The PC pried the boards up.', 'secrets': [
            {'secret': TRAPDOOR, 'how': 'judged', 'why': 'The PC pried the boards up by hand.'}]})
        state = self.runtime.load()[1]
        self.assertIn('way_4', state['known_exits'])
        self.assertEqual([e['cause'] for e in self.reveals()], ['judged'])

    def test_a_sealed_secret_is_refused_and_nothing_is_recorded(self):
        before = self.runtime.load()[0]
        with self.assertRaises(ValueError) as caught:
            self.record({'happened': 'Found the cart.', 'secrets': [{'secret': CART, 'how': 'found'}]})
        self.assertIn(CART, str(caught.exception))
        self.assertEqual(self.runtime.load()[0], before)


class Stalled(Variant):
    mutate = staticmethod(trapdoor_needed)

    def test_a_needed_secret_unearned_after_turns_here_is_named(self):
        source, state = self.play('3')
        self.assertTrue(kit_secrets.table(source)[TRAPDOOR].get('required'))
        self.assertNotIn('stalled', kit_secrets.packet_view(source, state))
        state = dict(state, room=dict(state['room'], turns_in={'here': kit_secrets.STALL_TURNS}))
        view = kit_secrets.packet_view(source, state)
        self.assertEqual(view['stalled']['secrets'], [TRAPDOOR])
        self.assertIn('judged', view['stalled']['rule'])


class Report(Variant):
    def test_the_speedrun_counts_judged_apart(self):
        from tools import speedrun
        self.play('3')
        source, state = self.runtime.source(), self.runtime.load()[1]
        self.commit(*kit_secrets.reveal_events(source, state, TRAPDOOR, 'judged', 'test',
                                               why='The PC pried the boards up by hand.'))
        counted = speedrun.secret_reveals(str(Path(self.tmp) / 'play.sqlite'))
        self.assertEqual(counted['by_cause'], {'judged': 1})
        self.assertEqual(counted['judged'][0]['secret'], TRAPDOOR)


class HerRollIsJudgedWhereSheKeepsHim(Variant):
    """Book A bench, 2026-12-19. At the table: the tools read his words as a move; Kit said he
    stays and called a search here. Her roll was judged in the room the tools read, the secret was
    dropped, and a pass found nothing. What a good DM does: the search is where she says he is.
    Who owns it: Kit's go."""

    def test_go_none_keeps_her_roll_and_its_secret_here(self):
        bridge = self.bridge('2')
        packet = bridge.prepare('I go to the Grinding Floor.', one_pass=True)
        body = self.runtime.pending_kit_turn(packet['turn_id'])['body']
        self.assertIn('move', [e.get('type') for e in body.get('events') or ()])  # the tools read a move
        roll = {'skill': 'investigation', 'mode': 'normal', 'secret': 'abbey_grain_in_cart',
                'cause': {'kind': 'item', 'ref': 'none', 'roots': []}}
        drafted = bridge.complete(packet['turn_id'], {'draft': True, 'decision': {
            'note': 'he stays and checks the cart', 'go': {'exit': 'none'}, 'roll_call': roll},
            'performance': {'segments': [{'speaker': 'Kit', 'text': 'Before you go, roll me Investigation on that cart.'}]}})
        self.assertNotIn('roll_call.secret', json.dumps(drafted))  # her secret stands: the cart is here


if __name__ == '__main__':
    unittest.main()
