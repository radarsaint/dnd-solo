"""Kit checks a draft before it counts (her toolset, T1; docs/rebuild/KIT_RULES_THE_TURN.md).

At the table: a DM sometimes wants to know how a move will land before she says it aloud.
What a good DM does: rolls behind the screen, sees what happened, then tells it once, well.
Who owns it: Kit. The tools run every check a real send faces, commit nothing, count nothing
against her, and keep the dice her declared moves fell on. Synthetic rooms; dice pinned."""
import unittest

from runtime.kit_agent import KitChatBridge
from test_kit_agent import RecordingModel
from test_kit_combat_acts_retarget import A
from test_kit_monster_initiative import Room
from test_kit_review101c import Arena, KILN_OPEN, without_shield, wizard


def call_plan(packet, **extra):
    plan = RecordingModel().plan(packet['input']['private'])
    plan['improv_read'].update(actor_ref='none', actor_basis='none')
    plan.update(move='world_description', focus_actor='none', **extra)
    for key in ('objective', 'visible_cue', 'player_opening'):
        plan['public_brief'].pop(key, None)
    plan['public_brief']['scope'] = 'call'
    return plan


def said(*lines):
    return {'segments': [{'speaker': 'Narrator', 'text': line} for line in lines]}


class ADraft(unittest.TestCase):
    def pry(self):
        room = Room(self)
        bridge = KitChatBridge(room.runtime, room.adjudicator)
        packet = bridge.prepare('I pry the claw open.', 't1', one_pass=True)
        return room, bridge, call_plan(packet, handles={'target': 'claw', 'act': 'pry'})

    def test_a_draft_shows_what_her_move_played_out_into_and_nothing_commits(self):
        room, bridge, plan = self.pry()
        before = room.runtime.load()[0]
        checked = bridge.complete('t1', {'draft': True, 'decision': plan,
                                         'performance': said('You kneel by the grey claw. Roll initiative.')})
        self.assertEqual(checked['stage'], 'draft_checked')
        self.assertFalse(checked['committed'])
        told = checked['for_kit_only']
        self.assertFalse(told['clean'])
        self.assertTrue(any('Your moves played out' in note and 'centipedes' in note for note in told['notes']),
                        told['notes'])
        self.assertIn('Nothing is committed and nothing counted against you', checked['next_step'])
        self.assertEqual(room.runtime.load()[0], before)
        self.assertFalse(room.state.get('triggers_fired'))
        self.assertIsNotNone(room.runtime.pending_kit_turn('t1'), 'her turn still waits')
        timing = room.runtime.kit_timing('t1') or {}
        self.assertFalse(timing.get('performance_rejections'), 'a draft is never held against her')
        self.assertEqual(timing.get('drafts'), 1)

        # She tells it; the real send commits her words only.
        done = bridge.complete('t1', {'decision': plan, 'performance': said(
            'The limb shifts under your hands and the carcass rocks. Two giant centipedes boil out from under '
            'it, mandibles clicking. Roll initiative.')})
        self.assertEqual(done['spoken'], 'Narrator: The limb shifts under your hands and the carcass rocks. Two '
                                         'giant centipedes boil out from under it, mandibles clicking. Roll '
                                         'initiative.')
        self.assertEqual(room.state['combat']['status'], 'awaiting_initiative')

    def test_a_clean_draft_says_what_the_player_would_hear(self):
        room, bridge, plan = self.pry()
        line = ('The limb shifts under your hands and the carcass rocks. Two giant centipedes boil out from '
                'under it, mandibles clicking. Roll initiative.')
        checked = bridge.complete('t1', {'draft': True, 'decision': plan, 'performance': said(line)})
        self.assertTrue(checked['for_kit_only']['clean'], checked)
        self.assertEqual(checked['for_kit_only']['the_player_would_hear'], 'Narrator: ' + line)
        self.assertIn('send it without draft', checked['next_step'])
        done = bridge.complete('t1', {'decision': plan, 'performance': said(line)})
        self.assertEqual(done['spoken'], 'Narrator: ' + line)

    def test_a_draft_that_breaks_a_rule_comes_back_as_a_note_not_a_rejection(self):
        room, bridge, plan = self.pry()
        checked = bridge.complete('t1', {'draft': True, 'decision': plan, 'performance': said('')})
        self.assertFalse(checked['for_kit_only']['clean'])
        self.assertTrue(checked['for_kit_only']['notes'])
        self.assertFalse((room.runtime.kit_timing('t1') or {}).get('rejected_attempts'))


class TheDiceStayAsTheyFell(unittest.TestCase):
    def test_the_real_send_keeps_the_dice_her_draft_saw(self):
        faces = [18]  # the ember imp hits on this face
        arena = Arena(self, 'kiln', sheet=without_shield(wizard(hp=60)), roll=lambda: faces[0])
        arena.act(KILN_OPEN)
        bridge = KitChatBridge(arena.runtime, arena.adjudicator)
        packet = bridge.prepare('I stab the kobold slinger with my dagger, 16 to hit, 3 piercing.', 'c1',
                                one_pass=True)
        plan = call_plan(packet, combat_acts=[A('attack', 1, target='archer', weapon='dagger',
                                                roll='16 to hit, 3 piercing')])
        checked = bridge.complete('c1', {'draft': True, 'decision': plan, 'performance': said('You strike.')})
        shown = ' '.join(checked['for_kit_only']['notes'])
        self.assertIn('The ember imp hits you', shown)
        faces[0] = 1  # had the dice been rolled again, every blow would miss
        told = [note.split('"')[1] for note in checked['for_kit_only']['notes'] if 'Your moves played out' in note]
        done = bridge.complete('c1', {'decision': plan, 'performance': said(*told)})
        self.assertIn('The ember imp hits you', done['spoken'])
        self.assertEqual(arena.runtime.load()[1]['combat']['hp']['archer'], 4)


if __name__ == '__main__':
    unittest.main()
