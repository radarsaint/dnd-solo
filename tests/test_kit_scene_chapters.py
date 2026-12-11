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


NESTED = '\n'.join([
    'PART 1: THE LOW FIELDS',
    '',
    '1. Old Barn',
    'Hay bales lean against the wall and a ladder climbs to a loft of loose boards.',
    '',
    'PART 2 | THE HIGH PASS',
    '',
    '1. Stone Hut',
    'A squat hut of piled stones sits against the slope with a cold hearth inside.',
    '',
    '  Back Shelf',
    '  A plank shelf runs along the back wall above a row of empty clay jars.',
    '',
    '2. Goat Pen',
    'A low stone wall rings a muddy pen where the gate hangs from one hinge.',
]) + '\n'


class RetitledPartKeepsItsRooms(unittest.TestCase):
    """The index can re-title a part after its rooms were labelled.

    A repeated part heading picks the cleaner title, so the rooms carry the
    first spelling while the part list carries the second. The rooms still
    belong to that part: a heading nested in its room 1 stays inside it.
    """

    def test_a_nested_heading_stays_inside_a_room_of_a_retitled_part(self):
        old = 'PART 2 | THE HIGH PASS'
        new = 'PART 2: THE HIGH PASS'
        chapters = [{'title': ONE, 'offset': NESTED.index(ONE), 'page': 1},
                    {'title': new, 'offset': NESTED.index(old), 'page': 2}]
        heads = [
            ('chapter', NESTED.index(ONE), None, None, ONE),
            ('location', NESTED.index('1. Old Barn'), '1', 'Old Barn', ONE),
            ('chapter', NESTED.index(old), None, None, old),
            ('location', NESTED.index('1. Stone Hut'), '1', 'Stone Hut', old),
            ('location', NESTED.index('2. Goat Pen'), '2', 'Goat Pen', old),
        ]
        scenes, checks, _front = kit_scenes.collect(NESTED, heads, chapters, lambda off: 1)
        self.assertFalse(any('shelf' in head[3].casefold() for head in scenes), scenes)
        self.assertTrue(any('shelf' in check['name'].casefold() for check in checks), checks)


LEAD = '\n'.join([
    'PART 1: THE LOW FIELDS',
    '',
    '1. Old Barn',
    'Hay bales lean against the wall and a ladder climbs to a loft of loose boards.',
    '',
    'PART 2 | THE HIGH PASS',
    '',
    'You climb out of the gorge onto a wind-scoured saddle between two grey peaks.',
    'If the characters linger here, the wind drives sleet across the open stone.',
    '',
    '1. Stone Hut',
    'A squat hut of piled stones sits against the slope with a cold hearth inside.',
]) + '\n'


class RetitledPartLeadIn(unittest.TestCase):
    """A re-titled part's lead-in belongs to that part, by position.

    The rooms carry the first spelling of the part title; the part list carries
    the cleaner second one. Finding the lead-in, placing a scene against the
    rooms, and anchoring a lone cue all go by where the text sits.
    """

    def setUp(self):
        old = 'PART 2 | THE HIGH PASS'
        self.new = 'PART 2: THE HIGH PASS'
        self.part_two = LEAD.index(old)
        self.chapters = [{'title': ONE, 'offset': LEAD.index(ONE), 'page': 1},
                         {'title': self.new, 'offset': self.part_two, 'page': 2}]
        self.heads = [
            ('chapter', LEAD.index(ONE), None, None, ONE),
            ('location', LEAD.index('1. Old Barn'), '1', 'Old Barn', ONE),
            ('chapter', self.part_two, None, None, old),
            ('location', LEAD.index('1. Stone Hut'), '1', 'Stone Hut', old),
        ]
        self.scenes, self.checks, _front = kit_scenes.collect(LEAD, self.heads, self.chapters, lambda off: 1)

    def test_the_lead_in_is_part_twos_opening_and_starts_in_part_two(self):
        opening = [head for head in self.scenes if head[4] == self.new]
        self.assertTrue(opening, self.scenes)
        record = opening[0][2]
        self.assertGreaterEqual(record['offset'], self.part_two, record)
        self.assertEqual(record['anchor']['name'], 'Stone Hut', record)

    def test_the_lead_in_cue_is_not_anchored_in_part_ones_room(self):
        for item in list(self.checks) + [head[2] for head in self.scenes]:
            anchor = (item.get('anchor') or {}).get('name') if isinstance(item.get('anchor'), dict) else None
            if item.get('offset', 0) >= self.part_two:
                self.assertNotEqual(anchor, 'Old Barn', item)


if __name__ == '__main__':
    unittest.main()
