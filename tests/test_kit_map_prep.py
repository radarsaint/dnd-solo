"""Module Map prep (runtime/kit_map_prep.py): map-plan / map-submit / map-status.

Fixtures are ORIGINAL synthetic adventures written for these tests (no published text):
a four-area keyed book and a small book whose places have unnumbered headings."""
import json
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runtime import kit_adventure, kit_map_prep  # noqa: E402
from runtime.kit_agent import hidden_fact_words, speakable_texts  # noqa: E402

KEYED = """The Kettle Bridge
A short test adventure for one character.
Adventure Background
The toll collector Mira Sallow has hidden the town’s stolen bell in the old cistern. She wants the reward money for herself.
Adventure Hook
The mayor offers 20 gp for the bell. The adventure begins when the characters reach the bridge gate (area 1).
1. Bridge Gate
> A narrow stone bridge crosses a fast stream. A woman in a grey coat leans on the
> toll post and watches you come.
Mira Sallow (commoner, see SRD) collects the toll. She wants the stranger to pay two copper and move along before anyone asks about the bell.
A rusty grate in the bridge floor hides a ladder down to the cistern. It is a secret door: a character who searches the floor finds it with a successful DC 13 Wisdom (Perception) check.
The ladder below the grate drops to area 3. The road beyond the gate leads to area 2.
2. Market Lane
> Empty stalls line a muddy lane. A dog barks somewhere out of sight.
Two thugs (see SRD) lounge behind a stall. If the characters ask about the bell, the thugs attack.
The lane leads back to the bridge gate (area 1).
3. Old Cistern
> Black water fills a vaulted chamber. Something bronze glints under the surface.
A giant rat (see SRD) hides in a drain. If a character wades into the water, the rat attacks.
The bell lies under the water. The ladder climbs to area 1.
4. Mayor’s Office
> A cramped office smells of ink and old wax.
The mayor waits here with the reward. Nothing leads from here but the door to area 2.
The office door opens onto the market lane (area 2).
"""

UNNUMBERED = """The Quiet Mill
A short test adventure with places named by headings only.
The Story So Far
The miller Tobyn Reed hid a stolen ledger under the millstone, and the town has blamed his apprentice for the theft.
Running the Adventure
The characters arrive at the green, and from there they can walk anywhere in the village.
The Village Green
A wide green slopes down to the river, crowded with carts and loud with an argument about the theft.
From the green, the characters can reach the mill and the river ford in a few minutes.
The Old Mill
The wheel turns slowly and flour dust hangs in the air of the grinding room.
Tobyn Reed (commoner, see SRD) works the stones. He wants the ledger to stay hidden until the fair is over.
The mill door leads back to the green.
The River Ford
Cold water runs over flat stones where the road crosses the river.
The road leads back to the green.
"""

OPEN_FRAGMENT = {
    'book': {'start': '1', 'situation': 'A toll collector hides a stolen bell for the reward.'},
    'locations': {'1': {
        'name': '1. Bridge Gate',
        'connections': [
            {'to': '2', 'src': 'The road beyond the gate leads to area 2.'},
            {'to': '3', 'secret': True, 'found_by': 'grate', 'src': 'The ladder below the grate drops to area 3.'}],
        'scene': {'hooks': [{'by': 'mira', 'text': 'She asks the stranger for two copper to cross.'}]}}},
    'people': {'Mira Sallow': {
        'location': '1', 'presence': 'Mira Sallow (commoner, see SRD) collects the toll.',
        'stats': {'srd': 'commoner'},
        'wants': 'She wants the stranger to pay two copper and move along before anyone asks about the bell.',
        'goal_now': 'Keep strangers away from the cistern.', 'attitude': 'indifferent',
        'knows': ['bell_hidden']}},
    'clues': {
        'grate': {'truth': 'A rusty grate in the bridge floor hides a ladder down to the cistern.',
                  'found_at': [{'location': '1', 'how': 'search', 'skills': ['Wisdom (Perception)'], 'dc': 13}]},
        'bell_hidden': {'truth': 'has hidden the town’s stolen bell in the old cistern'}},
}


def _run(*args):
    proc = subprocess.run([sys.executable, '-m', 'runtime.kit_agent', 'adventure'] + [str(a) for a in args],
                          cwd=str(ROOT), capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout or '{}')


