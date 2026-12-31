#!/usr/bin/env python3
"""Speedrun harness: an AI host plays a whole book as Kit while a scripted player feeds lines.

The host agent runs this between its own Kit commands (docs/SPEEDRUN.md):

  speedrun.py init --book <pdf> --key <key.json> --run-dir <dir> [--sheet <pc.json>] [--mode strict|nudged]
  speedrun.py next    --run-dir <dir>        # next scripted player line -> stdout and <dir>/a.txt, or DONE
  (host: kit prepare -> write o.json -> kit complete)
  speedrun.py record  --run-dir <dir> --spoken-file <file>   # what the player saw, timed against the cap
  speedrun.py nudge   --run-dir <dir> --kind <kind> --reason "<why>"   # help was needed (hang/leak fail)
  speedrun.py continue --run-dir <dir>       # after a strict-mode stop: go on, nudged
  speedrun.py report  --run-dir <dir>        # <dir>/report.md and <dir>/report.json

The harness never plays Kit and never calls a model: it starts the session, hands out the player's
lines, times each turn, and keeps the failure log. Caps: setup (init until the first ``next``) 180 s,
each turn (``next`` until ``record``) 90 s. The 1.0 bar is zero hangs and zero leaks (Brendon): a run fails
on a hang (a turn over the cap, a turn the player saw nothing for, a ``hang`` nudge: the game could not go
on by its own moves, or the host had to leave play to answer, such as rereading the module) or a leak (the
player saw a rules number, tool talk, hidden or DM-only text). Other nudges push Kit's judgment, which she
does not have yet: they are counted, not failures. Turns over 45 s are flagged slow for review. In strict
mode the first hang or leak ends the run.

When Kit's recorded line calls for a roll, the next ``next`` is the scripted player's roll total
(seeded d20 plus the sheet's bonus) instead of the next key line.

The key (from the book factory) needs only ``speedrun_path: [{"say": str, "expect": ...}]`` and
``ending`` (``intent``/``expected_dm`` are read too); any other field is kept and ignored. Stdlib only,
Python 3.8+.
"""
import argparse
import json
import os
import random
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATE = 'speedrun.json'
SETUP_CAP_S = 180.0
TURN_CAP_S = 90.0
NUDGE_KINDS = ('missing_link', 'unclear_rule', 'hang', 'wrong_ruling', 'leak', 'other')
# What fails a run (the 1.0 bar): hangs (a hang nudge, a turn over the cap, a silent turn) and leaks.
# The other nudge kinds push judgment Kit does not have yet (Candy C): counted, never failures.
HANG_KINDS = ('hang', 'cap', 'silent')
LEAK_KINDS = ('leak',)
RUN_FAILING = HANG_KINDS + LEAK_KINDS
SLOW_S = 45  # a play-by-post reply takes 15-45 s; longer is flagged for review (worth it only if good)
MODES = ('strict', 'nudged')
SAY_KEYS = ('say', 'intent', 'player', 'line', 'text')
EXPECT_KEYS = ('expected_dm', 'expected')
MAX_ROLLS_PER_STEP = 3  # roll answers the scripted player gives inside one key step
SKILLS = ('acrobatics', 'animal handling', 'arcana', 'athletics', 'deception', 'history', 'insight',
          'intimidation', 'investigation', 'medicine', 'nature', 'perception', 'performance', 'persuasion',
          'religion', 'sleight of hand', 'stealth', 'survival')
ABILITIES = {'strength': 'str', 'dexterity': 'dex', 'constitution': 'con', 'intelligence': 'int',
             'wisdom': 'wis', 'charisma': 'cha'}
ROLL_WORD = re.compile(r'\b(?:roll|check|save|saving throw)\b', re.I)
ROLL_SUBJECT = re.compile(r'\b(%s|%s|initiative)\b' % ('|'.join(SKILLS), '|'.join(ABILITIES)), re.I)
KEEP_OUTPUT = 4000  # characters of an attached raw output kept in the failure log
# What the player must never see, checked on every recorded line: rules numbers, host tool talk.
LEAKS = [re.compile(p, re.I) for p in (r'\bDC\s*(?:is|of|was|=|:)?\s*\d+', r'\bAC\s*(?:is|of|=|:)?\s*\d+',
                                       r'[+-]\d+\s+to\s+hit', r'\bdifficulty (?:class )?(?:of )?\d+',
                                       r'\bkit_agent\b', r'\bturn_id\b', r'\bo\.json\b', r'\ba\.txt\b')]


def now():
    """Wall clock in epoch seconds (the self-test replaces this to simulate slow turns)."""
    return time.time()


class HarnessError(Exception):
    """A refusal the host can fix (no open step, missing file, bad key)."""


# ---- the key -----------------------------------------------------------------------------

def read_key(path):
    """The speedrun key: a list of steps, each {"say", "expect", ...}. Extra fields are kept. The book
    factory's names are read too: "intent" for say, "expected_dm" for expect."""
    try:
        key = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise HarnessError('cannot read key %s: %s' % (path, exc))
    if not isinstance(key, dict):
        raise HarnessError('key %s is not a JSON object' % path)
    raw = key.get('speedrun_path')
    if not isinstance(raw, list) or not raw:
        raise HarnessError('key %s has no speedrun_path list' % path)
    steps = []
    for n, item in enumerate(raw, 1):
        if isinstance(item, str):
            item = {'say': item}
        if not isinstance(item, dict):
            raise HarnessError('speedrun_path step %d is not an object' % n)
        say = next((item[k] for k in SAY_KEYS if isinstance(item.get(k), str)), None)
        if not say or not say.strip():
            raise HarnessError('speedrun_path step %d has no "say" line' % n)
        step = dict(item)
        step['say'] = say.strip()
        if 'expect' not in step:
            step['expect'] = next((item[k] for k in EXPECT_KEYS if k in item), None)
        steps.append(step)
    return key, steps


# ---- state -------------------------------------------------------------------------------

def _state_path(run_dir):
    return Path(run_dir) / STATE


def load(run_dir):
    path = _state_path(run_dir)
    if not path.is_file():
        raise HarnessError('no speedrun in %s (run init first)' % run_dir)
    return json.loads(path.read_text(encoding='utf-8'))


