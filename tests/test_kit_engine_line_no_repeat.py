"""Nagatha's clean-host review (Low): the engine's event sentence repeated Kit's narration ("Roll
initiative." twice). Now the engine never speaks into her turn (docs/rebuild/KIT_RULES_THE_TURN.md):
what her declared act played out into comes back to her once, nothing committed, the dice kept; she
tells it. If she still leaves it out, her lines stand and the gap is logged. Synthetic carcass room;
dice pinned."""
import unittest

from runtime import kit_agent
from runtime.kit_agent import KitChatBridge
from test_kit_agent import RecordingModel
from test_kit_monster_initiative import Room


class EngineLineSaysItOnce(unittest.TestCase):
    def pry(self, *sends):
        """Kit declares the pry, then sends each narration in turn (the same decision each time)."""
        room = Room(self)
        bridge = KitChatBridge(room.runtime, room.adjudicator)
        packet = bridge.prepare('I pry the claw open.', 't1', one_pass=True)
        plan = RecordingModel().plan(packet['input']['private'])
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        plan.update(move='world_description', focus_actor='none', handles={'target': 'claw', 'act': 'pry'})
        for key in ('objective', 'visible_cue', 'player_opening'):
            plan['public_brief'].pop(key, None)
        plan['public_brief']['scope'] = 'call'
        results = []
        for narration in sends:
            try:
                results.append(bridge.complete('t1', {'decision': plan, 'performance': {'segments': [
                    {'speaker': 'Narrator', 'text': narration}]}}))
            except kit_agent.PerformanceRejected as shown:
                results.append(shown)
        return room, results

    def test_what_her_pry_played_out_into_comes_back_to_her_and_she_tells_it(self):
        room, (shown, told) = self.pry(
            'You kneel by the grey claw and work your fingers under the stiff talons. Roll initiative.',
            'The limb shifts under your hands and the carcass rocks. Two giant centipedes boil out from under '
            'it, mandibles clicking. Roll initiative.')
        self.assertTrue(shown.untold, shown)
        self.assertIn('Your moves played out', str(shown))
        self.assertIn('centipedes', ' '.join(shown.untold))
        # Every line the player hears is hers; "Roll initiative" is said once.
        self.assertEqual(told['spoken'], 'Narrator: The limb shifts under your hands and the carcass rocks. Two '
                                         'giant centipedes boil out from under it, mandibles clicking. Roll '
                                         'initiative.')
        self.assertEqual(told['spoken'].count('Roll initiative'), 1)
        self.assertEqual(room.state['combat']['status'], 'awaiting_initiative')

    def test_left_out_twice_her_lines_stand_and_the_gap_is_logged(self):
        line = 'You kneel by the grey claw and work your fingers under the stiff talons. Roll initiative.'
        room, (shown, committed) = self.pry(line, line)
        self.assertTrue(shown.untold, shown)
        self.assertEqual(committed['spoken'], 'Narrator: ' + line)  # never said for her
        self.assertEqual(room.state['combat']['status'], 'awaiting_initiative')  # the fight still starts
        self.assertEqual(committed['timing'].get('voice'), 'kit_untold')

    def test_her_own_words_for_the_outcome_are_not_repeated(self):
        self.assertEqual(kit_agent.untold_sentences(
            'Kit: The goblin\'s blade bites your arm for five damage.', 'The goblin hits you for 5 damage.'), '')
        self.assertEqual(kit_agent.untold_sentences(
            'Narrator: The goblin misses.', 'The goblin hits you for 5 damage.'), 'The goblin hits you for 5 damage.')


class Helper(unittest.TestCase):
    def test_only_exact_sentences_of_the_engine_line_drop(self):
        spoken = 'Narrator: The claw gives. Roll initiative!\nKit: Well. Roll initiative.'
        out = kit_agent.without_engine_sentences(spoken, 'Two centipedes boil out. Roll initiative.')
        self.assertEqual(out, 'Narrator: The claw gives.\nKit: Well.')
        self.assertEqual(kit_agent.without_engine_sentences('Narrator: Roll initiative.', 'Roll initiative.'), '')
        self.assertEqual(kit_agent.without_engine_sentences('Narrator: Initiative, now.', 'Roll initiative.'),
                         'Narrator: Initiative, now.')


if __name__ == '__main__':
    unittest.main()
