"""Persona-continuity H4: the README does not say Kit exists only through the bridge
(docs PR #60, C11)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class PersonaDocsTests(unittest.TestCase):
    def test_the_readme_does_not_say_kit_exists_only_through_the_bridge(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertNotIn('played only through the chat bridge', readme)
        self.assertIn('only when a game turn is in play', readme)


if __name__ == '__main__':
    unittest.main()
