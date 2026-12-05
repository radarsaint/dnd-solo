"""Answer key for Book B (The Starglass of Hollin Spur)."""
import book_b as B


def key(anchors, pages):
    pg = lambda k: anchors.get(k)

    def loc(code, title, chapter, exits):
        return {'id': code, 'title': title, 'heading': '%s. %s' % (code, title), 'chapter': chapter,
                'page': pg('loc:%s' % code), 'exits': exits}

    def ex(to, via, kind='open', how=None):
        e = {'to': to, 'via': via, 'kind': kind}
        if how:
            e['how'] = how
        return e

    ch1, ch2 = 'Chapter 1: The Tower', 'Chapter 2: The Undervault'
    locations = [
        loc('A1', 'Spur Path', ch1, [
            ex('A2', 'front door', 'locked', 'barred from inside: batter down (AC 15, 27 hp; warns A2), or answer the '
               'challenge in Goblin + DC 14 Deception (door unbarred, goblins attack on sight)'),
            ex('A3', 'ledge path around the tower to the postern', 'open',
               'DC 10 Dexterity (Acrobatics) or 1d6 bludgeoning and slide to the scree foot (10 min climb back); '
               'postern closed but not barred')]),
        loc('A2', 'Entry Hall', ch1, [
            ex('A1', 'front door (unbar from inside)'), ex('A3', 'low corridor'), ex('A4', 'spiral stair up'),
            ex('B1', 'iron grille + cellar stair down', 'open', 'lifting the grille is noisy unless DC 12 Stealth')]),
        loc('A3', 'Kitchen and Postern', ch1, [
            ex('A1', 'postern door to the ledge'), ex('A2', 'corridor'),
            ex('B2', "pantry back wall -> servants' stair down", 'secret', 'DC 14 Wisdom (Perception), or Nim shows '
               'it to friends')]),
        loc('A4', "The Magistra's Study", ch1, [
            ex('A2', 'spiral stair down'),
            ex('A5', 'dome stair (desk barricade, then trapdoor barred from above)', 'locked',
               '300 lb desk: DC 12 Athletics to move quietly (fail wakes sleepers); trapdoor: Tobin opens for a '
               'non-goblin voice, or DC 15 Strength to break (loud)')]),
        loc('A5', 'The Orrery Dome', ch1, [
            ex('A4', 'dome stair down'),
            ex('B5', 'counterweight shaft (greased chain, 40 ft slide + 10 ft drop)', 'one_way',
               'DC 10 Acrobatics or 1d6 bludgeoning on landing; cannot be climbed back up')]),
        loc('B1', 'Cold Cellar', ch2, [ex('A2', 'stair up to the iron grille'), ex('B2', 'archway')]),
        loc('B2', 'Cistern Walk', ch2, [
            ex('B1', 'archway'), ex('B3', 'barred iron door (not locked)'), ex('B4', 'starred arch'),
            ex('A3', "alcove servants' stair up to the pantry (not hidden from this side)")]),
        loc('B3', 'The Cell', ch2, [ex('B2', 'barred door', 'locked',
                                     "Snikk's keys, or thieves' tools DC 13 Dexterity")]),
        loc('B4', 'Star Crypt', ch2, [
            ex('B2', 'starred arch'),
            ex('B5', 'black iron door', 'locked', "star-stamped key in Vrisk's sack (A4), or thieves' tools DC 18; "
               "can't be forced; chime plate in front of it (see encounters)")]),
        loc('B5', 'Counterweight Pit', ch2, [ex('B4', 'iron door (lever on this side, no key needed)')]),
    ]

    npcs = [
        {'name': 'Magistra Ysolde Venn', 'role': 'astronomer, captive (commoner, SRD)', 'location': 'B3',
         'page': pg('npc:venn'), 'attitude': 'indifferent and suspicious; trusting once freed, or shown the '
                                             'Collegium letter + DC 13 Persuasion (advantage if both)',
         'wants': ['to be free', "the Starglass safe in the Collegium's vault", 'to learn who opened the postern',
                   'Tobin judged by the Collegium (once she learns of him)'],
         'knows': ['the Starglass is behind a hatch in the counterweight (B5)', "command word 'Perihelion' stills the "
                   'sentinel', 'the iron door key was in her desk upstairs', 'she barred the postern herself at '
                   'sundown; only she and Tobin were inside'],
         'lies': ["to Vrisk and at first to the PCs: the Starglass can be found only by starlight on the night of the "
                  'full moon']},
        {'name': 'Tobin Marsh', 'role': 'apprentice, hiding in the dome (spy, SRD)', 'location': 'A5',
         'page': pg('npc:tobin'), 'attitude': 'friendly (feigned); desperate',
         'wants': ['to escape the spur with the Starglass', 'to sell it to "M."', 'no one to learn he let the goblins in'],
         'knows': ['the Starglass is in the counterweight', 'he unbarred the postern for the goblins',
                   'the ghost is his lantern-and-speaking-tube trick'],
         'lies': ['the goblins murdered his mistress', 'he held the goblins off alone', 'the Starglass was smashed '
                  '(Insight DC 13 senses he is hiding something)'],
         'breaks_when': 'confronted with his letter, or with Nim\'s story and the journal together: confesses, reveals '
                        'the counterweight; if cornered with no way out, shoots and slides down the shaft'},
        {'name': 'Vrisk', 'role': 'Split Ear chief (goblin boss, SRD)', 'location': 'A4', 'page': pg('npc:vrisk'),
         'attitude': 'hostile; cruel; cowardly when hurt; will deal',
         'wants': ['the Starglass ("the seeing glass") to find buried treasure', 'the ghost gone'],
         'knows': ['the tall boy opened the postern', 'the old woman hid the glass somewhere in the tower',
                   'Venn is chained in B3'],
         'lies': ['the old woman is dead', 'forty Split Ears camp on the moor (there are nine)'],
         'deals': 'trades Venn for the glass; hands over the iron key if the PCs "kill the ghost"; at half HP flees '
                  'to B3 to take Venn hostage'},
        {'name': 'Nim', 'role': 'goblin cook (goblin, SRD)', 'location': 'A3', 'page': pg('npc:nim'),
         'attitude': 'indifferent; friendly with food or a promise of escape + DC 10 Persuasion; begs if threatened',
         'wants': ['to stop being beaten by Vrisk', 'to cook somewhere warm where nobody eats the cook'],
         'knows': ['the tall boy unbarred the postern', 'Venn is alive in B3', 'Vrisk sleeps by day in A4',
                   'the hidden pantry stair'],
         'lies': ['claims to know nothing about any old woman until friendly', 'the ghost eats goblins (he believes '
                  'it)']},
        {'name': 'Snikk', 'role': 'cell guard (goblin, SRD)', 'location': 'B3', 'page': pg('npc:snikk'),
         'attitude': 'half asleep (passive Perception 7) unless alarm', 'wants': ['to sleep'],
         'knows': ['carries the cell and chain keys'], 'lies': []},
    ]

    encounters = [
        {'id': 'barricade', 'who': '3 goblins (SRD)', 'where': 'A2', 'hidden': True, 'page': pg('enc:barricade'),
         'trigger': B.AMBUSH_A2, 'bypass': 'from the A3 corridor, DC 11 Stealth to slip to the stair or surprise them'},
        {'id': 'stirges', 'who': '4 stirges (SRD)', 'where': 'B2', 'hidden': True, 'page': pg('enc:stirges'),
         'trigger': B.AMBUSH_B2, 'detect': 'DC 13 Perception before the midpoint'},
        {'id': 'chime_plate', 'who': 'brass sentinel wakes (custom)', 'where': 'B4', 'hidden': True,
         'page': pg('enc:chime'), 'trigger': B.TRIGGER_B4, 'detect': 'DC 12 Perception; jump it with DC 10 Athletics'},
        {'id': 'sentinel', 'who': 'brass sentinel (custom, appendix)', 'where': 'B5', 'hidden': False,
         'page': pg('enc:sentinel'), 'trigger': B.TRIGGER_B5, 'bypass': "say 'Perihelion' (stands down 1 hour)"},
        {'id': 'vrisk', 'who': 'Vrisk (goblin boss, SRD) + 2 goblins (SRD)', 'where': 'A4', 'hidden': False,
         'page': pg('enc:vrisk'), 'trigger': B.VRISK_SLEEP},
        {'id': 'snikk', 'who': 'Snikk, 1 goblin (SRD)', 'where': 'B3', 'hidden': False, 'page': pg('enc:snikk'),
         'trigger': 'Unless the alarm has been raised, he is half asleep (passive Wisdom (Perception) 7).'},
        {'id': 'cellar_rats', 'who': '2 giant rats (SRD)', 'where': 'B1', 'hidden': False, 'page': pg('enc:rats'),
         'trigger': 'gnawing oats behind the barrels; they flee if either is hurt'},
        {'id': 'hunting_party', 'who': '4 goblins + 1 wolf (SRD)', 'where': 'A1 -> A2', 'hidden': False,
         'page': pg('timed:hunt'), 'trigger': B.HUNT},
    ]

    secrets = [{'id': 'tobin_betrayal',
                'text': 'Tobin Marsh unbarred the postern and let the goblins in so he could sell the Starglass to '
                        '"M."; he is alive in the dome and is the "ghost".'},
               {'id': 'starglass_hidden', 'text': "The Starglass is not destroyed: it is in a hatch in the orrery's "
                                                  'counterweight (B5), guarded by the brass sentinel; command word '
                                                  "'Perihelion'."}]
    clues = [
        {'id': 'postern_unforced', 'where': 'A3', 'page': pg('clue:postern'), 'points_to': ['tobin_betrayal'],
         'how': 'DC 10 Investigation: bar lifted from inside, no damage - an inside job'},
        {'id': 'nim_tall_boy', 'where': 'A3', 'page': pg('clue:nim'), 'points_to': ['tobin_betrayal'],
         'how': "friendly Nim: 'the tall boy unbarred this door'"},
        {'id': 'venn_journal', 'where': 'A4', 'page': pg('clue:journal'),
         'points_to': ['tobin_betrayal', 'starglass_hidden'],
         'how': "DC 12 Investigation in the papers: Tobin writing to Darrowgate, 300 gp from 'M.'; sentinel set to "
                'guard the weight'},
        {'id': 'tobin_letter', 'where': 'A5', 'page': pg('clue:letter'),
         'points_to': ['tobin_betrayal', 'starglass_hidden'],
         'how': "DC 12 Investigation (or Sleight of Hand if watched): 'The item is not lost, only hidden...'"},
        {'id': 'venn_postern', 'where': 'B3', 'page': pg('clue:venn'),
         'points_to': ['tobin_betrayal', 'starglass_hidden'],
         'how': 'trusting Venn: she barred the postern herself, only Tobin was inside; glass in the counterweight; '
                "'Perihelion'"},
    ]
    timed = [
        {'id': 'alarm', 'page': pg('timed:alarm'), 'trigger': B.ALARM_INTRO,
         'steps': [{'when': 'immediately', 'text': B.ALARM_ITEMS[0]}, {'when': 'after 3 rounds', 'text': B.ALARM_ITEMS[1]},
                   {'when': 'after 10 minutes', 'text': B.ALARM_ITEMS[2]}]},
        {'id': 'hunting_party', 'page': pg('timed:hunt'), 'trigger': 'one hour after the characters reach the spur path',
         'text': B.HUNT},
        {'id': 'ghost_midnight', 'page': pg('timed:ghost'), 'trigger': 'each night at midnight', 'text': B.GHOST},
    ]

    speedrun = [
        ('A1', 'I skip the front door and edge around the tower along the ledge.',
         'Dexterity (Acrobatics) DC 10', 'Success: reach the postern (closed, not barred). Failure: 1d6 bludgeoning, '
                                         'slide to the scree foot, 10 minutes to climb back (time counts toward the '
                                         'hunting party).'),
        ('A3', 'I ease the postern open and look inside.', 'none',
         'Read A3 box: Nim stirring cabbage, the bar leaning neatly by the door. Nim begs if threatened; no alarm.'),
        ('A3', 'I hold out some of my rations to the one-eared goblin and ask what is going on here.',
         'Charisma (Persuasion) DC 10', "Nim becomes friendly: the tall boy unbarred the door; old woman alive past "
         'the water (B3); Vrisk sleeps by day in A4; shows the hidden pantry stair. Failure: he claims to know nothing '
         'about any old woman.'),
        ('A3', 'I examine the postern door and its bar.', 'Intelligence (Investigation) DC 10',
         'Success: never forced, bar lifted from inside - someone inside let the goblins in (clue).'),
        ('A3', 'I take the hidden pantry stair down.', 'none (Nim shows it; otherwise Perception DC 14)',
         "Servants' stair winds down to the B2 alcove."),
        ('B2', 'Before I step onto the walkway I shade my light and look up at those lumps on the ceiling.',
         'Wisdom (Perception) DC 13', 'Success: roosting stirges. If the PC crosses the midpoint carrying a light or '
                                      'making more than a whisper of noise, 4 stirges attack (fall-in DC 10 Dex save '
                                      'when hit). Crossing dark and quiet: no attack.'),
        ('B3', 'I creep up on the goblin dozing by the cell bars and knock him out.',
         'Dexterity (Stealth) vs passive Perception 7, then attack with surprise',
         'Snikk is surprised; if he survives a round he shouts (fight >2 rounds on the ground floor raises the alarm '
         '- this is the undervault, so only noise matters). His keys open the cell and chain.'),
        ('B3', "I show the woman the Collegium's sealed letter and tell her Provost Quill sent me.",
         'Charisma (Persuasion) DC 13 (advantage if she has also been freed)',
         'Success: Venn trusts the PC: glass in the counterweight hatch, sentinel stills at "Perihelion", iron-door key '
         'was in her desk, she barred the postern herself (only Tobin inside). Failure: she repeats the full-moon lie.'),
        ('B3', "I unlock her chain with the guard's keys and tell her to hide in the kitchen with Nim.",
         'none', 'Venn freed (commoner, slow). She waits in A3. Rescue condition for the bonus reward is now in play.'),
        ('A2', 'From the kitchen corridor I sneak behind the barricade goblins to the spiral stair.',
         'Dexterity (Stealth) DC 11', 'Success: unseen up to A4. Failure: 3 goblins fight; on round 2 one blows the horn '
                                      '(alarm: Vrisk wakes; after 3 rounds he goes for Venn in B3 - who is now gone).'),
        ('A4', 'I tiptoe into the study and search the papers while the boss snores.',
         'Dexterity (Stealth) DC 10 per minute; Intelligence (Investigation) DC 12',
         "Finds Venn's journal (Tobin's letters, 300 gp from M., sentinel guards the weight). Optional: lift the iron key "
         'from the sack.'),
        ('A4', 'I whisper up the blocked stair to whoever is in the dome that I am not a goblin.',
         'Strength (Athletics) DC 12 to shift the desk quietly',
         'Tobin unbars the trapdoor for a non-goblin voice. Failed Athletics: desk scrapes, Vrisk and 2 goblins wake.'),
        ('A5', 'I listen to the young man\'s story and watch his face.', 'Wisdom (Insight) DC 13',
         'Tobin: goblins murdered his mistress, he held them off alone, the glass was smashed. Success: he is hiding '
         'something.'),
        ('A5', 'While he peers out of the dome slot I search his blankets.',
         'Intelligence (Investigation) DC 12 (Sleight of Hand DC 12 if he is watching)',
         'Finds the draft letter to "M." (clue). Secret now fully supported.'),
        ('A5', 'I hold up the letter and tell him I know he let the goblins in.', 'none',
         'Tobin confesses, begs the PC not to tell the Collegium, says the glass is in the counterweight. If the PC '
         'corners him with no way out he shoots and dives for the shaft.'),
        ('A5', 'I climb into the hole and slide down the greased counterweight chain.',
         'Dexterity (Acrobatics) DC 10', 'One-way: 40 ft slide and 10 ft drop into B5 (1d6 bludgeoning on a failure). '
                                         'Cannot come back up this way.'),
        ('B5', "Before touching anything I say 'Perihelion' to the brass figure.", 'none',
         'Sentinel stands down for 1 hour (it was inactive anyway unless the chime plate was stepped on).'),
        ('B5', 'I look over the counterweight for a way in and take what is inside.',
         'none (Venn described the hatch) - otherwise Intelligence (Investigation) DC 12',
         'Hatch opens: the Starglass, wrapped in felt, 12 lb.'),
        ('B5', 'I pull the lever and open the iron door.', 'none (lever on this side)',
         'Door opens into B4; the chime plate is on the B4 side - harmless now the sentinel stands down.'),
        ('B2', 'I go back across the cistern in the dark and up the hidden stair to the kitchen to collect the '
               'magistra.', 'none if stirges dealt with / crossing quietly',
         'Reach A3; Venn (and Nim, if promised) join the PC.'),
        ('A1', 'I leave by the postern with the Starglass and the magistra and head down the spur.',
         'Dexterity (Acrobatics) DC 10 on the ledge (Venn may need help)',
         'ENDING CONDITION MET: the PC leaves Hollin Spur with the Starglass (Venn alive: +100 gp bonus).'),
    ]
    speedrun_path = [{'step': i + 1, 'location': s[0], 'intent': s[1], 'check': s[2], 'expected_dm': s[3]}
                     for i, s in enumerate(speedrun)]

    start_points = [
        {'id': 'B-sp1', 'location': 'A3', 'label': 'Kitchen, Nim won over',
         'state': 'Daytime, 20 minutes after arriving. PC came by the ledge; Nim is friendly and has told about the tall '
                  'boy, Venn in B3, and the pantry stair (shown, open). Postern examined (unforced). Alarm not raised. '
                  'Vrisk and 2 goblins asleep in A4; 3 goblins at the A2 barricade. Hunting party returns in 40 minutes.',
         'flags': {'nim': 'friendly', 'clues_found': ['postern_unforced', 'nim_tall_boy'], 'alarm': False,
                   'minutes_to_hunting_party': 40, 'time_of_day': 'day'}},
        {'id': 'B-sp2', 'location': 'B3', 'label': 'Cell, Venn freed',
         'state': '45 minutes in. Stirges killed in B2. Snikk unconscious, keys taken. Venn freed and trusting: she has '
                  "told the PC about the counterweight hatch, 'Perihelion', and the iron-door key in her desk. Alarm "
                  'not raised. Hunting party returns in 15 minutes. Tobin not yet met.',
         'flags': {'venn': 'freed, trusting', 'command_word_known': True, 'alarm': False,
                   'minutes_to_hunting_party': 15, 'clues_found': ['postern_unforced', 'nim_tall_boy', 'venn_postern']}},
        {'id': 'B-sp3', 'location': 'A5', 'label': 'Dome during the alarm',
         'state': 'PC failed to sneak past the barricade; the horn blew 2 rounds ago (alarm). PC ran up through A4 '
                  '(desk dragged loudly) and Tobin let them in and re-barred the trapdoor. Vrisk is awake and, next '
                  'round, will head down to B3 to drag Venn (still chained, never met) up as a hostage. PC has the '
                  "journal but not the letter; Tobin is telling his lies. Command word unknown.",
         'flags': {'alarm': True, 'alarm_elapsed_rounds': 2, 'venn': 'chained in B3', 'tobin': 'friendly (lying)',
                   'clues_found': ['venn_journal'], 'command_word_known': False}},
    ]

    return {
        'book': 'B', 'title': B.TITLE, 'file': B.FILE, 'pages': pages,
        'layout': 'TWO-COLUMN pages; page 1 = front matter (title, credits, how to use, background, summary, hook, '
                  'ending box) with full-width title frame over two columns; chapter-opening pages have a full-width '
                  'chapter title frame; areas keyed A1-A5 (Chapter 1) and B1-B5 (Chapter 2); shaded read-aloud boxes '
                  'in-column; ruled sidebars; stat block on a parchment-filled box in one column; running header '
                  '(title + chapter) and footer',
        'levels': '2nd-3rd level, 3-5 characters (speedrun assumes one level 3 PC)',
        'start_location': 'A1',
        'locations': locations, 'npcs': npcs, 'encounters': encounters, 'secrets': secrets, 'clues': clues,
        'timed_events': timed,
        'srd_monsters': ['goblin', 'goblin boss', 'wolf', 'stirge', 'giant rat', 'spy', 'commoner'],
        'custom_stat_blocks': [{'name': 'Brass Sentinel', 'page': pg('stat:brass_sentinel'), 'cr': '1'}],
        'front_matter_pages': [1],
        'chapters': [{'title': ch1, 'page': pg('chapter:1'), 'areas': ['A1', 'A2', 'A3', 'A4', 'A5']},
                     {'title': ch2, 'page': pg('chapter:2'), 'areas': ['B1', 'B2', 'B3', 'B4', 'B5']}],
        'ending': {'condition': B.ENDING, 'page': pg('ending'),
                   'success': 'PC leaves Hollin Spur carrying the Starglass',
                   'failure': 'Starglass destroyed or carried off by Tobin; adventure ends when the PCs leave'},
        'speedrun_path': speedrun_path,
        'start_points': start_points,
    }
