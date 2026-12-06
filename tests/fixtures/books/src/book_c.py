"""Book C: A Tithe for the Grey Lady. Town/social + travel module: a village with locations to visit, an events
timeline, a short journey, and a final site. Headings are NOT numbered. Read-aloud is italic with a left rule (no
fill). Uses tables (timeline, roster).

Original synthetic test content for Kit. Not derived from any published adventure.
"""
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import Frame, PageTemplate

from common import (FOOTER, CENTER, Paragraph, Spacer, Table, TableStyle, TrackingDoc, WholeTable, anchor, colors,
                    para_style, ruled_box, statblock_flowables)

TITLE = 'A Tithe for the Grey Lady'
FILE = 'book_c_tithe_for_the_grey_lady.pdf'

ENDING = ('The adventure is finished when the brooch, the comb, and the cup have been laid on the Grey Lady’s '
          'bier, the Lady has released Bryony Crane, and the characters bring Bryony home to Thistlecombe. If dusk '
          'falls on the second day before the grave-goods are returned, the adventure ends in disaster (see '
          '“Dusk on the Second Day”).')
HOUNDS_MIDNIGHT = ('At midnight on the first day, four barrow hounds (see the appendix) come over the north wall and '
                   'fall on the sheep pens at the top of the green. If the characters are outdoors anywhere on the '
                   'green at that hour, the hounds turn on them. A character whose passive Wisdom (Perception) score '
                   'is 13 or higher hears them coming; any other character is surprised.')
DUSK_DAY2 = ('If dusk falls on the second day and the Lady’s grave-goods have not been laid on her bier, the '
             'Lady’s patience ends. Bryony falls into a sleep from which she does not wake, and from that night '
             'on, the barrow hounds come to Thistlecombe every night. The adventure is over, and the village’s '
             'troubles have only begun.')
HANGING_STONES = ('If the characters travel the drove road after Jory Penhallow has been accused, or after they have '
                  'searched his dye yard, Jory’s cousins Wat and Ferris (thugs, see SRD) are waiting for them '
                  'among the Hanging Stones. The cousins attack when the characters pass between the stones. '
                  'Compare each character’s passive Wisdom (Perception) score with the cousins’ Dexterity '
                  '(Stealth) total of 12; a character who fails to notice them is surprised.')
GALLERY = ('Two barrow hounds (see the appendix) lie among the bones, indistinguishable from them. If a creature walks '
           'the gallery without holding an offering of grain or one of the Lady’s stolen grave-goods openly in '
           'its hands, the hounds rise and attack it. A creature holding such an offering can pass while the hounds '
           'lift their heads and watch.')
JORY_FLEES = ('If the characters accuse Jory with evidence, he swears, kicks over a vat of boiling dye (each creature '
              'within 5 feet must succeed on a DC 11 Dexterity saving throw or take 4 (1d8) fire damage), and runs '
              'for the north gate, heading for the barrow to fetch his cup. His cousins go after him (see “The '
              'Hanging Stones”).')
TIMELINE = [
    ('Day 1, afternoon', 'The characters arrive. Rook Ashby is in the lockup at the reeve’s hall; his cart stands '
                         'impounded on the green.'),
    ('Day 1, sunset', 'From the steps of the reeve’s hall, Hollis Crane announces that the tinker will be taken to '
                      'the lord’s court at Harlow at dawn. Jory Penhallow leads the cheering.'),
    ('Day 1, midnight', 'The barrow hounds raid the sheep pens on the green (see “The Hounds at Midnight”).'),
    ('Day 2, dawn', 'Rook is put in a cart and driven south to Harlow, unless the characters have convinced the reeve '
                    'of his innocence. If no one has accused Jory, he slips out by the north gate at the same hour to '
                    'fetch his cup from the barrow.'),
    ('Day 2, late morning', 'If he left at dawn, Jory reaches the Grey Barrow and crawls into the robbers’ cut.'),
    ('Day 2, dusk', 'If the grave-goods have not been returned, see “Dusk on the Second Day.”'),
]