class Base(unittest.TestCase):
    TEXT = KEYED

    def setUp(self):
        warnings.simplefilter('ignore')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'kit.sqlite'
        kit_adventure.import_adventure(self.db, text=self.TEXT)
        # small batches so a short fixture still has several
        for name, value in (('OPENING_MIN', 300), ('OPENING_MAX', 900), ('FRONT_MAX', 700), ('BATCH_MAX', 700)):
            old = getattr(kit_map_prep, name)
            setattr(kit_map_prep, name, value)
            self.addCleanup(setattr, kit_map_prep, name, old)

    def index(self):
        return json.loads((kit_adventure.folder_for(self.db) / 'index.json').read_text(encoding='utf-8'))


class Plan(Base):
    def test_batches_cover_every_character_once_and_open_first(self):
        plan, _index, text = kit_map_prep.load_plan(self.db)
        covered = sorted((a, b) for batch in plan['batches'] for a, b in batch['ranges'])
        self.assertEqual(plan['batches'][0]['id'], 'open')
        self.assertEqual(covered[0][0], 0)
        self.assertEqual(covered[-1][1], len(text))
        for (a1, b1), (a2, b2) in zip(covered, covered[1:]):
            self.assertEqual(b1, a2, 'no gap and no overlap between batches')
        opening = plan['batches'][0]
        self.assertIn('book-1', opening['locations'], 'the opening holds the start the book names')
        self.assertEqual(plan['start_guess'], 'book-1')

    def test_plan_reply_carries_the_next_batch_text_and_instructions(self):
        view = kit_map_prep.plan_view(self.db)
        self.assertEqual(view['next_batch'], 'open')
        self.assertIn('1. Bridge Gate', view['batch']['text'])
        self.assertTrue(view['how'] and view['example'])
        other = kit_map_prep.plan_view(self.db, batch=view['batches'][-1]['id'])
        self.assertEqual(other['batch']['id'], view['batches'][-1]['id'])


