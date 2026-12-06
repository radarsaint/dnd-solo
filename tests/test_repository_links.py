"""Check Markdown file links without network access or a new dependency."""
import json
import re
import subprocess
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]


def markdown_sources():
    manifest = ROOT / 'KIT_SOURCE_MANIFEST.json'
    if (ROOT / '.git').exists():
        data = subprocess.check_output(
            ['git', '-C', str(ROOT), 'ls-files', '-z', '--', '*.md'])
        return [ROOT / p.decode('utf-8') for p in data.split(b'\x00') if p]
    if manifest.is_file():
        files = json.loads(manifest.read_text(encoding='utf-8'))['files']
        return [ROOT / f['path'] for f in files if f['path'].endswith('.md')]
    return [p for p in ROOT.rglob('*.md')
            if not any(part.startswith('.') or part in ('dist', 'build', 'venv', 'saves')
                       for part in p.relative_to(ROOT).parts)]


class RepositoryLinks(unittest.TestCase):
    def test_relative_markdown_file_links_exist(self):
        missing = []
        for path in markdown_sources():
            rel = path.relative_to(ROOT)
            for link in re.findall(r'\]\(([^)\s]+)(?:\s+"[^"]*")?\)',
                                   path.read_text(encoding='utf-8-sig')):
                target = unquote(link.split('#', 1)[0])
                if not target or re.match(r'^(https?:|mailto:|/|<)', target, re.I):
                    continue
                if not (path.parent / target).exists():
                    missing.append(str(rel) + ': ' + link)
        self.assertFalse(missing, '\n'.join(missing))


if __name__ == '__main__':
    unittest.main()
