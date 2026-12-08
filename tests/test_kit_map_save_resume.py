"""Original synthetic adventure: private world continuation without player-save leaks."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

from runtime import kit_checkpoint, kit_claims, kit_resume, kit_save
from runtime.state_context import Runtime
from tests.test_kit_module_map import Book, SHEET, ev


class MapSaveResume(Book):
    def setUp(self):
        super().setUp()
        self.runtime = Runtime(str(self.db))
        self.runtime.initialize(self.room('1'), 'here', room_path=str(self.rooms['1']))
        self.runtime.set_player_sheet(json.loads(SHEET.read_text(encoding='utf-8')))
        self.transport = tempfile.TemporaryDirectory()
        self.addCleanup(self.transport.cleanup)

    def advance(self):
        self.commit(ev('agenda_turn', acted=['mill_gang'], ticks={'barge_departure': 2}),
                    ev('attitude_shift', cause='a kind word', shifts=[
                        {'actor': 'brannoc_vey', 'from': 'indifferent', 'to': 'friendly'}]),
                    ev('open_threads', plant=[
                        {'id': 'wheel', 'hint': 'The wheel squeals now and then, as if something jams it.'}],
                       close=[], turn_id='t'))
        self.commit(ev('move', exit='way_2'))
        self.commit(ev('move', exit='way_1'))
        self.commit(ev('move', exit='way_3'))
        self.commit(ev('move', exit='way_2'))
        self.commit(*kit_claims.learned_events(self.runtime.source(), self.runtime.load()[1],
                                              'trapdoor_to_cellar', 'test'))
        self.commit(ev('move', exit='way_4'))

    def transported(self, pending=False):
        self.advance()
        if pending:
            from runtime.kit_agent import KitChatBridge, RoomAdjudicator
            KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10)).prepare('I look around.', one_pass=True)
        before = copy.deepcopy(self.runtime.load())
        ledger = self.runtime.db.execute('SELECT * FROM ledger ORDER BY seq').fetchall()
        result = kit_save.save(str(self.db))
        root = Path(self.transport.name)
        player, private = root / 'player.zip', root / 'private.zip'
        shutil.copyfile(result['zip'], player)
        shutil.copyfile(result['private_checkpoint'], private)
        self.runtime.close()
        self.runtime = None
        # Only the transported saves remain; old absolute room paths cannot work.
        shutil.rmtree(str(Path(str(self.db) + '.adventure')))
        self.db.unlink()
        return root / 'new' / 'continued.sqlite', player, private, before, ledger

    def test_cross_host_round_trip_and_revisit_keep_world_consequences(self):
        db, player, private, before, ledger = self.transported()
        result = kit_resume.resume(str(db), str(player), private_checkpoint=str(private))
        self.assertEqual(result['continuity'], 'full_private_checkpoint')
        restored = Runtime(str(db))
        try:
            revision, state = restored.load()
            self.assertEqual(revision, before[0])
            for key in ('book', 'agenda', 'actors', 'resources', 'known_facts', 'known_exits', 'player_sheet'):
                self.assertEqual(state.get(key), before[1].get(key), key)
            self.assertEqual(restored.db.execute('SELECT * FROM ledger ORDER BY seq').fetchall(), ledger)
            self.assertTrue(str(state['room']['path']).startswith(str(db) + '.adventure'))
            # Back to the grinding floor, then bridge, using the restored room graph.
            restored.commit('return-floor', revision, [ev('move', exit='way_3')])
            restored.commit('leave-cellar', restored.load()[0], [ev('move', exit='way_3')])
            restored.commit('enter-floor', restored.load()[0], [ev('move', exit='way_4')])
            rev, state = restored.load()
            self.assertIn('way_4', state['known_exits'])
            self.assertIn('trapdoor_to_cellar', state['claims']['learned'])
            for turn, way in [('leave-floor', 'way_2'), ('enter-yard', 'way_3'),
                              ('leave-yard', 'way_1'), ('return-bridge', 'way_2')]:
                restored.commit(turn, restored.load()[0], [ev('move', exit=way)])
            self.assertEqual(restored.load()[1]['attitudes']['brannoc_vey']['level'], 'friendly')
            self.assertEqual(restored.load()[1]['agenda']['clocks']['barge_departure'], 2)
            # Identical retry after reopening does not add another consequence.
            rev = restored.load()[0]
        finally:
            restored.close()
        restored = Runtime(str(db))
        try:
            restored.commit('return-bridge', rev - 1, [ev('move', exit='way_2')])
            self.assertEqual(restored.load()[0], rev)
        finally:
            restored.close()
        # A second generation can itself be saved and moved again.
        again = kit_save.save(str(db))
        other = Path(self.transport.name) / 'third' / 'again.sqlite'
        kit_resume.resume(str(other), again['zip'], private_checkpoint=again['private_checkpoint'])
        restored = Runtime(str(other))
        try:
            self.assertEqual(restored.load()[1]['book']['learned'], before[1]['book']['learned'])
            self.assertEqual(restored.load()[1]['attitudes']['brannoc_vey']['level'], 'friendly')
        finally:
            restored.close()

    def test_player_archive_contains_no_private_checkpoint_or_map(self):
        self.advance()
        result = kit_save.save(str(self.db))
        with zipfile.ZipFile(result['zip']) as archive:
            names = archive.namelist()
            texts = '\n'.join(archive.read(n).decode('utf-8') for n in names)
        self.assertNotIn('runtime.sqlite', names)
        self.assertFalse(any('adventure/' in n or 'checkpoint' in n for n in names))
        self.assertNotIn('source.txt', names)
        self.assertNotIn('module_map', texts)
        self.assertNotIn('barge_departure', texts)
        self.assertNotIn('goal_now', texts)
        self.assertNotIn(result['private_checkpoint'], texts)
        with zipfile.ZipFile(result['private_checkpoint']) as archive:
            self.assertIn('runtime.sqlite', archive.namelist())
            self.assertIn('adventure/module_map.json', archive.namelist())

    def test_missing_checkpoint_does_not_claim_resume_or_create_runtime(self):
        db, player, private, _, _ = self.transported()
        private.unlink()
        result = kit_resume.resume(str(db), str(player))
        self.assertEqual(result['stage'], 'needs_private_checkpoint')
        self.assertFalse(db.exists())
        self.assertFalse(Path(str(db) + '.adventure').exists())

    def test_checkpoint_cannot_be_used_with_an_edited_player_record(self):
        db, player, private, _, _ = self.transported()
        changed = player.with_name('edited.zip')
        with zipfile.ZipFile(player) as src, zipfile.ZipFile(changed, 'w') as dst:
            for name in src.namelist():
                text = src.read(name)
                if name == 'campaign.json':
                    body = json.loads(text)
                    body['gold_gp'] = 9999
                    text = json.dumps(body).encode()
                dst.writestr(name, text)
        with self.assertRaisesRegex(kit_resume.ResumeError, 'does not match'):
            kit_resume.resume(str(db), str(changed), private_checkpoint=str(private))
        self.assertFalse(db.exists())

    def test_tampered_checkpoint_is_refused_before_installing_files(self):
        db, player, private, _, _ = self.transported()
        bad = private.with_name('tampered.zip')
        with zipfile.ZipFile(private) as src, zipfile.ZipFile(bad, 'w') as dst:
            for name in src.namelist():
                data = src.read(name)
                dst.writestr(name, data + b'broken' if name == 'runtime.sqlite' else data)
        with self.assertRaisesRegex(kit_resume.ResumeError, 'integrity'):
            kit_resume.resume(str(db), str(player), private_checkpoint=str(bad))
        self.assertFalse(db.exists())
        self.assertFalse(Path(str(db) + '.adventure').exists())

    def test_edited_sheet_is_not_silently_discarded(self):
        db, player, private, _, _ = self.transported()
        changed = player.with_name('edited-sheet.zip')
        with zipfile.ZipFile(player) as src, zipfile.ZipFile(changed, 'w') as dst:
            for name in src.namelist():
                data = src.read(name)
                if name.endswith('/sheet.json'):
                    body = json.loads(data)
                    body['name'] = 'Edited name'
                    data = json.dumps(body).encode()
                dst.writestr(name, data)
        with self.assertRaisesRegex(kit_resume.ResumeError, 'sheet was edited'):
            kit_resume.resume(str(db), str(changed), private_checkpoint=str(private))
        self.assertFalse(db.exists())

    def test_sheet_edit_accepted_at_save_reaches_private_continuation(self):
        self.advance()
        first = kit_save.save(str(self.db))
        sheet_path = next(Path(first['folder']).glob('characters/*/sheet.json'))
        sheet = json.loads(sheet_path.read_text(encoding='utf-8'))
        sheet['gold_gp'] = 4321
        sheet_path.write_text(json.dumps(sheet), encoding='utf-8')
        saved = kit_save.save(str(self.db))
        db = Path(self.transport.name) / 'edited.sqlite'
        kit_resume.resume(str(db), saved['zip'], private_checkpoint=saved['private_checkpoint'])
        restored = Runtime(str(db))
        try:
            self.assertEqual(restored.load()[1]['player_sheet']['gold_gp'], 4321)
        finally:
            restored.close()

    def test_pending_turn_survives_transport_and_cli_resume(self):
        db, player, private, _, _ = self.transported(pending=True)
        process = subprocess.run([sys.executable, '-m', 'runtime.kit_agent', 'start',
                                  '--db', str(db), '--save', str(player),
                                  '--dm-checkpoint', str(private)], capture_output=True, text=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)['continuity'], 'full_private_checkpoint')
        restored = Runtime(str(db))
        try:
            pending = restored.db.execute('SELECT turn_id, revision FROM kit_pending').fetchone()
            self.assertIsNotNone(pending)
            self.assertEqual(pending[1], restored.load()[0])
            self.assertIsNotNone(restored.kit_packet(pending[0]))
        finally:
            restored.close()

    def test_accepted_campaign_edit_reaches_private_continuation(self):
        self.advance()
        saved = kit_save.save(str(self.db))
        path = Path(saved['folder']) / 'campaign.json'
        campaign = json.loads(path.read_text(encoding='utf-8'))
        campaign['loot'].append({'item': 'A player-kept token', 'room_id': 'earlier-room'})
        path.write_text(json.dumps(campaign), encoding='utf-8')
        saved = kit_save.save(str(self.db))
        db = Path(self.transport.name) / 'campaign-edit.sqlite'
        kit_resume.resume(str(db), saved['zip'], private_checkpoint=saved['private_checkpoint'])
        restored = Runtime(str(db))
        try:
            self.assertIn({'item': 'A player-kept token', 'from': 'earlier-room'}, restored.load()[1]['carried'])
        finally:
            restored.close()

    def test_failed_player_zip_publication_preserves_previous_archive(self):
        self.advance()
        result = kit_save.save(str(self.db))
        archive = Path(result['zip'])
        original = archive.read_bytes()
        real = kit_save.os.replace
        def fail_player(src, dst):
            if Path(dst) == archive:
                raise OSError('injected publication failure')
            return real(src, dst)
        with mock.patch.object(kit_save.os, 'replace', side_effect=fail_player):
            with self.assertRaises(OSError):
                kit_save.save(str(self.db))
        self.assertEqual(archive.read_bytes(), original)

    def test_relocation_does_not_rewrite_story_quotes(self):
        roots = [('/old/private', '/new/private')]
        value = {'room': '/old/private/rooms/a.json', 'quote': '/old/private is where the inscription begins'}
        fixed = kit_checkpoint.rebase(value, roots)
        self.assertEqual(fixed['quote'], value['quote'])
        self.assertEqual(Path(fixed['room']), Path('/new/private/rooms/a.json'))

    def test_damage_is_not_folded_twice_and_pending_save_is_allowed(self):
        self.commit(ev('combat_state', state={'status': 'over', 'hp': {}, 'order': [], 'pc_damage': 5}))
        expected = self.runtime.load()[1]['player_sheet']['hp'] - 5
        self.runtime.stage_kit_turn('waiting', self.runtime.load()[0], {'events': []})
        saved = kit_save.save(str(self.db))
        db = Path(self.transport.name) / 'hurt.sqlite'
        kit_resume.resume(str(db), saved['zip'], private_checkpoint=saved['private_checkpoint'])
        restored = Runtime(str(db))
        try:
            self.assertIsNotNone(restored.pending_kit_turn('waiting'))
            self.assertEqual(kit_save.collect(restored)[1]['hp'], expected)
            restored.discard_pending_kit_turn('waiting')
            # Leaving the room folds damage once too.
            restored.commit('leave', restored.load()[0], [ev('move', exit='way_2')])
            self.assertEqual(kit_save.collect(restored)[1]['hp'], expected)
        finally:
            restored.close()

    def test_public_metadata_survives_restore_and_next_save(self):
        saved = kit_save.save(str(self.db), journal_mode='character', recap='We stopped on the bridge.')
        path = Path(saved['folder']) / 'campaign.json'
        campaign = json.loads(path.read_text(encoding='utf-8'))
        campaign['threads'] = ['Find the missing token']
        campaign['debts'] = ['One favor owed']
        path.write_text(json.dumps(campaign), encoding='utf-8')
        saved = kit_save.save(str(self.db))
        db = Path(self.transport.name) / 'metadata.sqlite'
        kit_resume.resume(str(db), saved['zip'], private_checkpoint=saved['private_checkpoint'])
        again = kit_save.save(str(db))
        after = json.loads((Path(again['folder']) / 'campaign.json').read_text(encoding='utf-8'))
        self.assertEqual(after['threads'], campaign['threads'])
        self.assertEqual(after['debts'], campaign['debts'])
        self.assertEqual(after['journal_mode'], 'character')
        self.assertTrue(any(s.get('recap') == 'We stopped on the bridge.' for s in after['sessions']))

    def test_historical_campaign_edits_do_not_block_pending_checkpoint(self):
        saved = kit_save.save(str(self.db))
        path = Path(saved['folder']) / 'campaign.json'
        campaign = json.loads(path.read_text(encoding='utf-8'))
        campaign['threads'] = ['An accepted thread']
        path.write_text(json.dumps(campaign), encoding='utf-8')
        kit_save.save(str(self.db))
        self.runtime.stage_kit_turn('waiting', self.runtime.load()[0], {'events': []})
        saved = kit_save.save(str(self.db))
        self.assertEqual(saved['continuity'], 'full_private_checkpoint')

    def test_recap_survives_same_revision_restore_and_save_without_edits(self):
        saved = kit_save.save(str(self.db), recap='We stopped on the bridge.', journal_mode='character')
        db = Path(self.transport.name) / 'recap.sqlite'
        kit_resume.resume(str(db), saved['zip'], private_checkpoint=saved['private_checkpoint'])
        again = kit_save.save(str(db))
        campaign = json.loads((Path(again['folder']) / 'campaign.json').read_text(encoding='utf-8'))
        self.assertEqual(campaign['journal_mode'], 'character')
        self.assertTrue(any(s.get('recap') == 'We stopped on the bridge.' for s in campaign['sessions']))

    def test_edited_current_hp_equal_to_old_base_is_not_discarded(self):
        original_hp = self.runtime.load()[1]['player_sheet']['hp']
        self.commit(ev('combat_state', state={'status': 'over', 'hp': {}, 'order': [], 'pc_damage': 5}))
        saved = kit_save.save(str(self.db))
        path = next(Path(saved['folder']).glob('characters/*/sheet.json'))
        sheet = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(sheet['hp'], original_hp - 5)
        sheet['hp'] = original_hp
        path.write_text(json.dumps(sheet), encoding='utf-8')
        saved = kit_save.save(str(self.db))
        db = Path(self.transport.name) / 'healed.sqlite'
        kit_resume.resume(str(db), saved['zip'], private_checkpoint=saved['private_checkpoint'])
        restored = Runtime(str(db))
        try:
            self.assertEqual(kit_save.collect(restored)[1]['hp'], original_hp)
        finally:
            restored.close()


if __name__ == '__main__':
    unittest.main()