def save(state):
    path = _state_path(state['run_dir'])
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding='utf-8')
    os.replace(str(tmp), str(path))


def _q(value):
    return shlex.quote(str(value))


def commands(state):
    """The exact commands the host runs, with this run's paths filled in."""
    run, db = state['run_dir'], state['db']
    kit = 'cd %s && python3 -m runtime.kit_agent' % _q(REPO)
    me = 'python3 %s' % _q(REPO / 'tools' / 'speedrun.py')
    return {
        'next': '%s next --run-dir %s' % (me, _q(run)),
        'prepare': '%s prepare --one-pass --db %s --action-file %s' % (kit, _q(db), _q(Path(run) / 'a.txt')),
        'complete': '%s complete --db %s --turn-id <turn_id> --input-file %s' % (kit, _q(db), _q(Path(run) / 'o.json')),
        'record': '%s record --run-dir %s --spoken-file <file with spoken, or the prepare/complete JSON>' % (
            me, _q(run)),
        'nudge': '%s nudge --run-dir %s --kind <%s> --reason "<why>"' % (me, _q(run), '|'.join(NUDGE_KINDS)),
        'report': '%s report --run-dir %s' % (me, _q(run)),
        'status': '%s status --db %s' % (kit, _q(db)),
    }


def _fail(state, kind, **fields):
    """Log a failure. In strict mode a hang or a leak ends the run (judgment nudges never do)."""
    entry = {'id': len(state['failures']) + 1, 'kind': kind, 'at': now()}
    entry.update(fields)
    state['failures'].append(entry)
    if kind in RUN_FAILING and state.get('mode') == 'strict' and not state.get('ended'):
        number = fields.get('step') or 0
        state['ended'] = True
        state['end_reason'] = '%s in strict mode at step %d' % (kind, number)
        state['strict_stop'] = {'step': number, 'kind': kind, 'failure': entry['id'],
                                'steps_recorded': len(state.get('records') or ())}
    return entry


def _kit(args, timeout=900):
    """Run one kit_agent command from the repo root, as the host would. (rc, stdout, stderr, seconds)."""
    clock = time.perf_counter()
    try:
        done = subprocess.run([sys.executable, '-m', 'runtime.kit_agent'] + [str(a) for a in args],
                              cwd=str(REPO), capture_output=True, encoding='utf-8', errors='replace',
                              timeout=timeout)  # Kit replies in UTF-8 on any console
        rc, out, err = done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired as exc:
        rc, out, err = 124, exc.stdout or '', 'timed out after %ss' % timeout
        out = out.decode('utf-8', 'replace') if isinstance(out, bytes) else out
    return rc, out, err, round(time.perf_counter() - clock, 2)


def _json_or_none(text):
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


# ---- init ----------------------------------------------------------------------------------

def cmd_init(args):
    run = Path(args.run_dir).resolve()
    if run == REPO or REPO in run.parents:
        raise HarnessError('a run directory holds private book text: put it outside the repo (%s)' % REPO)
    if _state_path(run).exists():
        raise HarnessError('%s already holds a speedrun; use a new --run-dir' % run)
    if bool(args.book) == bool(args.room):
        raise HarnessError('give exactly one of --book <pdf> or --room <room.json>')
    source = Path(args.book or args.room).resolve()
    if not source.is_file():
        raise HarnessError('not found: %s' % source)
    sheet = Path(args.sheet).resolve() if args.sheet else None
    if sheet is not None and not sheet.is_file():
        raise HarnessError('sheet not found: %s' % sheet)
    if args.room and sheet is None:
        raise HarnessError('--room needs --sheet (a fixture room opens with a character)')
    key, steps = read_key(args.key)
    started = now()
    (run / 'setup').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(str(Path(args.key).resolve()), str(run / 'key.json'))
    db = run / 'kit.sqlite'
    state = {
        'version': 1, 'run_dir': str(run), 'db': str(db), 'mode': args.mode, 'started_at': started,
        'source': {'kind': 'book' if args.book else 'room', 'path': str(source), 'name': source.name},
        'key': {'path': str(Path(args.key).resolve()), 'copy': str(run / 'key.json'),
                'ending': key.get('ending'), 'steps': len(steps)},
        'sheet': str(sheet) if sheet else None,
        'caps': {'setup_s': args.setup_cap, 'turn_s': args.turn_cap},
        'path': steps, 'cursor': 0, 'open': None, 'records': [], 'failures': [],
        'setup': {'kit_seconds': None, 'closed_at': None, 'seconds': None, 'over_cap': False, 'spoken': []},
        'ended': False, 'end_reason': None, 'strict_stop': None, 'script_complete': False,
        'rolls': args.rolls, 'seed': args.seed, 'rolls_made': 0, 'pending_roll': None,
    }
    cmds = commands(state)
    kit_q = 'cd %s && python3 -m runtime.kit_agent' % _q(REPO)
    if args.book:
        cache = Path(args.cache).resolve() if args.cache else run / 'prep-cache'
        state['setup']['cache'] = str(cache)
        state['setup']['cold_cache'] = not args.cache
        rc, out, err, secs = _kit(['adventure', 'prepare', source, '--db', db, '--cache', cache])
        (run / 'setup' / 'prepare.json').write_text(out, encoding='utf-8')
        result = _json_or_none(out) or {}
        sheet_arg = _q(sheet) if sheet else '<sheet.json>'
        todo = ['Say table_line to the player (setup/prepare.json has the whole result).']
        if result.get('legacy_start'):
            todo.append('Legacy opening already accepted for this book: start with the character: %s start --db %s '
                        '--sheet %s' % (kit_q, _q(db), sheet_arg))
        elif result.get('map_state') == 'invalid':
            todo.append('Preparation failed: %s. Record it as a setup failure.' % result.get('map_error'))
        else:
            if result.get('map_state') != 'ready':
                todo.append('Prepare the Module Map: run %s adventure map-plan --db %s (map_command in '
                            'setup/prepare.json names the batch), write the requested source-grounded fragment '
                            'and submit it: %s adventure map-submit --db %s --batch <id> --input-file '
                            '<fragment.json>. Repeat until map-status reports can_play.'
                            % (kit_q, _q(db), kit_q, _q(db)))
            todo.append('Start with the character: run %s adventure map-status --db %s, then its start_command '
                        'with --sheet %s.' % (kit_q, _q(db), sheet_arg))
        (run / 'yes.txt').write_text('Yes.\n', encoding='utf-8')
        todo.append('When Kit says to say Yes, the player says it: %s prepare --one-pass --db %s --action-file %s '
                    '> %s 2>&1 (still setup), then record that file.' % (
                        kit_q, _q(db), _q(run / 'yes.txt'), _q(run / 'c.json')))
        todo.append('Record each line the player saw during setup (landing line, ready line, opening): '
                    + cmds['record'])
        todo.append('Then the first player line: ' + cmds['next'])
        summary = {'table_line': result.get('table_line'), 'cached': result.get('cached'),
                   'map_state': result.get('map_state'), 'map_command': result.get('map_command'),
                   'index_complete': result.get('index_complete'),
                   'prepare_total_ms': result.get('total_ms')}
    else:
        rc, out, err, secs = _kit(['start', '--db', db, '--room', source, '--sheet', sheet, '--regression'])
        (run / 'setup' / 'start.json').write_text(out, encoding='utf-8')
        result = _json_or_none(out) or {}
        prepared = result.get('prepared') or {}
        todo = []
        if prepared.get('turn_id'):
            todo.append('The opening is prepared (setup/start.json -> prepared). Write %s for it and run: %s' % (
                run / 'o.json', cmds['complete'].replace('<turn_id>', prepared['turn_id'])))
            todo.append('Record what the player saw: ' + cmds['record'])
        todo.append('Then the first player line: ' + cmds['next'])
        summary = {'stage': result.get('stage'), 'opening_turn_id': prepared.get('turn_id'),
                   'room_id': result.get('room_id')}
    if err.strip():
        (run / 'setup' / 'kit_stderr.txt').write_text(err, encoding='utf-8')
    state['setup']['kit_seconds'] = secs
    state['setup']['kit_rc'] = rc
    if rc != 0:
        _fail(state, 'setup_error', phase='setup', step=0, reason='kit setup command exited %d' % rc,
              attached_output=(err or out)[-KEEP_OUTPUT:])
    save(state)
    reply = {'stage': 'speedrun_ready' if rc == 0 else 'speedrun_setup_failed', 'run_dir': str(run),
             'mode': args.mode, 'steps': len(steps), 'kit_setup_seconds': secs, 'kit_exit': rc,
             'caps_s': state['caps'], 'setup': summary, 'setup_steps': todo, 'commands': cmds}
    print(json.dumps(reply, indent=1, ensure_ascii=False))
    return 0 if rc == 0 else 2


