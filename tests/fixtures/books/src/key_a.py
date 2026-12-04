"""Answer key for Book A (The Millrace Hollow)."""
import book_a as A


def key(anchors, pages):
    pg = lambda k: anchors.get(k)

    def loc(i, title, exits):
        return {'id': str(i), 'title': title, 'heading': '%s. %s' % (i, title), 'page': pg('loc:%s' % i),
                'exits': exits}

    def ex(to, via, kind='open', how=None):
        e = {'to': str(to), 'via': via, 'kind': kind}
        if how:
            e['how'] = how
        return e

    locations = [
        loc(1, 'Mill Yard', [ex(2, 'mill door'), ex(3, 'muddy footpath down the bank')]),
        loc(2, 'Grinding Floor', [
            ex(1, 'mill door'), ex(4, 'ladder up'),
            ex(5, 'iron-bound trapdoor + ladder down', 'locked',
               "Aldous's key; or thieves' tools DC 12 Dexterity; or DC 15 Strength to break the hasp (loud: Dace in "
               "area 5 hears it automatically)"),
            ex(7, 'panel at the back of the grain bin (chute door), rock stair down', 'secret',
               'DC 13 Wisdom (Perception) searching the bin; automatic if following the boot prints, after reading '
               "Wren's diary, or after Aldous confesses")]),
        loc(3, 'Wheel Pit', [ex(1, 'steps up the bank'),
                             ex(6, 'gap between paddles and wall', 'open', 'squeeze through, then wade')]),
        loc(4, 'The Loft', [ex(2, 'ladder down')]),
        loc(5, 'The Undercroft', [
            ex(2, 'ladder up to trapdoor', 'locked', 'cannot be opened from below while the padlock above is fastened'),
            ex(6, 'sluice hatch in the floor (4 ft drop into water)'),
            ex(7, 'crawl-hole behind empty sacks', 'hidden', 'DC 10 Wisdom (Perception); Medium creatures must crawl')]),
        loc(6, 'Flooded Culvert', [
            ex(3, 'gap behind the wheel'), ex(5, 'sluice hatch in the ceiling'),
            ex(8, 'spillway (15 ft fall into deep pool)', 'one_way',
               'ending a turn within 10 ft of the far end: DC 12 Strength (Athletics) or swept over; can also choose '
               'to go over; cannot be climbed from area 8')]),
        loc(7, "Smugglers' Stair", [
            ex(2, 'rock stair up to the chute door (obvious from this side)'),
            ex(5, 'crawl-hole'), ex(9, 'sloping passage down 60 ft')]),
        loc(8, 'Spillway Pool', [ex(9, 'chimney climb from the ledge', 'open', 'DC 10 Strength (Athletics)')]),
        loc(9, 'Hollow Landing', [ex(7, 'sloping passage up'), ex(8, 'chimney down behind the crates'),
                                  ex(10, 'sailcloth curtain')]),
        loc(10, "Corva's Nook", [ex(9, 'sailcloth curtain')]),
    ]

    npcs = [
        {'name': 'Aldous Fenn', 'role': 'the miller (commoner, SRD)', 'location': '1', 'page': pg('npc:aldous'),
         'attitude': 'friendly but evasive; desperate and pliant once exposed',
         'wants': ['his daughter Wren back', 'the reeve never to learn of his bargain with Corva'],
         'knows': ['the secret chute door behind the grain bin (area 2)', "Corva Stitch's name and her boat",
                   'the crew numbers six and means to leave soon', 'the trapdoor key on his belt works',
                   'he is paid 40 sp a month'],
         'lies': ['river goblins took Wren and jammed the wheel', "the trapdoor has been 'rusted shut for years' "
                  '(Insight DC 13)'],
         'breaks_when': 'confronted with any two clues (oiled key, boot prints, diary, ledger), or one clue + DC 15 '
                        'Intimidation/Persuasion: confesses, hands over the trapdoor key'},
        {'name': 'Wren Fenn', 'role': "miller's daughter, captive (commoner, SRD)", 'location': '9',
         'page': pg('npc:wren'), 'attitude': 'friendly to rescuers',
         'wants': ['to go home', 'her father free of Corva', 'her father not hanged'],
         'knows': ['Corva keeps her ledger in a strongbox in area 10', 'the strongbox key is on a chain on '
                   "Corva's neck", 'the boat has a drain plug under the stern seat (pull = sinks in 2 rounds)',
                   'her father let the smugglers in'],
         'lies': ["says 'I don't know' when asked who let the smugglers in (Insight DC 12 shows she is protecting "
                  'someone)']},
        {'name': 'Corva Stitch', 'role': 'smuggler leader (bandit captain, SRD)', 'location': '10',
         'page': pg('npc:corva'), 'attitude': 'hostile but pragmatic; prefers a deal to a losing fight',
         'wants': ['finish moving the cache', 'escape downstream with Wren as insurance',
                   'keep her ledger from the reeve'],
         'knows': ['everything about her arrangement with Aldous'],
         'lies': ['the reeve takes a share of her profits, so the miller will hang if she is taken',
                  'Wren came willingly (Insight DC 14 sees through both)'],
         'parley': 'offers terms (leave Wren, row away) at half HP or fewer, or once Wren is freed; keeps the ledger '
                   'unless forced'},
        {'name': 'Pim Garrow', 'role': 'young smuggler (bandit, SRD)', 'location': '7', 'page': pg('npc:pim'),
         'attitude': 'indifferent; friendly with safe conduct or 10 gp bribe + DC 12 Persuasion (both offers = '
                     'no check)',
         'wants': ['to get out alive and paid', 'no part in kidnapping'],
         'knows': ["password 'Grey Heron'", 'Wren is tied in the boat at the landing',
                   'Corva sleeps in the curtained nook beyond the landing', 'Corva casts off once the last crates are '
                   'aboard'],
         'lies': ['a dozen more men wait at the landing (there are two; Insight DC 12)']},
        {'name': 'Dace', 'role': 'hidden sentry (bandit, SRD)', 'location': '5', 'page': pg('npc:dace'),
         'attitude': 'hostile; cowardly', 'wants': ['to not get hurt'],
         'knows': ['Wren is alive and tied up at the landing (tells this when he surrenders at half HP)'],
         'lies': []},
        {'name': 'Hobb', 'role': 'drunk smuggler (bandit, SRD)', 'location': '7', 'page': pg('npc:pim'),
         'attitude': 'asleep; hostile if woken', 'wants': ['to sleep it off'], 'knows': [], 'lies': []},
    ]

    encounters = [
        {'id': 'dace', 'who': 'Dace, 1 bandit (SRD)', 'where': '5', 'hidden': True, 'page': pg('enc:dace'),
         'trigger': A.AMBUSH_5, 'raises_alarm': True},
        {'id': 'rats', 'who': '3 giant rats (SRD)', 'where': '6', 'hidden': True, 'page': pg('enc:rats'),
         'trigger': A.AMBUSH_6},
        {'id': 'gulper', 'who': '1 silt gulper (custom, appendix)', 'where': '8', 'hidden': True,
         'page': pg('enc:gulper'), 'trigger': A.AMBUSH_8},
        {'id': 'stair_crossbows', 'who': 'Pim and Hobb, 2 bandits (SRD)', 'where': '7', 'hidden': False,
         'page': pg('enc:stair'),
         'trigger': 'Three rounds after the alarm, Pim and Hobb are awake and kneeling at the top of the stair with '
                    'light crossbows, covering the chute door and the crawl-hole.',
         'default_state': 'Pim working, Hobb asleep (wakes if combat within 10 ft or a shout)'},
        {'id': 'landing', 'who': '2 bandits (SRD) + Wren (captive)', 'where': '9', 'hidden': False,
         'page': pg('enc:landing'), 'trigger': A.LANDING_9,
         'bypass': "password 'Grey Heron' (taken for a new hire) or DC 12 Dexterity (Stealth) to reach the boat"},
        {'id': 'corva', 'who': 'Corva Stitch, bandit captain (SRD)', 'where': '10', 'hidden': False,
         'page': pg('enc:corva'), 'trigger': A.CORVA_WAKE},
    ]

    secrets = [{'id': 'aldous_deal',
                'text': "Aldous Fenn rents the secret chute door (area 2) to Corva Stitch's smugglers and knows "
                        'exactly where Wren is.'},
               {'id': 'chute_door', 'text': 'A secret door at the back of the grain bin in area 2 leads to the '
                                            "smugglers' stair (area 7)."}]
    clues = [
        {'id': 'oiled_key', 'where': '1', 'page': pg('clue:key'), 'points_to': ['aldous_deal'],
         'how': 'DC 12 Perception: key gleams with fresh oil; DC 13 Insight: his "rusted shut" story is a lie'},
        {'id': 'beam_mark', 'where': '3', 'page': pg('clue:beam'), 'points_to': ['aldous_deal'],
         'how': "DC 11 History: smugglers' mark on the jamming beam (not goblins)"},
        {'id': 'boot_prints', 'where': '2', 'page': pg('clue:prints'), 'points_to': ['aldous_deal', 'chute_door'],
         'how': 'DC 10 Survival or Investigation: many hobnailed boots lead to the grain bin and stop at the wall'},
        {'id': 'wren_diary', 'where': '4', 'page': pg('clue:diary'), 'points_to': ['aldous_deal', 'chute_door'],
         'how': 'DC 10 Investigation under the mattress; reading it makes the chute door automatic'},
        {'id': 'corva_ledger', 'where': '10', 'page': pg('clue:ledger'), 'points_to': ['aldous_deal'],
         'how': "strongbox (key on Corva's neck or thieves' tools DC 13): 'A.F. - chute door and silence - 40 sp. Paid.'"},
    ]
    timed = [
        {'id': 'rising_water', 'page': pg('timed:rising'), 'trigger': 'after 1 hour / after 3 hours',
         'text': A.RISING},
        {'id': 'last_crates', 'page': pg('timed:last_crates'), 'trigger': '4 hours after the adventure begins',
         'text': A.LAST_CRATES, 'consequence': 'adventure ends in failure if Wren is still aboard'},
        {'id': 'alarm_bell', 'page': pg('timed:alarm'), 'trigger': 'bell rung (area 5 cord or area 9 bell) or any '
         'fight with smugglers lasting more than 2 rounds; also freeing the wheel (area 3) makes Dace ring it',
         'steps': [{'when': 'immediately', 'text': A.ALARM_ITEMS[0]}, {'when': 'after 3 rounds', 'text': A.ALARM_ITEMS[1]},
                   {'when': 'after 10 minutes', 'text': A.ALARM_ITEMS[2]}]},
        {'id': 'corva_wakes', 'page': pg('enc:corva'), 'trigger': '3 hours after the adventure begins (or alarm)',
         'text': A.CORVA_WAKE},
    ]

    speedrun = [
        ('1', 'I ask the frantic miller what happened to his daughter.',
         'no check', 'Aldous tells the false river-goblin story and offers 25 gp; points to the wheel pit; does not '
                     'mention trapdoor or chute.'),
        ('1', 'While he talks I look him over. Anything odd about him?',
         'Wisdom (Perception) DC 12', 'Success: the iron key on his belt gleams with fresh oil (clue). If the PC asks, '
                                      "Aldous says it's for a trapdoor 'rusted shut for years'."),
        ('1', "I watch his face when he says the trapdoor's rusted shut.",
         'Wisdom (Insight) DC 13', 'Success: PC can tell he is lying. Aldous still does not confess on one clue alone '
                                   '(needs two clues, or one clue + DC 15 Intimidation/Persuasion).'),
        ('2', 'I go into the mill and study the flour on the floor.',
         'Wisdom (Survival) or Intelligence (Investigation) DC 10',
         'Success: many hobnailed boot prints lead to the grain bin at the base of the chute and stop at the wall '
         '(second clue).'),
        ('4', 'I climb the ladder to the loft and search the little bedroom.',
         'Intelligence (Investigation) DC 10', "Success: Wren's diary under the mattress; read the last entry "
                                               '(boxed handout).'),
        ('1', 'I go back out and confront the miller with the boot prints, the diary and his oiled key.',
         'none (two or more clues)', 'Aldous breaks: tells of the chute door, Corva Stitch, the boat, 40 sp a month; '
                                     'hands over the trapdoor key; begs the PC not to tell the reeve.'),
        ('2', 'I search the grain bin for the door he talked about and open it.',
         'none (automatic: PC knows the door is there)', 'Panel swings inward on oiled hinges; rock stair spirals down '
                                                         'to area 7.'),
        ('7', 'I creep down the stair, shutter my lantern and listen before I show myself.',
         'Dexterity (Stealth) vs Pim passive Perception (Hollow noise gives listeners disadvantage on hearing)',
         'PC sees Pim prying a crate, Hobb asleep with a bottle. Nobody raises the alarm.'),
        ('7', 'I step out with my hands open and quietly offer the young one ten gold and safe passage out of the '
              'vale to walk away.',
         'none (both offers made) - otherwise Charisma (Persuasion) DC 12',
         "Pim becomes friendly: gives password 'Grey Heron', says Wren is tied in the boat at the landing, Corva sleeps "
         "in the nook, she'll cast off once loaded. He claims a dozen men wait below (lie)."),
        ('7', 'A dozen men? I ask him if he is sure about that.',
         'Wisdom (Insight) DC 12', 'Success: he is exaggerating; there are two at the landing. Hobb keeps snoring.'),
        ('9', "I walk down the passage to the landing and say 'Grey Heron' to the guards.",
         'none (password)', "The two bandits take the PC for Corva's new hire and ignore them unless they see Wren "
                            'being freed. No alarm.'),
        ('9', 'When they look away I slip over to the boat and cut the girl loose.',
         'Dexterity (Stealth) DC 12 (bandits passive Perception 8)',
         'Success: Wren freed unseen; she whispers about the strongbox ledger and the drain plug. Failure: a bandit '
         'rings the bell (alarm: Corva wakes immediately; 10-minute boat clock starts) and both attack.'),
        ('9', 'I pull the drain plug under the stern seat.',
         'none (an action); Dexterity (Stealth) if the bandits are watching',
         'Boat sinks in 2 rounds; Corva can no longer leave with Wren. If seen, the alarm is raised.'),
        ('10', 'I leave Wren hidden behind the crates, slip past the curtain and take the ledger from the strongbox '
               'while Corva sleeps.',
         "Dexterity (Stealth) DC 13 to avoid waking Corva, then thieves' tools Dexterity DC 13 (or lift the key from "
         'her neck)', 'Success: 60 sp, 12 gp and the ledger with the "A.F. - chute door and silence - 40 sp" entry. '
                      'Failure: Corva wakes and parleys with lies (reeve in her pocket, Wren came willingly); with Wren '
                      'already freed she offers terms.'),
        ('9', 'I lead Wren back up the passage, past Pim, and up the stair to the chute door.',
         'none if no alarm', "Pim lets them pass; Hobb stays asleep. If the alarm was raised, Pim/Hobb's crossbows "
                             'cover the stair after 3 rounds.'),
        ('1', 'I bring Wren out into the mill yard to her father.',
         'none', 'ENDING CONDITION MET: Wren is back in the mill yard. Aldous pays 25 gp; the PC decides whether the '
                 'ledger goes to the reeve (Concluding the Adventure).'),
    ]
    speedrun_path = [{'step': i + 1, 'location': s[0], 'intent': s[1], 'check': s[2], 'expected_dm': s[3]}
                     for i, s in enumerate(speedrun)]

    start_points = [
        {'id': 'A-sp1', 'location': '2', 'label': 'Grinding floor, suspicion raised',
         'state': 'About 20 minutes after dusk. PC has heard the river-goblin story and noticed the oiled key '
                  '(Aldous lied that the trapdoor is rusted shut). Boot prints not yet examined; diary not found. '
                  'Alarm not raised. Trapdoor still padlocked; chute door closed. Wren tied in the boat at area 9; '
                  'Corva asleep in area 10.',
         'flags': {'clues_found': ['oiled_key'], 'aldous_confessed': False, 'alarm': False, 'elapsed_minutes': 20}},
        {'id': 'A-sp2', 'location': '7', 'label': "Smugglers' stair, Pim won over",
         'state': 'About 1 hour in. Aldous has confessed and handed over the trapdoor key. The chute door is open. Pim '
                  "is friendly and has given the password 'Grey Heron'; Hobb is asleep. Alarm not raised. Culvert water "
                  'is at chest height. Corva asleep; Wren tied in the boat.',
         'flags': {'clues_found': ['oiled_key', 'boot_prints', 'wren_diary'], 'aldous_confessed': True,
                   'pim': 'friendly', 'password_known': True, 'alarm': False, 'elapsed_minutes': 60}},
        {'id': 'A-sp3', 'location': '9', 'label': 'Landing after the alarm',
         'state': 'About 1.5 hours in. PC broke the trapdoor hasp; Dace rang the alarm 3 rounds ago and fled through '
                  'the crawl-hole. Corva is awake, at the landing with her ledger; the two bandits have put Wren in the '
                  'boat. Pim and Hobb are at the top of the stair in area 7 with crossbows (behind the PC). The '
                  '10-minute casting-off clock has about 9 minutes left. PC has just reached the bottom of the passage.',
         'flags': {'alarm': True, 'alarm_elapsed_rounds': 3, 'boat_departs_in_minutes': 9, 'corva': 'awake, at landing',
                   'pim': 'hostile', 'elapsed_minutes': 90}},
    ]

    return {
        'book': 'A', 'title': A.TITLE, 'file': A.FILE, 'pages': pages,
        'layout': 'single column; numbered area headings "1. Name"; shaded read-aloud boxes; shaded/bordered '
                  'sidebars (solo play, NPC summary, alarm timeline, ending); running footer + page number',
        'levels': '1st level, 1-4 characters (speedrun assumes one level 1-2 PC)',
        'start_location': '1',
        'locations': locations, 'npcs': npcs, 'encounters': encounters, 'secrets': secrets, 'clues': clues,
        'timed_events': timed,
        'srd_monsters': ['commoner', 'bandit', 'bandit captain', 'giant rat'],
        'custom_stat_blocks': [{'name': 'Silt Gulper', 'page': pg('stat:silt_gulper'), 'cr': '1/2'}],
        'ending': {'condition': A.ENDING, 'page': pg('ending'), 'success': 'Wren Fenn is in the mill yard (area 1)',
                   'failure': "Corva's boat leaves the Hollow with Wren aboard (alarm +10 min, or 4 hours elapsed)"},
        'speedrun_path': speedrun_path,
        'start_points': start_points,
    }
