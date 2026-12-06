"""Regress complete delivery, wrong builds, partial mounts, and Python reset recovery."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('kit_host', ROOT / 'scripts/kit_host.py')
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)


class HostBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.temp.name)
        cls.repo = cls.home / 'source'
        cls.repo.mkdir()
        for name in host.REQUIRED:
            path = cls.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('source for ' + name + '\n')
        (cls.repo / 'runtime/__init__.py').write_text('')
        (cls.repo / 'runtime/kit_agent.py').write_text(
            "import sys\nassert sys.argv[1:] == ['persona']\n"
            "print('CANONICAL PERSONALITY AND VOICE')\n")
        (cls.repo / 'docs/voice').mkdir(parents=True)
        (cls.repo / 'docs/voice/table.md').write_text('voice\n')
        (cls.repo / 'docs/campaign').mkdir()
        (cls.repo / 'docs/campaign/source.md').write_text('reference material\n')
        (cls.repo / 'rooms').mkdir()
        (cls.repo / 'rooms/available.json').write_text('{}\n')
        # A complete package includes even a tracked file marked export-ignore.
        (cls.repo / '.gitattributes').write_text('docs/campaign/source.md export-ignore\n')
        cls.git('init', '-q')
        cls.git('config', 'user.name', 'Kit host test')
        cls.git('config', 'user.email', 'kit-test@example.invalid')
        cls.git('add', '.')
        cls.git('commit', '-qm', 'fixture')
        cls.commit = cls.git('rev-parse', 'HEAD').strip()
        cls.tree = cls.git('rev-parse', 'HEAD^{tree}').strip()
        (cls.repo / 'kit.sqlite').write_text('untracked save must stay local')
        cls.archive = cls.home / 'kit.zip'
        host.build(cls.repo, cls.archive)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @classmethod
    def git(cls, *args):
        return subprocess.check_output(['git', '-C', str(cls.repo), *args], text=True)

    def setUp(self):
        self.dest = self.home / self.id().split('.')[-1]

    def mount(self, archive=None):
        return host.mount(archive or self.archive, self.dest, self.commit, self.tree)

    def altered_archive(self, changes):
        self.dest.mkdir()
        path = self.dest / 'altered.zip'
        with zipfile.ZipFile(self.archive) as original, zipfile.ZipFile(path, 'w') as changed:
            for name in original.namelist():
                data = changes.get(name, original.read(name))
                if data is not None:
                    changed.writestr(name, data)
        return path

    def test_complete_tree_includes_host_docs_rooms_and_reference_bytes(self):
        report = self.mount()
        root = Path(report['root'])
        tracked = set(self.git('ls-files').splitlines())
        self.assertEqual(report['verified_files'], len(tracked))
        for name in tracked:
            # The archive promises committed bytes, not a checkout transformed
            # by the user's Git line-ending settings on Windows.
            expected = subprocess.check_output(['git', '-C', str(self.repo), 'show',
                                                f'{self.commit}:{name}'])
            self.assertEqual((root / name).read_bytes(), expected)
        self.assertFalse((root / 'kit.sqlite').exists())
        self.assertFalse(report['game_started'])
        self.assertFalse(report['host_context_read'])
        context = Path(report['host_context']).read_text()
        self.assertIn('source for HOST_INSTRUCTIONS.md', context)
        self.assertNotIn('source for AGENTS.md', context)
        self.assertIn('CANONICAL PERSONALITY AND VOICE', context)

    def test_reset_reinstalls_from_zip_without_network_or_git_in_host(self):
        first = self.mount()
        shutil.rmtree(Path(first['root']))
        Path(first['host_context']).unlink()
        second = self.mount()
        self.assertEqual(first['commit'], second['commit'])
        self.assertFalse(second['reused'])
        self.assertTrue(Path(second['host_context']).is_file())

    def test_partial_or_changed_existing_mount_is_repaired_and_preserved(self):
        first = self.mount()
        root = Path(first['root'])
        (root / 'HOST_INSTRUCTIONS.md').unlink()
        (root / 'runtime/kit_agent.py').write_text('broken\n')
        (root / 'kit.sqlite').write_text('existing user save')
        second = self.mount()
        self.assertFalse(second['reused'])
        saved = Path(second['preserved_previous_root'])
        self.assertEqual((saved / 'kit.sqlite').read_text(), 'existing user save')
        self.assertEqual(second['persona_exit'], 0)
        self.assertTrue(self.mount()['reused'])

    def test_untracked_inputs_are_preserved_but_not_executed_or_loaded(self):
        first = self.mount()
        root = Path(first['root'])
        (root / 'runtime/extra.py').write_text('raise RuntimeError("untrusted")\n')
        (root / 'docs/voice/extra.md').write_text('untracked voice\n')
        with self.assertRaisesRegex(ValueError, 'Unexpected untracked'):
            host.verify(root, self.commit, self.tree)
        second = self.mount()
        self.assertFalse(second['reused'])
        saved = Path(second['preserved_previous_root'])
        self.assertTrue((saved / 'runtime/extra.py').exists())
        self.assertFalse((Path(second['root']) / 'docs/voice/extra.md').exists())

    def test_reuse_regenerates_bytecode(self):
        first = self.mount()
        root = Path(first['root'])
        cache = root / 'runtime/__pycache__'
        cache.mkdir(exist_ok=True)
        rogue = cache / 'untracked.pyc'
        rogue.write_bytes(b'not trusted bytecode')
        second = self.mount()
        self.assertTrue(second['reused'])
        self.assertFalse(rogue.exists())

    def test_private_local_inputs_are_ignored_and_absent_from_source_bundle(self):
        # Use the actual ignore policy in a disposable Git repository.
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            subprocess.check_call(['git', 'init', '-q', str(repo)])
            (repo / '.gitignore').write_bytes((ROOT / '.gitignore').read_bytes())
            private = [
                'campaign/owned.PDF', 'campaign/owned.pdf',
                'tests/fixtures/books/not-an-original.pdf',
                'campaign/private.key.json', 'tests/fixtures/books/private.key.json',
                'saves/game.zip', 'snapshot.bundle', 'game.db', 'game.db-wal',
                'kit.sqlite3', 'kit.sqlite3-shm', 'kit.sqlite', '.env',
                '.private/notes.json', 'keys/cert.pem', 'keys/private.key',
                'keys/client.p12', 'keys/client.pfx',
                'rooms/private.adventure/source.txt',
            ]
            public = [
                'tests/fixtures/books/book_a_millrace_hollow.pdf',
                'tests/fixtures/books/book_b_starglass_of_hollin_spur.pdf',
                'tests/fixtures/books/book_c_tithe_for_the_grey_lady.pdf',
                'tests/fixtures/books/book_a_millrace_hollow.key.json',
                'tests/fixtures/books/book_b_starglass_of_hollin_spur.key.json',
                'tests/fixtures/books/book_c_tithe_for_the_grey_lady.key.json',
                'tests/fixtures/speedrun/vault.key.json',
            ]
            for name in private + public:
                path = repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('synthetic test placeholder', encoding='utf-8')
            for name in private:
                self.assertEqual(subprocess.run(
                    ['git', '-C', str(repo), 'check-ignore', '-q', name]
                ).returncode, 0, name)
            for name in public:
                self.assertEqual(subprocess.run(
                    ['git', '-C', str(repo), 'check-ignore', '-q', name]
                ).returncode, 1, name)
            subprocess.check_call(['git', '-C', str(repo), 'add', '.'])
            staged = set(subprocess.check_output(
                ['git', '-C', str(repo), 'ls-files'], text=True).splitlines())
            self.assertEqual(staged, set(public) | {'.gitignore'})
        # The complete distribution already promises committed bytes only;
        # explicit archive exclusion here complements that integrity contract.
        with zipfile.ZipFile(self.archive) as archive:
            self.assertNotIn(host.PREFIX + 'kit.sqlite', archive.namelist())

    def test_wrong_commit_and_wrong_external_tree_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'requested commit'):
            host.mount(self.archive, self.dest, '0' * 40, self.tree)
        with self.assertRaisesRegex(ValueError, 'requested source tree'):
            host.mount(self.archive, self.dest, self.commit, '0' * 40)

    def test_missing_file_or_corrupt_payload_cannot_be_called_mounted(self):
        name = host.PREFIX + 'HOST_INSTRUCTIONS.md'
        altered = self.altered_archive({name: None})
        with self.assertRaisesRegex(ValueError, 'Archive members'):
            self.mount(altered)
        self.assertFalse(list(self.dest.glob('kit-*')))
        altered.unlink()
        self.dest.rmdir()
        altered = self.altered_archive({name: b'wrong instructions'})
        with self.assertRaisesRegex(ValueError, 'verification'):
            self.mount(altered)
        self.assertFalse(list(self.dest.glob('kit-*')))

    def test_removing_both_file_and_manifest_row_does_not_hide_omission(self):
        with zipfile.ZipFile(self.archive) as z:
            manifest = json.loads(z.read(host.PREFIX + host.MANIFEST))
        name = 'docs/campaign/source.md'
        manifest['files'] = [x for x in manifest['files'] if x['path'] != name]
        altered = self.altered_archive({host.PREFIX + name: None,
                                       host.PREFIX + host.MANIFEST: json.dumps(manifest)})
        with self.assertRaisesRegex(ValueError, 'complete source tree'):
            self.mount(altered)

    def test_persona_failure_is_a_failed_load(self):
        first = self.mount()
        root = Path(first['root'])
        # Exercise the runtime probe directly: source verification precedes it
        # in mount(), and a command failure must never produce a ready report.
        (root / 'runtime/kit_agent.py').write_text('raise RuntimeError("cannot run")\n')
        with self.assertRaisesRegex(ValueError, 'persona failed'):
            host.host_context(root, {'commit': self.commit})


if __name__ == '__main__':
    unittest.main()
