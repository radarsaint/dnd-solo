"""START_HERE.md maps the ZIP for any GPT reader. These checks keep the map from rotting:
every listed path exists, every file the engine loads by path is on the load-at-table or
runtime-fixtures list, every dev-only folder carries its README_FOR_GPT.md, and AGENTS.md and
README.md point at START_HERE.md from their first line."""
import re
import json
import subprocess
import unittest
from pathlib import Path

from runtime import kit_agent, kit_prices, kit_texture, state_context

ROOT = Path(__file__).resolve().parent.parent
START = ROOT / 'START_HERE.md'
PATH = re.compile(r'`([A-Za-z0-9_.*/-]+(?:/|\.(?:md|json|py)))`')
DEV_FOLDERS = ('tests', 'docs/campaign', 'docs/architecture', 'docs/collab', 'scripts')


def block(name):
    text = START.read_text(encoding='utf-8')
    begin, end = f'<!-- {name}:begin -->', f'<!-- {name}:end -->'
    return text[text.index(begin) + len(begin):text.index(end)]


def paths(name):
    return PATH.findall(block(name))


class StartHereTests(unittest.TestCase):
    def test_every_listed_path_exists(self):
        for name in ('load-at-table', 'runtime-fixtures', 'reference', 'dev-only'):
            listed = paths(name)
            self.assertTrue(listed, name)
            for path in listed:
                if '*' in path:
                    self.assertTrue(list(ROOT.glob(path)), f'{name}: {path} matches nothing')
                else:
                    self.assertTrue((ROOT / path).exists(), f'{name}: {path} is missing')

    def test_repository_relative_file_links_resolve(self):
        # Check tracked Markdown, including retired records. A complete mounted
        # artifact uses its manifest instead of requiring a Git checkout.
        manifest = ROOT / 'KIT_SOURCE_MANIFEST.json'
        if manifest.is_file():
            tracked = [item['path'] for item in json.loads(
                manifest.read_text(encoding='utf-8'))['files']]
        elif (ROOT / '.git').exists():
            tracked = subprocess.check_output(
                ['git', 'ls-files', '-z'], cwd=ROOT).decode('utf-8').split('\0')
        else:
            tracked = [p.relative_to(ROOT).as_posix()
                       for folder in ('docs', 'tests', 'scripts', 'coordination',
                                      'assets', 'state', '.github')
                       for p in (ROOT / folder).rglob('*') if p.is_file()]
            tracked.extend(p.name for p in ROOT.iterdir() if p.is_file())
        for name in tracked:
            if not name.endswith('.md'):
                continue
            source = ROOT / name
            for link in re.findall(r'\]\(([^)\s]+)(?:\s+"[^"]*")?\)',
                                   source.read_text(encoding='utf-8')):
                target = link.split('#', 1)[0]
                if not target or re.match(r'^(https?:|mailto:|/|<)', target, re.I):
                    continue
                if re.search(r'\.(md|py|json|txt|yml|yaml|ps1|pdf)$|/
        table = set(paths('load-at-table'))
        fixtures = set(paths('runtime-fixtures'))

        def covered(target, listed):
            rel = Path(target).resolve().relative_to(ROOT).as_posix()
            return any(rel == p or (('*' in p) and Path(rel).match(p)) or (p.endswith('/') and rel.startswith(p))
                       for p in listed)

        for target in (state_context.PERSONALITY_CORE, kit_texture.TASTE_FILE, kit_prices.SRD_FILE,
                       Path(kit_agent.__file__)):
            self.assertTrue(covered(target, table), target)
        for voice in state_context.voice_files():
            self.assertTrue(covered(voice, table), voice)
        for target in (kit_agent.EXAMPLE_SHEET,):
            self.assertTrue(covered(target, fixtures), target)
        self.assertTrue(all(p.startswith('tests/') for p in fixtures), fixtures)

    def test_dev_only_folders_say_not_for_play(self):
        for folder in DEV_FOLDERS:
            note = ROOT / folder / 'README_FOR_GPT.md'
            self.assertTrue(note.is_file(), note)
            self.assertIn('not for play', note.read_text(encoding='utf-8').lower(), note)
            self.assertIn(f'`{folder}/`', block('dev-only'), folder)

    def test_tests_note_names_the_runtime_fixtures(self):
        note = (ROOT / 'tests/README_FOR_GPT.md').read_text(encoding='utf-8')
        for path in paths('runtime-fixtures'):
            self.assertIn(path[len('tests/'):] if path.startswith('tests/') else path, note, path)

    def test_agents_and_readme_point_here_first(self):
        for doc in ('AGENTS.md', 'README.md'):
            text = (ROOT / doc).read_text(encoding='utf-8')
            text = text.split('<!-- END COLD-START MOUNT BLOCK -->', 1)[-1]
            text = text.split('<!-- END PLAY LOOP BLOCK -->', 1)[-1]
            text = text.replace('</details>', '', 1)
            first = text.strip().splitlines()[0]
            self.assertIn('(START_HERE.md)', first, doc)


if __name__ == '__main__':
    unittest.main()
, target, re.I):
                    self.assertTrue((source.parent / target).exists(),
                                    f'{name}: missing relative link {link}')

    def test_files_the_engine_loads_by_path_are_listed(self):
        table = set(paths('load-at-table'))
        fixtures = set(paths('runtime-fixtures'))

        def covered(target, listed):
            rel = Path(target).resolve().relative_to(ROOT).as_posix()
            return any(rel == p or (('*' in p) and Path(rel).match(p)) or (p.endswith('/') and rel.startswith(p))
                       for p in listed)

        for target in (state_context.PERSONALITY_CORE, kit_texture.TASTE_FILE, kit_prices.SRD_FILE,
                       Path(kit_agent.__file__)):
            self.assertTrue(covered(target, table), target)
        for voice in state_context.voice_files():
            self.assertTrue(covered(voice, table), voice)
        for target in (kit_agent.EXAMPLE_SHEET,):
            self.assertTrue(covered(target, fixtures), target)
        self.assertTrue(all(p.startswith('tests/') for p in fixtures), fixtures)

    def test_dev_only_folders_say_not_for_play(self):
        for folder in DEV_FOLDERS:
            note = ROOT / folder / 'README_FOR_GPT.md'
            self.assertTrue(note.is_file(), note)
            self.assertIn('not for play', note.read_text(encoding='utf-8').lower(), note)
            self.assertIn(f'`{folder}/`', block('dev-only'), folder)

    def test_tests_note_names_the_runtime_fixtures(self):
        note = (ROOT / 'tests/README_FOR_GPT.md').read_text(encoding='utf-8')
        for path in paths('runtime-fixtures'):
            self.assertIn(path[len('tests/'):] if path.startswith('tests/') else path, note, path)

    def test_agents_and_readme_point_here_first(self):
        for doc in ('AGENTS.md', 'README.md'):
            text = (ROOT / doc).read_text(encoding='utf-8')
            text = text.split('<!-- END COLD-START MOUNT BLOCK -->', 1)[-1]
            text = text.split('<!-- END PLAY LOOP BLOCK -->', 1)[-1]
            text = text.replace('</details>', '', 1)
            first = text.strip().splitlines()[0]
            self.assertIn('(START_HERE.md)', first, doc)


if __name__ == '__main__':
    unittest.main()
