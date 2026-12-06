"""Book A: The Millrace Hollow. Single column, numbered areas "1. Name", shaded read-aloud, sidebars.

Original synthetic test content for Kit. Not derived from any published adventure.
"""
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import Frame, PageTemplate

from common import (FOOTER, CENTER, Paragraph, Spacer, TrackingDoc, anchor, bullet_list, colors, para_style,
                    shaded_box, statblock_flowables)

TITLE = 'The Millrace Hollow'
FILE = 'book_a_millrace_hollow.pdf'

# ---------------------------------------------------------------- load-bearing sentences (shared with the key)
AMBUSH_5 = ('If the characters break open the trapdoor, or if any character descends the ladder without '
            'succeeding on a DC 12 Dexterity (Stealth) check, Dace sees them. He yanks the alarm cord, raising '
            'the alarm (see “The Alarm Bell”), and then attacks.')
AMBUSH_6 = ('Three giant rats (see SRD) nest in the alcoves. If a character wades past the midpoint of the '
            'culvert, the rats leap from the alcoves and attack. Any character with a passive Wisdom '
            '(Perception) score lower than 13 is surprised.')
AMBUSH_8 = ('A silt gulper (see the stat block at the end of this adventure) lies buried in the silt at the '
            'bottom of the pool. If a creature enters the water—including a character swept over the '
            'spillway from area 6—the gulper rises and attacks it. A creature moving along the ledge is '
            'attacked only if it fails a DC 10 Dexterity (Acrobatics) check and slips into the pool.')
LANDING_9 = ('Two bandits (see SRD) guard the landing and Wren Fenn. If the alarm has not been raised, they are '
             'bored and inattentive (passive Wisdom (Perception) 8). If the characters are spotted at the landing, '
             'one bandit rings the bell, raising the alarm, and both attack.')
CORVA_WAKE = ('Corva sleeps until the alarm is raised, or until 3 hours after the adventure begins, when she rises '
              'to oversee the loading. A sleeping Corva wakes if a creature within 10 feet of her fails a DC 13 '
              'Dexterity (Stealth) check.')
RISING = ('After 1 hour, the water backed up behind the jammed wheel has risen to chest height in the flooded '
          'culvert (area 6). After 3 hours, the culvert is flooded to the roof, and a character can pass '
          'through it only by swimming underwater. Freeing the wheel (area 3) drains it to knee height.')
LAST_CRATES = ('Corva’s crew finishes loading the boat 4 hours after the adventure begins. At that point, '
               'if she has not already done so, Corva puts Wren aboard and casts off downstream. If the '
               'characters have not freed Wren by then, she is gone.')
ALARM_ITEMS = [
    '<b>Immediately:</b> Corva wakes, takes her ledger from the strongbox in area 10, and goes to the '
    'landing. The bandits at the landing put Wren into the boat.',
    '<b>After 3 rounds:</b> Pim and Hobb take up positions at the top of the stair in area 7 with crossbows '
    'loaded, watching the chute door and the crawl-hole.',
    '<b>After 10 minutes:</b> Corva casts off with Wren and two bandits rowing. The boat vanishes downstream. '
    'Unless the characters reach the landing (area 9) before then, Wren is lost and the adventure ends.',
]
ENDING = ('The adventure ends when Wren Fenn is brought back to the mill yard (area 1). It also ends, badly, '
          'if Corva’s boat leaves the Hollow with Wren aboard.')