class Submit(Base):
    def test_opening_fragment_merges_with_offsets_filled_and_ids_slugged(self):
        result = kit_map_prep.submit(self.db, 'open', OPEN_FRAGMENT)
        self.assertEqual(result['stage'], 'map_accepted', result)
        mp = json.loads((kit_adventure.folder_for(self.db) / 'map.json').read_text(encoding='utf-8'))
        _plan, _index, text = kit_map_prep.load_plan(self.db)
        person = mp['people']['mira_sallow']
        self.assertEqual(person['location'], 'book-1')
        span = person['presence']
        self.assertEqual(text[span['offset']:span['offset'] + len(span['quote'])], span['quote'])
        self.assertEqual(person['wants'].get('src', {}).get('offset') is not None, True, 'a book sentence is Sourced')
        self.assertEqual(person['goal_now']['basis'], 'interpretation', 'the host reading is marked')
        self.assertEqual(person['goal_now']['from'][0], span, 'and grounded on the presence quote')
        clue = mp['clues']['grate']
        self.assertEqual(clue['found_at'][0]['skills'], ['perception'])
        self.assertEqual(clue['found_at'][0]['dc']['value'], 13)
        self.assertEqual(clue['reveals_connection'], {'from': 'book-1', 'to': 'book-3'}, 'found_by implies it')
        self.assertEqual(mp['clues']['bell_hidden']['known_by'], {'mira_sallow': 'knows'}, 'knows implies known_by')
        self.assertEqual(mp['book']['start'], 'book-1')
        self.assertFalse(result['can_play'], 'neighbours of the start are not mapped yet')
        self.assertTrue(any('book-2' in row for row in result['pending_refs']))

    def test_a_findable_clue_without_learned_text_is_noted(self):
        # truth quotes the book's DM prose; a found clue without learned_text is spoken in it.
        result = kit_map_prep.submit(self.db, 'open', OPEN_FRAGMENT)
        notes = '\n'.join(result.get('notes') or ())
        self.assertIn('clues.grate.learned_text', notes)
        self.assertNotIn('clues.bell_hidden.learned_text', notes, 'not findable: nothing is spoken')

    def test_a_findable_clue_with_learned_text_is_not_noted(self):
        fragment = json.loads(json.dumps(OPEN_FRAGMENT))
        fragment['clues']['grate']['learned_text'] = 'Under your boot, a rusty grate covers a ladder going down.'
        result = kit_map_prep.submit(self.db, 'open', fragment)
        self.assertEqual(result['stage'], 'map_accepted', result)
        self.assertNotIn('clues.grate.learned_text', '\n'.join(result.get('notes') or ()))

    def test_quotes_forgive_marks_quotes_dashes_and_line_breaks(self):
        fragment = {'book': {'start': '1'}, 'locations': {'1': {
            'name': '1. Bridge Gate',
            'connections': [{'to': '2', 'src': 'The road beyond the gate leads to area 2.'}],
            'situation': {'text': 'A woman watches the bridge.',
                          'from': ['A narrow stone bridge crosses a fast stream. A woman in a grey coat leans on the toll post']}}},
            'clues': {'bell': {'truth': "has hidden the town's stolen bell in the old cistern"}}}
        result = kit_map_prep.submit(self.db, 'open', fragment)
        self.assertEqual(result['stage'], 'map_accepted', result)
        mp = json.loads((kit_adventure.folder_for(self.db) / 'map.json').read_text(encoding='utf-8'))
        quote = mp['locations']['book-1']['situation']['from'][0]['quote']
        self.assertIn('\n> ', quote, 'the exact source words, read-aloud marks included')
        self.assertIn('’', mp['clues']['bell']['truth']['src']['quote'])

    def test_problems_name_the_field_and_nothing_merges(self):
        fragment = json.loads(json.dumps(OPEN_FRAGMENT))
        fragment['people']['Mira Sallow']['presence'] = 'Mira Sallow juggles torches on the bridge.'
        fragment['people']['Mira Sallow']['stats'] = {'srd': 'toll goblin'}
        fragment['clues']['grate']['found_at'][0]['dc'] = 15
        fragment['encounters'] = {'x': {'people': ['mira'], 'trigger': {'on': 'sometimes'}}}
        result = kit_map_prep.submit(self.db, 'open', fragment)
        self.assertEqual(result['stage'], 'map_rejected')
        joined = '\n'.join(result['problems'])
        self.assertIn('people.Mira Sallow.presence: quote not found in the book', joined)
        self.assertIn('clues.grate.found_at[0].dc: DC 15 is not stated', joined)
        self.assertIn('encounters.x.location', joined)
        self.assertIn('encounters.x.trigger', joined)
        self.assertFalse((kit_adventure.folder_for(self.db) / 'map.json').exists())

    def test_hidden_person_needs_an_encounter_that_wakes_them(self):
        plan, _index, _text = kit_map_prep.load_plan(self.db)
        bid = kit_map_prep._batch_of_location(plan, self.index(), 'book-3')
        fragment = {'locations': {'3': {'name': '3. Old Cistern', 'connections': [
            {'to': '1', 'src': 'The ladder climbs to area 1.'}]}},
            'people': {'rat': {'location': '3', 'hidden': True, 'presence': 'A giant rat (see SRD) hides in a drain.',
                               'stats': {'srd': 'giant rat'}}}}
        result = kit_map_prep.submit(self.db, bid, fragment)
        self.assertEqual(result['stage'], 'map_rejected')
        self.assertTrue(any(p.startswith('people.rat: hidden, but no encounter wakes them') for p in result['problems']))
        fragment['encounters'] = {'rat_bites': {'people': ['rat'], 'awareness': 'ambush', 'trigger': {
            'on': 'disturb', 'nouns': ['water'], 'src': 'If a character wades into the water, the rat attacks.'}}}
        self.assertEqual(kit_map_prep.submit(self.db, bid, fragment)['stage'], 'map_accepted')

    def test_play_ready_after_the_start_and_its_neighbours_then_start_comes_from_the_map(self):
        self.assertEqual(kit_map_prep.submit(self.db, 'open', OPEN_FRAGMENT)['stage'], 'map_accepted')
        plan, index, _text = kit_map_prep.load_plan(self.db)
        for loc, name, conn in (('2', '2. Market Lane', 'The lane leads back to the bridge gate (area 1).'),
                                ('3', '3. Old Cistern', 'The ladder climbs to area 1.')):
            bid = kit_map_prep._batch_of_location(plan, index, 'book-' + loc)
            frag = {'locations': {loc: {'name': name, 'connections': [{'to': '1', 'src': conn}]}}}
            mp = json.loads((kit_adventure.folder_for(self.db) / 'map.json').read_text(encoding='utf-8'))
            old = kit_map_prep._read(kit_adventure.folder_for(self.db) / 'map_batches' / ('%s.json' % bid)) or {}
            for section, entries in old.items():
                frag.setdefault(section, {})
                if isinstance(entries, dict):
                    for key, value in entries.items():
                        frag[section].setdefault(key, value)
            result = kit_map_prep.submit(self.db, bid, frag)
            self.assertEqual(result['stage'], 'map_accepted', result)
        status = kit_map_prep.status(self.db)
        self.assertTrue(status['can_play'], status)
        self.assertIn('--start 1', status['start_command'])
        index = self.index()
        self.assertEqual(index['start'], 'book-1', 'the Map start is the book start')
        exits = {c['to']: c['secret'] for c in index['locations']['book-1']['connections']}
        self.assertEqual(exits, {'book-2': False, 'book-3': True}, "the Map's checked exits, secret flag kept")
        compiled = kit_adventure.choose_start(self.db, '1')
        room = json.loads(Path(compiled['room']).read_text(encoding='utf-8'))
        self.assertTrue(room['exits']['way_book_3']['secret'])
        # the engine's loader has the Map: the start room is projected, the NPC wants something
        engine = kit_adventure.folder_for(self.db) / 'module_map.json'
        self.assertTrue(engine.is_file(), result.get('engine_map'))
        self.assertEqual(room.get('_module_map', {}).get('location'), 'book-1')
        self.assertIn('pay two copper', room['actors']['mira_sallow']['motive'])

    def test_a_later_batch_may_extend_an_entry_and_pending_refs_resolve(self):
        self.assertEqual(kit_map_prep.submit(self.db, 'open', OPEN_FRAGMENT)['stage'], 'map_accepted')
        plan, index, _text = kit_map_prep.load_plan(self.db)
        bid = kit_map_prep._batch_of_location(plan, index, 'book-3')
        frag = {'clues': {'bell_hidden': {'found_at': [{'location': '3', 'how': 'search', 'words': ['water', 'bell']}]}}}
        result = kit_map_prep.submit(self.db, bid, frag)
        self.assertEqual(result['stage'], 'map_accepted', result)
        mp = json.loads((kit_adventure.folder_for(self.db) / 'map.json').read_text(encoding='utf-8'))
        clue = mp['clues']['bell_hidden']
        self.assertEqual(clue['found_at'][0]['location'], 'book-3')
        self.assertIn('stolen bell', clue['truth']['text'], 'the truth came from the other batch')

    def test_merged_map_meets_the_schema(self):
        self.assertEqual(kit_map_prep.submit(self.db, 'open', OPEN_FRAGMENT)['stage'], 'map_accepted')
        mp = json.loads((kit_adventure.folder_for(self.db) / 'map.json').read_text(encoding='utf-8'))
        self.assertEqual(kit_map_prep.schema_problems(mp), [])

    def test_cli_round_trip(self):
        code, plan = _run('map-plan', '--db', self.db)
        self.assertEqual((code, plan['stage']), (0, 'map_plan'))
        frag = self.db.parent / 'frag.json'
        frag.write_text(json.dumps({'book': {}}), encoding='utf-8')
        code, rejected = _run('map-submit', '--db', self.db, '--batch', 'open', '--input-file', frag)
        self.assertEqual((code, rejected['stage']), (2, 'map_rejected'))
        self.assertIn('book.start', rejected['problems'][0])
        frag.write_text(json.dumps(OPEN_FRAGMENT), encoding='utf-8')
        code, accepted = _run('map-submit', '--db', self.db, '--batch', 'open', '--input-file', frag)
        self.assertEqual((code, accepted['stage']), (0, 'map_accepted'))
        code, status = _run('map-status', '--db', self.db)
        self.assertEqual((code, status['start']), (0, 'book-1'))
        self.assertIn('open', status['batches_done'])