BARROW_HOUND = {
    'name': 'Barrow Hound',
    'type': 'Medium undead, unaligned',
    'Armor Class': '13',
    'Hit Points': '19 (3d8 + 6)',
    'Speed': '40 ft.',
    'abilities': {'STR': '14 (+2)', 'DEX': '15 (+2)', 'CON': '14 (+2)', 'INT': '3 (–4)',
                  'WIS': '12 (+1)', 'CHA': '6 (–2)'},
    'details': [('Skills', 'Perception +3, Stealth +4'), ('Damage Resistances', 'necrotic'),
                ('Damage Immunities', 'poison'), ('Condition Immunities', 'exhaustion, poisoned'),
                ('Senses', 'darkvision 60 ft., passive Perception 13'), ('Languages', '—'),
                ('Challenge', '1/2 (100 XP)')],
    'traits': [('Keen Smell', 'The hound has advantage on Wisdom (Perception) checks that rely on smell.'),
               ('Pack Tactics', 'The hound has advantage on an attack roll against a creature if at least one of the '
                                'hound’s allies is within 5 feet of the creature and the ally isn’t '
                                'incapacitated.'),
               ('Threshold Ward', 'The hound can’t cross a threshold marked with a sheaf of grain or an unbroken '
                                  'line of salt.')],
    'actions': [('Bite', '<i>Melee Weapon Attack:</i> +4 to hit, reach 5 ft., one target. <i>Hit:</i> 5 (1d6 + 2) '
                         'piercing damage plus 3 (1d6) necrotic damage. If the target is a creature, it must succeed '
                         'on a DC 11 Strength saving throw or be knocked prone.')],
}

INK = colors.HexColor('#2f4a2a')


def styles():
    s = {}
    s['title'] = para_style('title', fontName='Helvetica-Bold', fontSize=24, leading=28, textColor=INK, spaceAfter=2)
    s['subtitle'] = para_style('subtitle', fontName='Helvetica-Oblique', fontSize=11, leading=14, spaceAfter=12)
    s['h1'] = para_style('h1', fontName='Helvetica-Bold', fontSize=15, leading=18, spaceBefore=12, spaceAfter=5,
                         textColor=INK, keepWithNext=1)
    s['h2'] = para_style('h2', fontName='Helvetica-Bold', fontSize=12, leading=15, spaceBefore=10, spaceAfter=4,
                         textColor=INK, keepWithNext=1)
    s['h3'] = para_style('h3', fontName='Helvetica-BoldOblique', fontSize=10.5, leading=13, spaceBefore=6,
                         spaceAfter=2, keepWithNext=1)
    s['body'] = para_style('body', fontName='Times-Roman', fontSize=11, leading=14, spaceAfter=6)
    s['box'] = para_style('box', fontName='Times-Italic', fontSize=11, leading=14, spaceAfter=0)
    s['quote'] = para_style('quote', fontName='Times-Roman', fontSize=11, leading=14, leftIndent=22, rightIndent=22)
    s['cell'] = para_style('cell', fontName='Helvetica', fontSize=8.5, leading=10.5, spaceAfter=0)
    s['cellb'] = para_style('cellb', fontName='Helvetica-Bold', fontSize=8.5, leading=10.5, spaceAfter=0)
    s['note_title'] = para_style('note_title', fontName='Helvetica-Bold', fontSize=10, leading=12, spaceAfter=2,
                                 textColor=colors.white)
    s['note'] = para_style('note', fontName='Helvetica', fontSize=9, leading=11.5, spaceAfter=2)
    s['sb_name'] = para_style('sb_name', fontName='Helvetica-Bold', fontSize=13, leading=15, textColor=INK,
                              spaceAfter=0)
    s['sb_body'] = para_style('sb_body', fontName='Times-Roman', fontSize=10, leading=12, spaceAfter=2)
    s['sb_center'] = para_style('sb_center', fontName='Times-Roman', fontSize=9.5, leading=11, alignment=CENTER,
                                spaceAfter=0)
    s['sb_section'] = para_style('sb_section', fontName='Helvetica-Bold', fontSize=11, leading=14, spaceBefore=4,
                                 spaceAfter=2, textColor=INK)
    return s