SILT_GULPER = {
    'name': 'Silt Gulper',
    'type': 'Medium monstrosity, unaligned',
    'Armor Class': '12 (natural armor)',
    'Hit Points': '32 (5d8 + 10)',
    'Speed': '10 ft., swim 40 ft.',
    'abilities': {'STR': '15 (+2)', 'DEX': '12 (+1)', 'CON': '14 (+2)', 'INT': '2 (–4)',
                  'WIS': '12 (+1)', 'CHA': '3 (–4)'},
    'details': [('Skills', 'Stealth +3'), ('Senses', 'blindsight 30 ft., passive Perception 11'),
                ('Languages', '—'), ('Challenge', '1/2 (100 XP)')],
    'traits': [('Amphibious', 'The gulper can breathe air and water.'),
               ('Silt Cloud', 'While the gulper is underwater and hasn’t moved on its turn, it is heavily '
                              'obscured to creatures outside the water.')],
    'actions': [('Bite', '<i>Melee Weapon Attack:</i> +4 to hit, reach 5 ft., one target. <i>Hit:</i> 7 (1d10 + 2) '
                         'piercing damage. If the target is Medium or smaller, it is grappled (escape DC 12). '
                         'Until this grapple ends, the gulper can’t bite another target.'),
                ('Drag Down', 'The gulper swims up to half its speed, pulling a creature it has grappled along '
                              'with it. A creature pulled underwater must begin holding its breath.')],
}


def styles():
    s = {}
    s['title'] = para_style('title', fontName='Helvetica-Bold', fontSize=26, leading=30, alignment=CENTER,
                            textColor=colors.HexColor('#5a1e0e'), spaceAfter=4)
    s['subtitle'] = para_style('subtitle', fontName='Times-Italic', fontSize=12, leading=15, alignment=CENTER,
                               spaceAfter=14)
    s['h1'] = para_style('h1', fontName='Helvetica-Bold', fontSize=16, leading=20, spaceBefore=10, spaceAfter=6,
                         textColor=colors.HexColor('#5a1e0e'), keepWithNext=1)
    s['area'] = para_style('area', fontName='Times-Bold', fontSize=14, leading=17, spaceBefore=12, spaceAfter=5,
                           textColor=colors.HexColor('#5a1e0e'), keepWithNext=1)
    s['body'] = para_style('body', fontSize=10.5, leading=13.5)
    s['box'] = para_style('box', fontName='Times-Roman', fontSize=10.5, leading=13.5, spaceAfter=0)
    s['handout'] = para_style('handout', fontName='Times-Italic', fontSize=10.5, leading=13.5, leftIndent=24,
                              rightIndent=24)
    s['side_title'] = para_style('side_title', fontName='Helvetica-Bold', fontSize=10.5, leading=13, spaceAfter=2)
    s['side'] = para_style('side', fontName='Helvetica', fontSize=9, leading=11.5, spaceAfter=3)
    s['bullet'] = para_style('bullet', fontSize=10.5, leading=13.5, leftIndent=14, firstLineIndent=-8)
    s['sb_name'] = para_style('sb_name', fontName='Times-Bold', fontSize=13, leading=15,
                              textColor=colors.HexColor('#5a1e0e'), spaceAfter=0)
    s['sb_body'] = para_style('sb_body', fontName='Times-Roman', fontSize=10, leading=12, spaceAfter=2)
    s['sb_center'] = para_style('sb_center', fontName='Times-Roman', fontSize=9.5, leading=11, alignment=CENTER,
                                spaceAfter=0)
    s['sb_section'] = para_style('sb_section', fontName='Times-Bold', fontSize=11.5, leading=14, spaceBefore=4,
                                 spaceAfter=2, textColor=colors.HexColor('#5a1e0e'))
    return s


