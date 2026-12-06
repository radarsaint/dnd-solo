"""Book B: The Starglass of Hollin Spur. Two-column pages, front matter page, areas A1-A5 / B1-B5 under
chapter headings, stat block set in a column.

Original synthetic test content for Kit. Not derived from any published adventure.
"""
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import Frame, FrameBreak, NextPageTemplate, PageBreak, PageTemplate
from reportlab.platypus.flowables import Flowable

from common import (FOOTER, CENTER, Paragraph, Spacer, Table, TableStyle, TrackingDoc, WholeTable, anchor, colors,
                    para_style, shaded_box, statblock_flowables)

TITLE = 'The Starglass of Hollin Spur'
FILE = 'book_b_starglass_of_hollin_spur.pdf'

AMBUSH_A2 = ('Three goblins (see SRD) crouch behind the barricade, watching the front door. If the characters come '
             'through the front door, the goblins shoot from behind the barricade, which gives them half cover, and '
             'on the second round of combat one of them blows a horn, raising the alarm (see “Raising the '
             'Alarm”).')
AMBUSH_B2 = ('Four stirges (see SRD) roost on the ceiling. If a character carrying a light source, or making more '
             'noise than a whisper, crosses the midpoint of the walkway, the stirges drop from the ceiling and '
             'attack.')
TRIGGER_B4 = ('If a creature steps on the brass plate without first saying the word “Perihelion,” a chime '
              'sounds beyond the iron door and the brass sentinel in area B5 wakes. It waits beside the counterweight '
              'and attacks the first creature to enter area B5.')
TRIGGER_B5 = ('The brass sentinel (see the appendix) is inactive unless the chime plate in area B4 woke it. It '
              'activates and attacks if any creature touches the counterweight without first saying the word '
              '“Perihelion” within its hearing.')
VRISK_SLEEP = ('By day, all three sleep; a character who enters must succeed on a DC 10 Dexterity (Stealth) check '
               'for every minute spent here, or the goblins wake. At night, Vrisk paces the room and the goblins are '
               'awake.')
ALARM_ITEMS = [
    '<b>Immediately:</b> Vrisk and the goblins in area A4 wake. The goblins in area A2 hold the barricade.',
    '<b>After 3 rounds:</b> Vrisk goes down to the cell (area B3) with one goblin, takes the keys from Snikk, and '
    'drags Venn back up toward area A4 as a hostage.',
    '<b>After 10 minutes:</b> If the intruders have not been driven off, Vrisk and every surviving goblin barricade '
    'themselves in area A4 with Venn and shout that they will kill her unless the characters leave the tower and '
    'the glass is brought to them.',
]
ALARM_INTRO = ('If a goblin blows its horn, or if fighting anywhere on the ground floor lasts more than 2 rounds, '
               'the alarm is raised. The goblins respond as follows:')
HUNT = ('One hour after the characters reach the spur path, the Split Ears’ hunting party returns: four '
        'goblins (see SRD) and a wolf (see SRD) dragging a dead sheep. They knock at the front door and are let in. '
        'If the characters have left bodies, broken doors, or other signs of their passage where the hunters will '
        'see them, the hunters raise the alarm.')
GHOST = ('Each night at midnight, Tobin lights the colored lanterns, sets the orrery turning, and moans down the '
         'speaking-tube into the entry hall. Wheeling lights shine from the tower’s windows. For the next 10 '
         'minutes, every goblin in the tower cowers: goblins have disadvantage on Wisdom (Perception) checks and '
         'refuse to climb any stair.')
ENDING = ('The adventure ends when the characters leave Hollin Spur with the Starglass. If the Starglass is '
          'destroyed, or Tobin escapes with it, the adventure ends in failure when the characters leave the spur.')

BRASS_SENTINEL = {
    'name': 'Brass Sentinel',
    'type': 'Medium construct, unaligned',
    'Armor Class': '15 (natural armor)',
    'Hit Points': '33 (6d8 + 6)',
    'Speed': '25 ft.',
    'abilities': {'STR': '16 (+3)', 'DEX': '9 (–1)', 'CON': '13 (+1)', 'INT': '3 (–4)',
                  'WIS': '10 (+0)', 'CHA': '1 (–5)'},
    'details': [('Damage Immunities', 'poison, psychic'),
                ('Condition Immunities', 'charmed, exhaustion, frightened, paralyzed, poisoned'),
                ('Senses', 'darkvision 60 ft., passive Perception 10'),
                ('Languages', 'understands Common but can’t speak'), ('Challenge', '1 (200 XP)')],
    'traits': [('Command Word', 'A creature that speaks the sentinel’s command word within 30 feet of it causes '
                                'the sentinel to stand down for 1 hour. While standing down, it takes no actions '
                                'and ignores everything around it.'),
               ('Bound Ward', 'The sentinel never moves more than 30 feet from the object it was set to guard, and '
                              'it doesn’t pursue creatures that leave that area.')],
    'actions': [('Multiattack', 'The sentinel makes two slam attacks.'),
                ('Slam', '<i>Melee Weapon Attack:</i> +5 to hit, reach 5 ft., one target. <i>Hit:</i> 6 (1d6 + 3) '
                         'bludgeoning damage.'),
                ('Eye Flash (Recharge 5–6)', 'The sentinel’s eye flares. Each creature within 15 feet of it '
                                                  'that can see it must succeed on a DC 11 Constitution saving throw '
                                                  'or be blinded until the end of its next turn.')],
}