# ---- next ----------------------------------------------------------------------------------

def _close_setup(state):
    setup = state['setup']
    if setup.get('closed_at'):
        return
    setup['closed_at'] = now()
    setup['seconds'] = round(setup['closed_at'] - state['started_at'], 1)
    if setup['seconds'] > state['caps']['setup_s']:
        setup['over_cap'] = True
        _fail(state, 'cap', phase='setup', step=0, elapsed_s=setup['seconds'],
              reason='setup took %.0f s (cap %.0f s)' % (setup['seconds'], state['caps']['setup_s']))


def roll_call(spoken):
    """The roll Kit asked the player for in a recorded line, or None. Only Kit's own lines count
    ("Kit: Roll Perception for it."); a sentence with a number is a result, not a call.
    Returns {"skill": name or None, "save": bool, "line": ...}."""
    for line in reversed((spoken or '').splitlines()):
        if not line.startswith('Kit:'):
            continue
        for sentence in re.split(r'(?<=[.!?])\s+', line[4:]):
            if re.search(r'\d|\byou (?:roll|rolled|got)\b', sentence, re.I):
                continue  # a result being read back ("You roll Perception: 18."), not a call
            if ROLL_WORD.search(sentence):
                found = ROLL_SUBJECT.search(sentence)
                return {'skill': found.group(1).lower() if found else None,
                        'save': bool(re.search(r'\bsav(?:e|ing throw)\b', sentence, re.I)), 'line': line}
    return None


def _modifier(sheet, call):
    """The PC's bonus for a called roll, from a character_sheet_v1 file (0 when unknown)."""
    try:
        data = json.loads(Path(sheet).read_text(encoding='utf-8')) if sheet else {}
    except (OSError, ValueError):
        data = {}
    skill = (call or {}).get('skill')
    if not skill or not isinstance(data, dict):
        return 0
    if skill == 'initiative':
        value = data.get('initiative')
    elif skill in ABILITIES:
        abbr = ABILITIES[skill]
        value = (data.get('saving_throws') or {}).get(abbr) if call.get('save') else None
        if value is None:
            score = (data.get('abilities') or {}).get(abbr)
            value = (score - 10) // 2 if isinstance(score, int) else 0
    else:
        value = (data.get('skills') or {}).get(skill.replace(' ', '_'))
    return value if isinstance(value, int) else 0


def roll_answer(state, call):
    """The scripted player's answer to a roll: a total (d20 + the sheet's bonus) by the run's policy."""
    policy = state.get('rolls', 'seeded')
    count = state.get('rolls_made', 0)
    bonus = _modifier(state.get('sheet'), call)
    if policy == 'seeded':
        d20 = random.Random('%s:%d' % (state.get('seed', 1), count)).randint(1, 20)
    elif policy == 'high':
        d20 = 15
    else:
        return {'skill': (call or {}).get('skill'), 'd20': None, 'bonus': None, 'total': int(policy)}
    return {'skill': (call or {}).get('skill'), 'd20': d20, 'bonus': bonus, 'total': d20 + bonus}


