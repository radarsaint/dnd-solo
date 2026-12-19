#!/usr/bin/env python3
"""The list of the tools' mistakes, as Kit marked them.

When a flag on her card is wrong (runtime/kit_flags.py), she can answer it "Ignore this: the tools
misread the player". Each such answer is saved with the turn. This prints them, newest save first,
so we can see where the tools read the player badly:

  kit_misreads.py <save.sqlite or folder> [...]     # a folder is searched for kit.sqlite files
  kit_misreads.py --all                              # every save under the kit-runs folder

It reads saves only and prints to the terminal. Saves hold private play: keep the output local.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def saves(paths):
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            yield from sorted(path.rglob('*.sqlite'), key=lambda p: p.stat().st_mtime, reverse=True)
        elif path.is_file():
            yield path


def misreads(db):
    """[{turn_id, said, flag}] for every flag she marked as a misread in one save."""
    out = []
    try:
        conn = sqlite3.connect('file:%s?mode=ro' % db.as_posix(), uri=True)
        rows = conn.execute('SELECT kit_turns.turn_id, kit_turns.body FROM kit_turns '
                            'JOIN turns ON turns.id = kit_turns.turn_id ORDER BY turns.revision').fetchall()
    except sqlite3.Error:
        return out
    for turn_id, body in rows:
        record = json.loads(body)
        for flag in record.get('flags') or ():
            if flag.get('ignore') == 'misread':
                out.append({'turn_id': turn_id, 'said': record.get('player_input') or '', 'flag': flag})
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('paths', nargs='*')
    parser.add_argument('--all', action='store_true', help='every save under the kit-runs folder')
    args = parser.parse_args(argv)
    paths = list(args.paths)
    if args.all:
        # Saves live beside the repository's worktrees, in dev/kit-runs.
        paths.append(str(Path(__file__).resolve().parent.parent.parent / 'kit-runs'))
    if not paths:
        parser.error('name a save or a folder, or pass --all')
    total = 0
    for db in saves(paths):
        found = misreads(db)
        if not found:
            continue
        print('%s: %d' % (db, len(found)))
        for item in found:
            flag = item['flag']
            print('  The player said: "%s"' % item['said'][:200])
            print('    The tools flagged: %s' % (flag.get('about') or 'something'))
            if flag.get('why'):
                print('    Kit: %s' % flag['why'])
        total += len(found)
    print('%d misread%s marked.' % (total, '' if total == 1 else 's'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
