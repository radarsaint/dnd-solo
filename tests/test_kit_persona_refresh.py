"""Persona refresh: Kit's whole core once per scene, a voice anchor on every packet without it.

A cached session body leaves the core with the host's earliest context, where it drifts.
The bridge sends the core again on the first packet of a scene (session start or resume,
a new room or area, a fight over) and a short voice anchor on every other layered packet.
"""
import unittest
from unittest.mock import patch

from runtime import kit_manifest
from runtime.kit_agent import (KitChatBridge, RoomAdjudicator, persona_refresh_reason, window_voice_core)
from runtime.state_context import personality_core_text
from test_kit_manifests import Layers


class RefreshRule(unittest.TestCase):
    def test_first_packet_of_a_session_refreshes(self):
        self.assertEqual(persona_refresh_reason([], ['r', 'a'], False), 'session_start')

    def test_same_scene_does_not(self):
        recent = [{'persona': {'scene': ['r', 'a'], 'fighting': False}}]
        self.assertIsNone(persona_refresh_reason(recent, ['r', 'a'], False))

    def test_a_new_area_or_room_refreshes(self):
        recent = [{'persona': {'scene': ['r', 'a'], 'fighting': False}}]
        self.assertEqual(persona_refresh_reason(recent, ['r', 'b'], False), 'new_room')
        self.assertEqual(persona_refresh_reason(recent, ['s', 'a'], False), 'new_room')

    def test_a_fight_ending_refreshes_and_a_fight_going_on_does_not(self):
        fighting = [{'persona': {'scene': ['r', 'a'], 'fighting': True}}]
        self.assertEqual(persona_refresh_reason(fighting, ['r', 'a'], False), 'fight_over')
        self.assertIsNone(persona_refresh_reason(fighting, ['r', 'a'], True))

    def test_the_newest_marker_wins(self):
        recent = [{'persona': {'scene': ['r', 'a'], 'fighting': False}}, {'turn_id': 'x'},
                  {'persona': {'scene': ['r', 'b'], 'fighting': False}}, {'turn_id': 'y'}]
        self.assertIsNone(persona_refresh_reason(recent, ['r', 'b'], False))

    def test_a_long_scene_in_one_place_refreshes_on_a_clock(self):
        # A tavern conversation never changes scene: her whole personality still comes again
        # every PERSONA_REFRESH_EVERY packets, so the host does not drift back to an assistant.
        from runtime.kit_agent import PERSONA_REFRESH_EVERY as every
        here = {'scene': ['r', 'a'], 'fighting': False}
        recent = [{'persona': {**here, 'refreshed': True}}] + [{'persona': dict(here)}] * (every - 2)
        self.assertIsNone(persona_refresh_reason(recent, ['r', 'a'], False))
        recent.append({'persona': dict(here)})
        self.assertEqual(persona_refresh_reason(recent, ['r', 'a'], False), 'long_scene')
        recent.append({'persona': {**here, 'refreshed': True}})
        self.assertIsNone(persona_refresh_reason(recent, ['r', 'a'], False))


