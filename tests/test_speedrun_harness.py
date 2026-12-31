"""The speedrun harness (tools/speedrun.py) on a synthetic fixture room, with no model.

A fake host plays Kit from a canned decision file (tests/fixtures/speedrun/canned_decision.json):
init -> complete the opening -> record -> next -> prepare -> complete -> record ... -> nudge -> report.
The clock is replaced so a slow turn and a slow setup can be simulated without waiting.
"""
import ast
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import speedrun  # noqa: E402

ROOM = ROOT / 'tests/fixtures/fuzz/vault.json'
SHEET = ROOT / 'tests/fixtures/characters/nik.json'
KEY = ROOT / 'tests/fixtures/speedrun/vault.key.json'
CANNED = ROOT / 'tests/fixtures/speedrun/canned_decision.json'


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


def kit(*args):
    done = subprocess.run([sys.executable, '-m', 'runtime.kit_agent'] + [str(a) for a in args],
                          cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout, done.stderr


def fill(packet):
    """The canned host output for one packet: the template with this turn's values filled in."""
    public = packet['input']['public']
    event = public.get('accepted_public_event') or 'You take it in.'
    opening = public.get('action_kind') == 'opening'
    quote = ' '.join(event.rstrip('.!?').split()[:5])
    values = {'$EVENT': event, '$REPLY_TO': 'none' if opening else public.get('player_action', 'none'),
              '$SCOPE': 'feature' if opening else 'exchange', '$QUOTE': quote,
              '$SESSION': packet['session_manifest']['hash'], '$ROOM': packet['room_manifest']['hash']}

    def walk(value):
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items() if not k.startswith('_')}
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, str):
            for token, text in values.items():
                value = value.replace(token, text)
        return value
    return walk(json.loads(CANNED.read_text(encoding='utf-8')))


class FakeHost:
    """Plays Kit the way docs/SPEEDRUN.md says, with the canned decision instead of a model:
    one complete, and on a rejection one retry of the same turn_id."""

    def __init__(self, run):
        self.run = Path(run)
        self.db = self.run / 'kit.sqlite'

    def complete(self, packet):
        output = fill(packet)
        offered = (packet['input'].get('private') or {}).get('acts') or {}
        for act, answer in output.pop('when_offered').items():
            if offered.get(act):
                output['decision'][act] = answer
        retry = output.pop('retry_performance')
        result = self.run / 'c.json'
        for attempt in (output, dict(output, performance=retry)):
            (self.run / 'o.json').write_text(json.dumps(attempt), encoding='utf-8')
            rc, out, err = kit('complete', '--db', self.db, '--turn-id', packet['turn_id'],
                               '--input-file', self.run / 'o.json')
            result.write_text(out if rc == 0 else err, encoding='utf-8')
            if rc == 0:
                break
        return result

    def opening(self):
        start = json.loads((self.run / 'setup' / 'start.json').read_text(encoding='utf-8'))
        return self.complete(start['prepared'])

    def turn(self):
        rc, out, err = kit('prepare', '--one-pass', '--db', self.db, '--action-file', self.run / 'a.txt')
        packet = json.loads(out if rc == 0 and out.strip() else err)
        if packet.get('spoken') or 'input' not in packet:  # committed by prepare, or refused
            result = self.run / 'c.json'
            result.write_text(json.dumps(packet), encoding='utf-8')
            return result
        return self.complete(packet)


class SpeedrunHarnessTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name) / 'run'
        self.clock = Clock()
        patcher = mock.patch.object(speedrun, 'now', self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def sr(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = speedrun.main([str(a) for a in argv] + ['--run-dir', str(self.run_dir)])
        return code, out.getvalue().strip()

    def init(self, mode, *extra):
        code, out = self.sr('init', '--room', ROOM, '--key', KEY, '--sheet', SHEET, '--mode', mode, *extra)
        self.assertEqual(code, 0, out)
        reply = json.loads(out)
        self.assertEqual(reply['stage'], 'speedrun_ready')
        self.assertTrue(reply['setup']['opening_turn_id'])
        return reply

    def spoken(self, path):
        return speedrun.read_spoken(path)['spoken']

    def test_full_loop_on_fixture_room_with_cap_breach_roll_and_nudge(self):
        self.init('nudged', '--rolls', '14')
        host = FakeHost(self.run_dir)
        silent = 0
        opening = host.opening()
        self.assertTrue(self.spoken(opening), opening.read_text())
        self.assertEqual(self.sr('record', '--spoken-file', opening)[0], 0)
        self.clock.t += 20

        code, line = self.sr('next')
        self.assertEqual((code, line), (0, 'I look closely at the tapestry.'))
        self.assertEqual((self.run_dir / 'a.txt').read_text(encoding='utf-8').strip(), line)
        self.clock.t += 12
        result = host.turn()
        silent += not self.spoken(result)
        code, out = self.sr('record', '--spoken-file', result)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)['elapsed_s'], 12.0)
        called = json.loads(out)['roll_called']

        # Kit called the roll (detected from its line) or the host names it: the player answers 14.
        self.assertEqual(self.sr('next', *([] if called else ['--roll', 'perception']))[1], '14')
        self.clock.t += 100  # a slow turn: over the 90 s cap
        result = host.turn()
        silent += not self.spoken(result)
        self.assertTrue(json.loads(self.sr('record', '--spoken-file', result)[1])['over_cap'])

        self.assertEqual(self.sr('next', '--no-roll')[1], 'I search the rubble in the south corner.')
        self.clock.t += 60
        code, out = self.sr('nudge', '--kind', 'missing_link', '--reason', 'no way to the rubble pile')
        self.assertEqual(code, 0, out)
        self.assertFalse(json.loads(out)['run_ended'])
        self.clock.t += 50  # the cap restarted at the nudge: 50 s is inside it
        result = host.turn()
        silent += not self.spoken(result)
        self.assertFalse(json.loads(self.sr('record', '--spoken-file', result)[1])['over_cap'])

        code, out = self.sr('report')
        self.assertEqual(code, 0, out)
        report = json.loads((self.run_dir / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual((report['steps_reached'], report['roll_answers'], report['steps_total']), (2, 1, 3))
        self.assertFalse(report['ending_reached'])
        self.assertEqual(report['nudges_by_kind'], {'missing_link': 1})
        expected = {'cap': 1, 'missing_link': 1}
        if silent:
            expected['silent'] = silent
        self.assertEqual(report['failures_by_kind'], expected)
        self.assertEqual(report['latency']['per_turn_s'], [12.0, 100.0, 110.0])
        self.assertEqual(report['latency']['over_cap'], 1)
        self.assertEqual(report['setup']['seconds'], 20.0)
        self.assertFalse(report['setup']['over_cap'])
        nudge = [f for f in report['failures'] if f.get('type') == 'nudge'][0]
        self.assertEqual(nudge['step'], 2)
        self.assertEqual(nudge['player_line'], 'I search the rubble in the south corner.')
        self.assertTrue(nudge['last_kit_output'])
        self.assertEqual(report['transcript'][2]['nudges'], [nudge['id']])
        self.assertEqual([(r['step'], r['say']) for r in report['transcript']],
                         [(1, 'I look closely at the tapestry.'), (1, '14'),
                          (2, 'I search the rubble in the south corner.')])
        self.assertEqual(report['transcript'][1]['roll']['total'], 14)
        self.assertEqual(report['transcript'][2]['expect'],
                         'The rubble gives up what it hides, or Kit calls a check.')
        self.assertTrue(report['setup_spoken'][0]['spoken'])
        md = (self.run_dir / 'report.md').read_text(encoding='utf-8')
        self.assertIn('NOT FINISHED: 2 of 3 steps recorded', md)
        self.assertIn('### 1. Player: "I look closely at the tapestry."', md)
        self.assertIn('### 1 (roll perception: fixed). Player: "14"', md)
        self.assertIn('*Key check:* Intelligence (Investigation)', md)
        self.assertIn('missing_link', md)
        for record in report['transcript']:
            self.assertNotIn('dm_only', json.dumps(record))  # only spoken is kept, not the packet

    def test_strict_nudge_ends_the_run_and_continue_goes_on_nudged(self):
        self.init('strict')
        self.assertEqual(self.sr('next')[1], 'I look closely at the tapestry.')
        code, out = self.sr('nudge', '--kind', 'hang', '--reason', 'prepare never answered')
        self.assertTrue(json.loads(out)['run_ended'])
        self.assertEqual(self.sr('next')[1], 'DONE')
        said = self.run_dir / 'said.txt'
        said.write_text('Narrator: Dust settles.\nKit: What now?\n', encoding='utf-8')
        self.assertEqual(self.sr('record', '--spoken-file', said)[0], 2)  # the run is over
        code, out = self.sr('continue')
        self.assertEqual(json.loads(out)['open_step'], 1)
        self.assertEqual(self.sr('record', '--spoken-file', said)[0], 0)
        lines = []
        while True:
            line = self.sr('next')[1]
            if line == 'DONE':
                break
            lines.append(line)
            self.assertEqual(self.sr('record', '--spoken-file', said)[0], 0)
        self.assertEqual(lines, ['I search the rubble in the south corner.', 'I go to the oak door and pull it open.'])
        self.sr('report')
        report = json.loads((self.run_dir / 'report.json').read_text(encoding='utf-8'))
        # Every scripted step recorded is not an ending: a fixture room has no Module Map ending to
        # read, so the harness cannot say one was reached (#248).
        self.assertTrue(report['script_complete'])
        self.assertFalse(report['ending_reached'])
        self.assertEqual(report['strict_stop']['step'], 1)
        self.assertEqual(report['mode'], 'nudged')
        self.assertEqual(report['failures_by_kind'], {'hang': 1})
        self.assertEqual(report['verdict'], 'STOPPED (strict) at step 1 of 3')
        self.assertEqual(report['key_ending']['area'], 'cellar')

    def test_strict_mode_goes_on_past_a_judgment_nudge(self):
        self.init('strict')
        self.sr('next')
        code, out = self.sr('nudge', '--kind', 'unclear_rule', '--reason', 'which exit did he mean')
        self.assertFalse(json.loads(out)['run_ended'])
        self.assertFalse(json.loads(out)['fails_run'])
        self.assertNotEqual(self.sr('next')[1], 'DONE')

    def test_strict_mode_ends_at_an_automatic_leak(self):
        self.init('strict')
        self.sr('next')
        said = self.run_dir / 'said.txt'
        said.write_text('Kit: Roll Perception, DC 15.', encoding='utf-8')
        self.assertEqual(self.sr('record', '--spoken-file', said)[0], 0)
        state = speedrun.load(self.run_dir)
        self.assertTrue(state['ended'])
        self.assertEqual(state['strict_stop']['kind'], 'leak')
        self.assertEqual(self.sr('next')[1], 'DONE')

    def test_a_slow_turn_is_flagged_not_failed(self):
        self.init('nudged')
        self.sr('next')
        self.clock.t += 60  # over 45 s: slow; under the 90 s cap: not a hang
        said = self.run_dir / 'said.txt'
        said.write_text('Narrator: The tapestry shows a hunt.', encoding='utf-8')
        self.sr('record', '--spoken-file', said)
        self.sr('report')
        report = json.loads((self.run_dir / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['latency']['slow'], [1])
        self.assertEqual(report['hangs_total'], 0)
        self.assertIn('slow turn', report['verdict'])

    def test_roll_calls_get_scripted_roll_answers(self):
        self.init('nudged')  # seeded d20 plus the sheet's bonus
        self.assertEqual(self.sr('next')[1], 'I look closely at the tapestry.')
        said = self.run_dir / 'said.txt'
        said.write_text('Narrator: The cloth stirs.\nKit: Roll Perception for it.\n', encoding='utf-8')
        out = json.loads(self.sr('record', '--spoken-file', said)[1])
        self.assertEqual(out['roll_called'], 'perception')
        first = self.sr('next')[1]
        state = speedrun.load(self.run_dir)
        roll = state['open']['roll']
        self.assertEqual((roll['skill'], roll['bonus']), ('perception', 4))  # tests/fixtures/characters/nik.json
        self.assertEqual(int(first), roll['d20'] + 4)
        self.assertTrue(1 <= roll['d20'] <= 20)
        self.assertEqual(roll['d20'], speedrun.roll_answer({'seed': 1, 'rolls_made': 0, 'sheet': None},
                                                           {'skill': None})['d20'])  # the same seed, the same die
        for _ in range(speedrun.MAX_ROLLS_PER_STEP):  # Kit keeps asking: at most three answers per step
            self.sr('record', '--spoken-file', said)
            line = self.sr('next')[1]
        self.assertEqual(line, 'I search the rubble in the south corner.')
        self.assertEqual(speedrun.roll_call('Kit: Give me a Dexterity saving throw.'),
                         {'skill': 'dexterity', 'save': True, 'line': 'Kit: Give me a Dexterity saving throw.'})
        self.assertIsNone(speedrun.roll_call('Narrator: Thunder rolls; a roll of drums answers.'))
        self.assertEqual(speedrun.roll_call('Kit: Roll it.')['skill'], None)
        self.assertIsNone(speedrun.roll_call('Kit: You roll Perception: 18.'))  # a result read back
        self.assertEqual(speedrun._modifier(SHEET, {'skill': 'dexterity', 'save': True}), 2)
        self.assertEqual(speedrun._modifier(SHEET, {'skill': 'sleight of hand'}), 7)

    def test_slow_setup_silent_turn_and_out_of_order_calls(self):
        self.init('nudged')
        empty = self.run_dir / 'empty.txt'
        empty.write_text('', encoding='utf-8')
        self.clock.t += 200
        self.assertEqual(self.sr('next')[1], 'I look closely at the tapestry.')
        self.assertEqual(self.sr('next')[1], 'I look closely at the tapestry.')  # still open: same line
        rejected = self.run_dir / 'rejected.json'
        rejected.write_text(json.dumps({'stage': 'rejected', 'message': 'Fix: something'}), encoding='utf-8')
        self.assertEqual(self.sr('record', '--spoken-file', rejected)[0], 0)
        code, out = self.sr('record', '--spoken-file', empty)
        self.assertEqual(code, 2)
        self.assertIn('run next first', out)
        state = speedrun.load(self.run_dir)
        kinds = [f['kind'] for f in state['failures']]
        self.assertEqual(kinds, ['cap', 'silent'])
        self.assertEqual(state['failures'][0]['phase'], 'setup')
        self.assertIn('Fix: something', state['failures'][1]['attached_output'])
        code, out = self.sr('init', '--room', ROOM, '--key', KEY, '--sheet', SHEET)
        self.assertEqual(code, 2)  # never reuses a run dir
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = speedrun.main(['init', '--room', str(ROOM), '--key', str(KEY), '--sheet', str(SHEET),
                                  '--run-dir', str(ROOT / 'speedrun-run')])
        self.assertEqual(code, 2)  # private run data never lands in the repo
        self.assertIn('outside the repo', out.getvalue())
        self.assertFalse((ROOT / 'speedrun-run').exists())

    def test_his_own_sheet_numbers_are_his_not_a_leak(self):
        # He asked "remind me my AC": the DM reads him his own sheet. A monster's AC still leaks.
        self.assertEqual(speedrun.leaks('Your AC is 18 with the shield, but call it 16.'), [])
        self.assertEqual(speedrun.leaks('Your spell save DC is 13.'), [])
        self.assertEqual(speedrun.leaks("The ogre's AC is 11, and your AC is 18."), ['AC is 11'])
        self.assertEqual(speedrun.leaks('Roll Perception, DC 15.'), ['DC 15'])

    def test_rules_numbers_and_tool_talk_the_player_sees_are_logged_as_leaks(self):
        self.init('nudged')
        self.sr('next')
        mixed = self.run_dir / 'mixed.txt'  # a warning line, then the reply: only spoken is kept
        mixed.write_text('warning: slow disk\n' + json.dumps({
            'spoken': 'Kit: Roll Perception, DC 15. Then check turn_id.', 'turn_id': 't1',
            'timing': {'room_manifest': {'dm_only': 'secret'}}}) + '\n', encoding='utf-8')
        self.assertEqual(self.sr('record', '--spoken-file', mixed, '--note', 'by hand')[0], 0)
        self.assertEqual(self.sr('next', '--no-roll')[1], 'I search the rubble in the south corner.')
        said = self.run_dir / 'said.txt'
        said.write_text('Kit: Nothing you can be sure of.', encoding='utf-8')
        self.sr('record', '--spoken-file', said)
        state = speedrun.load(self.run_dir)
        self.assertEqual(state['records'][0]['spoken'], 'Kit: Roll Perception, DC 15. Then check turn_id.')
        self.assertEqual(state['records'][0]['turn_id'], 't1')
        self.assertNotIn('secret', json.dumps(state['records']))
        leak = [f for f in state['failures'] if f['kind'] == 'leak']
        self.assertEqual(len(leak), 1)
        self.assertEqual((leak[0]['type'], leak[0]['step']), ('auto', 1))
        self.assertIn('DC 15', leak[0]['reason'])
        self.assertIn('turn_id', leak[0]['reason'])
        self.sr('report')
        report = json.loads((self.run_dir / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['nudges_total'], 0)
        self.assertEqual(report['failures_by_kind'], {'leak': 1})
        self.assertIn('*Host note:* by hand', (self.run_dir / 'report.md').read_text(encoding='utf-8'))

    def test_key_reader_reads_both_key_styles_and_ignores_extra_fields(self):
        key, steps = speedrun.read_key(KEY)
        self.assertEqual(len(steps), 3)
        self.assertEqual(steps[1]['say'], 'I search the rubble in the south corner.')  # from intent
        self.assertEqual(steps[1]['expect'], 'The rubble gives up what it hides, or Kit calls a check.')
        self.assertEqual(steps[2], {'say': 'I go to the oak door and pull it open.', 'expect': None})
        self.assertIn('extra_top_level_field', key)
        bad = self.run_dir.parent / 'bad.json'
        for body in ({'ending': 'x'}, {'speedrun_path': []}, {'speedrun_path': [{'expect': 'no line'}]}):
            bad.write_text(json.dumps(body), encoding='utf-8')
            with self.assertRaises(speedrun.HarnessError):
                speedrun.read_key(bad)
        marked = self.run_dir.parent / 'marked.json'
        marked.write_text(json.dumps({'speedrun_path': ['a', {'say': 'b', 'ending': True}, 'c']}), encoding='utf-8')
        self.assertTrue(speedrun.read_key(marked)[1][1]['ending'])

    def test_harness_parses_as_python_3_8(self):
        path = ROOT / 'tools' / 'speedrun.py'
        ast.parse(path.read_text(encoding='utf-8'), filename=str(path), feature_version=(3, 8))


class EndingsAreTheRuntimes(unittest.TestCase):
    """#248: the verdict reads the ending the save records (kit_agent status), never the script.
    Map endings come from the original Millrace Module Map fixture (tests/test_kit_module_map.py)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name) / 'run'
        self.said = Path(temp.name) / 'said.txt'
        self.said.write_text('Narrator: You remain where you are.\n', encoding='utf-8')

    def sr(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = speedrun.main([str(a) for a in argv] + ['--run-dir', str(self.run_dir)])
        return code, out.getvalue().strip()

    def play_script(self, mode='nudged', nudge=False, kind='missing_link'):
        """init on the fixture room, then record the same uncommitted line for every step: the
        script completes while nothing in the game moves (the Dec 6 reproduction)."""
        self.assertEqual(self.sr('init', '--room', ROOM, '--key', KEY, '--sheet', SHEET, '--mode', mode)[0], 0)
        self.assertEqual(self.sr('record', '--spoken-file', self.said)[0], 0)
        while self.sr('next')[1] != 'DONE':
            if nudge:
                self.assertEqual(self.sr('nudge', '--kind', kind, '--reason', 'the host had to help')[0], 0)
                nudge = False
            self.assertEqual(self.sr('record', '--spoken-file', self.said)[0], 0)

    def map_save(self, barge_ticks=0):
        """A played Millrace Map save; six ticks fill the barge clock, which ends the book (failure)."""
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_kit_module_map import Book, ev
        book = Book('setUp')
        book.setUp()
        self.addCleanup(book.tearDown)
        runtime = book.play('1')
        book.commit(ev('beat', tags=['observe']))  # a played turn: the session's book record exists
        if barge_ticks:
            book.commit(ev('agenda_turn', acted=['mill_gang'], ticks={'barge_departure': barge_ticks}))
        path = str(runtime.path)
        runtime.close()
        book.runtime = None
        return path

    def report(self, db=None, key_ending=None):
        if db is not None:
            state = speedrun.load(self.run_dir)
            state['db'] = db
            state['key']['ending'] = key_ending
            speedrun.save(state)
        self.assertEqual(self.sr('report')[0], 0)
        return json.loads((self.run_dir / 'report.json').read_text(encoding='utf-8'))

    def assertNotClean(self, report):
        self.assertFalse(report['verdict'].startswith('CLEAN'), report['verdict'])

    def test_the_dec_6_reproduction_is_not_clean(self):
        self.play_script('strict')
        report = self.report()
        self.assertTrue(report['script_complete'])
        self.assertFalse(report['ending_reached'])
        self.assertNotClean(report)
        self.assertIn('no Module Map ending authority', report['verdict'])

    def test_a_finished_script_with_no_ending_committed(self):
        self.play_script()
        report = self.report(self.map_save(), {'success': 'The grain is back at the abbey.'})
        self.assertNotClean(report)
        self.assertTrue(report['verdict'].startswith('NOT FINISHED: script complete'), report['verdict'])
        self.assertEqual(report['failures_by_kind'], {'no_ending': 1})
        self.assertEqual(report['ending_check']['status']['status'], 'in_progress')

    def test_the_wrong_ending(self):
        self.play_script()
        report = self.report(self.map_save(barge_ticks=6), {'success': 'The grain is back at the abbey.'})
        self.assertNotClean(report)
        self.assertEqual(report['failures_by_kind'], {'wrong_ending': 1})
        self.assertIn('barge_gone', json.dumps(report['failures']))

    def test_the_expected_ending_committed_is_clean(self):
        self.play_script()
        report = self.report(self.map_save(barge_ticks=6), {'id': 'barge_gone', 'kind': 'failure'})
        self.assertEqual(report['verdict'], 'CLEAN: ending reached with no hangs or leaks')
        self.assertTrue(report['ending_reached'])
        self.assertEqual(report['ending_check']['status']['ending'], 'barge_gone')

    def test_a_judgment_nudge_is_counted_not_failed(self):
        # The 1.0 bar is zero hangs and zero leaks: a nudge to Kit's judgment is expected (Brendon).
        self.play_script(nudge=True)
        report = self.report(self.map_save(barge_ticks=6), {'id': 'barge_gone', 'kind': 'failure'})
        self.assertEqual(report['verdict'], 'CLEAN: ending reached with no hangs or leaks; 1 judgment nudge(s)')
        self.assertEqual((report['hangs_total'], report['leaks_total'], report['judgment_nudges']), (0, 0, 1))

    def test_a_hang_keeps_a_reached_ending_from_clean(self):
        # e.g. the host had to reread the module to answer the player
        self.play_script(nudge=True, kind='hang')
        report = self.report(self.map_save(barge_ticks=6), {'id': 'barge_gone', 'kind': 'failure'})
        self.assertEqual(report['verdict'], 'ENDING REACHED with 1 hang(s) and 0 leak(s)')

    def test_a_leak_keeps_a_reached_ending_from_clean(self):
        self.play_script(nudge=True, kind='leak')
        report = self.report(self.map_save(barge_ticks=6), {'id': 'barge_gone', 'kind': 'failure'})
        self.assertEqual(report['verdict'], 'ENDING REACHED with 0 hang(s) and 1 leak(s)')

    def test_an_ending_the_key_cannot_match_is_not_verified(self):
        self.play_script()
        report = self.report(self.map_save(barge_ticks=6), 'The story ends somehow.')
        self.assertNotClean(report)
        self.assertIsNone(report['ending_check']['verified'])

    def test_free_play_takes_any_ending_the_save_records(self):
        self.play_script()
        report = self.report(self.map_save(barge_ticks=6), {'any': True})
        self.assertTrue(report['ending_check']['verified'])

    def test_missing_status_is_a_failure(self):
        self.play_script()
        with mock.patch.object(speedrun, '_kit', return_value=(1, '', 'database is locked', 0.1)):
            report = self.report()
        self.assertNotClean(report)
        self.assertEqual(report['failures_by_kind'], {'missing_status': 1})


class TheRuntimeSaysWhetherARollWaits(unittest.TestCase):
    """Book A bench, 2026-12-19: "check under the stool" was read as a roll call and the player was
    made to roll twice. A runtime turn's roll is the save's pending_check, not a word in her lines."""

    def save(self, state):
        import sqlite3
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = Path(temp.name) / 'kit.sqlite'
        con = sqlite3.connect(db)
        con.execute('CREATE TABLE snapshots (revision INTEGER, body TEXT)')
        con.execute('INSERT INTO snapshots VALUES (1, ?)', (json.dumps(state),))
        con.commit()
        con.close()
        return db

    def test_a_called_check_waits(self):
        check = {'skill': 'investigation', 'ability': 'int', 'target': 10, 'called_turn': 't'}
        self.assertEqual(speedrun.waiting_check(self.save({'pending_check': check}))['skill'], 'investigation')

    def test_no_check_means_no_roll_whatever_the_words(self):
        self.assertEqual(speedrun.waiting_check(self.save({'area': 'x'})), {})
        self.assertIsNotNone(speedrun.roll_call('Kit: You check under the stool.'))  # the words alone would

    def test_a_held_description_is_no_roll(self):
        held = {'skill': 'perception', 'ability': 'wis', 'target': 0, 'called_turn': 't', 'held': {'area': 'a'}}
        self.assertEqual(speedrun.waiting_check(self.save({'pending_check': held})), {})

    def test_an_unreadable_save_falls_back(self):
        self.assertIsNone(speedrun.waiting_check(Path(tempfile.gettempdir()) / 'no-such-kit.sqlite'))


if __name__ == '__main__':
    unittest.main()
