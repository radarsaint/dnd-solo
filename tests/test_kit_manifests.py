"""PR2 (plan update #3): one-pass packets in three layers, SessionManifest, RoomManifest and
TurnDelta, stable first and content-hashed. Kit echoes the hashes or rehydrates. Nothing is
trimmed: the layers join back to the full packet. Watchroom fixture; no model."""
import json
import copy
import unittest

from runtime import kit_manifest
from kit_policy import RULES_MISS
from runtime.kit_agent import KitChatBridge, PerformanceRejected, RoomAdjudicator
from runtime.state_context import InvalidChange
from test_kit_watchroom_stalls import Stalls, landing


WAITING = {'segments': [
    {'speaker': 'Narrator', 'text': 'The humming keeps its four notes and its slow pace, and once it falters as if '
                                    'the singer has lost his place, then picks the tune up again without hurry.'},
    {'speaker': 'Narrator', 'text': 'Cold air breathes up the stairwell from below, carrying wet stone and old smoke, '
                                    'and somewhere far down a drip keeps its own patient time against the dark. Nobody comes up, and nobody calls out, and the light under the iron door holds steady and warm while the long minutes slowly pass.'}]}


def nbytes(value):
    return len(json.dumps(value, ensure_ascii=False).encode('utf-8'))


class Layers(Stalls):
    def setUp(self):
        super().setUp()
        self.bridge = KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10),
                                    manifests=True)

    def echo(self, packet):
        return {'session': packet['session_manifest']['hash'], 'room': packet['room_manifest']['hash']}

    def open_room(self, echo=True):
        packet = self.bridge.prepare(opening=True, one_pass=True, turn_id='open')
        plan = self.plan_for(packet)
        plan['public_brief'].update(scope='feature')
        output = {'decision': plan, 'performance': landing()}
        if echo:
            output['manifest'] = self.echo(packet)
        return packet, output

    def wait(self, turn):
        packet = self.bridge.prepare('I wait on the landing and listen to the humming.', turn, one_pass=True)
        plan = self.plan_for(packet)
        plan['public_brief'].update(reply_to='I wait on the landing', scope='feature')
        return packet, {'decision': plan, 'performance': WAITING, 'manifest': self.echo(packet)}


