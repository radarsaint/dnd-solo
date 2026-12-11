"""Places inside one book location (Module Map ``places``), and ways the Map adds.

The fixture is an ORIGINAL synthetic adventure written for this test (no published text). Its
second location is one heading that walks through three places in order (a rope bridge, a
painted door, a stair), each with its own read-aloud and its own check. Its way on is stated
only as "goes on at the peak", which the indexer does not read as a way.

A book like that used to compile into one area: every place's read-aloud perceivable at once
(including what happens later), no way on, and the later places' lines cut by the cap.
"""
import json
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runtime import kit_adventure, kit_map_prep, kit_module_map  # noqa: E402
from runtime.kit_agent import start_session  # noqa: E402
from runtime.state_context import Runtime, fact_order  # noqa: E402

SHEET = ROOT / 'tests' / 'fixtures' / 'characters' / 'nik.json'

BOOK = """The Frost Stair
A short test adventure for one character.
Running the Adventure
The adventure begins when the characters reach the foot of the mountain (area 1).
1. Mountain Foot
> Snow lies deep around a dark crack in the cliff. Cold air breathes out of it.
The crack opens into the gallery beyond (area 2).
2. The Gallery
> Inside the crack, a long gallery climbs into the mountain. Old lamps hang from iron hooks.
The gallery holds three trials, one after another.
Trial 1: The Rope Bridge
> A rope bridge sways over a black drop. Its planks are furred with frost. The far side is lost in mist.
A character must succeed on a DC 11 Dexterity (Acrobatics) check to cross without slipping.
A wolf (see SRD) waits in the mist on the far side of the bridge.
When a character steps onto the planks, the wolf attacks.
> The wolf bounds out of the mist with its teeth bared.
Trial 2: The Painted Door
> A door of painted wood blocks the way. On it, a fox and a heron argue in faded colors.
> The door swings open on its own, and warm air rolls out to meet you.
A character who says the heron's name opens the door. No check is needed.
Trial 3: The Glass Stair
> A stair of green glass spirals upward. Every step rings like a bell when you touch it.
> The ringing grows louder with each step you climb.
> Above you, the mist thins and the sky shows through.
> Snow drifts down the central well of the stair.
> A cold wind whistles past the glass.
> The steps grow narrower as you rise.
> The bell-notes echo from far above.
> A ledge circles the top of the stair.
> Light falls in a bright square onto the last step.
A character must succeed on a DC 12 Constitution saving throw or gain a level of exhaustion from the cold.
When the stair is climbed, the adventure goes on at the peak.
3. The Summit
> Wind tears across a bare peak. A stone hut leans against the rocks.
The gallery lies below (area 2).
"""


def _q(text, quote):
    offset = text.index(quote)
    return {'offset': offset, 'quote': quote}


def _fragment(text):
    gallery = {
        'name': '2. The Gallery',
        'connections': [
            {'to': '1', 'src': 'The crack opens into the gallery beyond (area 2).'},
            {'to': '3', 'src': 'When the stair is climbed, the adventure goes on at the peak.'}],
        'places': [
            {'id': 'bridge', 'name': 'the rope bridge', 'from': 'Trial 1: The Rope Bridge'},
            {'id': 'door', 'name': 'the painted door', 'from': 'Trial 2: The Painted Door'},
            {'id': 'stair', 'name': 'the glass stair', 'from': 'Trial 3: The Glass Stair'}]}
    people = {'wolf': {'name': 'Wolf', 'location': '2', 'stats': {'srd': 'wolf'},
                       'presence': 'A wolf (see SRD) waits in the mist on the far side of the bridge.'}}
    encounters = {'bridge_wolf': {'location': '2', 'people': ['wolf'], 'awareness': 'ambush',
                                  'starts_combat': True,
                                  'trigger': {'on': 'enter', 'src': 'When a character steps onto the planks, the wolf attacks.'}}}
    return {'book': {'start': '1'}, 'people': people, 'encounters': encounters, 'locations': {
        '1': {'name': '1. Mountain Foot',
              'connections': [{'to': '2', 'src': 'The crack opens into the gallery beyond (area 2).'}]},
        '2': gallery,
        '3': {'name': '3. The Summit',
              'connections': [{'to': '2', 'src': 'The gallery lies below (area 2).'}]}}}


