"""Explicit private source admission is a usable host command, not quote inference."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_kit_situation_inventory as inventory_helpers


class SourceAdmissionCLI(unittest.TestCase):
    # Reuse the original synthetic source with genuinely omitted local people,
    # without inheriting another suite's test methods.
    setUp = inventory_helpers.Inventory.setUp
    quote = inventory_helpers.Inventory.quote
    reading = inventory_helpers.Inventory.reading
    inventory = inventory_helpers.Inventory.inventory
    output = inventory_helpers.Inventory.output

    def run_cli(self, *args, db=None):
        return subprocess.run([sys.executable, '-m', 'runtime.kit_agent', 'admit-source-actors',
                               '--db', str(db or self.db), *args],
                              cwd=Path(__file__).resolve().parents[1], capture_output=True,
                              text=True, check=False)

    def propose(self):
        self.bridge.complete(self.packet['turn_id'], self.output(self.inventory()))
        self.assertNotIn('mara', self.runtime.load()[1]['actors'])
        self.assertNotIn('ash', self.runtime.load()[1]['actors'])

    def test_repeatable_actor_flags_admit_and_retry_without_duplicate_consequences(self):
        self.propose()
        before = self.runtime.load()[1]
        proc = self.run_cli('--actor', 'mara', '--actor', 'ash')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['stage'], 'source_actors_admitted')
        state = self.runtime.load()[1]
        self.assertEqual(state['actors']['mara']['status'], 'unconscious')
        self.assertEqual(state['elapsed_seconds'], before['elapsed_seconds'])
        self.assertEqual(state['room']['turns_in'], before['room']['turns_in'])
        self.assertEqual(self.runtime.source()['actors']['ash']['stat_block']['hp'], 18)
        revision = self.runtime.load()[0]
        retry = self.run_cli('--actor', 'mara', '--actor', 'ash')
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(self.runtime.load()[0], revision)

    def test_pending_turn_is_refused_as_json_and_preserved(self):
        self.propose()
        packet = self.bridge.prepare('I look around.', one_pass=True)
        revision = self.runtime.load()[0]
        pending = self.runtime.pending_kit_turn(packet['turn_id'])
        proc = self.run_cli('--actor', 'mara')
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, '')
        rejected = json.loads(proc.stderr)
        self.assertEqual(rejected['stage'], 'rejected')
        self.assertFalse(rejected['committed'])
        self.assertEqual(self.runtime.load()[0], revision)
        self.assertEqual(self.runtime.pending_kit_turn(packet['turn_id']), pending)
        self.assertNotIn('mara', self.runtime.load()[1]['actors'])

    def test_missing_actor_flag_names_it_without_creating_a_database(self):
        missing = self.db.with_name('missing-actor.sqlite')
        proc = self.run_cli(db=missing)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, '')
        self.assertNotIn('usage:', proc.stderr)
        rejected = json.loads(proc.stderr)
        self.assertEqual(rejected['stage'], 'rejected')
        self.assertEqual(rejected['missing'], ['actor'])
        self.assertFalse(missing.exists())

    def test_unknown_actor_is_refused_without_mutation(self):
        self.propose()
        before = self.runtime.load()
        proc = self.run_cli('--actor', 'invented')
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stderr)['stage'], 'rejected')
        self.assertEqual(self.runtime.load(), before)

    def test_missing_pinned_source_is_a_structured_refusal(self):
        self.propose()
        before = self.runtime.load()
        (Path(str(self.db) + '.adventure') / 'source.txt').unlink()
        proc = self.run_cli('--actor', 'mara')
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, '')
        self.assertEqual(json.loads(proc.stderr)['stage'], 'rejected')
        self.assertEqual(self.runtime.load(), before)


if __name__ == '__main__':
    unittest.main()
