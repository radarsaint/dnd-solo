"""A book whose Module Map is play-ready opens at the Map's start, even with no boxed read-aloud.

The fixture is an ORIGINAL synthetic adventure written for this test (no published text). Like a
web export, it boxes no read-aloud anywhere: the start place is plain DM prose. The opening
screen accepts that Map place, the host narrates the opening from the place's DM description
and the Map, and front matter is never offered as a start (kit_skim.host_opens, map_start).
"""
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
from runtime.kit_agent import start_session  # noqa: E402

SHEET = ROOT / 'tests' / 'fixtures' / 'characters' / 'nik.json'

UNBOXED = """The Lantern Ferry
A short test adventure for one character. It has no boxed read-aloud text.
Adventure Background
The ferry keeper Osric Venn owes money to river smugglers, and he will not cross the river after dark.
Running the Adventure
Play begins when the characters reach the ferry landing at dusk.
Ferry Landing
A wooden jetty juts into a slow brown river. Lanterns hang from posts along its length, and a flat ferry is tied to the last post.
Osric Venn (commoner, see SRD) sits on an upturned crate mending a net. He wants a fare of three silver from anyone who crosses, paid before the rope is untied.
A narrow path climbs from the jetty to the toll house.
Toll House
A squat stone hut with one shuttered window looks down on the landing.
The path leads back down to the ferry landing.
"""

MAP = {
    'book': {'start': 'ferry_landing'},
    'locations': {
        'ferry_landing': {
            'name': 'Ferry Landing',
            'connections': [{'to': 'toll_house', 'src': 'A narrow path climbs from the jetty to the toll house.'}],
            'scene': {'about': 'A ferry keeper who wants his fare before dark.',
                      'hooks': [{'by': 'osric', 'text': 'He names his fare and asks to be paid before he unties the rope.'}]}},
        'toll_house': {
            'name': 'Toll House',
            'connections': [{'to': 'ferry_landing', 'src': 'The path leads back down to the ferry landing.'}]}},
    'people': {'osric': {
        'name': 'Osric Venn', 'location': 'ferry_landing',
        'presence': 'Osric Venn (commoner, see SRD) sits on an upturned crate mending a net.',
        'stats': {'srd': 'commoner'},
        'wants': 'He wants a fare of three silver from anyone who crosses, paid before the rope is untied.',
        'attitude': 'indifferent'}},
}

OPENING = ('Lanterns are being lit along a wooden jetty as you come down to the river. The water is slow '
           'and brown, and a flat ferry knocks against the last post, its rope still tied. Up the bank, a '
           'squat stone hut with a shuttered window looks down on the landing.')
OPENING_2 = ('On an upturned crate near the ferry sits a weathered man with a net across his knees, working '
             'a tear closed with quick, rough fingers. He glances at the sky, then at you, and keeps mending.')


def _complete(db, turn_id, output):
    path = Path(db).parent / 'o.json'
    path.write_text(json.dumps(output), encoding='utf-8')
    proc = subprocess.run([sys.executable, '-m', 'runtime.kit_agent', 'complete', '--db', str(db),
                           '--turn-id', turn_id, '--input-file', str(path)],
                          cwd=str(ROOT), capture_output=True, text=True)
    return json.loads(proc.stdout or proc.stderr or '{}')


def _opening_output(packet):
    decision = {
        'goal': 'story_enjoyment',
        'appraisal': {'label': 'interest', 'intensity': 1, 'cause': 'A newcomer reaches the ferry at dusk.',
                      'goal_effect': 'advances', 'target': 'scene'},
        'memory_refs': [],
        'improv_read': {'story_anchor': 'scene', 'story_basis': 'scene_state', 'actor_ref': 'none',
                        'actor_basis': 'none', 'kit_choice': 'Open on the landing and the man by the ferry.'},
        'move': 'world_description',
        'public_brief': {'tactic': 'Let the landing carry the arrival.', 'reply_to': 'none', 'scope': 'feature',
                         'kit_focus': 'The jetty, the ferry, the man mending a net.', 'callback': 'none',
                         'mirror': 'steady energy, standard, dry humor: meet the even pace and let it land.',
                         'npc_notice': 'none'},
        'focus_actor': 'none', 'table_presence': 'present', 'tone': 'curious',
        'player_note': {'note': 'none', 'evidence_turns': [], 'replaces': 'none'},
        'player_mood': {'read': 'neutral', 'cue': 'none'},
        'turn_mode': 'description',
    }
    performance = {'segments': [
        {'speaker': 'Narrator', 'text': OPENING, 'reacts_to': 'none'},
        {'speaker': 'Narrator', 'text': OPENING_2, 'reacts_to': 'none'},
        {'speaker': 'Kit', 'text': 'What do you do?', 'reacts_to': 'Lanterns are being lit'}]}
    return {'decision': decision, 'performance': performance,
            'manifest': {'session': packet['session_manifest']['hash'], 'room': packet['room_manifest']['hash']}}


