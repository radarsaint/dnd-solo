"""Nagatha FAILED #122 at 9e33c4b: with no combat acts declared, a line in a fight was swallowed
and a turn synthesized. Her four playtest cases (a no-reaction line, a bare Avrae damage line, a
'backs off 30 feet' line, a second no-reaction line), rebuilt on the synthetic fixture rooms.

Kit-first loop (docs/rebuild/KIT_FIRST_LOOP.md): when Kit declares no combat acts (null or []), her
turn stands as she told it and nothing in the fight is resolved or synthesized: the fight is the
same, byte for byte."""
import json
import unittest

from runtime.kit_agent import KitChatBridge
from test_kit_combat_acts_retarget import kiln, shrine
from test_kit_combat_acts_slice2 import plan_for
from test_kit_review101c import rogue, warlock, without_shield, wizard

CASES = {
    'no reaction (warlock, kiln)': (lambda t: kiln(t, warlock(hp=60, gear=['dagger'])), 'No reaction.'),
    'avrae damage (wizard, shrine)': (lambda t: shrine(t, without_shield(wizard(hp=60)), 10), '3d8 (5, 8, 7) = 20 psychic'),
    'backs off (rogue, kiln)': (lambda t: kiln(t, rogue(speed='30 ft.')), 'Sorrel backs off 30 feet down the hall.'),
    'no reaction again (rogue, shrine)': (lambda t: shrine(t, rogue(), 10), 'No reaction.'),
}


class NoDeclarationResolvesNothing(unittest.TestCase):
    def test_null_or_empty_commits_her_turn_and_leaves_the_fight_byte_for_byte(self):
        for name, (build, text) in CASES.items():
            for declared in (None, []):
                with self.subTest(case=name, declared=declared):
                    arena = build(self)
                    runtime, bridge = arena.runtime, KitChatBridge(arena.runtime, arena.adjudicator)
                    fight = json.dumps(runtime.load()[1].get('combat'), sort_keys=True)
                    packet = bridge.prepare(text, 't', one_pass=True)
                    self.assertIn('combat_acts', packet['input']['private']['acts'])
                    plan = plan_for(packet)
                    plan['combat_acts'] = declared
                    result = bridge.complete('t', {'decision': plan, 'performance': {'segments': [
                        {'speaker': 'Narrator', 'text': 'You hold.'}]}})
                    self.assertIn('You hold.', result['spoken'])
                    self.assertNotIn('You declare', result['spoken'])
                    self.assertEqual(json.dumps(runtime.load()[1].get('combat'), sort_keys=True), fight)

if __name__ == '__main__':
    unittest.main()
