"""Check Markdown file links without network access or a new dependency."""
import re
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]


class RepositoryLinks(unittest.TestCase):
    def test_relative_markdown_file_links_exist(self):
        missing = []
        for path in ROOT.rglob('*.md'):
            rel = path.relative_to(ROOT)
            if any(part.startswith('.') or part in ('dist', 'build', 'venv', 'saves')
                   for part in rel.parts):
                continue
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
