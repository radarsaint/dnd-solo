"""Kit reads ahead (Brendon, 2026-12-12): travel was the weak spot. A batch mapped in parts stays
open while play can reach an unmapped place in it, and a later fragment for the same batch adds to
the earlier one. Book A run on 45ce9f8: the host mapped only areas 2-3 of b001, map-submit closed
the batch, and the loft (area 4) was never offered again."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from runtime import kit_map_prep, kit_prep

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / 'tests' / 'fixtures' / 'books' / 'book_a_millrace_hollow.pdf'
MAPS = ROOT / 'tests' / 'fixtures' / 'maps'
LOFT = {'locations': {'book-4': {'name': '4. The Loft', 'connections': [
    {'to': 'book-2', 'src': 'The ladder leads down to the grinding floor (area 2).'}]}}}


def load(name):
    return json.loads((MAPS / name).read_text(encoding='utf-8'))


class ReadsAhead(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / 'kit.sqlite'
        kit_prep.prepare(cls.db, BOOK, reader='stdlib', root=Path(cls.tmp.name) / 'cache')
        kit_map_prep.plan_view(cls.db)
        opened = kit_map_prep.submit(cls.db, 'open', load('book_a_open.json'))
        assert opened['stage'] == 'map_accepted', opened
        cls.partial = kit_map_prep.submit(cls.db, 'b001', load('book_a_b001_rooms_2_3.json'))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_1_a_partly_mapped_batch_is_offered_again(self):
        self.assertEqual(self.partial['stage'], 'map_accepted', self.partial)
        self.assertTrue(self.partial['can_play'])
        self.assertEqual(self.partial['next_batch'], 'b001')
        view = kit_map_prep.plan_view(self.db)['batch']
        self.assertEqual(view['id'], 'b001')
        self.assertIn('book-4', view['still_unmapped'])
        self.assertNotIn('book-2', view['still_unmapped'])

    def test_2_a_later_fragment_adds_to_the_batch(self):
        added = kit_map_prep.submit(self.db, 'b001', LOFT)
        self.assertEqual(added['stage'], 'map_accepted', added)
        mapped = kit_map_prep.status(self.db)['mapped']
        self.assertGreaterEqual(mapped['locations'], 4)
        frag = json.loads((kit_map_prep._paths(self.db)['frags'] / 'b001.json').read_text(encoding='utf-8'))
        self.assertTrue({'book-2', 'book-3', 'book-4'} <= set(frag['locations']))
        self.assertIn('chute_door', frag['clues'])


if __name__ == '__main__':
    unittest.main()


class LeftOutMatchesWholeIds(unittest.TestCase):
    def test_naming_book_30_does_not_leave_out_book_3(self):
        mp = {'unresolved': ['book-30 is a map key, not a place.']}
        self.assertTrue(kit_map_prep.left_out(mp, 'book-30'))
        self.assertFalse(kit_map_prep.left_out(mp, 'book-3'))
        self.assertTrue(kit_map_prep.left_out({'unresolved': ['Skip book-3.']}, 'book-3'))


class TheRoomInFrontOfThePlayerUpdates(unittest.TestCase):
    """At the table: Kit reads further into the room the PC is standing in (here, the chute door
    behind the grain bin). A DM who has read it has it in the room in front of the player. Before,
    the live room was compiled once and kept, so a Map change never reached it."""

    def test_a_clue_mapped_later_is_in_the_room_the_pc_is_in(self):
        from runtime import kit_adventure
        from runtime.kit_agent import start_session
        from runtime.state_context import Runtime
        first = load('book_a_b001_rooms_2_3.json')
        chute = {'clues': {'chute_door': first['clues'].pop('chute_door')}}
        for way in first['locations']['book-2']['connections']:
            way.pop('found_by', None)
            way.pop('secret', None)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)  # a session connection may still hold the db on Windows
        if True:
            db = Path(tmp) / 'kit.sqlite'
            kit_prep.prepare(db, BOOK, reader='stdlib', root=Path(tmp) / 'cache')
            kit_map_prep.plan_view(db)
            kit_map_prep.submit(db, 'open', load('book_a_open.json'))
            kit_map_prep.submit(db, 'b001', first)
            compiled = kit_adventure.compile_location(db, 'book-2')
            start_session(str(db), str(ROOT / 'tests' / 'fixtures' / 'characters' / 'nik.json'),
                          room=compiled['room'])

            def secrets_here():
                runtime = Runtime(str(db))
                try:
                    return set(((runtime.source().get('_module_map') or {}).get('book') or {}).get('secrets') or {})
                finally:
                    runtime.db.close()
            self.assertNotIn('chute_door', secrets_here())
            added = kit_map_prep.submit(db, 'b001', chute)
            self.assertEqual(added['stage'], 'map_accepted', added)
            self.assertIn('book-2', added['rooms']['recompiled'])
            self.assertTrue(added['rooms']['reloaded'], added['rooms'])
            self.assertIn('chute_door', secrets_here())


class AHeadUnreadPlaceWaitsForKitToRead(unittest.TestCase):
    """At the table: the player climbs to the loft, which Kit has not read yet. Before, the engine
    built a bare room from the index (no Map people, clues or secrets): the player walked into a
    wrong world. A good DM says "Hang on, let me read ahead to the loft", reads it, and the move
    goes through. Python names the batch; the host reads it; the same turn then completes."""

    def setUp(self):
        from runtime import kit_adventure
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        from runtime.state_context import Runtime
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.db = Path(tmp) / 'kit.sqlite'
        kit_prep.prepare(self.db, BOOK, reader='stdlib', root=Path(tmp) / 'cache')
        kit_map_prep.plan_view(self.db)
        kit_map_prep.submit(self.db, 'open', load('book_a_open.json'))
        kit_map_prep.submit(self.db, 'b001', load('book_a_b001_rooms_2_3.json'))
        compiled = kit_adventure.compile_location(self.db, 'book-2')
        start_session(str(self.db), str(ROOT / 'tests' / 'fixtures' / 'characters' / 'nik.json'),
                      room=compiled['room'])
        self.runtime = Runtime(str(self.db))
        self.addCleanup(self.runtime.db.close)
        self.bridge = KitChatBridge(self.runtime, RoomAdjudicator())

    def climb(self, turn_id='t1'):
        from test_kit_combat_acts_slice2 import plan_for
        packet = self.bridge.prepare('I climb the ladder to the loft.', turn_id, one_pass=True)
        self.assertIn('way_book_4', packet['input']['private']['acts']['go']['exits'])
        return packet, {'decision': plan_for(packet, go={'exit': 'way_book_4', 'how': 'climb', 'into': True}),
                        'performance': {'segments': [{'speaker': 'Narrator', 'text': 'You climb into the loft.'}]}}

    def test_the_packet_names_the_unread_places_next_to_the_pc(self):
        packet = self.bridge.prepare('I look around.', 'look', one_pass=True)
        ahead = packet['input']['private']['read_ahead']
        self.assertIn({'location': 'book-4', 'name': 'the Loft', 'batch': 'b001'}, ahead['unread'])
        self.assertNotIn('book-1', [p['location'] for p in ahead['unread']], 'the yard is mapped')
        self.assertIn('--batch b001', ahead['map_command'])

    def test_the_move_waits_while_she_reads_then_goes_through(self):
        _, output = self.climb()
        before = self.runtime.load()[0]
        held = self.bridge.complete('t1', output)
        self.assertEqual(held['stage'], 'read_ahead', held)
        self.assertFalse(held['committed'])
        self.assertEqual(held['table_line'], 'Hang on, let me read ahead to the Loft.')
        self.assertEqual(held['read_ahead']['batch'], 'b001')
        self.assertEqual(self.runtime.load()[0], before, 'nothing committed')
        self.assertEqual(kit_map_prep.submit(self.db, 'b001', LOFT)['stage'], 'map_accepted')
        done = self.bridge.complete('t1', output)
        self.assertEqual(done['revision'], before + 1, done)
        self.assertEqual(self.runtime.source()['_module_map']['location'], 'book-4')

    def test_a_place_left_out_on_purpose_goes_through(self):
        kit_map_prep.submit(self.db, 'b001', {'unresolved': ['book-4 is not mapped: test.']})
        _, output = self.climb()
        done = self.bridge.complete('t1', output)
        self.assertIn('revision', done, done)