def build(out_path):
    S = styles()
    PW, PH = letter
    LM, RM = 1.25 * inch, 1.0 * inch
    W = PW - LM - RM
    story = []
    P = lambda text, st='body', *keys: anchor(Paragraph(text, S[st]), *keys)

    def readaloud(text, *keys):
        t = ruled_box([Paragraph(text, S['box'])], W - 20, INK)
        t.hAlign = 'LEFT'
        anchor(t, *keys)
        story.append(t)
        story.append(Spacer(1, 7))

    def note(title, paras, *keys):
        rows = [[Paragraph(title, S['note_title'])]] + [[Paragraph(p, S['note'])] for p in paras]
        t = WholeTable(rows, colWidths=[W])
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), INK), ('BOX', (0, 0), (-1, -1), 1, INK),
                               ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                               ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
        anchor(t, *keys)
        story.append(Spacer(1, 4))
        story.append(t)
        story.append(Spacer(1, 9))

    def place(title, key, *more):
        story.append(P(title, 'h2', 'loc:%s' % key, *more))

    def grid(rows, widths, *keys, header=True):
        data = [[Paragraph(c, S['cellb'] if (header and r == 0) or c_i == 0 else S['cell'])
                 for c_i, c in enumerate(row)] for r, row in enumerate(rows)]
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        style = [('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#8a9a86')),
                 ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                 ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4)]
        if header:
            style.append(('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#d8e2d2')))
        t.setStyle(TableStyle(style))
        anchor(t, *keys)
        story.append(t)
        story.append(Spacer(1, 8))

    # ------------------------------------------------------------ opening
    story.append(P(TITLE, 'title'))
    story.append(P('A village adventure for characters of 1st to 3rd level — Synthetic Test Press Module C',
                   'subtitle'))
    story.append(P('Thistlecombe’s harvest fair should be the happiest week of the year. Instead, sheep are '
                   'vanishing from the folds, grey hounds have been seen on Gorse Hill, and last night the '
                   'reeve’s daughter disappeared from the fairground. The villagers have locked up a travelling '
                   'tinker and called it justice. The characters can do better.'))

    story.append(P('The Story So Far', 'h1', 'background'))
    story.append(P('For two hundred years the people of Thistlecombe have carried the first sheaf of every harvest '
                   'twelve miles north along the old drove road to the Grey Barrow on Gorse Hill, and left it at the '
                   'sealed door. Few remember why. The chapel’s sexton, Old Mabry, does: the barrow holds a '
                   'chieftain’s widow, the Grey Lady, buried with her hounds and her silver, and the first sheaf '
                   'is the village’s half of a bargain that keeps her sleeping.'))
    story.append(P('This year the new reeve, Hollis Crane, called the custom a waste of good grain. He kept the sheaf '
                   'in his storeroom, meaning to sell it at the fair.'))
    story.append(P('He was not the only one disturbing the barrow. A month ago Jory Penhallow, the village dyer, found '
                   'a soft place in the barrow’s chalk side and dug his way in. He stole three of the Lady’s '
                   'grave-goods: a bronze brooch, a silver comb, and a silver cup, each worked with running hounds. He '
                   'sold the brooch to a travelling tinker, Rook Ashby, on the first day of the fair; he hid the comb '
                   'in his dye yard; and he dropped the cup in his tunnel when the hounds woke and drove him out.'))
    story.append(P('Jory’s digging broke the barrow’s seal, but the village blames the reeve’s broken '
                   'custom, the reeve blames the stranger, and Jory is happy to let them. When the reeve’s '
                   'daughter, Bryony, learned from Old Mabry what the tithe meant, she took the sheaf from her '
                   'father’s storeroom and walked to Gorse Hill by moonlight to make the offering herself. The '
                   'Lady accepted the sheaf—and kept the girl. She will hold Bryony until her stolen goods come '
                   'home.'))
    note('Finishing the Adventure', [ENDING], 'ending')

    story.append(P('Running the Adventure', 'h1'))
    story.append(P('The first half of this adventure takes place in Thistlecombe, where the characters can visit the '
                   'places described below in any order. Things happen whether the characters are present or not; '
                   'use the timeline in “Events in Thistlecombe” to keep track. The second half is a '
                   'journey north on the drove road and an exploration of the Grey Barrow.'))
    story.append(P('<b>Getting the Characters Involved.</b> The characters arrive for the fair, or are passing through '
                   'on the north road, on the afternoon of the first day. The reeve has posted a reward of 50 gp for '
                   'news of his daughter.'))

    # ------------------------------------------------------------ village
    story.append(P('Thistlecombe', 'h1', 'village'))
    story.append(P('Thistlecombe is a village of sixty cottages around a long, sloping green where the fair is held. '
                   'Every place described below is a few minutes’ walk from the green. The drove road leaves the '
                   'village by the north gate, at the top of the green.'))

    story.append(P('Events in Thistlecombe', 'h2', 'timeline'))
    grid([('When', 'What Happens')] + TIMELINE, [1.3 * inch, W - 1.3 * inch], 'timeline:table')
    story.append(P('<b>The Hounds at Midnight.</b> ' + HOUNDS_MIDNIGHT, 'body', 'timed:midnight'))
    story.append(P('The hounds flee toward Gorse Hill if two of them are destroyed, or at the first cockcrow. A '
                   'character who stays indoors hears howling and the screams of sheep, and in the morning finds a '
                   'pen torn open and grey paw prints that smell of cold earth.'))
    story.append(P('<b>Dusk on the Second Day.</b> ' + DUSK_DAY2, 'body', 'timed:dusk'))

    # Fairground
    place('The Fairground', 'fairground')
    readaloud('The village green slopes up toward a stone gateway, crowded with stalls, pens of sheep and goats, and '
              'a striped awning where a fiddler is playing to nobody. The fair has the strained, too-loud cheer of '
              'people trying not to talk about something. Near the top of the green a painted tinker’s cart '
              'stands with its shafts on the ground and a rope tied across its door. A notice is nailed to the '
              'gatepost.')
    story.append(P('The notice offers 50 gp from the reeve for the safe return of his daughter, Bryony Crane. Anyone at '
                   'the fair will share the gossip: Bryony vanished last night; the tinker was arrested this morning '
                   'because someone saw him near the reeve’s hall; sheep have been disappearing for three nights; '
                   'and the shepherds have seen grey dogs on Gorse Hill.'))
    story.append(P('<b>Rook’s Cart.</b> The tinker’s cart is impounded. It holds pots, needles, ribbons, and '
                   'cheap trinkets. A small drawer under the driver’s seat is locked; Rook keeps its key hidden '
                   'in the hollow of the cart’s left shaft, and a character with thieves’ tools can open it '
                   'with a successful DC 12 Dexterity check. One of the reeve’s men (guard, see SRD) watches the '
                   'cart by day; at night it is unwatched. In the drawer, wrapped in a rag, is a bronze brooch worked '
                   'with running hounds. A character who succeeds on a DC 12 Intelligence (History) check recognizes '
                   'it as very old—the kind of thing found in graves.', 'body', 'clue:brooch', 'item:brooch'))
    story.append(P('From the fairground, the characters can reach every other place in the village in a few minutes. '
                   'The north gate opens onto the drove road.'))

    # Inn
    place('The Ox and Lantern', 'ox_and_lantern', 'npc:hetty')
    readaloud('The village’s only inn is a long, low room with a fire at each end and a ceiling so black with '
              'smoke that the beams have vanished. It is full of fairgoers and loud with them. Behind the bar, a big '
              'woman with forearms like hams is pulling ale and scolding three people at once.')
    story.append(P('Hetty Varr (commoner, see SRD) runs the inn. She wants the fair to go on and trouble to stay '
                   'outside her door. She is friendly to anyone who buys a drink and happily shares gossip, which she '
                   'exaggerates but never invents. If asked who has been acting strangely, she says:'))
    story.append(P('“Jory Penhallow, the dyer. He’s been standing drinks for the whole room all week, and him '
                   'a man who’d skin a flea for its hide. And his boots! White to the ankle, every night. There’s '
                   'no chalk in Thistlecombe, love. Nearest chalk’s up on Gorse Hill.”', 'quote', 'clue:hetty'))
    story.append(P('Hetty also says the tinker sold trinkets and kept to himself, and that Old Mabry at the chapel '
                   '“knows all the old stories, if you can get her to tell them.” Rooms cost 5 sp a night. A '
                   'character who stays here through midnight on the first day is indoors (see “The Hounds at '
                   'Midnight”).'))

    # Reeve's hall
    place('The Reeve’s Hall', 'reeves_hall', 'npc:hollis', 'npc:rook')
    readaloud('A stone house with a slate roof stands at the bottom of the green, the only building in Thistlecombe '
              'with glass in its windows. A barred cell is built into one end of it, facing the street; a lean man in '
              'a patched coat sits inside on the straw, watching the fair through the bars. In the doorway of the '
              'hall, a grey-faced man with a reeve’s chain around his neck is shouting at two farmers.')
    story.append(P('<b>Hollis Crane.</b> The reeve (noble, see SRD) is frightened for his daughter and furious at '
                   'everyone. He wants Bryony back and someone punished, and most of all he wants no one to say that '
                   'his broken custom brought this on the village. He is indifferent toward strangers and becomes '
                   'hostile toward anyone who publicly defends the tinker.'))
    story.append(P('He knows the tithe sheaf vanished from his storeroom on the night Bryony disappeared, and in his '
                   'heart he suspects she took it to the barrow. He will not say so. If asked about the tithe, he '
                   'claims the custom “was given up years ago” and that the sheaf was sold at market. A '
                   'character who succeeds on a DC 12 Wisdom (Insight) check can tell he is lying. Caught out and '
                   'asked in private, he admits the sheaf is missing and breaks down.', 'body', 'clue:sheaf'))
    story.append(P('He also claims the tinker was seen “skulking around the hall” on the night Bryony '
                   'vanished. If asked who saw him, he says it was Jory Penhallow.'))
    story.append(P('<b>The Lockup.</b> The cell door is locked, and the reeve carries the key. A character can pick '
                   'the lock with thieves’ tools and a successful DC 13 Dexterity check, but doing so in daylight, '
                   'in full view of the green, is a crime. The reeve lets characters talk to his prisoner through the '
                   'bars if they ask politely.'))
    story.append(P('<b>Rook Ashby.</b> The tinker (commoner, see SRD) wants his freedom and his cart. He is indifferent '
                   'toward the characters, and frightened. He tells them freely that he saw a girl walking north out '
                   'of the fair at moonrise last night with a bundle of wheat on her shoulder, and that he told the '
                   'reeve, who did not want to hear it.', 'body', 'clue:rook_saw'))
    story.append(P('If asked about the bronze brooch in his cart, Rook lies: he says he bought it at a dead man’s '
                   'sale in Dunmere. A character who succeeds on a DC 13 Wisdom (Insight) check can tell he is lying. '
                   'If a character promises to help free him and succeeds on a DC 12 Charisma (Persuasion) check, or '
                   'simply points out that he is likely to hang anyway, he admits the truth: Jory Penhallow sold it to '
                   'him on the first day of the fair for 6 gp and asked him to keep quiet about where it came from. '
                   'Rook tells characters who agree to help him where the drawer key is hidden.', 'body', 'clue:rook_jory'))

    # Chapel
    place('The Chapel of the Sower', 'chapel', 'npc:mabry')
    readaloud('A squat chapel of flint and old brick stands among yew trees on the east side of the green. Inside, '
              'sheaves of wheat are bound to every pillar, and the air smells of dust and candle wax. A tiny, bent '
              'woman with a broom is sweeping the same patch of floor over and over, as if she has forgotten she is '
              'doing it.')
    story.append(P('<b>Old Mabry.</b> The sexton (acolyte, see SRD) is eighty years old and knows every story '
                   'Thistlecombe ever told. She wants the tithe honored and Bryony safe, and she does not want anyone '
                   'to learn that she told Bryony the truth and watched her go. She is indifferent toward the '
                   'characters.'))
    story.append(P('If asked about the Grey Barrow or the tithe, Mabry tells the old story: the Grey Lady was a '
                   'chieftain’s widow, buried on Gorse Hill with her hounds and her silver—a brooch, a comb, '
                   'and a cup, each worked with running hounds. When Thistlecombe was first ploughed, its founders '
                   'made a bargain with her: the first sheaf every year, and she would keep her hounds at home. '
                   '“Break the bargain, or rob her bed, and the hounds come looking.”', 'body', 'clue:mabry_tale'))
    story.append(P('Mabry also says that when she walked up Gorse Hill to lay flowers last week, she saw a heap of '
                   'fresh white chalk spilled down the barrow’s north side “like a wound,” though the '
                   'sealed door was untouched.', 'body', 'clue:mabry_chalk'))
    story.append(P('If asked whether she saw Bryony, Mabry says she was abed. A character who succeeds on a DC 12 '
                   'Wisdom (Insight) check knows this is a lie. If the characters tell her they mean to go to the '
                   'barrow, or succeed on a DC 13 Charisma (Persuasion) check, she admits that she told Bryony the '
                   'story and watched her leave with the sheaf at moonrise. She describes exactly where the chalk spill '
                   'lies, which lets the characters find the robbers’ cut without a check, and tells them that '
                   'barrow hounds can’t cross a threshold marked with grain or salt.'))

    # Dye yard
    place('Penhallow’s Dye Yard', 'dye_yard', 'npc:jory')
    readaloud('At the bottom of a muddy lane off the green, steaming vats stand under a lean-to roof, and lengths of '
              'wet cloth hang from poles like flags: madder red, weld yellow, woad blue. A wiry man with blue-black '
              'hands to the elbow is stirring a vat with a long paddle. He looks up and grins. “Customers! Or are '
              'you here about the poor girl? Terrible business.”')
    story.append(P('<b>Jory Penhallow.</b> The dyer (commoner, see SRD) is friendly and talkative, and every word he '
                   'says is meant to steer the characters toward the tinker. He wants his grave-robbing kept secret, '
                   'the tinker punished in his place, and his cup back from the barrow. He knows the inside of the '
                   'barrow as well as anyone living, and he knows his digging broke its seal.'))
    story.append(P('He lies: he says he was at his vats all night when Bryony vanished, that he saw the tinker '
                   '“skulking about the reeve’s hall,” and that he has never been up Gorse Hill in his '
                   'life. A character who succeeds on a DC 13 Wisdom (Insight) check knows he is lying about Gorse '
                   'Hill.'))
    story.append(P('<b>The Spade and the Boots.</b> A character who looks around the yard and succeeds on a DC 12 Wisdom '
                   '(Perception) check notices a spade and a pair of boots by the cottage door, both caked with white '
                   'chalk.', 'body', 'clue:boots'))
    story.append(P('<b>Under the Vats.</b> Jory hid the silver comb in a sack under the third vat. A character who '
                   'searches the yard and succeeds on a DC 13 Intelligence (Investigation) check finds it. Jory works '
                   'in the yard from dawn to dusk and sleeps in the cottage behind it; a character who searches at '
                   'night must succeed on a DC 10 Dexterity (Stealth) check or wake him.', 'body', 'clue:comb',
                   'item:comb'))
    story.append(P('<b>If Jory Is Exposed.</b> ' + JORY_FLEES, 'body', 'enc:jory_flees'))

    # ------------------------------------------------------------ journey
    story.append(P('The Drove Road', 'h1', 'loc:drove_road'))
    story.append(P('The old drove road runs twelve miles north from Thistlecombe’s gate, over open sheepwalk and '
                   'through a strip of birch wood, to Gorse Hill. On foot the journey takes about 4 hours. The road is '
                   'easy to follow, and no navigation check is needed.'))
    readaloud('The road climbs out of the valley between drystone walls, then runs on alone across the high pasture, '
              'green and empty under a huge sky. Ahead, where the road dips through a fold in the land, a ring of tall '
              'stones leans together like old men sharing gossip.')
    story.append(P('<b>The Hanging Stones.</b> ' + HANGING_STONES, 'body', 'enc:cousins', 'npc:cousins'))
    story.append(P('The cousins are bullies, not fanatics. If either is reduced to half his hit points, or if a '
                   'character shows them proof of what Jory did and succeeds on a DC 13 Charisma (Intimidation) check, '
                   'they give up and confess that Jory paid them to “keep folk off the hill.” Gorse Hill '
                   'lies an hour beyond the stones.'))

    # ------------------------------------------------------------ barrow
    story.append(P('The Grey Barrow', 'h1', 'barrow'))
    story.append(P('The barrow is a long mound of turf and chalk on the crown of Gorse Hill, its eastern end faced with '
                   'great grey stones. Inside it is dark, cold, and dry, and the ceilings are 6 feet high.'))

    place('The Forecourt', 'forecourt')
    readaloud('A half-ring of standing stones frames the barrow’s eastern end, where a single slab of grey stone, '
              'taller than a man and carved with running hounds, closes the entrance. A withered wreath lies at its '
              'foot. Gorse grows thick and yellow along the flanks of the mound.')
    story.append(P('<b>The Sealed Door.</b> The slab can’t be moved by any strength the characters possess. It '
                   'opens from the inside, when the Lady wills it.'))
    story.append(P('<b>The Robbers’ Cut.</b> On the north side of the mound, behind a screen of gorse, a fresh '
                   'tunnel has been dug into the chalk, with a heap of white spoil below it. A character who searches '
                   'the flanks of the mound finds it with a successful DC 14 Wisdom (Perception) check, or '
                   'automatically if Old Mabry described the chalk spill. Snagged on the gorse by the tunnel mouth is a '
                   'rag stained deep indigo—dyer’s blue.', 'body', 'clue:rag', 'exit:forecourt-cut'))

    place('The Robbers’ Cut', 'robbers_cut')
    readaloud('The tunnel is barely wide enough to crawl through, its walls of soft white chalk scored with spade '
              'marks. It slopes steeply down. Twenty feet in, the floor gives way to a slide of loose rubble that falls '
              'away into darkness.')
    story.append(P('<b>The Cup.</b> Wedged into a niche near the top of the slide, where Jory dropped it as he fled, is '
                   'the Lady’s silver cup. A character who searches the tunnel finds it with a successful DC 10 '
                   'Intelligence (Investigation) check. If Jory reached the barrow before the characters (see the '
                   'timeline), he is here instead, trying to work the cup loose; he fights only if cornered.',
                   'body', 'item:cup', 'enc:jory_cut'))
    story.append(P('<b>The Slide.</b> The rubble slide drops 15 feet into the hound gallery. A character who goes down '
                   'it must succeed on a DC 12 Dexterity (Acrobatics) check or land prone, taking 2 (1d4) bludgeoning '
                   'damage. The loose chalk can’t be climbed back up; once the characters go down, the only way '
                   'out is through the sealed door.', 'body', 'exit:cut-gallery'))

    place('The Hound Gallery', 'hound_gallery')
    readaloud('A long, narrow passage lined with upright slabs. In niches between the slabs lie the bones of great '
              'dogs, each curled as if asleep, each with a collar of green bronze. The air is very cold. At the far '
              'end, an archway glows with a faint grey light.')
    story.append(P('<b>The Hounds.</b> ' + GALLERY, 'body', 'enc:gallery'))
    story.append(P('If the characters destroy these hounds, the Lady knows it, and she is hostile when they reach her '
                   'chamber. The slide from the robbers’ cut comes down at the east end of the gallery, beside the '
                   'inner face of the sealed door, which can’t be opened from this side either until the Lady '
                   'wills it. The archway leads to the Lady’s chamber.'))

    place('The Lady’s Chamber', 'ladys_chamber', 'npc:lady', 'npc:bryony')
    readaloud('In a round chamber at the heart of the mound, a stone bier holds a shape wrapped in grey cloth, and on '
              'the bier lies a sheaf of wheat. Curled on the floor beside it, wrapped in a shawl, a girl with red hair '
              'is sleeping. Above the bier, pale and still as moonlight on water, stands a tall woman in grey, and her '
              'eyes are already on you.')
    story.append(P('<b>The Grey Lady.</b> The Lady is a spirit bound to the barrow. She can’t leave it and does '
                   'not fight; if attacked, she fades and reappears a moment later, and the hounds in the gallery rise '
                   'and come. (If you need statistics for her, use the ghost in the SRD, but she never uses Possession '
                   'or Horrifying Visage.) She wants her grave-goods back and the bargain honored. She knows the thief '
                   'by sight: a man with blue-stained hands. She speaks an old form of Common, slowly. At first she is '
                   'hostile, and accuses the characters of being thieves come back for more.'))
    story.append(P('<b>Bryony Crane.</b> Bryony (commoner, see SRD) sleeps a sleep the characters can’t break. Once '
                   'awake, she wants to go home and to make her father keep the tithe. She saw the robbers’ tunnel '
                   'and knows it was dug by someone from the village, but not by whom.'))
    story.append(P('<b>Returning the Goods.</b> When the brooch, the comb, and the cup have all been laid on the bier, '
                   'the Lady’s anger passes. She wakes Bryony, the sealed door grinds open, and the barrow hounds '
                   'return to their niches. If the characters bring only some of the goods, the Lady names what is '
                   'still missing and waits; Bryony sleeps on. If asked who robbed her, the Lady says: “The '
                   'blue-handed man, who dug like a badger and fled like a hare.”', 'body', 'clue:lady',
                   'exit:gallery-forecourt'))
    story.append(P('Bryony wakes confused but unharmed. The characters can then lead her out through the open sealed '
                   'door and down the drove road to Thistlecombe.'))

    # ------------------------------------------------------------ conclusion
    story.append(P('Concluding the Adventure', 'h1', 'conclusion'))
    story.append(P(ENDING))
    story.append(P('When the characters bring Bryony home, the reeve pays the 50 gp reward. If they also bring proof of '
                   'Jory’s crimes—the comb, Rook’s confession, the indigo rag, or the Lady’s '
                   'words as Bryony repeats them—the reeve frees Rook and has Jory put in the lockup in his place. '
                   'Shamed, Hollis Crane swears that the first sheaf will go to Gorse Hill every year he is reeve. Rook '
                   'gives each character a trinket from his cart, and Old Mabry rings the chapel bell for an hour.'))
    story.append(P('<b>Experience.</b> In addition to experience for defeating monsters, award 100 XP to each character '
                   'if Bryony is brought home, and 50 XP if Jory is exposed.'))

    story.append(P('Who’s Who in Thistlecombe', 'h1', 'roster'))
    grid([('Name', 'Where', 'Wants', 'Hides'),
          ('Hollis Crane, reeve', 'The Reeve’s Hall', 'Bryony back; someone punished', 'That the tithe sheaf '
           'vanished with Bryony'),
          ('Rook Ashby, tinker', 'The lockup', 'Freedom and his cart', 'That he bought the brooch from Jory'),
          ('Jory Penhallow, dyer', 'Penhallow’s Dye Yard', 'His grave-robbing kept secret; his cup back',
           'Everything'),
          ('Old Mabry, sexton', 'The Chapel of the Sower', 'The tithe honored; Bryony safe', 'That she watched '
           'Bryony go'),
          ('Hetty Varr, innkeeper', 'The Ox and Lantern', 'The fair to go on', 'Nothing'),
          ('The Grey Lady', 'The Lady’s Chamber', 'Her grave-goods back; the bargain kept', 'Nothing')],
         [1.35 * inch, 1.35 * inch, 1.6 * inch, W - 4.3 * inch], 'roster:table')

    story.append(P('Appendix: Barrow Hound', 'h1', 'appendix'))
    story.append(P('Barrow hounds are the bones of hunting dogs buried with their mistress, raised by her will to guard '
                   'her rest. They are grey and lean, with eyes like wet stones, and they smell of cold earth.'))
    story.extend(statblock_flowables(BARROW_HOUND, S, W, INK, anchor_keys=('stat:barrow_hound',)))

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(INK)
        canvas.setFont('Helvetica-Bold', 7.5)
        if doc.page > 1:
            canvas.drawRightString(PW - RM, PH - 0.5 * inch, TITLE.upper())
        canvas.setFont('Helvetica', 7.5)
        canvas.setFillColor(colors.HexColor('#555555'))
        canvas.drawString(LM, 0.5 * inch, 'Page %d' % doc.page)
        canvas.drawRightString(PW - RM, 0.5 * inch, FOOTER)
        canvas.restoreState()

    doc = TrackingDoc(out_path, pagesize=letter, title=TITLE, author='Synthetic Test Press',
                      leftMargin=LM, rightMargin=RM, topMargin=0.85 * inch, bottomMargin=0.85 * inch)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id='main')
    doc.addPageTemplates([PageTemplate(id='single', frames=[frame], onPage=decorate)])
    doc.build(story)
    return doc.anchors, doc.page