class Unnumbered(Base):
    TEXT = UNNUMBERED

    def test_places_the_index_missed_get_heading_ids_and_compile(self):
        self.assertEqual([k for k, v in self.index()['locations'].items() if v.get('type') == 'room'], [])
        view = kit_map_prep.plan_view(self.db)
        ids = {h['id'] for h in view['batch'].get('book_headings') or ()}
        self.assertTrue({'village_green', 'old_mill', 'river_ford'} <= ids, ids)
        plan, _index, _text = kit_map_prep.load_plan(self.db)
        fragments = {}
        for heading in plan['headings']:
            if heading['id'] in ('village_green', 'old_mill', 'river_ford'):
                fragments.setdefault(kit_map_prep._batch_of_offset(plan, heading['offset']), []).append(heading['id'])
        bodies = {
            'village_green': {'name': 'The Village Green', 'connections': [
                {'to': 'The Old Mill', 'src': 'From the green, the characters can reach the mill and the river ford in a few minutes.'},
                {'to': 'river_ford', 'src': 'From the green, the characters can reach the mill and the river ford in a few minutes.'}]},
            'old_mill': {'name': 'The Old Mill', 'connections': [{'to': 'village_green', 'src': 'The mill door leads back to the green.'}]},
            'river_ford': {'name': 'The River Ford', 'connections': [{'to': 'the_village_green', 'src': 'The road leads back to the green.'}]}}
        order = [b['id'] for b in plan['batches'] if b['id'] in fragments]
        for bid in order:
            frag = {'locations': {lid: bodies[lid] for lid in fragments[bid]}}
            if bid == 'open' or 'village_green' in fragments[bid]:
                frag['book'] = {'start': 'village_green'}
            result = kit_map_prep.submit(self.db, bid, frag)
            self.assertEqual(result['stage'], 'map_accepted', result)
        status = kit_map_prep.status(self.db)
        self.assertTrue(status['can_play'], status)
        index = self.index()
        self.assertEqual(index['start'], 'village_green')
        self.assertTrue({'old_mill', 'river_ford', 'village_green'} <= set(index['locations']))
        green = index['locations']['village_green']
        self.assertTrue(UNNUMBERED[green['body'][0]:green['body'][1]].startswith('A wide green'))
        # (compiled directly to check the neighbours; test_kit_map_opening starts such a place)
        compiled = kit_adventure.compile_location(self.db, 'village_green', neighbours=True)
        room = json.loads(Path(compiled['room']).read_text(encoding='utf-8'))
        self.assertEqual(sorted(room['exits']), ['way_old_mill', 'way_river_ford'])
        self.assertTrue(kit_adventure.room_file(self.db, 'old_mill').is_file(), 'neighbours compile too')


