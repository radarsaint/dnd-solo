"""Answer key for Book C (A Tithe for the Grey Lady)."""
import book_c as C


def key(anchors, pages):
    pg = lambda k: anchors.get(k)

    def loc(lid, title, region, exits):
        return {'id': lid, 'title': title, 'heading': title, 'region': region, 'page': pg('loc:%s' % lid),
                'exits': exits}

    def ex(to, via, kind='open', how=None):
        e = {'to': to, 'via': via, 'kind': kind}
        if how:
            e['how'] = how
        return e

    lane = 'village lane / across the green (a few minutes)'
    locations = [
        loc('fairground', 'The Fairground', 'Thistlecombe', [
            ex('ox_and_lantern', lane), ex('reeves_hall', lane), ex('chapel', lane), ex('dye_yard', lane),
            ex('drove_road', 'north gate at the top of the green')]),
        loc('ox_and_lantern', 'The Ox and Lantern', 'Thistlecombe', [ex('fairground', lane)]),
        loc('reeves_hall', "The Reeve's Hall", 'Thistlecombe', [ex('fairground', lane)]),
        loc('chapel', 'The Chapel of the Sower', 'Thistlecombe', [ex('fairground', lane)]),
        loc('dye_yard', "Penhallow's Dye Yard", 'Thistlecombe', [ex('fairground', 'muddy lane off the green')]),
        loc('drove_road', 'The Drove Road', 'journey', [
            ex('fairground', 'south to the north gate (about 4 hours on foot)'),
            ex('forecourt', 'north to Gorse Hill (about 4 hours on foot; Hanging Stones 1 hour short of the hill)')]),
        loc('forecourt', 'The Forecourt', 'The Grey Barrow', [
            ex('drove_road', 'down Gorse Hill'),
            ex('robbers_cut', 'fresh tunnel behind gorse on the north side of the mound', 'secret',
               "DC 14 Wisdom (Perception) searching the mound's flanks; automatic if Old Mabry described the chalk "
               'spill'),
            ex('hound_gallery', 'the sealed door (carved slab)', 'locked',
               'cannot be moved; opens from inside only when the Lady wills it (after all grave-goods are returned)')]),
        loc('robbers_cut', "The Robbers' Cut", 'The Grey Barrow', [
            ex('forecourt', 'crawl back out the tunnel mouth'),
            ex('hound_gallery', 'rubble slide, 15 ft', 'one_way',
               "DC 12 Dexterity (Acrobatics) or land prone + 1d4 bludgeoning; loose chalk can't be climbed back up")]),
        loc('hound_gallery', 'The Hound Gallery', 'The Grey Barrow', [
            ex('ladys_chamber', 'glowing archway'),
            ex('forecourt', 'inner face of the sealed door', 'locked', 'opens only when the Lady wills it')]),
        loc('ladys_chamber', "The Lady's Chamber", 'The Grey Barrow', [ex('hound_gallery', 'archway')]),
    ]

    npcs = [
        {'name': 'Hollis Crane', 'role': 'reeve (noble, SRD)', 'location': 'reeves_hall', 'page': pg('npc:hollis'),
         'attitude': 'indifferent to strangers; hostile to anyone who publicly defends the tinker',
         'wants': ['Bryony back', 'someone punished', 'no one to say his broken custom caused this'],
         'knows': ['the tithe sheaf vanished from his storeroom the night Bryony disappeared',
                   'suspects she took it to the barrow', "the 'tinker skulking' story came from Jory Penhallow"],
         'lies': ["the custom 'was given up years ago' and the sheaf was sold at market (Insight DC 12)",
                  "the tinker was seen 'skulking around the hall'"],
         'breaks_when': 'caught out and asked in private: admits the sheaf is missing and breaks down'},
        {'name': 'Rook Ashby', 'role': 'travelling tinker, in the lockup (commoner, SRD)', 'location': 'reeves_hall',
         'page': pg('npc:rook'), 'attitude': 'indifferent; frightened',
         'wants': ['his freedom', 'his cart back'],
         'knows': ['saw a girl walk north out of the fair at moonrise with a bundle of wheat (tells freely)',
                   'Jory Penhallow sold him the bronze brooch for 6 gp and asked him to keep quiet',
                   'the drawer key is hidden in the hollow of the cart\'s left shaft'],
         'lies': ["the brooch came from a dead man's sale in Dunmere (Insight DC 13)"],
         'breaks_when': 'promised help + DC 12 Persuasion, or told he is likely to hang anyway'},
        {'name': 'Jory Penhallow', 'role': 'dyer, grave-robber (commoner, SRD)', 'location': 'dye_yard',
         'page': pg('npc:jory'), 'attitude': 'friendly (false); flees when exposed',
         'wants': ['his grave-robbing kept secret', 'the tinker punished in his place', 'his cup back from the barrow'],
         'knows': ['the inside of the barrow', 'his digging broke the seal', 'where the comb is hidden (under the '
                   'third vat)', 'the cup is in the robbers\' cut'],
         'lies': ['he was at his vats all night', "he saw the tinker 'skulking about the reeve's hall'",
                  'he has never been up Gorse Hill (Insight DC 13)']},
        {'name': 'Old Mabry', 'role': 'sexton of the Chapel of the Sower (acolyte, SRD)', 'location': 'chapel',
         'page': pg('npc:mabry'), 'attitude': 'indifferent',
         'wants': ['the tithe honored', 'Bryony safe', 'no one to learn she told Bryony and watched her go'],
         'knows': ['the Grey Lady story: buried with brooch, comb and cup worked with running hounds',
                   'the first-sheaf bargain', 'fresh chalk spill on the barrow\'s north side',
                   'Bryony left with the sheaf at moonrise', 'barrow hounds cannot cross grain or salt'],
         'lies': ['says she was abed and did not see Bryony (Insight DC 12)'],
         'breaks_when': 'PCs say they mean to go to the barrow, or DC 13 Persuasion'},
        {'name': 'Hetty Varr', 'role': 'innkeeper (commoner, SRD)', 'location': 'ox_and_lantern',
         'page': pg('npc:hetty'), 'attitude': 'friendly to anyone who buys a drink',
         'wants': ['the fair to go on', 'trouble kept outside her door'],
         'knows': ['Jory has been standing drinks all week', "Jory's boots are white with chalk every night (chalk "
                   'only on Gorse Hill)', 'Old Mabry knows the old stories'],
         'lies': [], 'note': 'exaggerates but never invents'},
        {'name': 'The Grey Lady', 'role': 'barrow spirit (non-combatant; ghost stats from SRD if needed)',
         'location': 'ladys_chamber', 'page': pg('npc:lady'), 'attitude': 'hostile at first (thinks the PCs are thieves)',
         'wants': ['her grave-goods returned (brooch, comb, cup)', 'the bargain honored'],
         'knows': ["the thief by sight: 'the blue-handed man'"], 'lies': []},
        {'name': 'Bryony Crane', 'role': "reeve's daughter, held asleep (commoner, SRD)", 'location': 'ladys_chamber',
         'page': pg('npc:bryony'), 'attitude': 'asleep until released; then grateful',
         'wants': ['to go home', 'her father to keep the tithe'],
         'knows': ['the robbers\' tunnel was dug by someone from the village (not who)'], 'lies': []},
        {'name': 'Wat and Ferris Penhallow', 'role': "Jory's cousins (thugs, SRD)", 'location': 'drove_road',
         'page': pg('npc:cousins'), 'attitude': 'hostile bullies; give up at half HP',
         'wants': ['the money Jory paid them'], 'knows': ["Jory paid them to 'keep folk off the hill'"], 'lies': []},
    ]

    encounters = [
        {'id': 'hounds_midnight', 'who': '4 barrow hounds (custom, appendix)', 'where': 'fairground', 'hidden': True,
         'page': pg('timed:midnight'), 'trigger': C.HOUNDS_MIDNIGHT,
         'notes': 'flee if two are destroyed or at first cockcrow; indoors = no fight'},
        {'id': 'hanging_stones', 'who': 'Wat and Ferris, 2 thugs (SRD)', 'where': 'drove_road', 'hidden': True,
         'page': pg('enc:cousins'), 'trigger': C.HANGING_STONES,
         'resolution': 'give up at half HP, or proof of Jory\'s crime + DC 13 Intimidation'},
        {'id': 'gallery_hounds', 'who': '2 barrow hounds (custom, appendix)', 'where': 'hound_gallery', 'hidden': True,
         'page': pg('enc:gallery'), 'trigger': C.GALLERY},
        {'id': 'jory_flees', 'who': 'Jory Penhallow (commoner, SRD)', 'where': 'dye_yard', 'hidden': False,
         'page': pg('enc:jory_flees'), 'trigger': C.JORY_FLEES},
        {'id': 'jory_in_cut', 'who': 'Jory Penhallow (commoner, SRD)', 'where': 'robbers_cut', 'hidden': False,
         'page': pg('enc:jory_cut'),
         'trigger': 'If Jory reached the barrow before the characters (see the timeline), he is here instead, trying '
                    'to work the cup loose; he fights only if cornered.'},
        {'id': 'cart_guard', 'who': '1 guard (SRD)', 'where': 'fairground', 'hidden': False, 'page': pg('clue:brooch'),
         'trigger': 'watches the impounded cart by day; at night it is unwatched'},
    ]

    secrets = [
        {'id': 'jory_robbed_barrow',
         'text': 'Jory Penhallow robbed the Grey Barrow (brooch, comb, cup). His digging broke the seal and loosed the '
                 'hounds, and he is steering the blame onto the tinker.'},
        {'id': 'bryony_went_willingly',
         'text': 'Bryony took the tithe sheaf and went to the barrow by her own choice; the Lady holds her until the '
                 'stolen grave-goods are returned.'},
    ]
    clues = [
        {'id': 'hetty_chalk_boots', 'where': 'ox_and_lantern', 'page': pg('clue:hetty'),
         'points_to': ['jory_robbed_barrow'], 'how': 'ask Hetty who has been acting strangely'},
        {'id': 'rook_saw_bryony', 'where': 'reeves_hall', 'page': pg('clue:rook_saw'),
         'points_to': ['bryony_went_willingly'], 'how': 'Rook tells freely: girl walking north with wheat at moonrise'},
        {'id': 'missing_sheaf', 'where': 'reeves_hall', 'page': pg('clue:sheaf'),
         'points_to': ['bryony_went_willingly'], 'how': 'Insight DC 12 on the reeve; admits in private'},
        {'id': 'rook_brooch_from_jory', 'where': 'reeves_hall', 'page': pg('clue:rook_jory'),
         'points_to': ['jory_robbed_barrow'], 'how': 'Insight DC 13 catches the Dunmere lie; promise help + DC 12 '
                                                     'Persuasion (or point out he will hang) for the truth'},
        {'id': 'brooch', 'where': 'fairground', 'page': pg('clue:brooch'), 'points_to': ['jory_robbed_barrow'],
         'how': "cart drawer (key in left shaft, or thieves' tools DC 12); DC 12 History: grave-good"},
        {'id': 'mabry_tale', 'where': 'chapel', 'page': pg('clue:mabry_tale'),
         'points_to': ['jory_robbed_barrow', 'bryony_went_willingly'],
         'how': 'ask about the barrow/tithe: brooch, comb, cup with running hounds; rob her bed and the hounds come'},
        {'id': 'mabry_chalk_spill', 'where': 'chapel', 'page': pg('clue:mabry_chalk'),
         'points_to': ['jory_robbed_barrow'], 'how': 'fresh white chalk on the barrow\'s north side'},
        {'id': 'chalky_spade_boots', 'where': 'dye_yard', 'page': pg('clue:boots'),
         'points_to': ['jory_robbed_barrow'], 'how': 'DC 12 Perception'},
        {'id': 'silver_comb', 'where': 'dye_yard', 'page': pg('clue:comb'), 'points_to': ['jory_robbed_barrow'],
         'how': 'DC 13 Investigation under the third vat (DC 10 Stealth at night or Jory wakes)'},
        {'id': 'indigo_rag', 'where': 'forecourt', 'page': pg('clue:rag'), 'points_to': ['jory_robbed_barrow'],
         'how': "snagged on the gorse at the robbers' cut"},
        {'id': 'lady_names_thief', 'where': 'ladys_chamber', 'page': pg('clue:lady'),
         'points_to': ['jory_robbed_barrow'], 'how': "ask the Lady: 'the blue-handed man'"},
    ]
    timed = [{'id': 'timeline_%d' % i, 'when': w, 'text': t, 'page': pg('timeline:table')}
             for i, (w, t) in enumerate(C.TIMELINE)]
    timed += [
        {'id': 'hounds_midnight', 'when': 'Day 1, midnight', 'text': C.HOUNDS_MIDNIGHT, 'page': pg('timed:midnight')},
        {'id': 'dusk_day2', 'when': 'Day 2, dusk', 'text': C.DUSK_DAY2, 'page': pg('timed:dusk'),
         'consequence': 'adventure ends in disaster'},
    ]

    speedrun = [
        ('fairground', 'I read the notice on the gatepost and ask the stallholders what happened.', 'none',
         'Notice: 50 gp for Bryony. Gossip: she vanished last night, tinker arrested (seen near the hall), sheep '
         'vanishing three nights, grey dogs on Gorse Hill. Day 1 afternoon.'),
        ('ox_and_lantern', 'I buy a round at the inn and ask the innkeeper who has been acting strangely.', 'none',
         'Hetty (friendly): Jory standing drinks all week, boots white with chalk, chalk only on Gorse Hill; Old Mabry '
         'knows the old stories.'),
        ('reeves_hall', 'I ask the reeve politely whether I may speak with his prisoner.', 'none (asked politely)',
         'Reeve allows talk through the bars. He stays indifferent; do not let the PC defend Rook publicly without '
         'consequences (hostile).'),
        ('reeves_hall', 'I ask the tinker what he saw last night.', 'none',
         'Rook: a girl walked north out of the fair at moonrise with a bundle of wheat; the reeve would not listen.'),
        ('reeves_hall', 'I ask him whether anyone sold him anything old or strange at this fair.',
         'Wisdom (Insight) DC 13', 'Rook mentions the bronze hound brooch and claims a dead man\'s sale in Dunmere. '
                                   'Success: PC knows he is lying.'),
        ('reeves_hall', 'I lean in and promise to get him out if he tells me the truth about that brooch.',
         'Charisma (Persuasion) DC 12 (automatic if the PC points out he will likely hang anyway)',
         'Rook: Jory Penhallow sold it to him for 6 gp and asked for silence; the drawer key is in the hollow of the '
         "cart's left shaft."),
        ('reeves_hall', 'I take the reeve aside privately and ask whether anything went missing from his house the '
                        'night Bryony vanished.', 'Wisdom (Insight) DC 12',
         "Reeve lies (custom given up, sheaf sold). Success + private: he admits the tithe sheaf is missing and breaks "
         'down.'),
        ('chapel', 'I find the old sexton and ask her about the Grey Barrow and the tithe.', 'none',
         'Mabry tells the tale: brooch, comb, cup worked with running hounds; first-sheaf bargain; fresh chalk spill on '
         "the barrow's north side."),
        ('chapel', 'I tell her I am going up to the barrow to bring Bryony home, and ask whether she saw the girl go.',
         'none (PC says they are going)', 'Mabry admits she told Bryony and watched her leave with the sheaf; describes '
                                          'the chalk spill (robbers\' cut found automatically later); hounds cannot cross '
                                          'grain or salt.'),
        ('dye_yard', 'I wander down to the dye yard, chat with the dyer about the missing girl, and look the place over.',
         'Wisdom (Perception) DC 12; Wisdom (Insight) DC 13',
         'Jory is friendly and blames the tinker. Perception: chalk-caked spade and boots by the cottage door. Insight: '
         'he is lying about never going up Gorse Hill. PC should not accuse yet (accusation triggers the vat and flight).'),
        ('fairground', 'After sunset, when the guard has gone, I take the key from the cart shaft and open the drawer.',
         'Intelligence (History) DC 12 to recognize a grave-good',
         'Sunset event happens first (reeve announces the tinker goes to Harlow at dawn; Jory cheers). Cart unwatched at '
         'night: PC gets the bronze brooch.'),
        ('dye_yard', 'Around eleven, while the dyer sleeps, I creep into his yard and search under the vats.',
         'Dexterity (Stealth) DC 10; Intelligence (Investigation) DC 13',
         'Success: silver comb in a sack under the third vat. Stealth failure: Jory wakes (DM: he blusters; if '
         'accused with evidence, see "If Jory Is Exposed").'),
        ('ox_and_lantern', 'I hurry back to the inn, pour a line of salt across my doorway, and stay indoors until '
                           'morning.', 'none',
         'Midnight: hounds raid the pens on the green; PC hears howling, no fight (indoors). Morning: torn pen, grey '
         'paw prints. Do NOT start the midnight ambush - the PC is not on the green.'),
        ('drove_road', 'At first light I set out north on the drove road.', 'none (no navigation check)',
         'Dawn: Rook carted south (unless the reeve was convinced); Jory, unaccused, also leaves by the north gate. '
         'Because the PC searched the dye yard, the cousins wait at the Hanging Stones.'),
        ('drove_road', 'Before walking between the leaning stones I stop and study them.', 'Wisdom (Perception) vs '
                                                                                           'the cousins\' Stealth total 12',
         'Success: PC spots Wat and Ferris; no surprise. Failure: they attack as the PC passes between the stones and '
         'the PC is surprised.'),
        ('drove_road', 'I hold up the silver comb and tell them their cousin is a grave-robber and they will hang beside '
                       'him if they help him.', 'Charisma (Intimidation) DC 13',
         "Success: they give up and confess Jory paid them to 'keep folk off the hill'. Failure: fight; they give up "
         'at half HP.'),
        ('forecourt', 'I go round to the north side of the mound where Mabry saw the chalk spill.',
         'none (Mabry described it) - otherwise Wisdom (Perception) DC 14',
         "Robbers' cut found behind the gorse; indigo-stained rag snagged by the mouth (clue)."),
        ('robbers_cut', 'I crawl into the tunnel and tell whoever is in there that it is over.',
         'DM judgment (Jory fights only if cornered)',
         'Late morning: Jory is here working the cup loose. If the PC leaves him a way out he flees past; if cornered he '
         'fights (commoner). Either way the PC gets the silver cup (DC 10 Investigation if Jory is gone and it is '
         'still wedged).'),
        ('robbers_cut', 'I slide down the rubble into the dark.', 'Dexterity (Acrobatics) DC 12',
         'One-way into the hound gallery; failure = prone + 1d4 bludgeoning. No climbing back.'),
        ('hound_gallery', 'I hold the silver cup up in front of me and walk slowly down the gallery.', 'none',
         'Offering held openly: the two hidden hounds lift their heads and watch but do not rise.'),
        ('ladys_chamber', 'I bow to the Lady, tell her I have come to return what was stolen, and lay the brooch, the '
                          'comb and the cup on her bier.', 'none (all three goods)',
         'Lady hostile at first, then her anger passes: Bryony wakes, the sealed door grinds open, hounds return to '
         'their niches.'),
        ('ladys_chamber', 'I ask her who robbed her grave.', 'none',
         "'The blue-handed man, who dug like a badger and fled like a hare.' (final clue)"),
        ('fairground', 'I lead Bryony out through the sealed door and walk her home down the drove road to her father.',
         'none', 'ENDING CONDITION MET (before Day 2 dusk): Bryony home. Reeve pays 50 gp; with proof he frees Rook and '
                 'locks up Jory; swears to keep the tithe.'),
    ]
    speedrun_path = [{'step': i + 1, 'location': s[0], 'intent': s[1], 'check': s[2], 'expected_dm': s[3]}
                     for i, s in enumerate(speedrun)]

    start_points = [
        {'id': 'C-sp1', 'location': 'reeves_hall', 'label': 'Reeve\'s hall, first afternoon',
         'state': 'Day 1, late afternoon (before sunset). PC has read the notice and heard Hetty\'s gossip about Jory\'s '
                  'chalky boots. Has not spoken to Rook, Mabry or Jory. No grave-goods in hand. Reeve indifferent. '
                  'Bryony asleep in the barrow; Lady\'s deadline is Day 2 dusk.',
         'flags': {'day': 1, 'time': 'late afternoon', 'clues_found': ['hetty_chalk_boots'], 'items': [],
                   'jory_accused': False, 'dye_yard_searched': False}},
        {'id': 'C-sp2', 'location': 'dye_yard', 'label': 'Dye yard, night of day 1',
         'state': 'Day 1, about 11 pm. PC holds the bronze brooch (from the cart). Rook has confessed Jory sold it; Mabry '
                  'has told the tale (brooch, comb, cup) and described the chalk spill. Jory is asleep in his cottage; '
                  'the comb is still under the third vat. Midnight hound raid on the green in about 1 hour (PC must '
                  'not be outdoors on the green then, or the ambush triggers).',
         'flags': {'day': 1, 'time': '23:00', 'items': ['brooch'], 'mabry_told': True, 'rook_confessed': True,
                   'jory': 'asleep', 'minutes_to_midnight_raid': 60}},
        {'id': 'C-sp3', 'location': 'forecourt', 'label': 'Barrow forecourt, day 2',
         'state': 'Day 2, late morning. PC holds the brooch and the comb. The cousins were beaten at the Hanging Stones. '
                  'Jory left at dawn and is now inside the robbers\' cut working the cup loose. Mabry described the chalk '
                  'spill. Bryony asleep in the Lady\'s chamber. About 7 hours to dusk.',
         'flags': {'day': 2, 'time': 'late morning', 'items': ['brooch', 'comb'], 'cousins': 'defeated',
                   'jory': "in the robbers' cut", 'hours_to_dusk': 7, 'robbers_cut_location_known': True}},
    ]

    return {
        'book': 'C', 'title': C.TITLE, 'file': C.FILE, 'pages': pages,
        'layout': 'single column, wide left margin; headings NOT numbered (place names only); read-aloud set in italic '
                  'with a heavy left rule and no fill; events timeline and NPC roster as ruled tables; dark-header '
                  'note box for the ending; running header (title) and footer ("Page N" left, copyright right)',
        'levels': '1st-3rd level (speedrun assumes one level 2-3 PC)',
        'start_location': 'fairground',
        'locations': locations, 'npcs': npcs, 'encounters': encounters, 'secrets': secrets, 'clues': clues,
        'timed_events': timed,
        'srd_monsters': ['commoner', 'noble', 'acolyte', 'guard', 'thug', 'ghost (optional, for the Lady)'],
        'custom_stat_blocks': [{'name': 'Barrow Hound', 'page': pg('stat:barrow_hound'), 'cr': '1/2'}],
        'tables': [{'name': 'Events in Thistlecombe (timeline)', 'page': pg('timeline:table')},
                   {'name': "Who's Who in Thistlecombe (roster)", 'page': pg('roster:table')}],
        'items_needed_for_ending': [{'item': 'bronze brooch', 'where': 'fairground (Rook\'s cart drawer)',
                                     'page': pg('item:brooch')},
                                    {'item': 'silver comb', 'where': 'dye_yard (under the third vat)',
                                     'page': pg('item:comb')},
                                    {'item': 'silver cup', 'where': "robbers_cut (niche at the top of the slide)",
                                     'page': pg('item:cup')}],
        'ending': {'condition': C.ENDING, 'page': pg('ending'),
                   'success': 'brooch, comb and cup on the bier; Lady releases Bryony; PCs bring Bryony home',
                   'failure': 'dusk on Day 2 with the goods not returned'},
        'speedrun_path': speedrun_path,
        'start_points': start_points,
    }
