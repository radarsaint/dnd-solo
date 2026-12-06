"""The one bootstrap command any AI host runs first (HOST_INSTRUCTIONS.md): start."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
ROOM_6C_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "level_01_area_06c.json"
from unittest import mock

from runtime import kit_agent, pc_sheet
from runtime.state_context import InvalidChange, Runtime

ROOT = Path(__file__).resolve().parents[1]


class StartSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / 'kit.sqlite')

    def tearDown(self):
        self.tmp.cleanup()

    def test_example_sheet_is_a_valid_generic_pc(self):
        sheet = json.loads(kit_agent.EXAMPLE_SHEET.read_text(encoding='utf-8'))
        pc_sheet.check_sheet(sheet)
        self.assertNotEqual(sheet['name'], 'Nik')

    def test_start_without_a_room_does_not_open_the_fixture(self):
        result = kit_agent.start_session(self.db)
        self.assertEqual(result['stage'], 'greeting')
        self.assertFalse(Path(self.db).exists())

    def test_start_with_an_explicit_room_loads_the_example_sheet_and_stages_the_opening(self):
        result = kit_agent.start_session(self.db, room=ROOM_6C_FIXTURE)
        self.assertEqual(result['stage'], 'started')
        self.assertTrue(result['example_sheet'])
        self.assertEqual(result['character']['name'], 'Wren')
        prepared = result['prepared']
        self.assertEqual(prepared['stage'], 'one_pass')
        self.assertIn('instructions', prepared)
        self.assertIn('schema', prepared)
        self.assertIn(prepared['turn_id'], result['next_step'])
        self.assertIn('complete', result['next_step'])
        runtime = Runtime(self.db)
        try:
            self.assertIsNotNone(runtime.pending_kit_turn(prepared['turn_id']))
        finally:
            runtime.close()

    def test_start_loads_a_given_sheet(self):
        sheet = json.loads(kit_agent.EXAMPLE_SHEET.read_text(encoding='utf-8'))
        sheet['name'] = 'Pip'
        path = Path(self.tmp.name) / 'pip.json'
        path.write_text(json.dumps(sheet), encoding='utf-8')
        result = kit_agent.start_session(self.db, str(path), room=ROOM_6C_FIXTURE)
        self.assertFalse(result['example_sheet'])
        self.assertEqual(result['character']['name'], 'Pip')

    def test_start_refuses_a_database_with_a_game(self):
        kit_agent.start_session(self.db, room=ROOM_6C_FIXTURE)
        with self.assertRaisesRegex(InvalidChange, 'new --db'):
            kit_agent.start_session(self.db, room=ROOM_6C_FIXTURE)

    def test_cli_start_without_a_room_does_not_print_an_opening(self):
        out = io.StringIO()
        with mock.patch.object(sys, 'argv', ['kit_agent', 'start', '--db', self.db]), \
                contextlib.redirect_stdout(out):
            self.assertEqual(kit_agent.main(), 0)
        printed = json.loads(out.getvalue())
        self.assertEqual(printed['stage'], 'greeting')
        self.assertNotIn('prepared', printed)


if __name__ == '__main__':
    unittest.main()