class Packets(Layers):
    def turns(self, n, start=0):
        packets = []
        for i in range(start, start + n):
            packet, _ = self.wait(f'w{i}')
            packets.append(packet)
            self.bridge.abandon(f'w{i}')
        return packets

    def test_the_core_is_in_the_first_packet_and_the_anchor_in_every_one(self):
        packet, output = self.open_room()
        self.assertIn('personality_core', packet['session_manifest']['body'])
        self.assertNotIn('persona_refresh', packet)            # the session body already carries it
        self.assertNotIn('voice_anchor', packet)               # the whole core is here; no anchor needed
        self.bridge.complete('open', output)
        for later in self.turns(9):                            # turn 9 still has her voice
            self.assertEqual(later['voice_anchor'], window_voice_core())
            self.assertTrue(later['session_manifest'].get('cached'))
            self.assertNotIn('persona_refresh', later)         # same scene: no resend

    def test_a_new_room_sends_the_whole_core_once(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        here = self.bridge._scene_now
        with patch.object(self.bridge, '_scene_now', lambda room, delta: (['elsewhere', 'hall'], False)):
            moved, again = self.turns(2)
        self.assertEqual(moved['persona_refresh']['why'], 'new_room')
        # Her North Star rides every scene refresh (Brendon, 2026-12-12), named in the note.
        self.assertIn('## North Star', moved['persona_refresh']['personality_core'])
        self.assertIn('North Star', moved['persona_refresh']['note'])
        self.assertEqual(moved['persona_refresh']['personality_core'],
                         personality_core_text(source=self.runtime.source()))
        self.assertNotIn('persona_refresh', again)
        self.assertNotIn('voice_anchor', moved)                # the refresh carries the whole core
        self.assertEqual(again['voice_anchor'], window_voice_core())
        self.assertTrue(here)

    def test_a_fight_ending_sends_the_whole_core_once(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        scene = self.bridge._scene_now(packet['room_manifest']['body'], packet)[0]
        with patch.object(self.bridge, '_scene_now', lambda room, delta: (scene, True)):
            during = self.turns(2)
        with patch.object(self.bridge, '_scene_now', lambda room, delta: (scene, False)):
            after, settled = self.turns(2, start=2)
        self.assertFalse(any('persona_refresh' in p for p in during))
        self.assertEqual(after['persona_refresh']['why'], 'fight_over')
        self.assertNotIn('persona_refresh', settled)

    def test_scene_reads_a_running_fight_from_state(self):
        packet, _ = self.open_room()
        _, state = self.runtime.load()
        state = dict(state, combat={'status': 'running'})
        with patch.object(self.runtime, 'load', lambda: (None, state)):
            self.assertTrue(self.bridge._scene_now({}, {})[1])

    def test_compact_mode_still_sends_the_core_at_a_new_scene(self):
        self.bridge = KitChatBridge(self.runtime, RoomAdjudicator(roll=lambda: 10, npc_roll=lambda: 10),
                                    manifests=True, compact=True)
        packet, output = self.open_room()
        # The compact host read the core at load (personality_ref): the opening holds the anchor.
        self.assertNotIn('personality_core', packet['session_manifest']['body'])
        self.assertNotIn('persona_refresh', packet)
        self.assertEqual(packet['voice_anchor'], window_voice_core())
        self.bridge.complete('open', output)
        with patch.object(self.bridge, '_scene_now', lambda room, delta: (['elsewhere', 'hall'], False)):
            moved, = self.turns(1)
        self.assertEqual(moved['persona_refresh']['why'], 'new_room')
        self.assertEqual(moved['persona_refresh']['personality_core'],
                         personality_core_text(source=self.runtime.source()))

    def test_a_resume_starts_a_new_scene(self):
        packet, output = self.open_room()
        self.bridge.complete('open', output)
        # A resumed save has no telemetry rows: the first packet is a session start.
        with patch.object(self.runtime, 'recent_kit_timings', lambda limit=8: []):
            resumed, _ = self.wait('r1')
        self.assertTrue('persona_refresh' in resumed or 'body' in resumed['session_manifest'])

    def test_the_host_is_told_what_the_anchor_and_refresh_are(self):
        self.assertIn('voice_anchor', kit_manifest.MANIFEST_RULE)
        self.assertIn('persona_refresh', kit_manifest.MANIFEST_RULE)


class CoreInEveryConversation(Layers):
    """Restores the check a deleted spec carried: every Kit packet path carries her core."""
    def test_full_one_pass_packet_carries_the_core(self):
        packet = KitChatBridge(self.runtime).prepare(opening=True, one_pass=True, turn_id='plain')
        self.assertEqual(packet['input']['private']['personality_core'], personality_core_text(source=self.runtime.source()))

    def test_layered_rehydrate_gives_the_core_back(self):
        packet, _ = self.open_room()
        full = self.bridge.rehydrate('open')
        self.assertIn('personality_core', full['session_manifest']['body'])


if __name__ == '__main__':
    unittest.main()
