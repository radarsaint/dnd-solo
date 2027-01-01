"""v0.11.1: fast first play. One-command prepare cached per book hash, the opening's
place named for where play starts, and every scene item shape in the skim request.

Original synthetic source only. No published adventure text.
"""
import json
import tempfile
import unittest
from pathlib import Path

from runtime import kit_adventure, kit_prep, kit_skim

OPENING = (
    "PART 1: THE LONG ROAD\n"
    "> You have walked the north road since dawn. Ahead, a cart lies on its side across the ruts.\n"
    "> Crows lift from the ditch as you come near.\n"
    "Two bandits hide in the ditch, one on each side of the road. They wait until someone "
    "nears the cart and then attack. They were paid in Millbrook.\n"
    "\n"
    "WATCH TOWER\n"
    "The bandits came from an old watch tower a mile north. Its door hangs open and the stair is dark.\n"
    "\n"
    "1. Tower Gate\n"
    "> A rusted gate blocks the tower stair.\n"
    "The gate is locked.\n"
    "\f"
    "PART 2: MILLBROOK\n"
    "> A mill wheel turns slowly over brown water. Smoke rises from a dozen chimneys.\n"
    "The town is quiet and wary of strangers.\n"
    "\n"
    "MARKET SQUARE\n"
    "Stalls line the square.\n"
    "\n"
    "1. Mill House\n"
    "> Flour dust hangs in the air.\n"
)


class OpeningPlaceName(unittest.TestCase):
    """A part's unnumbered opening with its own read-aloud, before a later site heading
    (a two-column page can print that heading beside the opening)."""

    def setUp(self):
        self.index = kit_adventure.build_index(kit_adventure.prepare_source(OPENING))
        self.start = self.index['locations'][self.index['start']]

    def test_the_opening_is_named_for_its_part_not_the_later_site(self):
        self.assertEqual(self.start['name'], 'The Long Road')
        self.assertNotEqual(self.start['name'].casefold(), 'watch tower')
        self.assertEqual(self.start['heading'], 'WATCH TOWER')

    def test_its_creatures_stay_even_when_a_later_part_is_named_beside_them(self):
        self.assertIn('bandit', [c['name'] for c in self.start['creatures']])

    def test_a_part_with_no_boxed_lead_in_keeps_its_heading(self):
        text = OPENING.replace(
            '> You have walked the north road since dawn. Ahead, a cart lies on its side across the ruts.\n'
            '> Crows lift from the ditch as you come near.\n',
            'This part runs along the north road, where a cart lies overturned.\n')
        index = kit_adventure.build_index(kit_adventure.prepare_source(text))
        self.assertEqual(index['locations'][index['start']]['name'], 'WATCH TOWER')


class PrepareCache(unittest.TestCase):
    def setUp(self):
        from test_kit_adventure_pdf import make_pdf
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.cache = root / 'cache'
        self.pdf = root / 'book.pdf'
        self.pdf.write_bytes(make_pdf([
            [('text', 70, 735, '1. North Road', 11),
             ('text', 70, 700, 'A lantern lights the wagon road.', 9)],
            [('text', 70, 735, '2. Bridge', 11),
             ('text', 70, 700, 'A river roars beneath the bridge.', 9)],
        ]))
        self.root = root

    def _prepare(self, name):
        db = self.root / name / 'kit.sqlite'
        db.parent.mkdir()
        return db, kit_prep.prepare(str(db), str(self.pdf), reader='pdftotext', root=str(self.cache))

    def test_one_command_ingests_and_indexes_and_times_each_step(self):
        db, report = self._prepare('a')
        self.assertEqual(report['stage'], 'adventure_prepared')
        self.assertFalse(report['cached'])
        self.assertTrue(report['index_complete'])
        for step in ('hash_ms', 'ingest_ms', 'index_ms', 'cache_save_ms'):
            self.assertIn(step, report['steps_ms'])
        self.assertEqual(report['table_line'], kit_skim.READING_LANDING)
        self.assertTrue(report['cache_saved'])

    def test_the_same_book_in_a_fresh_save_restores_from_the_cache(self):
        first, _ = self._prepare('a')
        second, report = self._prepare('b')
        self.assertTrue(report['cached'])
        self.assertTrue(report['index_complete'])
        self.assertNotIn('ingest_ms', report['steps_ms'])
        # Every cached path now points at the new save, never the old one.
        folder = kit_adventure.folder_for(second)
        for path in folder.rglob('*.json'):
            self.assertNotIn(str(kit_adventure.folder_for(first)), path.read_text(encoding='utf-8'), path)
        self.assertIsNotNone(kit_adventure.retained_pdf_source(second))
        self.assertTrue(kit_adventure.readiness(second)['index_complete'])

    def test_an_accepted_skim_is_cached_with_the_book(self):
        db, _ = self._prepare('a')
        kit_prep.after_skim(str(db), {'stage': 'skim_accepted'})
        meta = json.loads((self.cache / kit_prep._entry_name(kit_prep.book_sha(self.pdf), 'pdftotext') / 'meta.json').read_text())
        self.assertEqual(meta['stage'], 'skim_accepted')

    def test_a_save_not_prepared_through_prepare_is_never_cached(self):
        db = self.root / 'plain' / 'kit.sqlite'
        db.parent.mkdir()
        kit_adventure.ingest_adventure(str(db), pdf=str(self.pdf), reader='pdftotext')
        kit_prep.after_skim(str(db), {'stage': 'skim_accepted'})
        self.assertFalse(self.cache.exists())