def build(out_path):
    S = styles()
    W = letter[0] - 2 * 0.9 * inch
    story = []
    P = lambda text, st='body', *keys: anchor(Paragraph(text, S[st]), *keys)
    BOX_FILL = colors.HexColor('#ece4d4')
    SIDE_FILL = colors.HexColor('#dfe8ef')

    def box(text, *keys):
        t = shaded_box([Paragraph(text, S['box'])], W, BOX_FILL)
        anchor(t, *keys)
        story.append(t)
        story.append(Spacer(1, 7))

    def sidebar(title, paras, *keys, bullets=None):
        rows = [Paragraph(title, S['side_title'])] + [Paragraph(p, S['side']) for p in paras]
        if bullets:
            rows += [Paragraph('<font name="Symbol">\u2022</font> ' + b, S['side']) for b in bullets]
        t = shaded_box(rows, W - 40, SIDE_FILL, border=colors.HexColor('#5b7c99'))
        t.hAlign = 'CENTER'
        anchor(t, *keys)
        story.append(Spacer(1, 4))
        story.append(t)
        story.append(Spacer(1, 9))

    def area(num, name, *keys):
        story.append(P('%s. %s' % (num, name), 'area', 'loc:%s' % num, *keys))

    # ------------------------------------------------------------ opening
    story.append(P(TITLE, 'title'))
    story.append(P('An adventure for one to four characters of 1st level · Synthetic Test Press Module A',
                   'subtitle'))
    story.append(P('Harrow Mill has ground the grain of Pellin Vale for ninety years. Three nights ago its great '
                   'wheel jammed fast, and the next morning the miller’s daughter was gone from her bed. The '
                   'miller swears that river goblins took her. The truth is waiting below the millrace, in a cave '
                   'the miller has been renting to smugglers.'))
    story.append(P('This adventure is designed to be played in a single session of three to four hours. It works '
                   'best for a small party, and includes advice for running it for a single character.'))

    story.append(P('Adventure Background', 'h1', 'background'))
    story.append(P('Aldous Fenn inherited Harrow Mill from his father, and with it a stack of debts the mill has '
                   'never earned enough to pay. Last spring a smuggler named Corva Stitch offered him a way out: '
                   'forty silver pieces a month for the use of a forgotten door. Behind the mill’s grain chute, '
                   'a panel opens onto a stair that drops into the Hollow, a natural cave that runs down to a '
                   'stretch of Pellin Creek flowing underground. Corva’s crew have used it ever since to move '
                   'untaxed brandy and stolen goods by boat, unseen by the toll-keepers on the vale road.'))
    story.append(P('Aldous’s daughter Wren, sixteen and nobody’s fool, noticed the boot prints in the flour '
                   'and the voices in the walls. Four nights ago she followed the smugglers through the chute door. '
                   'Corva’s crew caught her. Rather than kill the miller’s child—and lose the '
                   'miller’s cooperation—Corva kept her. To discourage anyone from following, the smugglers '
                   'wedged a timber into the mill wheel, which backed water up into the old culvert beneath the '
                   'mill.'))
    story.append(P('Aldous knows exactly where his daughter is. He cannot go to the reeve without confessing his own '
                   'crime, and he cannot face Corva’s crew alone. So he tells a story about river goblins to '
                   'any stranger with a sword, and hopes they will do what he cannot.'))
    story.append(P('Corva, for her part, has decided the Hollow is no longer safe. Her crew is loading the last of '
                   'the cache. When they are done, she will row away downstream and take Wren with her as insurance '
                   'against the miller’s tongue.'))

    sidebar('Running This Adventure for One Character',
            ['Harrow Mill is built to be talked through as much as fought through. A lone character who bargains '
             'with Pim Garrow (area 7), uses the smugglers’ password, and keeps the alarm bell quiet can '
             'finish the adventure without drawing a blade.',
             'If you run the adventure for one character, make these changes: Hobb (area 7) is asleep and wakes '
             'only if combat breaks out next to him; only two bandits wait at the landing (area 9); and Corva '
             'Stitch offers terms as soon as she has taken any damage.'], 'sidebar:solo')

    story.append(P('Adventure Hook', 'h1'))
    story.append(P('The characters are traveling the vale road at dusk when they come to the lane for Harrow Mill. '
                   'Alternatively, the reeve of Pellin has heard that the mill wheel stopped and asks them to find '
                   'out why, for a fee of 10 gp. Either way, the adventure begins when the characters arrive in the '
                   'mill yard (area 1).'))

    story.append(P('Time in the Hollow', 'h1', 'timed'))
    story.append(P('The adventure begins at dusk. Keep rough track of time once the characters reach the mill; '
                   'several things happen on a schedule whatever the characters do.'))
    story.append(P('<b>Rising Water.</b> ' + RISING, 'body', 'timed:rising'))
    story.append(P('<b>The Last Crates.</b> ' + LAST_CRATES, 'body', 'timed:last_crates'))
    story.append(P('<b>The Alarm Bell.</b> If the smugglers learn that intruders are in the Hollow, they act '
                   'quickly. See the sidebar “The Alarm Bell” in area 5.'))

    sidebar('Finishing the Adventure', [ENDING, 'See “Concluding the Adventure” for rewards and '
                                                 'what becomes of the Fenn family.'], 'ending')

    # ------------------------------------------------------------ keyed areas
    story.append(P('Harrow Mill and the Hollow', 'h1', 'keyed'))
    story.append(P('Unless noted otherwise, the mill’s rooms are unlit after dark, ceilings in the mill are 10 '
                   'feet high, and the floors are pine boards dusted with flour. In the Hollow, the cave ceilings '
                   'are 8 to 15 feet high, the stone is slick, and the noise of rushing water is everywhere: '
                   'creatures in the Hollow have disadvantage on Wisdom (Perception) checks that rely on hearing, '
                   'except in area 10.'))

    # 1
    area(1, 'Mill Yard', 'npc:aldous')
    box('The lane ends in a rutted yard before a tall timber mill. Its great wheel stands motionless in the '
        'millrace, water heaping white against a beam wedged between two paddles. Lamplight shows in a lower '
        'window. A broad man in a flour-dusted apron hurries across the mud toward you, twisting a cap in his '
        'hands. “Please,” he says. “You have weapons. Please—they took my girl.”')
    story.append(P('This is Aldous Fenn (commoner, see SRD), the miller. He tells the following story, all of it '
                   'false except the last part: river goblins have been stealing grain for a month, they jammed '
                   'his wheel three nights ago, and the next morning his daughter Wren was gone. He offers 25 gp, '
                   'all the coin he has, to anyone who brings her back. The coins are bright new silver and gold, '
                   'which a character who handles them may find odd for a miller in debt.'))
    story.append(P('Aldous points the characters to the wheel pit (area 3), where he says the goblins come and go '
                   '“through the water.” He does not mention the trapdoor or the grain chute.'))
    story.append(P('<b>The Oiled Key.</b> An iron key hangs from Aldous’s belt. A character who succeeds on a '
                   'DC 12 Wisdom (Perception) check notices that the key gleams with fresh oil. If asked about it, '
                   'Aldous says it opens the trapdoor in the mill floor, which has been “rusted shut for '
                   'years.” A character who succeeds on a DC 13 Wisdom (Insight) check can tell he is lying.',
                   'body', 'clue:key'))
    story.append(P('<b>Breaking Aldous.</b> If the characters confront Aldous with any two of the clues listed in '
                   'the sidebar “What Aldous Knows,” he breaks down and tells the truth: the chute door in '
                   'area 2, Corva Stitch and her boat, and the forty silver a month. He hands over the trapdoor key '
                   'and begs the characters not to tell the reeve. A character can also force a confession with '
                   'only one clue by succeeding on a DC 15 Charisma (Intimidation or Persuasion) check.'))
    story.append(P('The mill door opens into the grinding floor (area 2). A muddy footpath runs down the bank to '
                   'the wheel pit (area 3).'))
    sidebar('What Aldous Knows',
            ['Aldous Fenn wants his daughter back without the reeve ever learning of his bargain. He knows '
             'everything about the smugglers: the secret door behind the grain chute, Corva Stitch’s name, '
             'that her crew numbers six, and that they mean to leave soon. He lies about the river goblins and '
             'about the trapdoor. He is friendly but evasive; once exposed, he becomes desperate and does '
             'whatever the characters ask.',
             'Four clues can be used to break his story:'],
            'sidebar:aldous',
            bullets=['the oiled key on his belt (area 1);', 'the boot prints in the flour (area 2);',
                     'Wren’s diary (area 4);', 'Corva’s ledger (area 10).'])

    # 2
    area(2, 'Grinding Floor')
    box('Two millstones as wide as cart wheels sit silent beneath a canopy of wooden gears. Flour lies in a fine '
        'pale skin over everything. A ladder climbs to a loft. Against the far wall, a square wooden grain chute '
        'runs down from the ceiling into a boxed bin at floor level. In the middle of the floor, an iron-bound '
        'trapdoor is fastened with a heavy padlock.')
    story.append(P('<b>Boot Prints.</b> A character who examines the floor and succeeds on a DC 10 Wisdom '
                   '(Survival) or Intelligence (Investigation) check notices that the flour has been churned by '
                   'hobnailed boots—many more feet than one miller’s. The tracks lead to the grain bin at '
                   'the base of the chute and stop at the wall, as though the walkers went through it.',
                   'body', 'clue:prints'))
    story.append(P('<b>The Chute Door.</b> The back of the grain bin is a panel that swings inward on oiled hinges. '
                   'It is a secret door: a character who searches the bin finds it with a successful DC 13 Wisdom '
                   '(Perception) check, or automatically if the character is following the boot prints or already '
                   'knows the door is there. Beyond it, a narrow stair cut in the rock spirals down to area 7.',
                   'body', 'exit:2-7'))
    story.append(P('<b>The Trapdoor.</b> The padlock opens with Aldous’s key. Without it, a character can pick '
                   'the lock with thieves’ tools and a successful DC 12 Dexterity check, or break the hasp with '
                   'a successful DC 15 Strength check. Breaking the hasp is loud: the bandit in area 5 hears it '
                   'automatically. A ladder below the trapdoor leads down to the undercroft (area 5).',
                   'body', 'exit:2-5'))
    story.append(P('The ladder leads up to the loft (area 4). The mill door leads back out to the yard (area 1).'))

    # 3
    area(3, 'Wheel Pit')
    box('Steps cut into the bank lead down to a stone pit where the wheel’s lowest paddles dip into the race. '
        'Water foams against the jammed timber and spills sideways into a low arch beneath the mill, black and '
        'fast.')
    story.append(P('The timber jammed in the wheel is an oak beam with a smugglers’ mark—a circle crossed '
                   'by a wavy line—burned into one end. A character who succeeds on a DC 11 Intelligence '
                   '(History) check recognizes the mark of the vale’s smugglers. This is not goblin work.',
                   'body', 'clue:beam'))
    story.append(P('<b>Freeing the Wheel.</b> A character who succeeds on a DC 14 Strength (Athletics) check levers '
                   'the beam free. The wheel groans and turns, and the water in the culvert (area 6) drops to knee '
                   'height. The noise carries: the bandit in area 5 rings the alarm bell (see “The Alarm '
                   'Bell”).'))
    story.append(P('Behind the wheel, a gap between the paddles and the wall leads into the flooded culvert (area '
                   '6). A character must squeeze through, then wade. The steps climb back to the yard (area 1).'))

    # 4
    area(4, 'The Loft')
    box('Sacks of grain are stacked under the eaves. At the gable end, behind a curtain of sacking, a narrow bed, '
        'a stool, and a shelf of carved wooden birds make a small, tidy room.')
    story.append(P('This is Wren’s room. A character who searches it finds her diary under the mattress with a '
                   'successful DC 10 Intelligence (Investigation) check. The last entry reads:', 'body', 'clue:diary'))
    story.append(P('“Father has new silver and will not say where it comes from. There are boot marks in the '
                   'flour every morning, and I hear men laughing inside the wall after dark. He told me never to '
                   'touch the grain bin. Tonight I will see where they go.”', 'handout'))
    story.append(P('A character who has read the entry and then searches the grain bin in area 2 finds the chute '
                   'door automatically. The ladder leads down to the grinding floor (area 2).'))

    # 5
    area(5, 'The Undercroft', 'npc:dace')
    box('The ladder descends into a low stone cellar filled with the mill’s slow machinery. A great toothed '
        'gear, taller than a man, meshes with the wheel’s axle where it pierces the wall. The air is wet and '
        'cold. Against the outer wall a wooden hatch is set into the floor, and from beneath it comes the sound of '
        'rushing water.')
    story.append(P('<b>Hidden Sentry.</b> A bandit (see SRD) named Dace keeps watch here, hidden behind the great '
                   'gear with a shuttered lantern and the alarm cord within reach. ' + AMBUSH_5 + ' A character '
                   'who comes down quietly can spot the lantern’s thin glow on the wall behind the gear with a '
                   'successful DC 12 Wisdom (Perception) check; if Dace is spotted before he notices the '
                   'characters, he is surprised.', 'body', 'enc:dace'))
    story.append(P('Dace is a coward. If he is reduced to half his hit points or fewer, he surrenders and tells the '
                   'characters that Wren is alive and tied up at the landing.'))
    story.append(P('<b>Sluice Hatch.</b> The hatch opens onto the flooded culvert (area 6), 4 feet below. '
                   '<b>Crawl-Hole.</b> Behind a stack of empty sacks, a ragged hole has been knocked through the back '
                   'wall. It is easy to find (DC 10 Wisdom (Perception)) and leads into the smugglers’ stair in '
                   'area 7. A Medium character must crawl to pass through. The ladder climbs to the trapdoor in the '
                   'grinding floor (area 2); while the padlock above is fastened, the trapdoor can\u2019t be opened '
                   'from below.'))
    sidebar('The Alarm Bell',
            ['A cord runs from the undercroft (area 5) through a hole in the rock to a brass bell hung over the '
             'landing (area 9). The smugglers also shout and whistle if they are attacked. The alarm is raised if '
             'the bell is rung or if any fight with the smugglers lasts more than 2 rounds. Once the alarm is '
             'raised, the smugglers react as follows:'],
            'timed:alarm', bullets=ALARM_ITEMS)

    # 6
    area(6, 'Flooded Culvert')
    box('A stone-lined tunnel carries the overflow beneath the mill. Black water swirls waist-deep, pulling '
        'steadily toward the far end, where the tunnel drops away with a roar into the dark. Square alcoves, once '
        'used to hold sluice boards, line both walls just above the waterline.')
    story.append(P('The water is waist-deep when the adventure begins (see “Rising Water” for how it '
                   'changes). Wading counts as difficult terrain.'))
    story.append(P('<b>Rats.</b> ' + AMBUSH_6, 'body', 'enc:rats'))
    story.append(P('<b>The Spillway.</b> The far end of the culvert is a spillway that plunges into the Hollow. A '
                   'creature that ends its turn within 10 feet of the far end must succeed on a DC 12 Strength '
                   '(Athletics) check or be swept over the edge, falling 15 feet into the pool in area 8 (no damage; '
                   'the pool is deep). A creature can also choose to go over. The spillway can’t be climbed '
                   'from below: the culvert leads to area 8 one way only.', 'body', 'exit:6-8'))
    story.append(P('The gap behind the wheel leads back to the wheel pit (area 3). The sluice hatch in the ceiling '
                   'near the middle of the tunnel leads up to the undercroft (area 5).'))

    # 7
    area(7, 'Smugglers’ Stair', 'npc:pim')
    box('A stair cut into raw rock spirals down from the mill above and ends in a long chamber stacked with crates '
        'and casks. A lantern hangs from a hook. A young man, little more than a boy, is prying the lid off a crate '
        'with a crowbar; another man snores on a pile of sacking, a bottle cradled against his chest. Beyond them, '
        'the passage slopes down toward the sound of rushing water.')
    story.append(P('Pim Garrow and Hobb are bandits (see SRD). Hobb is drunk and asleep; he wakes only if combat '
                   'breaks out within 10 feet of him or someone shouts. Pim is working and does not expect anyone to '
                   'come down the stair, since only Corva’s crew use it.'))
    story.append(P('<b>Pim Garrow.</b> Pim joined Corva’s crew for the pay, not for kidnapping, and he does not '
                   'like what is being done to Wren. If a character speaks to him before any violence, he is '
                   'indifferent. A character who offers him safe conduct out of the vale or a bribe of at least 10 '
                   'gp, and succeeds on a DC 12 Charisma (Persuasion) check, makes him friendly. (Offering both makes '
                   'the check unnecessary.) A friendly Pim tells the characters the smugglers’ password '
                   '(“Grey Heron”), that Wren is tied up in the boat at the landing, that Corva sleeps in '
                   'the curtained nook beyond the landing, and that she plans to cast off once the last crates are '
                   'aboard.', 'body', 'npc:pim:detail'))
    story.append(P('Pim lies about one thing: he claims a dozen more of Corva’s men are waiting at the landing. '
                   'A character who succeeds on a DC 12 Wisdom (Insight) check realizes he is exaggerating; there '
                   'are only two.'))
    story.append(P('<b>If the Alarm Has Been Raised.</b> Three rounds after the alarm, Pim and Hobb are awake and '
                   'kneeling at the top of the stair with light crossbows, covering the chute door and the '
                   'crawl-hole. They shout a warning down to the landing as soon as they see intruders.',
                   'body', 'enc:stair'))
    story.append(P('<b>Treasure.</b> The crates hold eight casks of brandy (10 gp each, but heavy) and bolts of dyed '
                   'wool. Under the sacking where Hobb sleeps are his wages: 14 sp.'))
    story.append(P('The stair climbs to the chute door (area 2). The crawl-hole leads to the undercroft (area 5). '
                   'The sloping passage descends 60 feet to the landing (area 9).'))

    # 8
    area(8, 'Spillway Pool')
    box('Water thunders from a hole high in the cave wall into a wide, churning pool. The surface is thick with '
        'grey silt that turns in slow clouds. A narrow ledge, slick with spray, runs around the edge of the pool '
        'toward a rough chimney in the rock.')
    story.append(P('<b>Silt Gulper.</b> ' + AMBUSH_8, 'body', 'enc:gulper'))
    story.append(P('<b>The Chimney.</b> A character on the ledge can climb the chimney to the landing (area 9) with a '
                   'successful DC 10 Strength (Athletics) check. The chimney comes out behind a stack of crates at '
                   'the landing, so a character who climbs it quietly is not noticed by the bandits there unless '
                   'they are already alert.'))
    story.append(P('<b>Treasure.</b> In the silt lie the bones of a smuggler who drowned here last winter, with a '
                   'belt pouch holding 9 gp and a silver ring worth 15 gp.'))

    # 9
    area(9, 'Hollow Landing', 'npc:wren')
    box('The cave opens onto a rock shelf beside a black, fast-moving river that comes out of one tunnel and '
        'vanishes into another. A flat-bottomed boat is tied to an iron ring, half loaded with crates. A girl with '
        'flour-pale hair sits in its stern, her wrists bound. Two men lounge on casks near a brass bell hung from '
        'a bracket in the rock. Beyond them, a curtain of old sailcloth covers a cave mouth.')
    story.append(P(LANDING_9 + ' A character who arrives by the passage from area 7 and gives the password '
                   '“Grey Heron” is taken for a new hire sent by Corva; the bandits ignore that character '
                   'unless they see Wren being freed. A character who succeeds on a DC 12 Dexterity (Stealth) check '
                   'can reach the boat unseen.', 'body', 'enc:landing'))
    story.append(P('<b>Wren Fenn.</b> Wren (commoner, see SRD) is bound but unhurt. She wants to go home, and she '
                   'wants her father free of Corva, though she will not see him hanged. If asked who let the '
                   'smugglers into the mill, she says, “I don’t know.” A character who succeeds on a '
                   'DC 12 Wisdom (Insight) check can tell she is protecting someone. She knows that Corva keeps her '
                   'ledger in a strongbox in the nook (area 10) and wears its key on a chain around her neck. She '
                   'also knows the boat has a drain plug under the stern seat: a character who pulls it (an action) '
                   'sinks the boat in 2 rounds, stranding the smugglers.', 'body', 'npc:wren:detail'))
    story.append(P('<b>Casting Off.</b> Untying the boat takes an action. Once Corva is aboard, the boat moves '
                   'downstream at 30 feet per round and is out of sight after 2 rounds.'))
    story.append(P('The sloping passage climbs to area 7. The chimney behind the crates descends to the ledge in '
                   'area 8. The curtained cave mouth leads to area 10.'))

    # 10
    area(10, 'Corva’s Nook', 'npc:corva')
    box('Behind the sailcloth is a small, dry cave furnished with a camp bed, a folding table, and an iron-banded '
        'strongbox. A woman with cropped grey hair and a scar through one eyebrow lies on the camp bed, fully '
        'dressed, her boots on and a sword within reach.')
    story.append(P('Corva Stitch (bandit captain, see SRD) leads the smugglers. She wants to finish moving the '
                   'cache, get downstream with Wren as insurance, and keep her ledger out of the reeve’s hands. '
                   'She knows everything about her arrangement with Aldous Fenn.'))
    story.append(P('<b>Asleep.</b> ' + CORVA_WAKE, 'body', 'enc:corva'))
    story.append(P('<b>Parley.</b> Corva prefers a deal to a fight she might lose. She opens with two lies: that the '
                   'reeve takes a share of her profits, so the miller will hang if she is taken, and that Wren came '
                   'with her willingly. A character who succeeds on a DC 14 Wisdom (Insight) check sees through '
                   'both. If Corva is reduced to half her hit points or fewer, or if the characters have already '
                   'freed Wren, she offers terms: she leaves the girl and rows away, and the characters let her go. '
                   'She will not part with the ledger unless forced.'))
    story.append(P('<b>The Ledger.</b> The strongbox is locked; its key hangs around Corva’s neck. A character '
                   'can pick the lock with thieves’ tools and a successful DC 13 Dexterity check. Inside are '
                   '60 sp, 12 gp, and Corva’s ledger. Among its entries, repeated every month, is this one:',
                   'body', 'clue:ledger'))
    story.append(P('“A.F. — chute door and silence — 40 sp. Paid.”', 'handout'))
    story.append(P('The ledger is proof of Aldous’s bargain, and of a year of Corva’s smuggling. The reeve '
                   'of Pellin will pay 50 gp for it. The only way out of the nook is the curtain back to the landing '
                   '(area 9).'))

    # conclusion
    story.append(P('Concluding the Adventure', 'h1', 'conclusion'))
    story.append(P(ENDING))
    story.append(P('If Wren comes home, Aldous pays the promised 25 gp. What happens next depends on what the '
                   'characters know. If they hand the ledger to the reeve, Aldous is fined heavily and loses the '
                   'mill, but Wren pleads for him and he is not hanged. If the characters keep his secret, Aldous '
                   'swears to brick up the chute door. Wren may ask the characters to choose; she wants her father '
                   'safe, but she also wants him free of Corva for good.'))
    story.append(P('If Corva escapes with Wren, the miller goes to the reeve the next morning and confesses '
                   'everything, hoping the reeve’s men can catch the boat downstream. That is the beginning of '
                   'another adventure.'))
    story.append(P('<b>Experience.</b> In addition to experience for defeating monsters, award 100 XP to each '
                   'character if Wren is returned, and 50 XP if the ledger reaches the reeve.'))

    story.append(P('Appendix: New Creature', 'h1'))
    story.append(P('A silt gulper is a blind, wide-mouthed fish as long as a man, with a jaw like a coal scuttle. It '
                   'lies buried in the mud of underground pools and rises at any splash.'))
    story.extend(statblock_flowables(SILT_GULPER, S, W, colors.HexColor('#5a1e0e'),
                                     anchor_keys=('stat:silt_gulper',)))

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(colors.HexColor('#555555'))
        canvas.drawCentredString(letter[0] / 2.0, 0.5 * inch, FOOTER)
        canvas.drawRightString(letter[0] - 0.9 * inch, 0.5 * inch, str(doc.page))
        canvas.restoreState()

    doc = TrackingDoc(out_path, pagesize=letter, title=TITLE, author='Synthetic Test Press',
                      leftMargin=0.9 * inch, rightMargin=0.9 * inch, topMargin=0.8 * inch, bottomMargin=0.9 * inch)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id='main')
    doc.addPageTemplates([PageTemplate(id='single', frames=[frame], onPage=on_page)])
    doc.build(story)
    return doc.anchors, doc.page
