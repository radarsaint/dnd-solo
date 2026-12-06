"""Keep retired room examples out of current host entry points and CLI help."""
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRY_POINTS = (
    'README.md', 'START_HERE.md', 'AGENTS.md', 'HOST_INSTRUCTIONS.md', 'LOAD_KIT.md',
    'PROJECT_BOOTSTRAP.md', 'PROJECT_CONTROL.md', 'CONTRIBUTING.md',
    'KIT_PORTABLE.md', 'docs/CUSTOM_GPT_SETUP.md', 'docs/HOST_GUIDE.md',
    'docs/PLAY_CARD.md', 'docs/LANDING_CARD.md', 'docs/WHAT_WE_ARE_BUILDING.md',
    'docs/personality/dm-personality-core.md', 'docs/architecture/KRABS.md',
    'docs/rebuild/HANDOFF.md', 'docs/rebuild/MODULE_MAP.md',
    'docs/architecture/PLAYER_SAVE.md', 'docs/architecture/ROOM_LOADER.md',
    'docs/architecture/kit-claims-knowers.md', 'docs/GPT_HANDOFF_CLAIMS.md',
    'docs/architecture/kit-agendas.md', 'docs/GPT_HANDOFF_AGENDAS.md',
    'docs/architecture/kit-expression-gap.md', 'docs/PROJECT_UNDERSTANDING.md',
    'scripts/cold_start_block.md',
)
RETIRED = re.compile(r'\b6c\b|06c|uktarl', re.I)


class HostInstructionScope(unittest.TestCase):
    def test_host_entry_points_agree_on_book_preparation(self):
        for name in ('HOST_INSTRUCTIONS.md', 'LOAD_KIT.md', 'scripts/play_loop_block.md',
                     'docs/LANDING_CARD.md', 'docs/CUSTOM_GPT_SETUP.md',
                     'docs/HOST_GUIDE.md'):
            text = (ROOT / name).read_text(encoding='utf-8')
            with self.subTest(path=name):
                for command in ('map-plan', 'map-submit', 'map-status'):
                    self.assertIn(command, text)
                self.assertIn('start_command', text)

    def test_startup_has_no_legacy_agent_dependencies(self):
        retired_agents = re.compile(r'\b(?:grok|nagatha|skippy)\b', re.I)
        for name in ('PROJECT_BOOTSTRAP.md', 'COORDINATION.md',
                     'coordination/AGENTS_AND_TOOLS.md', 'coordination/control.json',
                     'coordination/context_state.json',
                     'AGENTS.md', 'HOST_INSTRUCTIONS.md', 'START_HERE.md', 'LOAD_KIT.md',
                     'docs/CUSTOM_GPT_SETUP.md', 'docs/collab/README.md',
                     'docs/collab/README_FOR_GPT.md', 'coordination/HANDOFF_TEMPLATE.md',
                     'scripts/README-project-context-status.md', 'CONTRIBUTING.md'):
            with self.subTest(path=name):
                self.assertIsNone(retired_agents.search((ROOT / name).read_text(encoding='utf-8')))

    def test_development_does_not_require_mounting_or_persona(self):
        text = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('CONTRIBUTING.md', text)
        self.assertIn('HOST_INSTRUCTIONS.md', text)
        self.assertLess(text.index('Development or review'), text.index('Loading, playing'))
        self.assertNotIn('PLAY LOOP BLOCK', text)
        self.assertNotIn('COLD-START MOUNT BLOCK', text)
        self.assertNotIn('prepare --one-pass', text)
        self.assertIn('a contributor need not mount Kit', text)
        self.assertNotIn('You are Kit (Kitiara) in every context.', text)

    def test_active_instructions_do_not_resurface_retired_room(self):
        for name in ENTRY_POINTS:
            with self.subTest(path=name):
                self.assertIsNone(RETIRED.search((ROOT / name).read_text(encoding='utf-8')))
        for path in (ROOT / 'docs/voice').glob('*.md'):
            with self.subTest(path=str(path)):
                self.assertIsNone(RETIRED.search(path.read_text(encoding='utf-8')))

    def test_cli_help_is_campaign_independent(self):
        env = dict(os.environ, PYTHONUTF8='1')
        result = subprocess.run(
            [sys.executable, '-m', 'runtime.kit_agent', '--help'], cwd=str(ROOT),
            env=env, capture_output=True, text=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(RETIRED.search(result.stdout))


if __name__ == '__main__':
    unittest.main()