def cmd_next(args):
    state = load(args.run_dir)
    run = Path(state['run_dir'])
    if state['ended']:
        print('DONE')
        print('run ended: %s' % state['end_reason'], file=sys.stderr)
        return 0
    if state['open']:
        step = state['open']
        (run / 'a.txt').write_text(step['say'] + '\n', encoding='utf-8')
        print(step['say'])
        print('step %d is still open (%.0f s): finish it and record it, or nudge.' % (
            step['index'] + 1, now() - step['issued_at']), file=sys.stderr)
        return 0
    _close_setup(state)
    call = state.get('pending_roll')
    if args.roll:
        call = {'skill': None if args.roll == 'd20' else args.roll.lower(), 'save': False, 'line': 'forced'}
    if call and not args.no_roll and state['records']:
        last = state['records'][-1]
        rolls_here = sum(1 for r in state['records'] if r['step'] == last['step'] and r.get('roll'))
        if args.roll or rolls_here < MAX_ROLLS_PER_STEP:
            rolled = roll_answer(state, call)
            state['rolls_made'] = state.get('rolls_made', 0) + 1
            state['pending_roll'] = None
            say = str(rolled['total'])
            (run / 'a.txt').write_text(say + '\n', encoding='utf-8')
            state['open'] = {'index': last['step'] - 1, 'say': say, 'roll': rolled, 'issued_at': now(),
                             'clock_from': now(), 'nudges': []}
            save(state)
            print(say)
            print('roll answer (%s): d20 %s + %s. Prepare it as the player\'s next message, then record.' % (
                rolled['skill'] or 'plain', rolled['d20'], rolled['bonus']), file=sys.stderr)
            return 0
    state['pending_roll'] = None
    if state['cursor'] >= len(state['path']):
        state['ended'] = True
        state['end_reason'] = 'path complete'
        save(state)
        print('DONE')
        return 0
    index = state['cursor']
    step = state['path'][index]
    (run / 'a.txt').write_text(step['say'] + '\n', encoding='utf-8')
    state['open'] = {'index': index, 'say': step['say'], 'issued_at': now(), 'clock_from': now(), 'nudges': []}
    state['cursor'] = index + 1
    save(state)
    print(step['say'])
    print('step %d/%d, written to %s, cap %.0f s. Now: prepare, decide, complete, then record.' % (
        index + 1, len(state['path']), run / 'a.txt', state['caps']['turn_s']), file=sys.stderr)
    return 0


# ---- record --------------------------------------------------------------------------------

def _kit_json(text):
    """The Kit reply object in a saved output: the whole text, or else its last line that is one."""
    parsed = _json_or_none(text.strip())
    if parsed is None and '{' in text:
        for line in reversed(text.splitlines()):
            parsed = _json_or_none(line.strip())
            if parsed is not None:
                break
    return parsed


def read_spoken(path):
    """What the player saw: plain text, or the JSON a prepare/complete printed (only its ``spoken``
    is kept, never the packet)."""
    text = sys.stdin.read() if str(path) == '-' else Path(path).read_text(encoding='utf-8')
    found = {'spoken': text.strip()}
    parsed = _kit_json(text)
    if parsed is None and text.lstrip().startswith('{'):
        found = {'spoken': '', 'kit_message': 'unreadable Kit JSON: ' + ' '.join(text.split())[:300]}
    if parsed is not None:
        found = {'spoken': str(parsed.get('spoken') or '').strip(), 'turn_id': parsed.get('turn_id'),
                 'kit_stage': parsed.get('stage'), 'engine_line': parsed.get('engine_line'),
                 'rejected_attempts': parsed.get('rejected_attempts')}
        if not found['spoken'] and parsed.get('message'):
            found['kit_message'] = str(parsed['message'])[:KEEP_OUTPUT]
    return found


OWN_NUMBER = re.compile(r'\byour\s+(?:[\w-]+\s+){0,3}$', re.I)


def leaks(spoken, said=''):
    """Rules numbers or host tool talk in what the player saw (not counting his own words).

    His own sheet is his: "your AC is 18" or "your spell save DC is 13" is the DM reading him his
    own numbers, never a leak (a kf3 game flagged Kit answering "remind me my AC")."""
    hits = []
    for pattern in LEAKS:
        for match in pattern.finditer(spoken or ''):
            if OWN_NUMBER.search((spoken or '')[max(0, match.start() - 40):match.start()]):
                continue
            if match.group(0).casefold() not in (said or '').casefold() and match.group(0) not in hits:
                hits.append(match.group(0))
    return hits