class MapOpening(unittest.TestCase):
    def setUp(self):
        warnings.simplefilter('ignore')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'kit.sqlite'
        kit_adventure.import_adventure(self.db, text=UNBOXED)
        plan, _index, _text = kit_map_prep.load_plan(self.db)
        self.assertEqual([b['id'] for b in plan['batches']], ['open'], 'the small book is one batch')
        result = kit_map_prep.submit(self.db, 'open', MAP)
        self.assertEqual(result['stage'], 'map_accepted', result)
        self.assertTrue(result['can_play'], result)

    def test_a_map_start_with_no_read_aloud_opens_and_the_host_narrates_it(self):
        chosen = kit_adventure.choose_start(self.db, 'ferry_landing')
        self.assertNotEqual(chosen.get('stage'), 'pick_start', chosen)
        room = json.loads(Path(chosen['room']).read_text(encoding='utf-8'))
        self.assertFalse(room['_module_map']['read_aloud'], 'the book boxes nothing here')
        opened = start_session(self.db, str(SHEET), room=chosen['room'], manifests=True)
        self.assertEqual(opened['stage'], 'started', opened)
        self.assertEqual(opened.get('opening_by'), 'host')
        self.assertFalse(opened['committed'], 'Python does not speak the DM prose as the opening')
        self.assertNotIn('spoken', opened)
        packet = opened['prepared']
        private = packet['input']['private']
        seen = ' '.join(private['dm_context']['player_perceivable']['known_facts_here'])
        self.assertIn('wooden jetty', seen, 'the host gets what the character perceives')
        osric = packet['room_manifest']['body']['dm_only']['actors']['osric']
        self.assertIn('three silver', osric['motive'], 'and who is here and what they want')
        self.assertTrue(private['story_brief']['hooks'], 'and the hook they raise')
        done = _complete(self.db, opened['turn_id'], _opening_output(packet))
        self.assertTrue(done.get('spoken'), done)
        self.assertIn('Lanterns are being lit', done['spoken'])
        self.assertNotIn('see SRD', done['spoken'])

    def test_front_matter_is_never_offered_as_a_start(self):
        for token in ('Adventure Background', 'The Lantern Ferry', 'Running the Adventure'):
            picked = kit_adventure.choose_start(self.db, token)
            self.assertEqual(picked['stage'], 'pick_start', (token, picked))
            self.assertEqual([p['pick'] for p in picked['places']], ['ferry_landing'], token)
            self.assertIn('Ferry Landing', picked['table_line'])
        by_name = kit_adventure.choose_start(self.db, 'The Ferry Landing')
        self.assertTrue(by_name.get('room'), 'a Map place can be named by its name')

    def test_a_cached_prepare_with_a_ready_map_points_at_its_start(self):
        from runtime import kit_prep
        ready = kit_prep.map_route(self.db)
        self.assertEqual(ready['map_state'], 'ready', ready)
        self.assertIn('--start ferry_landing', ready['start_command'])
        self.assertNotIn('skim', ready['next'].replace('no skim', ''))

    def test_kit_says_she_is_reading_the_book_until_the_map_is_ready(self):
        from runtime import kit_prep, kit_skim
        ready = kit_prep.map_route(self.db)
        self.assertEqual(kit_prep.landing_line(ready), kit_skim.LANDING)
        for state in ('not_started', 'partial'):
            line = kit_prep.landing_line({'map_state': state})
            self.assertIn('read through this', line)
            self.assertIn("who you're playing", line)
        legacy = {'map_state': 'not_started', 'legacy_start': True}
        self.assertEqual(kit_prep.landing_line(legacy), kit_skim.LANDING)

    def test_a_cold_prepare_says_kit_is_reading(self):
        from runtime import kit_prep
        pdf = ROOT / 'tests' / 'fixtures' / 'books' / 'book_a_millrace_hollow.pdf'
        with tempfile.TemporaryDirectory() as tmp:
            out = kit_prep.prepare(Path(tmp) / 'kit.sqlite', pdf, reader='stdlib', root=Path(tmp) / 'cache')
        self.assertEqual(out['map_state'], 'not_started', out)
        self.assertIn('read through this', out['table_line'])

    def test_cli_start_command_from_the_map_opens(self):
        command = kit_map_prep.status(self.db)['start_command'].replace('<sheet.json>', str(SHEET)).split()
        proc = subprocess.run([sys.executable] + command[1:], cwd=str(ROOT), capture_output=True, text=True)
        opened = json.loads(proc.stdout)
        self.assertEqual((opened['stage'], opened.get('opening_by')), ('started', 'host'), opened)


class BoxedMapOpening(unittest.TestCase):
    """A Map place whose book boxes read-aloud keeps the book's own words as its opening."""

    def test_boxed_start_is_spoken_from_the_book(self):
        from test_kit_map_prep import KEYED, OPEN_FRAGMENT
        warnings.simplefilter('ignore')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = Path(temp.name) / 'kit.sqlite'
        kit_adventure.import_adventure(db, text=KEYED)
        self.assertEqual(kit_map_prep.submit(db, 'open', OPEN_FRAGMENT)['stage'], 'map_accepted')
        chosen = kit_adventure.choose_start(db, '1')
        room = json.loads(Path(chosen['room']).read_text(encoding='utf-8'))
        self.assertTrue(room['_module_map']['read_aloud'])
        opened = start_session(db, str(SHEET), room=chosen['room'], manifests=True)
        self.assertTrue(opened['committed'], opened)
        self.assertIn('narrow stone bridge', opened['spoken'])


if __name__ == '__main__':
    unittest.main()
