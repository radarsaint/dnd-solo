"""Original synthetic preparation: no book or game data."""
import json
import tempfile
import unittest
from pathlib import Path

from runtime import kit_adventure, kit_prep


class CacheIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / 'cache'
        self.db = self.root / 'first.sqlite'
        self.folder = kit_adventure.folder_for(self.db)
        self.folder.mkdir()
        self.sha = 'a' * 64
        (self.folder / 'source.pdf.json').write_text(json.dumps({'sha256': self.sha}))
        self.mutable = self.folder / 'paths.json'
        self.original = {'db': str(self.db.resolve()), 'state': 'book-prepared'}
        self.mutable.write_text(json.dumps(self.original))
        self.entry = kit_prep.save(self.db, 'indexed', root=self.cache)

    def test_session_writes_do_not_change_cached_preparation(self):
        self.mutable.write_text(json.dumps({'state': 'session-only'}))
        cached = self.entry / 'adventure' / 'paths.json'
        self.assertEqual(json.loads(cached.read_text()), self.original)

    def test_restore_does_not_rewrite_the_first_save_or_cache(self):
        second = self.root / 'second.sqlite'
        kit_prep.restore(second, self.sha, root=self.cache)
        self.assertEqual(json.loads(self.mutable.read_text()), self.original)
        cached = self.entry / 'adventure' / 'paths.json'
        self.assertEqual(json.loads(cached.read_text()), self.original)
        restored = kit_adventure.folder_for(second) / 'paths.json'
        self.assertEqual(json.loads(restored.read_text())['db'], str(second.resolve()))
        restored.write_text(json.dumps({'state': 'second-session-only'}))
        self.assertEqual(json.loads(cached.read_text()), self.original)

    def test_reader_requests_use_separate_cache_entries(self):
        self.assertNotEqual(kit_prep._entry_name(self.sha, reader='stdlib'),
                            kit_prep._entry_name(self.sha, reader='pdfplumber'))

    def test_a_different_reader_request_cannot_restore_this_entry(self):
        second = self.root / 'second.sqlite'
        self.assertIsNone(kit_prep.restore(second, self.sha, root=self.cache, reader='stdlib'))
        self.assertFalse(kit_adventure.folder_for(second).exists())

    def test_after_skim_retains_the_requested_reader_cache(self):
        kit_prep.save(self.db, 'indexed', root=self.cache, reader='stdlib')
        kit_prep.after_skim(self.db, {'stage': 'skim_accepted'})
        entry = self.cache / kit_prep._entry_name(self.sha, reader='stdlib')
        self.assertEqual(json.loads((entry / 'meta.json').read_text())['stage'], 'skim_accepted')


if __name__ == '__main__':
    unittest.main()


class ALinkIsReadAgainstThisSave(unittest.TestCase):
    """At the table: five games shared one prepared book, and a room file carried another
    game's path; the player walked toward the next place and the screen said the room could
    not be run (or loaded the other game's room). A DM's book is her own copy: a way on
    always leads to this save's own copy of that location."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sha = 'b' * 64
        self.other = self.root / 'other' / 'kit.sqlite'
        self.this = self.root / 'this' / 'kit.sqlite'
        self.link = {'room': str(kit_adventure.room_file(self.other, 'book-3', self.sha)), 'area': 'gate',
                     'adventure': {'db': str(self.other), 'location': 'book-3', 'source_sha256': self.sha}}
        mine = kit_adventure.folder_for(self.this)
        mine.mkdir(parents=True)
        (mine / 'index.json').write_text(json.dumps({'sha256': self.sha}))  # this save has its own copy

    def test_a_link_naming_another_save_leads_into_this_one(self):
        local = kit_adventure.local_link(self.link, self.this)
        self.assertEqual(Path(local['room']), kit_adventure.room_file(self.this.resolve(), 'book-3', self.sha))
        self.assertEqual(Path(local['adventure']['db']), self.this.resolve())
        self.assertEqual(local['area'], 'gate')
        self.assertEqual(self.link['adventure']['db'], str(self.other))  # the stored link is not changed

    def test_a_hand_made_link_or_no_save_is_left_alone(self):
        hand_made = {'room': 'rooms/yard.json', 'area': 'gate'}
        self.assertIs(kit_adventure.local_link(hand_made, self.this), hand_made)
        self.assertIs(kit_adventure.local_link(self.link, None), self.link)

    def test_the_same_place_in_two_saves_is_the_same_place(self):
        # Book A bench, 2026-12-19: the walk back to the yard (two places on) was refused in every
        # run, because the room link named another save's copy of the yard.
        from runtime import kit_rooms
        mine = kit_adventure.room_file(self.this, 'book-3', self.sha)
        self.assertTrue(kit_rooms._same_place(str(mine), self.link['room']))
        self.assertFalse(kit_rooms._same_place(str(mine), str(kit_adventure.room_file(self.other, 'book-4', self.sha))))
        self.assertFalse(kit_rooms._same_place(str(mine), str(kit_adventure.room_file(self.other, 'book-3', 'c' * 64))))
        self.assertFalse(kit_rooms._same_place('a/yard.json', 'b/yard.json'))  # hand-made rooms: the path decides

    def test_a_save_without_its_own_copy_reads_the_book_where_it_was_prepared(self):
        elsewhere = self.root / 'session' / 'play.sqlite'
        self.assertIs(kit_adventure.local_link(self.link, elsewhere), self.link)