def cmd_record(args):
    state = load(args.run_dir)
    if state['ended']:
        raise HarnessError('the run has ended (%s); nothing to record.%s' % (
            state['end_reason'], ' Run continue to go on, nudged.' if state['strict_stop'] else ''))
    got = read_spoken(args.spoken_file)
    at = now()
    if not state['open']:
        if state['setup'].get('closed_at'):
            raise HarnessError('no open step: run next first')
        state['setup']['spoken'].append({'at': at, 'spoken': got['spoken'],
                                         'elapsed_s': round(at - state['started_at'], 1),
                                         'engine_line': got.get('engine_line'),
                                         'rejections': got.get('rejected_attempts')})
        shown = leaks(got['spoken'])
        if shown:
            _fail(state, 'leak', type='auto', phase='setup', step=0,
                  reason='the player saw ' + ', '.join('"%s"' % hit for hit in shown))
        save(state)
        print(json.dumps({'recorded': 'setup', 'setup_elapsed_s': round(at - state['started_at'], 1),
                          'cap_s': state['caps']['setup_s'], 'next': commands(state)['next']}))
        return 0
    step = state['open']
    index = step['index']
    elapsed = round(at - step['issued_at'], 1)
    cap_elapsed = round(at - step.get('clock_from', step['issued_at']), 1)
    key_step = state['path'][index]
    rolled = step.get('roll')
    record = {'step': index + 1, 'say': step['say'], 'expect': None if rolled else key_step.get('expect'),
              'spoken': got['spoken'], 'turn_id': args.turn_id or got.get('turn_id'),
              'issued_at': step['issued_at'], 'recorded_at': at, 'elapsed_s': elapsed,
              'cap_elapsed_s': cap_elapsed, 'over_cap': cap_elapsed > state['caps']['turn_s'],
              'nudges': step.get('nudges') or [], 'rejections': args.rejections,
              'engine_line': got.get('engine_line'), 'kit_stage': got.get('kit_stage')}
    if args.rejections is None and got.get('rejected_attempts') is not None:
        record['rejections'] = got['rejected_attempts']
    if got.get('kit_message'):
        record['kit_message'] = got['kit_message']
    if args.note:
        record['note'] = args.note
    if rolled:
        record['roll'] = rolled
    elif key_step.get('check') is not None:
        record['check'] = key_step['check']
    if record['over_cap']:
        _fail(state, 'cap', phase='turn', step=index + 1, player_line=step['say'], elapsed_s=cap_elapsed,
              reason='turn took %.0f s (cap %.0f s)' % (cap_elapsed, state['caps']['turn_s']))
    if not record['spoken']:
        _fail(state, 'silent', phase='turn', step=index + 1, player_line=step['say'],
              reason='the player saw nothing for this turn',
              attached_output=got.get('kit_message'))
    shown = leaks(record['spoken'], step['say'])
    if shown:
        _fail(state, 'leak', type='auto', phase='turn', step=index + 1, player_line=step['say'],
              reason='the player saw ' + ', '.join('"%s"' % hit for hit in shown))
    state['records'].append(record)
    state['open'] = None
    if not rolled and (key_step.get('ending') is True or index == len(state['path']) - 1):
        # The script is done. Whether the adventure ended is the runtime's to say (report, #248).
        state['script_complete'] = True
    # Whether a roll waits on the player is the runtime's record, not a guess from words: "check
    # under the stool" is no roll call (Book A bench, 2026-12-19). Words only for a line that did not
    # come from a runtime turn, or when the save is unreadable.
    waiting = waiting_check(Path(state['db'])) if state.get('db') and record.get('turn_id') else None
    state['pending_roll'] = (roll_call(record['spoken']) if waiting is None else
                             ({'skill': waiting['skill'], 'save': bool(waiting.get('save')),
                               'line': 'the runtime holds a called %s check' % waiting['skill']}
                              if waiting else None))
    save(state)
    print(json.dumps({'recorded': index + 1, 'of': len(state['path']), 'roll_answer': bool(rolled),
                      'elapsed_s': elapsed, 'over_cap': record['over_cap'], 'silent': not record['spoken'],
                      'roll_called': (state['pending_roll'] or {}).get('skill') or bool(state['pending_roll']),
                      'next': commands(state)['next']}))
    return 0


# ---- nudge / continue ----------------------------------------------------------------------

def _last_spoken(state):
    for record in reversed(state['records']):
        if record.get('spoken'):
            return record['spoken']
    for line in reversed(state['setup']['spoken']):
        if line.get('spoken'):
            return line['spoken']
    return None


def cmd_nudge(args):
    state = load(args.run_dir)
    if state['ended']:
        raise HarnessError('the run has ended (%s); nothing to nudge.%s' % (
            state['end_reason'], ' Run continue to go on, nudged.' if state['strict_stop'] else ''))
    attached = None
    if args.output_file:
        attached = Path(args.output_file).read_text(encoding='utf-8', errors='replace')[-KEEP_OUTPUT:]
    if state['open']:
        phase, number, line = 'turn', state['open']['index'] + 1, state['open']['say']
    elif state['setup'].get('closed_at') and state['records']:
        last = state['records'][-1]
        phase, number, line = 'after_turn', last['step'], last['say']
    else:
        phase, number, line = 'setup', 0, None
    entry = _fail(state, args.kind, type='nudge', phase=phase, step=number, player_line=line,
                  reason=args.reason, last_kit_output=_last_spoken(state), attached_output=attached,
                  mode=state['mode'])
    if state['open']:
        state['open'].setdefault('nudges', []).append(entry['id'])
        state['open']['clock_from'] = now()  # the nudge is the failure; the cap restarts for the retry
    reply = {'nudge': entry['id'], 'kind': args.kind, 'step': number, 'mode': state['mode'],
             'fails_run': args.kind in RUN_FAILING}
    if state['ended']:  # strict mode, and a hang or a leak (_fail)
        state['strict_stop']['nudge'] = entry['id']
        reply['run_ended'] = True
        reply['next'] = ('Strict run over. To keep playing and log further failures, run: python3 %s continue '
                         '--run-dir %s' % (_q(REPO / 'tools' / 'speedrun.py'), _q(state['run_dir'])))
    else:
        reply['run_ended'] = False
        reply['next'] = 'Logged. Carry on with this step (the turn cap restarts now).'
    save(state)
    print(json.dumps(reply, ensure_ascii=False))
    return 0


def cmd_continue(args):
    state = load(args.run_dir)
    if not state['strict_stop'] or state['mode'] != 'strict' or not state['ended']:
        raise HarnessError('continue only follows a strict-mode nudge that ended the run')
    state['mode'] = 'nudged'
    state['ended'] = False
    state['end_reason'] = None
    if state['open']:
        state['open']['clock_from'] = now()
    save(state)
    print(json.dumps({'mode': 'nudged', 'strict_stop': state['strict_stop'],
                      'open_step': state['open']['index'] + 1 if state['open'] else None,
                      'next': 'Finish the open step and record it.' if state['open'] else commands(state)['next']}))
    return 0


# ---- report --------------------------------------------------------------------------------

def expected_ending(key_ending):
    """What the key says a won run ends on: {'kind'} and, when the key names one, {'id'}.
    The book factory's keys give 'success' and 'failure' conditions; the run is meant to win."""
    if not isinstance(key_ending, dict):
        return {}
    out = {}
    kind = key_ending.get('kind') or ('success' if key_ending.get('success') else None)
    if kind:
        out['kind'] = str(kind)
    if key_ending.get('id'):
        out['id'] = str(key_ending['id'])
    return out