ACCENT = colors.HexColor('#1f3a5f')


class ChapterMark(Flowable):
    """Zero-size marker that sets the running-header chapter name when drawn."""

    def __init__(self, name):
        Flowable.__init__(self)
        self.name = name

    def wrap(self, aw, ah):
        return 0, 0

    def draw(self):
        self.canv._kit_chapter = self.name


def styles():
    s = {}
    s['title'] = para_style('title', fontName='Times-Bold', fontSize=30, leading=34, alignment=CENTER,
                            textColor=ACCENT, spaceAfter=6)
    s['subtitle'] = para_style('subtitle', fontName='Times-Italic', fontSize=12.5, leading=16, alignment=CENTER,
                               spaceAfter=10)
    s['credits'] = para_style('credits', fontName='Helvetica', fontSize=8, leading=10, alignment=CENTER,
                              spaceAfter=1)
    s['chapter'] = para_style('chapter', fontName='Times-Bold', fontSize=22, leading=26, textColor=ACCENT,
                              spaceAfter=2)
    s['chapter_sub'] = para_style('chapter_sub', fontName='Times-Italic', fontSize=10.5, leading=13, spaceAfter=0)
    s['h1'] = para_style('h1', fontName='Times-Bold', fontSize=15, leading=18, spaceBefore=6, spaceAfter=4,
                         textColor=ACCENT, keepWithNext=1)
    s['area'] = para_style('area', fontName='Helvetica-Bold', fontSize=11.5, leading=14, spaceBefore=9,
                           spaceAfter=3, textColor=ACCENT, keepWithNext=1)
    s['body'] = para_style('body', fontName='Times-Roman', fontSize=9.5, leading=11.6, spaceAfter=4)
    s['box'] = para_style('box', fontName='Times-Roman', fontSize=9.5, leading=11.6, spaceAfter=0)
    s['handout'] = para_style('handout', fontName='Times-Italic', fontSize=9.5, leading=11.6, leftIndent=12,
                              rightIndent=8)
    s['bullet'] = para_style('bullet', fontName='Times-Roman', fontSize=9.5, leading=11.6, leftIndent=10,
                             firstLineIndent=-7, spaceAfter=2)
    s['side_title'] = para_style('side_title', fontName='Helvetica-Bold', fontSize=9, leading=11, spaceAfter=2)
    s['side'] = para_style('side', fontName='Helvetica', fontSize=8, leading=10, spaceAfter=2)
    s['sb_name'] = para_style('sb_name', fontName='Times-Bold', fontSize=13, leading=15, textColor=ACCENT,
                              spaceAfter=0)
    s['sb_body'] = para_style('sb_body', fontName='Times-Roman', fontSize=9, leading=11, spaceAfter=2)
    s['sb_center'] = para_style('sb_center', fontName='Times-Roman', fontSize=8.5, leading=10, alignment=CENTER,
                                spaceAfter=0)
    s['sb_section'] = para_style('sb_section', fontName='Times-Bold', fontSize=10.5, leading=13, spaceBefore=3,
                                 spaceAfter=2, textColor=ACCENT)
    return s


