"""A scene heading belongs to the numbered rooms of its own part. Synthetic text only.

Two parts both number their first room 1. An indented heading in part 2 sits
before part 2's room 1. It is not inside part 1's room 1, so it is not demoted
to a check as if it were nested in a room from another part.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runtime import kit_scenes  # noqa: E402

ONE = 'PART 1: THE LOW FIELDS'
TWO = 'PART 2: THE HIGH PASS'
TEXT = '\n'.join([
    ONE,
    '',
    '1. Old Barn',
    'Hay bales lean against the wall and a ladder climbs to a loft of loose boards.',
    '',
    TWO,
    '',
    '  Windy Shelf',
    '  A narrow shelf of stone runs along the cliff above the river gorge below.',
    '',
    '1. Stone Hut',
    'A squat hut of piled stones sits against the slope with a cold hearth inside.',
]) + '\n'


def _at(line):
    return TEXT.index(line)


class SceneHeadingStaysInItsPart(unittest.TestCase):
    def setUp(self):
        self.chapters = [{'title': ONE, 'offset': _at(ONE), 'page': 1},
                         {'title': TWO, 'offset': _at(TWO), 'page': 2}]
        self.heads = [
            ('chapter', _at(ONE), None, None, ONE),
            ('location', _at('1. Old Barn'), '1', 'Old Barn', ONE),
            ('chapter', _at(TWO), None, None, TWO),
            ('location', _at('1. Stone Hut'), '1', 'Stone Hut', TWO),
        ]

    def test_a_part_two_heading_is_not_inside_part_ones_room(self):
        scenes, checks, _front = kit_scenes.collect(TEXT, self.heads, self.chapters, lambda off: 1)
        shelf = [head for head in scenes if 'shelf' in head[3].casefold()]
        self.assertEqual(len(shelf), 1, (scenes, checks))
        record = shelf[0][2]
        self.assertEqual(shelf[0][4], TWO)
        self.assertNotEqual(record['anchor']['name'], 'Old Barn', record)
        self.assertFalse(any('shelf' in check['name'].casefold() for check in checks), checks)


if __name__ == '__main__':
    unittest.main()