def runtime_ending(state):
    """The ending as the save records it (kit_agent status, read-only), never the script's say-so
    (#248). {'verified': True|False|None, 'reason', 'status', 'failures': [...]}; None is unknown."""
    rc, out, err, _ = _kit(['status', '--db', state['db']], timeout=120)
    data = _json_or_none(out)
    if rc != 0 or not isinstance(data, dict):
        return {'verified': False, 'reason': 'kit_agent status could not be read',
                'failures': [{'kind': 'missing_status', 'reason': 'kit_agent status could not be read '
                              '(exit %s): %s' % (rc, (err or out or '').strip()[:300])}]}
    module = data.get('module')
    evidence = {'committed_turns': data.get('committed_turns'), 'status': module}
    if not isinstance(module, dict):
        return dict(evidence, verified=None, failures=[],
                    reason='no Module Map ending authority in this save (a fixture room or a legacy save)')
    script_done = bool(state.get('script_complete', state.get('ending_reached')))
    if module.get('status') != 'complete':
        failures = [] if not script_done else [{
            'kind': 'no_ending', 'reason': 'every scripted step was recorded, but the runtime records no '
                                           'ending (module %s; reached %s)' % (
                module.get('status'), ', '.join(module.get('locations_reached') or ()) or 'nothing')}]
        return dict(evidence, verified=False, failures=failures, reason='the runtime records no ending')
    want = expected_ending(state['key'].get('ending'))
    wrong = [k for k in ('kind', 'id') if k in want and str(module.get('kind' if k == 'kind' else 'ending')) != want[k]]
    if wrong:
        return dict(evidence, verified=False, reason='the runtime ended on the wrong ending', failures=[{
            'kind': 'wrong_ending', 'reason': 'the runtime ended on %s (%s); the key expects %s' % (
                module.get('ending'), module.get('kind'), json.dumps(want))}])
    key_ending = state['key'].get('ending')
    if not want and isinstance(key_ending, dict) and key_ending.get('any') is True:
        # Free play: no script and no expected ending; any ending the save records is the game finished.
        return dict(evidence, verified=True, failures=[],
                    reason='the runtime ended on %s (%s); free play takes any ending' % (
                        module.get('ending'), module.get('kind')))
    if not want:
        return dict(evidence, verified=None, failures=[],
                    reason='the runtime ended on %s (%s), but the key names no kind or id to match' % (
                        module.get('ending'), module.get('kind')))
    return dict(evidence, verified=True, failures=[],
                reason='the runtime ended on %s (%s), as the key expects' % (module.get('ending'), module.get('kind')))


def waiting_check(db):
    """The check the runtime holds open for the player (its saved pending_check), {} when none,
    or None when the save cannot be read."""
    import sqlite3
    if not db or not Path(db).is_file():
        return None
    try:
        con = sqlite3.connect('file:%s?mode=ro' % Path(db).as_posix(), uri=True)
        try:
            row = con.execute('SELECT body FROM snapshots ORDER BY revision DESC LIMIT 1').fetchone()
        finally:
            con.close()
        check = (json.loads(row[0]) if row else {}).get('pending_check')
    except (sqlite3.Error, ValueError):
        return None
    if not isinstance(check, dict) or check.get('held') or not check.get('skill'):
        return {}
    return check


def secret_reveals(db):
    """How each secret was earned in the run's ledger, by cause (runtime/kit_secrets.py): what the
    engine earned (check, told, found) apart from the host's rulings (judged)."""
    import sqlite3
    out = {'by_cause': {}, 'judged': []}
    if not db or not Path(db).is_file():
        return out
    try:
        con = sqlite3.connect('file:%s?mode=ro' % Path(db).as_posix(), uri=True)
        try:
            rows = con.execute('SELECT body FROM ledger ORDER BY seq').fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return out
    for (body,) in rows:
        try:
            event = json.loads(body)
        except ValueError:
            continue
        if event.get('type') != 'secret_revealed':
            continue
        cause = event.get('cause') or 'unknown'
        out['by_cause'][cause] = out['by_cause'].get(cause, 0) + 1
        if cause == 'judged':
            out['judged'].append({'secret': event.get('secret'), 'why': event.get('why')})
    return out


