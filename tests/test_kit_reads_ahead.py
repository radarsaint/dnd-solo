"""Kit reads ahead (Brendon, 2026-12-12): travel was the weak spot. A batch mapped in parts stays
open while play can reach an unmapped place in it, and a later fragment for the same batch adds to
the earlier one. Book A run on 45ce9f8: the host mapped only areas 2-3 of b001, map-submit closed
the batch, and the loft (area 4) was never offered again."""
import json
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