class Places(unittest.TestCase):
    def setUp(self):
        warnings.simplefilter('ignore')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'kit.sqlite'
        kit_adventure.import_adventure(self.db, text=BOOK)
        self.index, self.text = kit_adventure._load(self.db)
        plan, _index, _text = kit_map_prep.load_plan(self.db)
        result = None
        for batch in plan['batches']:
            result = kit_map_prep.submit(self.db, batch['id'], _fragment(self.text))
            if result.get('stage') == 'map_accepted' and result.get('batches_done') == len(plan['batches']):
                break
        self.assertEqual(result['stage'], 'map_accepted', result)

    def room(self):
        chosen = kit_adventure.choose_start(self.db, '2')
        return json.loads(Path(chosen['room']).read_text(encoding='utf-8')), chosen['room']

    def test_each_place_is_its_own_area_with_its_own_read_aloud(self):
        room, _ = self.room()
        inside = [k for k, a in room['areas'].items() if not a.get('outside')]
        self.assertEqual(inside, ['here', 'bridge', 'door', 'stair'])
        by_area = {}
        for fact in room['facts'].values():
            if fact['visible']:
                by_area.setdefault(fact['area'], []).append(fact['text'])
        self.assertIn('Old lamps hang from iron hooks.', by_area['here'])
        self.assertIn('A rope bridge sways over a black drop.', by_area['bridge'])
        self.assertIn('The door swings open on its own, and warm air rolls out to meet you.', by_area['door'])
        self.assertNotIn('The door swings open on its own, and warm air rolls out to meet you.', by_area['here'])
        # The cap is per place: the stair's nine lines are all kept beside the rest.
        self.assertIn('Light falls in a bright square onto the last step.', by_area['stair'])

    def test_each_place_keeps_its_own_check(self):
        room, _ = self.room()
        hidden = {f['text']: f['area'] for f in room['facts'].values() if not f['visible']}
        bridge = next(t for t in hidden if 'DC 11' in t)
        stair = next(t for t in hidden if 'DC 12' in t)
        self.assertEqual((hidden[bridge], hidden[stair]), ('bridge', 'stair'))

    def test_places_join_in_order_and_the_way_on_leaves_from_the_last(self):
        room, _ = self.room()
        ways = {k: e['areas'] for k, e in room['exits'].items()}
        self.assertEqual(ways['way_bridge'], ['here', 'bridge'])
        self.assertEqual(ways['way_door'], ['bridge', 'door'])
        self.assertEqual(ways['way_stair'], ['door', 'stair'])
        self.assertEqual(ways['way_book_3'][0], 'stair', ways)

    def test_a_creature_in_a_place_waits_and_springs_there(self):
        room, _ = self.room()
        self.assertEqual(room['actors']['wolf']['location'], 'bridge')
        trigger = next(t for t in room['triggers'] if t['id'] == 'bridge_wolf')
        self.assertEqual(trigger['on'], {'enter': 'bridge'})
        held = {room['facts'][k]['text'] for k in trigger.get('reveals') or ()}
        self.assertIn('The wolf bounds out of the mist with its teeth bared.', held)
        shown = {f['text'] for f in room['facts'].values() if f['visible']}
        self.assertIn('Light falls in a bright square onto the last step.', shown,
                      'the trigger holds back its own place only, not the places after it')

    def test_a_map_way_the_indexer_missed_is_added(self):
        self.assertNotIn('book-3', [c['to'] for c in self.index['locations']['book-2']['connections']],
                         'precondition: the index does not read "goes on at the peak" as a way')
        room, _ = self.room()
        self.assertIn('way_book_3', room['exits'])

    def test_the_draft_validates_against_the_same_map(self):
        mapped = kit_module_map.load_for(self.db, self.index['sha256'])['locations']['book-2']
        draft, sidecar = kit_adventure.draft_room(self.db, 'book-2', self.index, self.text, mapped=mapped)
        self.assertEqual(kit_adventure.validate(draft, sidecar, self.index, self.text, db=self.db), [])

    def test_the_player_hears_only_the_place_they_stand_in(self):
        _, path = self.room()
        opened = start_session(self.db, str(SHEET), room=path, manifests=True)
        heard = opened.get('spoken') or ' '.join(opened.get('player_hears') or ())
        self.assertIn('Old lamps hang from iron hooks.', heard)
        self.assertNotIn('rope bridge', heard)
        self.assertNotIn('swings open', heard)

    def test_a_place_must_sit_inside_its_location(self):
        problems = kit_module_map.place_problems(
            {'locations': {'book-2': {'places': [{'id': 'x', 'from': _q(self.text, '3. The Summit')}]}}},
            self.index['locations'])
        self.assertTrue(any('not inside' in p for p in problems), problems)
        problems = kit_module_map.place_problems(
            {'locations': {'book-2': {'places': [{'id': 'x', 'from': _q(self.text, 'Trial 2: The Painted Door'),
                                             'joins': ['stair']}]}}}, self.index['locations'])
        self.assertTrue(any('joins' in p for p in problems), problems)


class BookOrder(unittest.TestCase):
    def test_ten_or_more_lines_arrive_in_book_order(self):
        facts = {f'seen_{n}': {'area': 'here', 'visible': True, 'text': str(n)} for n in range(1, 13)}
        source = {'facts': dict(sorted(facts.items())), 'exits': {}}  # stored sources are key-sorted
        state = {'area': 'here', 'known_facts': [], 'known_exits': [], 'room': {}}
        Runtime._observe(state, source)
        self.assertEqual(state['known_facts'], [f'seen_{n}' for n in range(1, 13)])
        self.assertEqual(sorted(['seen_10', 'seen_2'], key=fact_order), ['seen_2', 'seen_10'])


if __name__ == '__main__':
    unittest.main()