class Speakable(unittest.TestCase):
    """An NPC in plain view may say what she wants and openly knows; her secrets stay fenced."""

    WANT = 'Mira desperately wants someone finding her missing twin brother Kael before midsummer.'
    SECRET = 'Mira secretly sold brass ferry keys to river smugglers last winter.'
    OPEN = 'Ferry crossings stop entirely after dusk each evening.'
    SOURCE = {
        'actors': {'mira': {'name': 'Mira', 'location': 'here', 'status': 'alive', 'motive': WANT,
                            'knowledge': [OPEN], 'secrets': [SECRET]}},
        'facts': {'dm_1': {'area': 'here', 'visible': False, 'text': WANT},
                  'dm_2': {'area': 'here', 'visible': False, 'text': SECRET},
                  'dm_3': {'area': 'here', 'visible': False, 'text': OPEN}},
        'story': {'here': {'hooks': [{'id': 'h', 'by': 'mira', 'text': 'Asks the stranger to search the river path.'}]}}}

    def test_own_want_and_open_knowledge_are_not_hidden_runs_but_secrets_are(self):
        runs = hidden_fact_words(self.SOURCE, {'area': 'here', 'actors': {}})
        self.assertFalse([r for r in runs if 'twin brother' in r or 'ferry crossings' in r], runs)
        self.assertIn('secretly sold brass', runs)

    def test_absent_or_hidden_speaker_does_not_unlock_anything(self):
        runs = hidden_fact_words(self.SOURCE, {'area': 'here', 'actors': {'mira': {'status': 'hidden'}}})
        self.assertTrue([r for r in runs if 'twin brother' in r])
        self.assertEqual(speakable_texts(self.SOURCE, {'area': 'elsewhere', 'actors': {}}), [])

    def test_hook_text_is_speakable_by_its_speaker(self):
        texts = speakable_texts(self.SOURCE, {'area': 'here', 'actors': {}})
        self.assertIn('Asks the stranger to search the river path.', texts)


if __name__ == '__main__':
    unittest.main()