def summarize(state, ending=None):
    records = state['records']
    key_records = [r for r in records if not r.get('roll')]
    nudges = [f for f in state['failures'] if f.get('type') == 'nudge']
    by_kind = {}
    for failure in state['failures']:
        by_kind[failure['kind']] = by_kind.get(failure['kind'], 0) + 1
    nudge_kinds = {}
    for nudge in nudges:
        nudge_kinds[nudge['kind']] = nudge_kinds.get(nudge['kind'], 0) + 1
    times = [r['elapsed_s'] for r in records]
    latency = {'per_turn_s': times,
               'mean_s': round(statistics.mean(times), 1) if times else None,
               'median_s': round(statistics.median(times), 1) if times else None,
               'max_s': max(times) if times else None,
               'over_cap': sum(1 for r in records if r['over_cap']),
               'slow_over_s': SLOW_S,
               'slow': [r['step'] for r in records if r['elapsed_s'] > SLOW_S and not r['over_cap']]}
    open_step = None
    if state['open']:
        waited = round(now() - state['open']['issued_at'], 1)
        open_step = {'step': state['open']['index'] + 1, 'say': state['open']['say'], 'waiting_s': waited,
                     'over_cap': now() - state['open'].get('clock_from', state['open']['issued_at'])
                     > state['caps']['turn_s']}
    total = len(state['path'])
    ending = ending or {'verified': None, 'reason': 'not checked', 'failures': []}
    script_done = bool(state.get('script_complete', state.get('ending_reached')))
    all_failures = list(state['failures'])
    for item in ending.get('failures') or ():
        all_failures.append(dict(item, id=len(all_failures) + 1, type='ending', phase='report'))
        by_kind[item['kind']] = by_kind.get(item['kind'], 0) + 1
    failures = len(all_failures)
    hangs = [f for f in all_failures if f['kind'] in HANG_KINDS]
    leaked = [f for f in all_failures if f['kind'] in LEAK_KINDS]
    judgment = [f for f in nudges if f['kind'] not in RUN_FAILING]
    reached = ending.get('verified') is True
    # CLEAN only when the save itself records the key's ending (#248): finishing the script is not it.
    # The 1.0 bar: zero hangs and zero leaks. Judgment nudges are expected until Kit has judgment.
    if reached and not hangs and not leaked:
        verdict = 'CLEAN: ending reached with no hangs or leaks'
    elif reached:
        verdict = 'ENDING REACHED with %d hang(s) and %d leak(s)' % (len(hangs), len(leaked))
    elif state['ended'] and state['strict_stop']:
        verdict = 'STOPPED (strict) at step %d of %d' % (state['strict_stop']['step'], total)
    elif script_done and ending.get('verified') is None:
        verdict = 'ENDING NOT VERIFIED: script complete; %s' % ending.get('reason')
    elif script_done:
        verdict = 'NOT FINISHED: script complete, but %s' % ending.get('reason')
    else:
        verdict = 'NOT FINISHED: %d of %d steps recorded' % (len(key_records), total)
    secrets = secret_reveals(state.get('db'))
    # Allowed, and never read as engine progress: the host's judgment and slow turns, counted.
    if judgment:
        verdict += '; %d judgment nudge(s)' % len(judgment)
    if secrets['judged']:
        verdict += '; %d judged reveal(s)' % len(secrets['judged'])
    if latency['slow']:
        verdict += '; %d slow turn(s) over %d s' % (len(latency['slow']), SLOW_S)
    return {
        'verdict': verdict, 'run_dir': state['run_dir'], 'source': state['source'], 'mode': state['mode'],
        'sheet': state['sheet'], 'key': state['key']['path'], 'key_ending': state['key'].get('ending'),
        'steps_total': total, 'steps_reached': len(key_records), 'roll_answers': len(records) - len(key_records),
        'ending_reached': reached, 'script_complete': script_done,
        'ending_check': {k: v for k, v in ending.items() if k != 'failures'},
        'rolls': state.get('rolls'), 'seed': state.get('seed'),
        'ended': state['ended'], 'end_reason': state['end_reason'], 'strict_stop': state['strict_stop'],
        'setup': {'seconds': state['setup'].get('seconds'), 'over_cap': state['setup'].get('over_cap'),
                  'kit_seconds': state['setup'].get('kit_seconds'), 'kit_exit': state['setup'].get('kit_rc'),
                  'cold_cache': state['setup'].get('cold_cache'), 'cap_s': state['caps']['setup_s']},
        'turn_cap_s': state['caps']['turn_s'],
        'failures_total': failures, 'failures_by_kind': by_kind,
        'hangs_total': len(hangs), 'leaks_total': len(leaked), 'judgment_nudges': len(judgment),
        'nudges_total': len(nudges), 'nudges_by_kind': nudge_kinds,
        'secrets': secrets,
        'latency': latency,
        'rejections_total': sum(r.get('rejections') or 0 for r in records),
        'engine_lines': sum(1 for r in records if r.get('engine_line')),
        'silent_turns': sum(1 for r in records if not r.get('spoken')),
        'open_step': open_step,
        'failures': all_failures,
        'setup_spoken': state['setup']['spoken'],
        'transcript': records,
    }