class StableFirst(Layers):
    def test_the_first_packet_carries_both_bodies_first(self):
        packet, _ = self.open_room()
        # Her card leads, then the copies she keeps (card first, every packet).
        keys = [k for k in packet if k != 'first_try']
        self.assertEqual(keys[:3], ['session_manifest', 'room_manifest', 'manifest_rule'])
        if 'first_try' in packet:
            self.assertEqual(list(packet)[0], 'first_try')
        for layer in ('session_manifest', 'room_manifest'):
            self.assertEqual(packet[layer]['hash'], kit_manifest.digest(packet[layer]['body']))
        self.assertIn('personality_core', packet['session_manifest']['body'])   # the core, untrimmed
        self.assertIn('dm_only', packet['room_manifest']['body'])               # dm_only, untrimmed
        self.assertNotIn('instructions', packet)
        self.assertNotIn('personality_core', packet['input']['private'])

    def test_the_layers_join_back_to_the_full_packet(self):
        full = KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10)).prepare(
            opening=True, one_pass=True, turn_id='full')
        session, room, delta = kit_manifest.split(full)
        self.assertEqual(kit_manifest.join(session, room, delta), full)
        layered, hashes, _ = kit_manifest.layered(full)
        self.assertEqual(kit_manifest.join(layered['session_manifest']['body'], layered['room_manifest']['body'],
                                           layered), full)

    def test_later_turns_send_hashes_only(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        later, _ = self.wait('w1')
        self.assertEqual(later['session_manifest'], {'hash': packet['session_manifest']['hash'], 'cached': True})
        self.assertTrue(later['room_manifest'].get('cached') or 'body' in later['room_manifest'])
        self.assertLess(nbytes(later), 30_000)
        private = later['input']['private']
        for key in ('player_action', 'accepted_public_event', 'story_brief', 'kit_state', 'dialogue_history'):
            self.assertIn(key, private)                       # the turn delta keeps the turn
        self.assertIn('player_perceivable', private['dm_context'])

    def test_the_default_bridge_sends_the_full_packet(self):
        packet = KitChatBridge(self.runtime).prepare(opening=True, one_pass=True, turn_id='plain')
        self.assertIn('instructions', packet)
        self.assertNotIn('session_manifest', packet)


class EchoOrRehydrate(Layers):
    def test_same_id_source_reload_refreshes_hidden_source_content(self):
        full = KitChatBridge(self.runtime).prepare(opening=True, one_pass=True, turn_id='source')
        first, timing = self.bridge._layer('before-reload', full)
        self.runtime.record_kit_timing('before-reload', **timing)
        self.bridge.abandon('source')
        source = self.runtime.source()
        source['facts']['new_source_fact'] = {'area': self.runtime.load()[1]['area'],
            'visible': False, 'text': 'A newly verified source condition.'}
        self.runtime.reload_room(source)
        changed = copy.deepcopy(full)
        changed['input']['private']['dm_context'] = self.runtime.context()['dm_context']
        second, _ = self.bridge._layer('after-reload', changed)
        self.assertIn('body', second['room_manifest'])
        self.assertNotEqual(first['room_manifest']['hash'], second['room_manifest']['hash'])
        # The new hidden fact reaches her as one more handle, never its text (_unnamed_hidden).
        self.assertEqual(len(second['room_manifest']['body']['dm_only']['hidden_here']),
                         len(first['room_manifest']['body']['dm_only'].get('hidden_here') or ()) + 1)
        self.assertNotIn('newly verified source condition', json.dumps(second))

    def test_same_id_changed_room_is_sent_and_rehydrated_then_cached(self):
        full = KitChatBridge(self.runtime).prepare(opening=True, one_pass=True, turn_id='source')
        first, timing = self.bridge._layer('before', full)
        self.runtime.record_kit_timing('before', **timing)
        changed = copy.deepcopy(full)
        changed['input']['private']['dm_context']['constraints'] = ['A newly verified source condition.']
        second, timing = self.bridge._layer('after', changed)
        self.runtime.record_kit_timing('after', **timing)
        self.assertNotEqual(first['room_manifest']['hash'], second['room_manifest']['hash'])
        self.assertIn('body', second['room_manifest'])
        self.assertEqual(second['room_manifest']['body']['constraints'],
                         ['A newly verified source condition.'])
        restored = self.bridge.rehydrate('after')
        self.assertEqual(restored['room_manifest'], second['room_manifest'])
        third, _ = self.bridge._layer('unchanged', changed)
        self.assertEqual(third['room_manifest'],
                         {'hash': second['room_manifest']['hash'], 'cached': True})

    def test_the_echo_is_optional(self):
        # runtime/kit_decision.py: the manifest echo is bookkeeping; leaving it out commits.
        packet, output = self.open_room(echo=False)
        self.assertNotIn('manifest', output)
        self.assertTrue(self.bridge.complete('open', output)['spoken'])

    def test_a_wrong_hash_is_a_note_and_rehydrate_gives_both_bodies(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        later, output = self.wait('w1')
        stale = dict(output, manifest={'session': 'stale', 'room': later['room_manifest']['hash']})
        self.assertIn('rehydrate', ' '.join(self.bridge.complete('w1', stale).get('notes') or []))
        later, output = self.wait('w2')
        full = self.bridge.rehydrate('w2')
        self.assertEqual(full['session_manifest'], packet['session_manifest'])
        self.assertEqual(full['room_manifest']['hash'], later['room_manifest']['hash'])
        self.assertEqual(kit_manifest.digest(full['room_manifest']['body']), full['room_manifest']['hash'])
        output['manifest'] = self.echo(full)
        self.assertTrue(self.bridge.complete('w2', output)['spoken'])


class Resend(Layers):
    def test_bodies_stay_cached_instead_of_being_resent(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        sent = []
        # A body the host already has is not sent again, however many turns follow.
        # Rehydrate is the way back to the full session.
        done = {'open'}
        self.runtime.committed_kit_turn_ids = lambda: set(done)
        for n in range(kit_manifest.FULL_EVERY + 1):
            later, out = self.wait(f'w{n}')
            sent.append('body' in later['session_manifest'])
            self.assertTrue(later['session_manifest'].get('cached'))
            self.assertNotIn('body', later['room_manifest'])
            self.bridge.abandon(f'w{n}')
            done.add(f'w{n}')
        self.assertFalse(any(sent))
        full = self.bridge.rehydrate('w0')
        self.assertIn('body', full['session_manifest'])

    def test_abandoned_prepares_do_not_count_toward_the_window(self):
        # #150 retest 4: bursts of abandoned prepares forced 60 KB resends.
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        sent = []
        for n in range(kit_manifest.FULL_EVERY * 2):
            later, out = self.wait(f'a{n}')
            sent.append('body' in later['session_manifest'])
            self.bridge.abandon(f'a{n}')
        self.assertFalse(any(sent))

    def test_a_rejection_streak_resends_the_bodies(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        later, out = self.wait('w1')
        flat = dict(out, performance=RULES_MISS)
        # A mechanics miss gets one retry, then her lines stand with the miss logged (the exit rule:
        # the engine never speaks in her place). That turn counts as the streak.
        with self.assertRaises(PerformanceRejected):
            self.bridge.complete('w1', flat)
        self.assertTrue(self.bridge.complete('w1', flat)['let_stand'])
        again, _ = self.wait('w2')
        # The body is not re-sent: the reasons and the hash are, and rehydrate still restores it.
        self.assertTrue(again['session_manifest'].get('cached'))
        notice = again['rejection_notice']
        self.assertEqual(notice['session_hash'], again['session_manifest']['hash'])
        self.assertGreaterEqual(notice['rejections'], kit_manifest.REJECT_STREAK)
        self.assertTrue(notice['reasons'] and all(notice['reasons']))
        self.assertIn('rehydrate', notice['note'])
        full = self.bridge.rehydrate('w2')
        self.assertEqual(full['session_manifest']['hash'], again['session_manifest']['hash'])
        self.assertIn('body', full['session_manifest'])

    def test_no_notice_without_a_streak(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        later, _ = self.wait('w1')
        self.assertNotIn('rejection_notice', later)


class LiveCli(unittest.TestCase):
    """The live host's CLI sends layers by default and rehydrates on request."""

    def test_start_and_prepare_send_layers_and_rehydrate_restores_them(self):
        import contextlib, io, tempfile
        from pathlib import Path
        from unittest.mock import patch
        from runtime import kit_agent
        from test_kit_room_review import WATCH
        db = str(Path(tempfile.mkdtemp()) / 'kit.sqlite')

        def cli(*args):
            out = io.StringIO()
            with patch('sys.argv', ['kit_agent', *args, '--db', db]), contextlib.redirect_stdout(out):
                self.assertEqual(kit_agent.main(), 0)
            return json.loads(out.getvalue())
        opening = cli('start', '--regression', '--room', str(WATCH))['prepared']
        self.assertIn('body', opening['session_manifest'])
        cli('abandon', '--turn-id', opening['turn_id'])
        later = cli('prepare', '--one-pass', '--action', 'I wait on the landing.', '--turn-id', 'w')
        self.assertTrue(later['session_manifest'].get('cached'))
        full = cli('rehydrate', '--turn-id', 'w')
        self.assertEqual(full['session_manifest']['hash'], later['session_manifest']['hash'])
        self.assertEqual(kit_manifest.digest(full['session_manifest']['body']), full['session_manifest']['hash'])


class CacheGenerations(unittest.TestCase):
    def test_changed_body_replaces_hash_and_resets_areas_without_mutating_old_cache(self):
        old = kit_manifest.remember_cache({}, room_id='same', room_hash='old', area='a')
        new = kit_manifest.remember_cache(old, room_id='same', room_hash='new', area='b')
        self.assertEqual(old['rooms']['same'], {'hash': 'old', 'areas': ['a']})
        self.assertEqual(new['rooms']['same'], {'hash': 'new', 'areas': ['b']})
        repeat = kit_manifest.remember_cache(new, room_id='same', room_hash='new', area='c')
        self.assertEqual(repeat['rooms']['same'], {'hash': 'new', 'areas': ['b', 'c']})


if __name__ == '__main__':
    unittest.main()
