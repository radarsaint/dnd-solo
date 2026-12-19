"""Path counts: which path answered each player line, and whose voice reached the player.

Measure before fixing (docs/PROJECT_UNDERSTANDING.md). Reads only telemetry fields from saved
games (kit.sqlite), never spoken text, so it is safe to run on games of purchased books.

    python tools/kit_paths.py <save.sqlite or folder> [...]

answered_by: the path in KitChatBridge.prepare that answered the line ('kit' is a staged turn
Kit narrates; anything else answered without asking her). kind: the adjudicated turn kind for
staged turns. voice: on committed Kit turns, whose words the player heard ('kit'; 'kit_untold'
when she was shown an outcome she had left untold and still left it out: her lines stood, nothing was
said for her; 'engine_said' in saves from before that change; 'said_less' when sentences were cut;
'engine_line' when the engine's line stood in for hers). Saves from before the counts existed
show as 'unrecorded'.
"""
import collections
import json
import sqlite3
import sys
from pathlib import Path


def saves(paths):
    for path in map(Path, paths):
        if path.is_dir():
            yield from sorted(path.rglob('kit.sqlite'))
        elif path.is_file():
            yield path


def counts(paths):
    totals = {'answered_by': collections.Counter(), 'kind': collections.Counter(),
              'voice': collections.Counter(), 'games': 0, 'lines': 0}
    for save in saves(paths):
        try:
            db = sqlite3.connect(f'file:{save}?mode=ro', uri=True)
            try:
                rows = db.execute("SELECT body FROM kit_telemetry").fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            continue
        totals['games'] += 1
        for (body,) in rows:
            try:
                fields = json.loads(body)
            except ValueError:
                continue
            totals['lines'] += 1
            totals['answered_by'][fields.get('answered_by', 'unrecorded')] += 1
            if fields.get('kind'):
                totals['kind'][fields['kind']] += 1
            if fields.get('outcome') == 'committed':
                totals['voice'][fields.get('voice', 'unrecorded')] += 1
    return totals


def report(totals):
    out = [f"{totals['games']} games, {totals['lines']} player lines"]
    for name in ('answered_by', 'kind', 'voice'):
        out.append(f'\n{name}:')
        out += [f'  {count:6d}  {key}' for key, count in totals[name].most_common()]
    return '\n'.join(out)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(report(counts(sys.argv[1:])))