def build(out_path):
    S = styles()
    PW, PH = letter
    M = 0.6 * inch
    GUT = 0.3 * inch
    TOP = 0.75 * inch
    BOT = 0.8 * inch
    CW = (PW - 2 * M - GUT) / 2.0
    BODY_H = PH - TOP - BOT
    story = []
    P = lambda text, st='body', *keys: anchor(Paragraph(text, S[st]), *keys)
    BOX_FILL = colors.HexColor('#e6e9ee')

    def box(text, *keys):
        t = shaded_box([Paragraph(text, S['box'])], CW, BOX_FILL, pad=6)
        anchor(t, *keys)
        story.append(t)
        story.append(Spacer(1, 5))

    def sidebar(title, paras, *keys, bullets=None):
        rows = [Paragraph(title, S['side_title'])] + [Paragraph(p, S['side']) for p in paras]
        if bullets:
            rows += [Paragraph('<font name="Symbol">\u2022</font> ' + b, S['side']) for b in bullets]
        t = WholeTable([[r] for r in rows], colWidths=[CW])
        t.setStyle(TableStyle([('LINEABOVE', (0, 0), (-1, 0), 2, ACCENT), ('LINEBELOW', (0, -1), (-1, -1), 2, ACCENT),
                               ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f4efe2')),
                               ('LEFTPADDING', (0, 0), (-1, -1), 6), ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                               ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))
        anchor(t, *keys)
        story.append(Spacer(1, 3))
        story.append(t)
        story.append(Spacer(1, 7))

    def area(code, name, *keys):
        story.append(P('%s. %s' % (code, name), 'area', 'loc:%s' % code, *keys))

    def bullets(items):
        for it in items:
            story.append(Paragraph('<font name="Symbol">\u2022</font> ' + it, S['bullet']))

    # ------------------------------------------------------------ front matter (page 1)
    story.append(ChapterMark('Introduction'))
    story.append(P(TITLE, 'title'))
    story.append(P('A Dungeon Adventure for Three to Five Characters of 2nd–3rd Level', 'subtitle'))
    credits = [
        '<b>Design:</b> Tamsin Oakhurst · <b>Development and Editing:</b> Ruben Calloway · '
        '<b>Proofreading:</b> Ida Penrose',
        '<b>Layout:</b> The Test Press Studio · <b>Cartography:</b> not included in this test printing · '
        '<b>Playtesting:</b> the Tuesday Lantern Club',
        'Synthetic Test Press is an imaginary publisher. This module is an original work made as test data; it '
        'contains no text from any published adventure.',
        'Creature names followed by “see SRD” refer to the System Reference Document 5.1.',
    ]
    ct = Table([[Paragraph(c, S['credits'])] for c in credits], colWidths=[PW - 2 * M - 1.2 * inch])
    ct.setStyle(TableStyle([('LINEABOVE', (0, 0), (-1, 0), 0.8, ACCENT), ('LINEBELOW', (0, -1), (-1, -1), 0.8, ACCENT),
                            ('TOPPADDING', (0, 0), (-1, -1), 1.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5)]))
    story.append(ct)
    story.append(NextPageTemplate('twocol'))
    story.append(FrameBreak())

    story.append(P('How to Use This Book', 'h1', 'front:how_to_use'))
    story.append(P('This adventure is divided into two chapters. Chapter 1 describes the tower of Hollin Spur from '
                   'its gate to its dome; its areas are keyed A1 through A5. Chapter 2 describes the undervault cut '
                   'into the rock beneath the tower; its areas are keyed B1 through B5. The appendix holds the '
                   'statistics of a new creature, the brass sentinel.'))
    story.append(P('Text in a shaded box is meant to be read aloud or paraphrased for the players when their '
                   'characters first arrive in an area. Everything else is for the Dungeon Master. A creature '
                   'name followed by “see SRD” uses the statistics in the System Reference Document 5.1. '
                   'The adventure can be completed in a single session of about four hours.'))
    story.append(P('Adventure Background', 'h1', 'background'))
    story.append(P('Magistra Ysolde Venn of the Collegium at Darrowgate spent eleven years grinding the Starglass, '
                   'a lens of flawless rock crystal a foot across, through which, she claimed, a patient eye could '
                   'read the weather of the coming season. She raised a tower-observatory on Hollin Spur, a crag '
                   'above the moorland road, and lived there with a single apprentice, Tobin Marsh.'))
    story.append(P('Tobin tired of the cold and of his mistress’s temper. When a collector in Darrowgate, who '
                   'signs his letters only “M.,” offered three hundred gold pieces for the lens, Tobin '
                   'agreed. He could not steal it outright—Venn kept it locked in the orrery dome—so he '
                   'struck a bargain with the Split Ear goblins of the moor: he would unbar the postern one night, '
                   'they would drive the old woman off, and he would take the glass in the confusion.'))
    story.append(P('It went wrong. Warned by the clatter, Venn hid the Starglass inside the orrery’s '
                   'counterweight before the goblins seized her. Their boss, Vrisk, decided that the “seeing '
                   'glass” was worth more than the apprentice’s promises and turned on Tobin, who fled to '
                   'the dome and barred the stair. For a month Tobin has lived up there, frightening the goblins '
                   'with a “ghost” made of colored lanterns and moans down an old speaking-tube. Vrisk keeps '
                   'Venn chained in the undervault, demanding to know where the glass is. She has told him it can '
                   'be found only by starlight on the night of the full moon. She is stalling.'))
    story.append(P('Adventure Summary', 'h1'))
    story.append(P('The characters approach the tower, get past or through the goblins, and discover that Venn is '
                   'alive. They meet Tobin, who claims to be a hero, and can uncover his betrayal from the clues '
                   'scattered through the tower. To finish the adventure they must recover the Starglass from the '
                   'counterweight pit, where Venn’s brass sentinel still stands guard, and carry it away.'))
    story.append(P('Adventure Hook', 'h1'))
    story.append(P('Provost Amberly Quill of the Collegium has heard nothing from Venn in five weeks. She hires the '
                   'characters to go to Hollin Spur, offering 150 gp for the safe return of the Starglass and '
                   '100 gp more if Venn is brought home alive. She gives them a letter of introduction sealed with '
                   'the Collegium’s star, which Venn will recognize.'))
    sidebar('Finishing the Adventure', [ENDING], 'ending')

    # ------------------------------------------------------------ chapter 1
    story.append(NextPageTemplate('chapter'))
    story.append(PageBreak())
    story.append(ChapterMark('Chapter 1: The Tower'))
    story.append(P('Chapter 1: The Tower', 'chapter', 'chapter:1'))
    story.append(P('Areas A1–A5 · the spur path, the ground floor, the magistra’s study, and the '
                   'orrery dome', 'chapter_sub'))
    story.append(NextPageTemplate('twocol'))
    story.append(FrameBreak())

    story.append(P('The tower of Hollin Spur is a squat drum of dressed stone, four stories tall, crowned by a '
                   'copper dome. The Split Ear goblins hold the ground floor and the study; Tobin Marsh holds the '
                   'dome. The goblins do not go up to the dome, and Tobin does not come down.'))
    sidebar('Tower Features',
            ['<b>Walls and Doors.</b> Walls are dressed stone. Doors are oak bound with iron and are unlocked unless '
             'noted.', '<b>Light.</b> The ground floor is lit by the kitchen fire and a few guttering candles. '
             'Elsewhere it is dark; goblins have darkvision.',
             '<b>Ceilings.</b> Ceilings are 12 feet high. The spiral stair climbs the curved outer wall.'],
            'sidebar:features')
    sidebar('Raising the Alarm', [ALARM_INTRO], 'timed:alarm', bullets=ALARM_ITEMS)
    story.append(P('<b>The Hunting Party.</b> ' + HUNT, 'body', 'timed:hunt'))
    story.append(P('<b>The Ghost of the Spur.</b> ' + GHOST, 'body', 'timed:ghost'))

    # A1
    area('A1', 'Spur Path')
    box('The path climbs the spur in tight switchbacks until the tower stands before you: a squat drum of grey '
        'stone four stories tall, capped with a copper dome gone green with age. The great front door is shut. '
        'Goblin rags flutter from an arrow slit beside it, and from somewhere around the curve of the wall drifts '
        'the smell of woodsmoke and boiled cabbage.')
    story.append(P('The front door is barred from inside. It can’t be opened from here except by battering it '
                   'down (AC 15, 27 hit points), which gives the goblins in area A2 plenty of warning. Knocking '
                   'draws a challenge in Goblin from the arrow slit: “Hunters? Say who!” The goblins are '
                   'expecting their hunting party. A character who answers in Goblin and succeeds on a DC 14 '
                   'Charisma (Deception) check gets the door unbarred, but the goblins attack as soon as they see '
                   'who is outside.', 'body', 'exit:A1-A2'))
    story.append(P('<b>Ledge Path.</b> A ledge two feet wide runs around the curve of the tower above a 30-foot slope '
                   'of loose scree. A character who follows it must succeed on a DC 10 Dexterity (Acrobatics) check '
                   'or slip, taking 3 (1d6) bludgeoning damage and sliding to the foot of the scree, from which it is '
                   'a 10-minute climb back up. The ledge ends at the postern door of the kitchen (area A3), which is '
                   'closed but not barred.', 'body', 'exit:A1-A3'))

    # A2
    area('A2', 'Entry Hall')
    box('A round hall, its floor strewn with straw and gnawed bones. An overturned table and a heap of broken chairs '
        'make a barricade facing the front door. A stone stair spirals up the curved wall, and an iron grille in '
        'the floor covers a second stair that drops into darkness. A low corridor leads off toward the smell of '
        'cooking.')
    story.append(P('<b>Goblins at the Barricade.</b> ' + AMBUSH_A2, 'body', 'enc:barricade'))
    story.append(P('The goblins watch the door, not the kitchen corridor. A character coming from area A3 who '
                   'succeeds on a DC 11 Dexterity (Stealth) check can slip behind the barricade to the spiral stair, '
                   'or attack the goblins with surprise.'))
    story.append(P('<b>Iron Grille.</b> Lifting the grille over the cellar stair is noisy unless a character succeeds '
                   'on a DC 12 Dexterity (Stealth) check. The stair leads down to area B1. The spiral stair climbs to '
                   'the study (area A4). The corridor leads to the kitchen (area A3).'))

    # A3
    area('A3', 'Kitchen and Postern', 'npc:nim')
    box('Smoke hangs under the beams of a cramped kitchen. A pot of grey cabbage bubbles over the hearth, stirred '
        'by a goblin with one ear and a ladle nearly as long as he is. Behind him, a stout door in the outer wall '
        'stands shut, its heavy bar leaning neatly against the wall beside it. A narrow pantry opens off one '
        'corner.')
    story.append(P('<b>Nim.</b> The cook is a goblin (see SRD) named Nim who has never won a fight in his life and '
                   'does not mean to start now. If threatened, he drops the ladle and begs. He is indifferent toward '
                   'the characters. A character who gives him food, or promises to take him away from Vrisk, and '
                   'succeeds on a DC 10 Charisma (Persuasion) check makes him friendly. He speaks Goblin and a '
                   'little broken Common.'))
    story.append(P('Nim wants to stop being beaten by Vrisk and to cook somewhere warm where nobody eats the cook. '
                   'He believes the ghost in the dome eats goblins and will say so to anyone; this is untrue, but '
                   'Nim does not know it. Until he is friendly, he claims he knows nothing about any old woman. A '
                   'friendly Nim tells the characters the following:'))
    bullets(['The “tall boy” unbarred this door the night the Split Ears came. Vrisk promised the boy a '
             'share, then wanted the shiny seeing-glass for himself, so the boy ran up the stairs and locked himself '
             'in with the ghost.',
             'The old woman is alive, chained in the cellar past the water (area B3). Vrisk goes down every day to '
             'shout at her about the full moon.',
             'Vrisk sleeps through the day in the old woman’s book room (area A4) and walks about at night.',
             'There is a hidden stair in the pantry. Nim shows it to friends.'])
    anchor(story[-4], 'clue:nim')
    story.append(P('<b>The Postern.</b> A character who examines the postern and succeeds on a DC 10 Intelligence '
                   '(Investigation) check sees that it was never forced: the bar was lifted from its brackets on the '
                   'inside and leaned against the wall, and the hinges and bolts are unscratched. Someone inside the '
                   'tower let the goblins in. The goblins leave the door unbarred so Nim can fetch water from the '
                   'spring below the ledge.', 'body', 'clue:postern'))
    story.append(P('<b>Pantry Stair.</b> The pantry’s back wall is a secret door. A character who searches the '
                   'pantry finds it with a successful DC 14 Wisdom (Perception) check, or Nim shows it to them. '
                   'Behind it, a narrow servants’ stair winds down to the cistern walk (area B2).',
                   'body', 'exit:A3-B2'))
    story.append(P('The postern opens onto the ledge path (area A1). The corridor leads to the entry hall (area A2).'))

    # A4
    area('A4', 'The Magistra’s Study', 'npc:vrisk')
    box('Bookshelves line the curved walls, most of them emptied onto the floor in drifts of torn paper. A great '
        'desk has been dragged across the room to block a narrow stair that climbs toward the dome. On a nest of '
        'star charts and fur cloaks, a broad goblin in a dented helmet snores beside a sack that clinks whenever he '
        'shifts.')
    story.append(P('<b>Vrisk.</b> The Split Ears are led by Vrisk, a goblin boss (see SRD). Two goblins (see SRD) doze '
                   'by the door. ' + VRISK_SLEEP, 'body', 'enc:vrisk'))
    story.append(P('Vrisk wants the Starglass, which he calls “the seeing glass” and believes will show him '
                   'buried treasure, and he wants the ghost gone. He knows that the tall boy opened the postern, '
                   'that the old woman hid the glass somewhere in the tower, and that she is chained in area B3. He '
                   'lies freely: he claims the old woman is dead, and that forty Split Ears are camped on the moor '
                   '(there are nine, counting the hunting party). He is cruel to his own goblins and a coward when '
                   'hurt. Offered a deal, he will trade the old woman for the glass, or hand over the key in his sack '
                   'if the characters “kill the ghost” first. If Vrisk is reduced to half his hit points or '
                   'fewer, he flees down to area B3 to take Venn hostage.'))
    story.append(P('<b>The Sack.</b> Vrisk’s sack holds 34 gp, a dozen silver spoons (2 gp each), and a heavy '
                   'iron key stamped with a star. The key opens the iron door in area B4.'))
    story.append(P('<b>The Journal.</b> A character who searches the papers and succeeds on a DC 12 Intelligence '
                   '(Investigation) check finds Magistra Venn’s journal. Her last entry reads:',
                   'body', 'clue:journal'))
    story.append(P('“Tobin has been writing to someone in Darrowgate. Today I found the reply in his coat: three '
                   'hundred gold for ‘the item,’ signed only M. I have said nothing yet. Tonight I set the '
                   'sentinel to guard the weight, and the word stays with me.”', 'handout'))
    story.append(P('<b>The Dome Stair.</b> The desk blocking the stair weighs 300 pounds. Moving it quietly requires '
                   'a successful DC 12 Strength (Athletics) check; on a failure it scrapes loudly and wakes anyone '
                   'sleeping in the room. The stair beyond climbs to a trapdoor that Tobin has barred from above. '
                   'Breaking it requires a DC 15 Strength check and is loud. Tobin opens it for anyone who talks to '
                   'him through it and does not sound like a goblin.', 'body', 'exit:A4-A5'))
    story.append(P('The spiral stair leads down to the entry hall (area A2). The dome stair leads up to the orrery '
                   'dome (area A5).'))

    # A5
    area('A5', 'The Orrery Dome', 'npc:tobin')
    box('Cold light falls through a slot in the copper dome onto an enormous brass orrery: rings within rings, '
        'planets of polished stone on long arms, all of it hung from a central shaft that disappears into a dark '
        'hole in the floor. Lanterns with colored glass panes sit in a ring around the machine. A thin young man in '
        'an ink-stained coat rises from a nest of blankets, a crossbow aimed at your chest.')
    story.append(P('<b>Tobin Marsh.</b> Tobin (use the spy statistics, see SRD) has lived here for a month on '
                   'rainwater and stolen goblin food. He wants to get off the spur with the Starglass and sell it to '
                   'his buyer, and he wants no one to learn that he let the goblins in. He greets the characters as '
                   'rescuers and is friendly.'))
    story.append(P('Tobin tells the characters that the goblins murdered his mistress, that he has held them off '
                   'alone with his “ghost,” and that the Starglass was smashed in the attack. All three '
                   'statements are lies. A character who succeeds on a DC 13 Wisdom (Insight) check senses that he is '
                   'hiding something. Tobin knows the Starglass is hidden in the orrery’s counterweight—he '
                   'saw Venn take it below before the goblins seized her—but he does not know the sentinel’s '
                   'command word.'))
    story.append(P('<b>Tobin’s Letter.</b> Among Tobin’s blankets is a draft letter. A character who '
                   'searches the blankets finds it with a successful DC 12 Intelligence (Investigation) check, or a '
                   'DC 12 Dexterity (Sleight of Hand) check if Tobin is watching. It reads:', 'body', 'clue:letter'))
    story.append(P('“To M.— The item is not lost, only hidden. Get me off this rock and I will deliver it as '
                   'we agreed. —T.”', 'handout'))
    story.append(P('If the characters confront Tobin with the letter, or with Nim’s story and the journal '
                   'together, he confesses. He begs them to say nothing to the Collegium and tells them the glass is '
                   'in the counterweight. If cornered with no way out, he shoots the nearest character and tries to '
                   'slide down the counterweight shaft to reach the glass himself.'))
    story.append(P('<b>Counterweight Shaft.</b> The orrery’s central shaft passes through a hole in the floor 4 '
                   'feet across, and its chain is thick with grease. A character can climb into the hole and slide '
                   'down the chain 40 feet to area B5, dropping the last 10 feet from the shaft’s mouth in the '
                   'ceiling (a successful DC 10 Dexterity (Acrobatics) check avoids 3 (1d6) bludgeoning damage). The '
                   'greased chain can’t be climbed, and the shaft mouth is out of reach from below: the shaft is '
                   'a one-way route down.', 'body', 'exit:A5-B5'))
    story.append(P('<b>The Ghost Lanterns.</b> The colored lanterns and a speaking-tube in the wall, which ends in the '
                   'entry hall, are how Tobin works his ghost (see “The Ghost of the Spur”). The dome stair '
                   'leads down to the study (area A4).'))

    # ------------------------------------------------------------ chapter 2
    story.append(NextPageTemplate('chapter'))
    story.append(PageBreak())
    story.append(ChapterMark('Chapter 2: The Undervault'))
    story.append(P('Chapter 2: The Undervault', 'chapter', 'chapter:2'))
    story.append(P('Areas B1–B5 · the cellar, the cistern, the cell, the star crypt, and the counterweight '
                   'pit', 'chapter_sub'))
    story.append(NextPageTemplate('twocol'))
    story.append(FrameBreak())
    story.append(P('The undervault was cut into the spur long before Magistra Venn built her tower: an old cistern '
                   'and a small tomb, which she put to use as a cellar and as the pit for her orrery’s '
                   'counterweight. Ceilings are 8 feet high, the walls sweat with damp, and there is no light.'))

    area('B1', 'Cold Cellar')
    box('The stair ends in a low cellar that smells of earth and old apples. Barrels and crates have been smashed '
        'open and picked over. Something heavy has been dragged through the dust toward an archway on the far side, '
        'where water drips and echoes.')
    story.append(P('The drag marks were made when the goblins hauled Venn to her cell. Two giant rats (see SRD) are '
                   'gnawing at a burst sack of oats behind the barrels; they flee if either is hurt. Among the '
                   'wreckage, a character who succeeds on a DC 12 Wisdom (Perception) check finds a sealed jar of '
                   'honey and a bottle of good wine (10 gp) that the goblins missed.', 'body', 'enc:rats'))
    story.append(P('The stair climbs to the iron grille in the entry hall (area A2). The archway leads to the cistern '
                   'walk (area B2).'))

    area('B2', 'Cistern Walk')
    box('A stone walkway two feet wide crosses a black cistern. Water drips from a vaulted ceiling hung with pale, '
        'lumpy shapes. On the far side the walkway splits: one branch leads to a door of iron bars, the other to a '
        'crumbling arch carved with stars. In an alcove near you, a narrow stair climbs up into the wall.')
    story.append(P('<b>Stirges.</b> ' + AMBUSH_B2 + ' A character who looks up and succeeds on a DC 13 Wisdom '
                   '(Perception) check before reaching the midpoint realizes that the lumps are roosting stirges.',
                   'body', 'enc:stirges'))
    story.append(P('<b>The Cistern.</b> The water is 10 feet deep and very cold. A character hit by a stirge while on '
                   'the walkway must succeed on a DC 10 Dexterity saving throw or fall in. Climbing back onto the '
                   'walkway takes a successful DC 10 Strength (Athletics) check.'))
    story.append(P('The alcove stair climbs to the kitchen pantry (area A3); from this side it is not hidden. The '
                   'archway leads to the cold cellar (area B1). The barred door leads to the cell (area B3), and the '
                   'starred arch to the star crypt (area B4).'))

    area('B3', 'The Cell', 'npc:venn', 'npc:snikk')
    box('Behind the iron bars is a cell barely tall enough to stand in. A grey-haired woman in a torn scholar’s '
        'robe sits against the wall, a chain running from her ankle to a ring in the floor. She narrows her eyes '
        'against your light. “If you have come to ask about the full moon again,” she says, “the '
        'answer has not changed.”')
    story.append(P('<b>Guard.</b> A goblin (see SRD) named Snikk sits on a stool outside the bars. Unless the alarm '
                   'has been raised, he is half asleep (passive Wisdom (Perception) 7). He carries the keys to the '
                   'cell door and to Venn’s ankle chain.', 'body', 'enc:snikk'))
    story.append(P('<b>Magistra Ysolde Venn.</b> Venn (commoner, see SRD) is starved and stiff but sharp. She wants '
                   'to be free, to see the Starglass safe in the Collegium’s vault, and to learn who opened the '
                   'postern. At first she is indifferent and suspicious, and she tells the characters the same lie '
                   'she told Vrisk: that the Starglass can be found only by starlight on the night of the full moon. '
                   'She trusts characters who free her, or who show her the Collegium’s letter and succeed on a '
                   'DC 13 Charisma (Persuasion) check (made with advantage if they have done both). A trusting Venn '
                   'tells them the following:'))
    bullets(['The Starglass is inside the counterweight in area B5, behind a hatch in its upper face.',
             'A brass sentinel guards the counterweight. Saying the word “Perihelion” aloud near it makes '
             'it stand still.',
             'The iron door to the counterweight pit is locked, and the key was in her desk upstairs.',
             'She barred the postern herself at sundown on the night of the attack. Only she and Tobin were inside.'])
    anchor(story[-1], 'clue:venn')
    story.append(P('Venn does not know that Tobin is alive. Learning that he is, and learning of the letter, makes '
                   'her furious; she wants him delivered to the Collegium for judgment.'))
    story.append(P('Unlocking the cell door or the chain without Snikk’s keys requires thieves’ tools and a '
                   'successful DC 13 Dexterity check. The chain can’t be broken without a DC 20 Strength check. '
                   'The barred door leads back to the cistern walk (area B2).'))

    area('B4', 'Star Crypt')
    box('This vault is older than the tower above it. Faded stars are carved across the low ceiling, and three stone '
        'coffins lie open and empty along the walls. In the far wall is a door of black iron studded with brass '
        'rivets shaped like planets. Before it, a square brass plate is set flush into the floor.')
    story.append(P('<b>Chime Plate.</b> ' + TRIGGER_B4 + ' A character who searches the floor and succeeds on a DC '
                   '12 Wisdom (Perception) check notices that the plate is a pressure plate. It covers the whole '
                   'doorway, so it can’t be walked around, but a character can jump over it with a successful '
                   'DC 10 Strength (Athletics) check.', 'body', 'enc:chime'))
    story.append(P('<b>Iron Door.</b> The door is locked. The star-stamped key from Vrisk’s sack (area A4) opens '
                   'it. Without the key, a character can pick the lock with thieves’ tools and a successful DC 18 '
                   'Dexterity check; the door can’t be forced. From the B5 side, it opens with a simple lever.',
                   'body', 'exit:B4-B5'))
    story.append(P('<b>The Coffins.</b> The coffins are empty; Venn sent their bones to be reburied at Darrowgate '
                   'years ago. A character who searches the middle coffin finds a loose base board hiding Venn’s '
                   'spare lens-grinding kit (25 gp). The starred arch leads to the cistern walk (area B2). The iron '
                   'door leads to the counterweight pit (area B5).'))

    area('B5', 'Counterweight Pit')
    box('A tall, narrow shaft rises into darkness overhead. Hanging from a chain as thick as a man’s arm, a '
        'great drum of brass and lead turns slowly, a hand’s breadth above the floor. Beside it stands a '
        'figure of riveted brass seven feet tall, its faceplate a polished disk engraved with a single open eye. It '
        'does not move.')
    story.append(P('<b>Brass Sentinel.</b> ' + TRIGGER_B5 + ' It fights until destroyed but never leaves this room. '
                   'Speaking the command word at any time makes it stand down for 1 hour.', 'body', 'enc:sentinel'))
    story.append(P('<b>The Starglass.</b> A hatch in the counterweight’s upper face is closed with a simple '
                   'catch. A character who examines the counterweight finds it with a successful DC 12 Intelligence '
                   '(Investigation) check, or automatically if Venn or Tobin has described it. Inside, wrapped in '
                   'felt, is the Starglass: a disk of flawless rock crystal a foot across, set in a brass ring and '
                   'weighing 12 pounds. It is worth 750 gp to the Collegium, and far more to the right buyer.',
                   'body', 'item:starglass'))
    story.append(P('The iron door leads to the star crypt (area B4). The shaft’s mouth in the ceiling, 10 feet '
                   'up, leads to the orrery dome (area A5), but it can’t be climbed from here.'))

    story.append(P('Concluding the Adventure', 'h1', 'conclusion'))
    story.append(P(ENDING))
    story.append(P('Provost Quill pays 150 gp for the Starglass and 100 gp more if Venn returns alive. If the '
                   'characters bring Tobin to Darrowgate with his letter, the Collegium expels him and hands him to '
                   'the city watch, and Venn insists on paying the characters a further 50 gp from her own purse. If '
                   'Tobin goes free, he is not seen again—but someone who signs himself “M.” still '
                   'wants the glass.'))
    story.append(P('<b>Experience.</b> In addition to experience for defeating monsters, award 150 XP to each '
                   'character if the Starglass is recovered and 100 XP if Venn is rescued.'))

    story.append(P('Appendix: Brass Sentinel', 'h1', 'appendix'))
    story.append(P('Magistra Venn built the brass sentinel from a design she bought from a clockmaker in Darrowgate. '
                   'It obeys a single command word and guards a single object. Others like it may stand guard '
                   'wherever a scholar has something worth keeping.'))
    sb = statblock_flowables(BRASS_SENTINEL, S, CW - 12, ACCENT)
    t = WholeTable([[f] for f in sb], colWidths=[CW])
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f3ead3')),
                           ('LINEABOVE', (0, 0), (-1, 0), 2.5, ACCENT), ('LINEBELOW', (0, -1), (-1, -1), 2.5, ACCENT),
                           ('LEFTPADDING', (0, 0), (-1, -1), 6), ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                           ('TOPPADDING', (0, 0), (-1, -1), 0.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 0.5)]))
    anchor(t, 'stat:brass_sentinel')
    story.append(t)

    # ------------------------------------------------------------ page templates
    def decorate(canvas, doc):
        canvas.saveState()
        chapter = getattr(canvas, '_kit_chapter', '')
        canvas.setFont('Helvetica', 7.5)
        canvas.setFillColor(ACCENT)
        if doc.page > 1:
            canvas.drawString(M, PH - 0.45 * inch, TITLE.upper())
            canvas.drawRightString(PW - M, PH - 0.45 * inch, chapter.upper())
            canvas.setStrokeColor(ACCENT)
            canvas.setLineWidth(0.6)
            canvas.line(M, PH - 0.5 * inch, PW - M, PH - 0.5 * inch)
        canvas.setFillColor(colors.HexColor('#555555'))
        canvas.drawString(M, 0.45 * inch, FOOTER)
        canvas.drawRightString(PW - M, 0.45 * inch, str(doc.page))
        canvas.restoreState()

    def columns(top_reserved):
        h = BODY_H - top_reserved
        return [Frame(M, BOT, CW, h, id='left', leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
                Frame(M + CW + GUT, BOT, CW, h, id='right', leftPadding=0, rightPadding=0, topPadding=0,
                      bottomPadding=0)]

    front_h = 2.15 * inch
    chap_h = 0.85 * inch
    front = [Frame(M, PH - TOP - front_h, PW - 2 * M, front_h, id='title', leftPadding=0, rightPadding=0)] + \
        columns(front_h + 0.1 * inch)
    chap = [Frame(M, PH - TOP - chap_h, PW - 2 * M, chap_h, id='chaptitle', leftPadding=0, rightPadding=0)] + \
        columns(chap_h + 0.1 * inch)
    doc = TrackingDoc(out_path, pagesize=letter, title=TITLE, author='Synthetic Test Press')
    doc.addPageTemplates([PageTemplate(id='front', frames=front, onPageEnd=decorate),
                          PageTemplate(id='chapter', frames=chap, onPageEnd=decorate),
                          PageTemplate(id='twocol', frames=columns(0), onPageEnd=decorate)])
    doc.build(story)
    return doc.anchors, doc.page
