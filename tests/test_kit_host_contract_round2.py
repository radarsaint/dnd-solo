"""Host transcript contract: the real CLI, not direct scene-contract APIs.

All printed text is original synthetic test prose. No published content.
Each test starts from a PDF, uses pdftotext, stages the host form, then drives
start -> prepare -> complete -> bare-roll prepare through Kit's own CLI.
"""
import json
import copy
from contextlib import ExitStack
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from shutil import which

from test_kit_adventure_pdf import make_pdf
from test_kit_agent import RecordingModel
from test_kit_scene_contract_gpt import FICTION, LOW_SHEET, SCENE, SHEET

ROOT = Path(__file__).resolve().parents[1]
PRESENCE = 'Two bandits hide by the ditch and want the caravan supplies.'
FIND = 'A careful look notices the broken branches under the pine.'
AFTER = '2. The Tower'
COND_ATTACK = 'If the bandits go unnoticed, they spring from their hiding place and attack.'


def call(*args):
    done = subprocess.run([sys.executable, '-m', 'runtime.kit_agent', *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, timeout=18)
    if done.returncode:
        raise AssertionError('Host CLI failure: %s\n%s' % (done.stdout, done.stderr))
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise AssertionError('Non-JSON host packet: %r' % done.stdout)


@unittest.skipUnless(which('pdftotext'), 'requires pdftotext -layout')
class NormalHostPath(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.db = self.dir / 'game.sqlite'
        self.pdf = self.dir / 'source.pdf'

    def write_pdf(self, order):
        # Box precedes, follows or is interrupted by the encounter. Include a
        # contents dot leader and a sidebar so the layout is not an API fixture.
        if order == 'before':
            layout = [('text', 70, 700, FICTION, 9),
                      ('text', 70, 670, PRESENCE, 9),
                      ('text', 70, 640, FIND, 9)]
        elif order == 'after':
            layout = [('text', 70, 700, PRESENCE, 9),
                      ('text', 70, 670, FIND, 9),
                      ('text', 70, 640, FICTION, 9)]
        else:
            layout = [('text', 70, 700, PRESENCE, 9),
                      ('text', 70, 670, FICTION, 9),
                      ('text', 70, 640, FIND, 9)]
        if getattr(self, 'attack_if_unnoticed', False):
            layout.append(('text', 70, 610, COND_ATTACK, 9))
        self.pdf.write_bytes(make_pdf([
            [('text', 70, 700, 'Contents ' + '.' * 80 + ' 2', 10)],
            [('text', 70, 735, '1. The North Road', 11),
             ('text', 323, 700, 'A sidebar about supplies and weather.', 9),
             *layout,
             ('text', 70, 555, AFTER, 11),
             ('text', 70, 525, 'A bell rings on a high tower.', 9)],
        ]))

    def skim(self, order):
        self.write_pdf(order)
        received = call('ingest', self.pdf, '--reader', 'pdftotext', '--db', self.db)
        self.assertTrue(received.get('skim_request', {}).get('source_verified_required'))
        early = {
            'burst': FICTION, 'source_quote': FICTION,
            'page_start': 2, 'page_end': 2, 'alt_starts': [],
            'design_start_name': 'The North Road',
        }
        form = self.dir / 'skim.json'
        form.write_text(json.dumps(early))
        missing = call('adventure', 'skim', '--db', self.db, '--file', form)
        self.assertEqual(missing['stage'], 'scene_required', missing)
        bound = missing['scene_request']['source_span']
        self.assertIn(PRESENCE, bound)
        self.assertIn(FICTION, bound)
        self.assertIn(FIND, bound)
        self.assertNotIn('A bell rings on a high tower', bound)
        self.assertFalse(missing.get('committed'))
        # The host is given exact field errors and a source excerpt; the repair
        # is a scene-only JSON object, not a new room or a new skim.
        scene = getattr(self, 'scene', SCENE)
        bad = json.loads(json.dumps(scene))
        bad['people'][0]['quote'] = 'A fabricated sentry.'
        form.write_text(json.dumps({'scene': bad}))
        repair = call('adventure', 'skim', '--db', self.db, '--file', form)
        self.assertEqual(repair['stage'], 'scene_required', repair)
        self.assertIn('people[0]', ' '.join(repair['scene_request']['problems']))
        form.write_text(json.dumps({'scene': scene}))
        accepted = call('adventure', 'skim', '--db', self.db, '--file', form)
        self.assertEqual(accepted['stage'], 'skim_accepted', accepted)
        self.assertNotIn('source_span', json.dumps(accepted))
        return accepted

    def action(self, text):
        path = self.dir / 'action.txt'
        path.write_text(text)
        return call('prepare', '--one-pass', '--db', self.db, '--action-file', path)

    def start(self):
        started = call('start', '--db', self.db, '--sheet', LOW_SHEET)  # the roll path, not the passive
        self.assertEqual(started['stage'], 'started', started)
        opening = self.action('Yes.')
        self.assertIn(FICTION, opening.get('spoken') or '')
        return opening

    def kit_turn(self, packet, reply_to, segments, move='world_description', scope='feature',
                 roll_call=None):
        """Kit's own decision and words for a turn that came to her, through the real complete."""
        plan = RecordingModel().plan(packet['input']['private'])
        plan.update(move=move, table_presence='brief', focus_actor='none')
        if roll_call:
            plan['roll_call'] = roll_call
        plan['improv_read'].update(actor_ref='none', actor_basis='none')
        plan['public_brief'].update(reply_to=reply_to, scope=scope)
        path = self.dir / 'decision.json'
        path.write_text(json.dumps({'decision': plan, 'performance': {'segments': segments}}))
        done = subprocess.run([sys.executable, '-m', 'runtime.kit_agent', 'complete', '--db', str(self.db),
                               '--turn-id', packet['turn_id'], '--input-file', str(path)],
                              cwd=ROOT, capture_output=True, text=True, timeout=18)
        if done.returncode:
            # Her moves played out into results she had not told: she tells them and sends again.
            untold = json.loads(done.stderr.strip().splitlines()[-1]).get('untold')
            self.assertTrue(untold, done.stderr)
            told = list(segments[:-1]) + [{'speaker': 'Narrator', 'text': ' '.join(untold)}] + list(segments[-1:])
            path.write_text(json.dumps({'decision': plan, 'performance': {'segments': told}}))
            return call('complete', '--db', self.db, '--turn-id', packet['turn_id'], '--input-file', path)
        return json.loads(done.stdout)

    def comes_to_kit(self, packet):
        """The turn is Kit's: nothing spoken by Python, nothing committed before she answers."""
        self.assertEqual(packet.get('stage'), 'one_pass', packet)
        self.assertFalse(packet.get('spoken'), packet)
        self.assertFalse(packet.get('committed'), packet)
        if 'first_try' in packet:
            self.assertIsInstance(packet['first_try'], list)
        return packet['input']['private']

    def complete_check(self, packet, action, skill='perception'):
        """The look (or sneak) that needs a roll. Kit calls it herself when the turn comes to her;
        while the engine_spoken route exists the call is already spoken and committed."""
        name = skill.title()
        if packet.get('stage') == 'one_pass':
            self.comes_to_kit(packet)
            # No outcomes: the roll comes back to Kit as a turn.
            done = self.kit_turn(packet, action, [
                {'speaker': 'Kit', 'text': 'Something about this stretch feels wrong. Roll %s.' % name}],
                move='ruling', scope='call', roll_call={
                    'skill': skill, 'mode': 'normal', 'target': 'none',
                    'cause': {'kind': 'position', 'ref': 'none', 'roots': []}})
            self.assertIn('Roll %s' % name, done.get('spoken') or '')
        else:
            self.assertEqual(packet.get('stage'), 'called_roll', packet)
            self.assertTrue(packet.get('committed'), packet)
            self.assertIn('Roll %s' % name, packet.get('spoken') or '')
        from runtime.state_context import Runtime
        runtime = Runtime(str(self.db))
        try:
            self.assertEqual((runtime.load()[1].get('pending_check') or {}).get('skill'), skill)
        finally:
            runtime.close()

    def state(self):
        from runtime.state_context import Runtime
        runtime = Runtime(str(self.db))
        try:
            return runtime.load()[1]
        finally:
            runtime.close()

    def test_normal_host_path_handles_missing_form_repair_roll_and_restart(self):
        for order in ('before', 'after', 'middle'):
            with self.subTest(order=order):
                # One independent save and synthetic source per layout.
                self.db = self.dir / (order + '.sqlite')
                self.skim(order)
                self.start()
                called = self.action('I look around.')
                self.complete_check(called, 'I look around.')
                found = self.action('18')
                read = self.comes_to_kit(found)  # the roll result is Kit's to tell
                self.assertNotIn('DC', read.get('accepted_public_event') or '')
                told = self.kit_turn(found, '18', [
                    {'speaker': 'Narrator', 'text': 'Two figures crouch low in the ditch, watching the wagons.'},
                    {'speaker': 'Kit', 'text': 'What do you do?'}])
                self.assertIn('crouch low in the ditch', told.get('spoken') or '')
                self.assertNotIn('DC', told.get('spoken') or '')
                self.assertNotIn('surprised', told.get('spoken') or '')
                state = self.state()
                self.assertFalse(state.get('pending_check'))
                bandits = [actor for actor in state['actors'].values() if 'Bandit' in (actor.get('name') or '')]
                self.assertTrue(bandits)
                self.assertTrue(all(actor.get('status') == 'alive' for actor in bandits), bandits)  # the pass revealed them
                self.assertFalse(state.get('combat'))
                self.pdf.unlink()
                # The PDF retained with the save survives removal of the upload.
                indexed = call('adventure', 'index', '--db', self.db)
                self.assertEqual(indexed.get('stage'), 'index_deep', indexed)
                # Recovery uses a fresh process for every CLI call.
                again = self.action('18')
                # Nothing is waiting: the bare number resolves no phantom check and commits nothing.
                # It is Kit's turn to ask what it is for (her notes suggest the question).
                self.assertEqual(again['stage'], 'one_pass', again)
                self.assertFalse(again.get('committed'), again)
                self.assertIn('What is the 18 for?', ' '.join(again.get('first_try') or []))
                self.assertFalse(self.state().get('pending_check'))
                self.assertFalse(self.state().get('combat'))
                status = call('status', '--db', self.db)
                # Her question about the stray number is waiting: the host is told how to finish it
                # (never a restart).
                self.assertEqual(status.get('state'), 'awaiting_completion', status)
                self.assertIn('kit_agent complete', status.get('next_command') or '')
                self.assertNotIn('kit_agent start', status.get('next_command') or '')
    def test_authored_failed_notice_starts_fight_through_real_host_path(self):
        # A failure is never permission for Python to invent an ambush.
        # Here the actual source, and then the host's sourced condition,
        # explicitly state what the hidden creatures do if unnoticed.
        self.attack_if_unnoticed = True
        self.scene = copy.deepcopy(SCENE)
        self.scene['pressures'][0].update(
            quote=COND_ATTACK, status='conditional', activation='failed_notice')
        self.skim('before')
        self.start()
        self.complete_check(self.action('I look around.'), 'I look around.')
        outcome = self.action('4')
        read = self.comes_to_kit(outcome)  # the failed notice is Kit's to tell
        self.assertNotIn('DC', read.get('accepted_public_event') or '')
        # Nothing has happened yet: the fight starts only when Kit's turn commits.
        self.assertFalse(self.state().get('combat'))
        told = self.kit_turn(outcome, '4', [
            {'speaker': 'Narrator', 'text': 'The ditch erupts: blades flash as the ambush springs on you.'},
            {'speaker': 'Kit', 'text': 'You are caught flat-footed. Roll initiative.'}])
        self.assertIn('Roll initiative', told.get('spoken') or '')
        self.assertNotIn('DC', told.get('spoken') or '')
        state = self.state()
        self.assertEqual(state['combat']['status'], 'awaiting_initiative')
        self.assertEqual(state['combat']['surprised'], ['pc'])
        self.assertEqual(len(state.get('triggers_fired') or []), 1)

    def test_unwritten_action_reaches_a_committed_table_ready_clarification(self):
        self.skim('before')
        self.start()
        packet = self.action('I burn the wagon.')
        # Kit rules the turn (docs/rebuild/KIT_RULES_THE_TURN.md): the engine's question is
        # her hint, on her card; nothing is spoken or committed before she answers.
        self.assertEqual(packet.get('stage'), 'one_pass', packet)
        self.assertTrue(packet.get('turn_id'), packet)
        self.assertFalse(packet.get('committed'), packet)
        self.assertNotIn('spoken', packet)
        card = '\n'.join(packet['first_try'])
        self.assertIn('Nothing is decided yet: what happens is your call.', card)
        self.assertIn('This is only a suggestion', card)
        self.assertIn('set it alight', card)
        self.assertNotIn('rules the act', card)


    def test_sneak_and_roll_use_real_complete_path_without_free_bypass(self):
        self.skim('middle')
        self.start()
        self.complete_check(self.action('I sneak past the bandits.'), 'I sneak past the bandits.', 'stealth')
        rolled = self.action('18')
        read = self.comes_to_kit(rolled)  # no free bypass: the result waits on Kit's turn
        self.assertNotIn('DC', read.get('accepted_public_event') or '')
        told = self.kit_turn(rolled, '18', [
            {'speaker': 'Narrator', 'text': 'You keep low and ease along the verge without a sound.'},
            {'speaker': 'Kit', 'text': 'What do you do?'}])
        self.assertIn('ease along the verge', told.get('spoken') or '')
        self.assertNotIn('You slip past.', told.get('spoken') or '')
        self.assertNotIn('Roll initiative', told.get('spoken') or '')
        state = self.state()
        self.assertFalse(state.get('combat'))
        self.assertFalse(state.get('pending_check'))


class StagedSceneTests(unittest.TestCase):
    """A staged read-aloud character does not enter before the book's reveal is committed.

    The Go on release that used to read her entrance aloud is retired; "Go on" is now a turn
    for Kit, and nothing in it may bring her on stage early."""

    def test_mentioned_later_character_does_not_enter_before_the_book_says(self):
        from runtime import kit_adventure, kit_skim
        from runtime.kit_agent import KitChatBridge, RoomAdjudicator, start_session
        from runtime.state_context import InvalidChange, Runtime
        with tempfile.TemporaryDirectory() as temporary, ExitStack() as cleanup:
            db = Path(temporary) / 'stage.sqlite'
            intro = 'The caravan halts on the road beneath a leaning pine.'
            next_line = 'Captain Mara steps onto the road and hails the caravan.'
            orders = 'Captain Mara has orders to hold the road until the wagons pass.'
            source = ('1. The North Road\n> ' + intro + '\n'
                      'Decide marching order before reaching the pass.\n'
                      '> ' + next_line + '\n' + orders + '\n'
                      '2. The Tower\n> A bell rings on a high tower.\n')
            kit_adventure.ingest_adventure(db, text=source)
            scene = {'place': {'name': 'road', 'quote': intro},
                     'people': [{'id': 'captain_mara', 'name': 'Captain Mara',
                                 'quote': next_line, 'visibility': 'staged', 'kind': 'person',
                                 'goal': {'quote': orders, 'status': 'established'},
                                 'knowledge': []}],
                     'discoveries': [], 'pressures': []}
            reply = {'burst': intro, 'source_quote': intro,
                     'page_start': 1, 'page_end': 1,
                     'alt_starts': [], 'design_start_name': 'The North Road',
                     'scene': scene}
            accepted = kit_skim.accept(db, reply)
            self.assertEqual(accepted['stage'], 'skim_accepted', accepted)
            start_session(str(db), str(SHEET))
            runtime = Runtime(str(db))
            cleanup.callback(runtime.close)
            bridge = KitChatBridge(runtime, RoomAdjudicator())
            first = bridge.prepare('Yes.')
            self.assertIn(intro, first.get('spoken') or '')
            self.assertNotIn('Captain Mara', first.get('spoken') or '')
            self.assertEqual(runtime.load()[1]['actors']['captain_mara']['status'], 'hidden')
            revision = runtime.load()[0]
            second = bridge.prepare('Go on', one_pass=True)
            # The turn is Kit's: nothing spoken by Python, nothing committed before she answers.
            self.assertEqual(second.get('stage'), 'one_pass', second)
            self.assertFalse(second.get('spoken'), second)
            self.assertFalse(second.get('committed'), second)
            self.assertEqual(runtime.load()[0], revision)
            self.assertNotIn('Captain Mara', second['input']['private']['accepted_public_event'])
            plan = RecordingModel().plan(second['input']['private'])
            plan.update(move='world_description', table_presence='brief', focus_actor='none')
            plan['improv_read'].update(actor_ref='none', actor_basis='none')
            plan['public_brief'].update(reply_to='Go on', scope='feature')
            # Naming her before the book has revealed her is refused, not committed.
            with self.assertRaises(InvalidChange):
                bridge.complete(second['turn_id'], {'decision': plan, 'performance': {'segments': [
                    {'speaker': 'Narrator', 'text': 'Captain Mara strides out from the pines and hails you.'},
                    {'speaker': 'Kit', 'text': 'What do you do?'}]}})
            self.assertEqual(runtime.load()[1]['actors']['captain_mara']['status'], 'hidden')
            told = bridge.complete(second['turn_id'], {'decision': plan, 'performance': {'segments': [
                {'speaker': 'Narrator', 'text': 'The pine creaks over the stopped wagons.'},
                {'speaker': 'Kit', 'text': 'What do you do?'}]}})
            self.assertIn('pine creaks', told.get('spoken') or '')
            self.assertEqual(runtime.load()[1]['actors']['captain_mara']['status'], 'hidden')
            # Calling out does not address someone the book has not brought on stage.
            third = bridge.prepare('I talk to Captain Mara.', one_pass=True)
            self.assertEqual(third.get('stage'), 'one_pass', third)
            self.assertNotIn('Captain Mara', third['input']['private']['accepted_public_event'])