def _text(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _quote_block(text):
    return '\n'.join('> ' + line if line else '>' for line in str(text).splitlines()) or '> (nothing)'


def render_md(summary):
    out = ['# Speedrun report', '', '**%s**' % summary['verdict'], '',
           '- Source: %s (%s); mode: %s' % (summary['source']['name'], summary['source']['kind'], summary['mode']),
           '- Steps reached: %d of %d; script complete: %s' % (
               summary['steps_reached'], summary['steps_total'], 'yes' if summary['script_complete'] else 'no'),
           '- Ending reached (runtime): %s; %s' % (
               {True: 'yes', False: 'no', None: 'not verified'}[summary['ending_check'].get('verified')],
               summary['ending_check'].get('reason'))]
    if summary['strict_stop']:
        out.append('- Strict run stopped at step %d (%s)' % (summary['strict_stop']['step'],
                                                              summary['strict_stop']['kind']))
    setup = summary['setup']
    out.append('- Setup: %s s (cap %.0f s%s); kit setup command %s s%s' % (
        setup['seconds'] if setup['seconds'] is not None else 'not closed', setup['cap_s'],
        ', OVER' if setup['over_cap'] else '', setup['kit_seconds'],
        ', cold prep cache' if setup.get('cold_cache') else ''))
    lat = summary['latency']
    out.append('- Turn latency: mean %s s, median %s s, max %s s; over the %.0f s cap: %d' % (
        lat['mean_s'], lat['median_s'], lat['max_s'], summary['turn_cap_s'], lat['over_cap']))
    out.append('- Run-failing (the 1.0 bar is zero of each): hangs %d, leaks %d' % (
        summary['hangs_total'], summary['leaks_total']))
    out.append('- Judgment nudges (expected until Kit has judgment): %d; slow turns over %d s: %s' % (
        summary['judgment_nudges'], summary['latency']['slow_over_s'],
        ', '.join('step %d' % n for n in summary['latency']['slow']) or 'none'))
    out.append('- Failure log: %d %s; nudges: %d %s' % (
        summary['failures_total'], json.dumps(summary['failures_by_kind']), summary['nudges_total'],
        json.dumps(summary['nudges_by_kind'])))
    secrets = summary.get('secrets') or {}
    out.append('- Secrets revealed by cause: %s%s' % (
        json.dumps(secrets.get('by_cause') or {}),
        ''.join('\n  - judged %s: %s' % (j['secret'], j['why']) for j in secrets.get('judged') or ())))
    out.append('- Rejections: %d; engine fallback lines: %d; silent turns: %d' % (
        summary['rejections_total'], summary['engine_lines'], summary['silent_turns']))
    if summary['key_ending'] is not None:
        out.append('- Key ending: %s' % _text(summary['key_ending']))
    if summary['open_step']:
        out.append('- Open step %d waiting %s s: "%s"' % (summary['open_step']['step'],
                                                         summary['open_step']['waiting_s'], summary['open_step']['say']))
    out += ['', '## Failures', '']
    if not summary['failures']:
        out.append('None.')
    for f in summary['failures']:
        out.append('%d. **%s** at step %s (%s): %s' % (f['id'], f['kind'], f.get('step'), f.get('phase'),
                                                       f.get('reason')))
        if f.get('player_line'):
            out.append('   - Player: "%s"' % f['player_line'])
        if f.get('last_kit_output'):
            out.append('   - Last Kit output: %s' % ' / '.join(str(f['last_kit_output']).splitlines())[:600])
        if f.get('attached_output'):
            out.append('   - Attached: %s' % ' '.join(str(f['attached_output']).split())[:600])
    out += ['', '## Transcript', '']
    for line in summary['setup_spoken']:
        flags = ['engine line'] if line.get('engine_line') else []
        if line.get('rejections'):
            flags.append('%s rejection(s)' % line['rejections'])
        out += ['**Setup** (%s s%s)' % (line['elapsed_s'], '; ' + ', '.join(flags) if flags else ''), '',
                _quote_block(line['spoken'] or '(nothing shown)'), '']
    nudges = {f['id']: f for f in summary['failures'] if f.get('type') == 'nudge'}
    for r in summary['transcript']:
        flags = []
        if r['over_cap']:
            flags.append('OVER CAP')
        if not r['spoken']:
            flags.append('SILENT')
        if r.get('engine_line'):
            flags.append('engine line')
        if r.get('rejections'):
            flags.append('%s rejection(s)' % r['rejections'])
        label = '%d' % r['step']
        if r.get('roll'):
            how = ('fixed' if r['roll'].get('d20') is None else
                   'd20 %s + %s' % (r['roll']['d20'], r['roll'].get('bonus')))
            label += ' (roll %s: %s)' % (r['roll'].get('skill') or 'plain', how)
        out.append('### %s. Player: "%s"  (%s s%s)' % (label, r['say'], r['elapsed_s'],
                                                       '; ' + ', '.join(flags) if flags else ''))
        out += ['', _quote_block(r['spoken'] or '(nothing shown)'), '']
        for nid in r.get('nudges') or ():
            if nid in nudges:
                out += ['*Nudge %d (%s): %s*' % (nid, nudges[nid]['kind'], nudges[nid]['reason']), '']
        if r.get('note'):
            out += ['*Host note:* %s' % r['note'], '']
        if r.get('check') is not None:
            out += ['*Key check:* %s' % _text(r['check']), '']
        if r.get('expect') is not None:
            out += ['*Key expects:* %s' % _text(r['expect']), '']
    return '\n'.join(out).rstrip() + '\n'


def cmd_report(args):
    state = load(args.run_dir)
    summary = summarize(state, runtime_ending(state))
    run = Path(state['run_dir'])
    (run / 'report.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding='utf-8')
    (run / 'report.md').write_text(render_md(summary), encoding='utf-8')
    print(json.dumps({'verdict': summary['verdict'], 'steps_reached': summary['steps_reached'],
                      'steps_total': summary['steps_total'], 'failures': summary['failures_by_kind'],
                      'report_md': str(run / 'report.md'), 'report_json': str(run / 'report.json')},
                     ensure_ascii=False))
    return 0


# ---- CLI -----------------------------------------------------------------------------------

def parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--run-dir', default=os.environ.get('SPEEDRUN_DIR') or '.',
                        help='the run directory (default $SPEEDRUN_DIR, else the current directory)')
    ap = argparse.ArgumentParser(prog='speedrun.py', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='command')
    sub.required = True
    init = sub.add_parser('init', parents=[common], help='start the Kit session and the clock')
    init.add_argument('--book', help='the adventure PDF (runs adventure prepare)')
    init.add_argument('--room', help='a fixture room JSON instead of a book (engineering; mounts with --regression)')
    init.add_argument('--key', required=True, help='the speedrun key JSON (speedrun_path, ending)')
    init.add_argument('--sheet', help='character_sheet_v1 JSON for the PC')
    init.add_argument('--mode', choices=MODES, default='strict',
                      help='strict: the first hang or leak ends the run (default); nudged: everything is '
                           'logged and play goes on')
    init.add_argument('--cache', help='book prep cache to reuse (default: a fresh one in the run dir, a cold setup)')
    init.add_argument('--setup-cap', type=float, default=SETUP_CAP_S, help='setup cap in seconds (default 180)')
    init.add_argument('--turn-cap', type=float, default=TURN_CAP_S, help='per-turn cap in seconds (default 90)')
    init.add_argument('--rolls', default='seeded', type=_roll_policy,
                      help='how the scripted player answers a roll Kit calls: seeded (d20 from --seed plus the '
                           "sheet's bonus, default), high (15 plus the bonus), or a fixed total such as 12")
    init.add_argument('--seed', type=int, default=1, help='seed for seeded rolls (default 1)')
    nxt = sub.add_parser('next', parents=[common], help='print the next player line (and write a.txt), or DONE. '
                                                        'After Kit calls a roll, the line is the roll total.')
    nxt.add_argument('--roll', metavar='SKILL', help='answer a roll Kit called that was not detected (skill name, '
                                                     'or d20 for a plain roll)')
    nxt.add_argument('--no-roll', action='store_true', help='Kit did not really call a roll: give the next key line')
    record = sub.add_parser('record', parents=[common], help='record what the player saw for the open step')
    record.add_argument('--spoken-file', required=True,
                        help='text the player saw, or the JSON prepare/complete printed (its spoken is used); - = stdin')
    record.add_argument('--turn-id')
    record.add_argument('--rejections', type=int, help='complete attempts rejected before this reply')
    record.add_argument('--note')
    nudge = sub.add_parser('nudge', parents=[common], help='log that help was needed (a hang or leak fails the run)')
    nudge.add_argument('--reason', required=True)
    nudge.add_argument('--kind', required=True, choices=NUDGE_KINDS)
    nudge.add_argument('--output-file', help='the raw output that shows the problem (kept, last 4000 chars)')
    sub.add_parser('continue', parents=[common], help='after a strict-mode nudge: go on in nudged mode')
    sub.add_parser('report', parents=[common], help='write report.md and report.json in the run dir')
    return ap


def _roll_policy(value):
    if value in ('seeded', 'high') or value.lstrip('-').isdigit():
        return value
    raise argparse.ArgumentTypeError('use seeded, high or a number')


HANDLERS = {'init': cmd_init, 'next': cmd_next, 'record': cmd_record, 'nudge': cmd_nudge,
            'continue': cmd_continue, 'report': cmd_report}


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return HANDLERS[args.command](args)
    except HarnessError as exc:
        print(json.dumps({'stage': 'refused', 'error': str(exc)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    sys.exit(main())
