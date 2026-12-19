"""Hold undeclared combat acts to the recorded pre-#122 baseline.

Kit-first loop (docs/rebuild/KIT_FIRST_LOOP.md): with nothing declared her turn stands as she told
it, and the fight (combat and actors) is exactly the recorded baseline: nothing resolved or
synthesized. The baseline's ruling text is no longer said to anyone.

The four original cases were captured at de442cf; the recording utility is
preserved in Git history at 2ae5e51ab2516286ba257179e4aaf3a9c7e3364a,
scripts/combat_acts_main_golden.py. Do not regenerate against current main.
The fixture remains immutable evidence; these helpers only recreate the arena
and project the current state for comparison.
"""
import json
import unittest
from pathlib import Path

from runtime.kit_agent import KitChatBridge
from test_kit_combat_acts_slice2 import plan_for
from test_kit_review101c import KILN_OPEN, Arena, rogue, warlock, without_shield, wizard

GOLDEN = json.loads((Path(__file__).parent / 'fixtures' / 'combat_acts_main_fallback.json').read_text())


SHRINE_OPEN = 'Initiative 25. I stab the adept with my dagger, 3 to hit, 3 piercing.'
SHEETS = {'warlock': lambda: warlock(hp=60, gear=['dagger']), 'wizard': lambda: without_shield(wizard(hp=60)),
          'rogue': lambda: rogue(speed='30 ft.')}


def build(test, room, sheet, die):
    arena = Arena(test, room, sheet=SHEETS[sheet](), roll=lambda: die)
    arena.act(KILN_OPEN if room == 'kiln' else SHRINE_OPEN)
    return arena


def state_view(runtime):
    revision, state = runtime.load()
    return {'revision': revision, 'combat': state.get('combat'), 'actors': state.get('actors'),
            'refused_attempts': [{k: v for k, v in a.items() if k not in ('at', 'time', 'recorded_at')}
                                 for a in state.get('refused_attempts') or ()]}


class FallbackIsRealMains(unittest.TestCase):
    def test_the_golden_was_recorded_on_main(self):
        self.assertEqual(GOLDEN['main_sha'], 'de442cf')
        self.assertEqual(len(GOLDEN['cases']), 4)
        for case in GOLDEN['cases'].values():
            self.assertEqual(case['ruling']['stage'], 'pending_ruling')

    def test_undeclared_is_her_turn_and_the_baseline_fight(self):
        for name, case in GOLDEN['cases'].items():
            for declared in ('omitted', None, []):
                with self.subTest(case=name, declared=declared):
                    arena = build(self, case['room'], case['sheet'], case['die'])
                    bridge = KitChatBridge(arena.runtime, arena.adjudicator)
                    packet = bridge.prepare(case['text'], 't', one_pass=True)
                    self.assertIn('combat_acts', packet['input']['private']['acts'], '#122 offers it')
                    plan = plan_for(packet)
                    plan.pop('combat_acts', None)
                    if declared != 'omitted':
                        plan['combat_acts'] = declared
                    result = bridge.complete('t', {'decision': plan, 'performance': {'segments': [
                        {'speaker': 'Narrator', 'text': 'You hold.'}]}})
                    self.assertIn('You hold.', result['spoken'])
                    view = json.loads(json.dumps(state_view(arena.runtime)))
                    for part in ('combat', 'actors'):
                        self.assertEqual(view[part], case['after'][part])


if __name__ == '__main__':
    unittest.main()