def _keyed_pdf(path):
    """The original Kettle Bridge fixture (test_kit_map_prep) as a PDF, one keyed area a page."""
    from test_kit_adventure_pdf import make_pdf
    from test_kit_map_prep import KEYED
    pages, page, y = [], [], 740
    for line in KEYED.replace('’', "'").strip('\n').split('\n'):
        if line[:2] in ('2.', '3.', '4.') and page:
            pages.append(page)
            page, y = [], 740
        page.append(('text', 60, y, line, 9))
        y -= 14
    pages.append(page)
    path.write_bytes(make_pdf(pages))


def _open_fragment():
    from test_kit_map_prep import OPEN_FRAGMENT
    frag = json.loads(json.dumps(OPEN_FRAGMENT).replace('\\u2019', "'"))
    frag['clues']['grate']['found_at'][0].pop('dc')  # the PDF wraps that sentence
    return frag


class PrepareRoutesToTheMap(unittest.TestCase):
    """adventure prepare names one next step, the Module Map, by where its preparation stands
    (#247). The legacy opening skim is never offered as next unless a save already chose it."""

    def setUp(self):
        import warnings
        warnings.simplefilter('ignore')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pdf = self.root / 'kettle.pdf'
        _keyed_pdf(self.pdf)

    def _prepare(self, name):
        db = self.root / name / 'kit.sqlite'
        db.parent.mkdir(exist_ok=True)
        return db, kit_prep.prepare(str(db), str(self.pdf), root=str(self.root / 'cache'))

    def assertNoSkimOffered(self, report):
        self.assertNotIn('skim_request', report)
        self.assertNotIn('skim_command', report)
        self.assertNotIn('skim the opening', report['next'].casefold())

    def test_cold_prepare_points_at_the_map_plan(self):
        db, report = self._prepare('a')
        self.assertEqual(report['map_state'], 'not_started')
        self.assertEqual(report['map_command'],
                         'python3 -m runtime.kit_agent adventure map-plan --db %s' % kit_prep._q(db))
        self.assertIn('map_command', report['next'])
        self.assertNoSkimOffered(report)
        self.assertEqual(report['table_line'], kit_skim.READING_LANDING)

    def test_start_before_the_map_points_at_the_map_never_the_skim(self):
        # A host that runs start before mapping a prepared book is told to map it, not to skim.
        from runtime import kit_map_prep
        from runtime.kit_agent import start_session
        sheet = Path(__file__).resolve().parent / 'fixtures' / 'pc_sheets' / 'ilsevel.json'
        db, _ = self._prepare('a')
        opened = start_session(str(db), str(sheet))
        self.assertEqual(opened['stage'], 'awaiting_map', opened)
        self.assertIn('adventure map-plan', opened['map_command'])
        self.assertNotIn('skim_request', opened)
        self.assertFalse(opened['committed'])
        self.assertTrue(opened['sheet_kept'])
        self.assertEqual(opened['table_line'], kit_skim.READING_LANDING)
        kit_map_prep.plan_view(db)
        opened = start_session(str(db), str(sheet))
        self.assertEqual(opened['map_state'], 'partial', opened)
        self.assertTrue(opened['map_command'].endswith('--batch open'), opened['map_command'])
        self.assertNotIn('skim_request', opened)

    def test_cli_output_for_a_cold_pdf(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        db = self.root / 'cli' / 'kit.sqlite'
        db.parent.mkdir()
        done = subprocess.run([sys.executable, '-m', 'runtime.kit_agent', 'adventure', 'prepare', str(self.pdf),
                               '--db', str(db), '--cache', str(self.root / 'cache')],
                              cwd=str(root), capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual(report['map_state'], 'not_started')
        self.assertIn('adventure map-plan', report['map_command'])
        self.assertNoSkimOffered(report)

    def test_a_partial_map_resumes_at_its_next_batch_in_the_same_and_a_fresh_save(self):
        from runtime import kit_map_prep
        db, _ = self._prepare('a')
        self.assertEqual(kit_map_prep.plan_view(db)['next_batch'], 'open')
        again = kit_prep.prepare(str(db), str(self.pdf), root=str(self.root / 'cache'))
        self.assertEqual(again['map_state'], 'partial')
        self.assertTrue(again['map_command'].endswith('--batch open'), again['map_command'])
        accepted = kit_map_prep.submit(db, 'open', _open_fragment())
        self.assertEqual(accepted['stage'], 'map_accepted', accepted)
        self.assertFalse(accepted['can_play'])
        for report in (kit_prep.prepare(str(db), str(self.pdf), root=str(self.root / 'cache')),
                       self._prepare('fresh')[1]):
            self.assertEqual(report['map_state'], 'partial')
            self.assertEqual(report['module_map']['batches_done'], 1, 'mapped batches are kept, not restarted')
            # The fragment's start '1' is the index's key for "1. Bridge Gate": 'book-1' from the
            # stdlib reader, '1' from the layout reader. Either way it is the opening, mapped.
            self.assertIn(report['module_map']['start'], ('1', 'book-1'))
            self.assertNotIn('start_command', report, 'an unready opening is never started')
            self.assertIn('--batch %s' % report['module_map']['next_batch'], report['map_command'])
            self.assertNoSkimOffered(report)
        self.assertTrue(self._prepare('fresh2')[1]['cached'])

    def test_an_unreadable_map_fails_with_an_actionable_error(self):
        from unittest import mock
        from runtime import kit_map_prep
        db, _ = self._prepare('a')
        kit_map_prep.plan_view(db)
        with mock.patch.object(kit_map_prep, 'status', side_effect=kit_map_prep.MapError('plan file damaged')):
            report = kit_prep.map_route(db)
        self.assertEqual((report['stage'], report['map_state']), ('map_invalid', 'invalid'))
        self.assertIn('plan file damaged', report['map_error'])
        self.assertIn('map_status_command', report['next'])
        self.assertNotIn('start_command', report)
        self.assertNoSkimOffered(report)

    def test_a_legacy_opening_already_accepted_keeps_its_start(self):
        db, _ = self._prepare('a')
        kit_skim._write(db, dict(kit_skim._read(db), status='accepted'))
        kit_prep.after_skim(str(db), {'stage': 'skim_accepted'})
        _, report = self._prepare('b')
        self.assertTrue(report['cached'])
        self.assertTrue(report.get('legacy_start'), report)
        self.assertIn('runtime.kit_agent status', report['status_command'])


class SceneShape(unittest.TestCase):
    def test_every_scene_item_shape_is_in_the_request(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        shape = kit_skim.request_for(Path(folder.name) / 'kit.sqlite')['scene_shape']
        self.assertEqual(set(shape['discoveries'][0]), {'quote', 'status'})
        self.assertEqual(set(shape['pressures'][0]), {'kind', 'quote', 'status', 'actors', 'activation'})
        self.assertEqual(set(shape['people'][0]['knowledge'][0]), {'quote', 'status'})


class RepliesAreUtf8OnAnyConsole(unittest.TestCase):
    """A Windows console's cp1252 made Kit's JSON come out in that code page, and crash on any
    character outside it (Codex's Book A speedrun: map-plan, UnicodeEncodeError)."""

    def test_map_plan_on_a_cp1252_console_is_utf8_json(self):
        import os
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / 'kit.sqlite'
        book = root / 'tests' / 'fixtures' / 'books' / 'book_a_millrace_hollow.pdf'
        env = dict(os.environ, PYTHONIOENCODING='cp1252', PYTHONUTF8='0')
        for argv in (['adventure', 'prepare', str(book), '--db', str(db), '--cache', str(Path(tmp.name) / 'cache')],
                     ['adventure', 'map-plan', '--db', str(db)]):
            done = subprocess.run([sys.executable, '-m', 'runtime.kit_agent'] + argv, cwd=str(root), env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        reply = json.loads(done.stdout.decode('utf-8'))  # cp1252 bytes are not UTF-8
        self.assertIn('·', json.dumps(reply, ensure_ascii=False), 'the book title carries a middle dot')


if __name__ == '__main__':
    unittest.main()
