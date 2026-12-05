# Synthetic test books for Kit

Three ORIGINAL, copyright-free D&D 5e modules made as development and test data (no text from any published
adventure). Each `*.pdf` has a matching `*.key.json` answer key with locations, exits, NPCs, encounters and their
triggers, clues and secrets, timed events, the ending condition, a speedrun path, and three resume start points.
To rebuild: `cd src && python3 build_all.py && python3 verify.py`. The sources in `src/` are the single source of
truth, and page numbers in the keys are taken from the build.

## Book A: The Millrace Hollow (`book_a_millrace_hollow.pdf`, 8 pp.)
- Layout: single column, numbered areas "1. Mill Yard" ... "10. Corva's Nook", shaded read-aloud boxes, blue bordered sidebars.
- Story: a miller's daughter is held by the smugglers her father secretly rents a hidden door to. Level 1, 1-4 PCs.
- Graph: 10 areas, including a locked trapdoor, a secret chute door, a hidden crawl-hole, and a one-way spillway (6 -> 8).
- World: 4 main NPCs (Aldous, Wren, Corva, Pim) plus 2 minor ones, 3 hidden ambushes, a 5-clue chain, an alarm bell (immediately / 3 rounds / 10 minutes), rising water (1 h / 3 h), and the boat leaving after 4 h.
- Custom stat block: Silt Gulper. Ending: Wren is back in the mill yard (fails if the boat leaves with her).

## Book B: The Starglass of Hollin Spur (`book_b_starglass_of_hollin_spur.pdf`, 6 pp.)
- Layout: TWO-COLUMN pages. Page 1 is front matter (title, credits, how to use, background, hook); full-width chapter openers; running header.
- Areas A1-A5 come under "Chapter 1: The Tower" and B1-B5 under "Chapter 2: The Undervault". The stat block sits on a parchment box in a column.
- Story: an apprentice let goblins into his mistress's observatory to steal a lens. She is alive in the cellar; he is the "ghost" in the dome. Levels 2-3.
- Graph: a secret pantry stair, a barred door, a barricaded dome stair, an iron door, and a one-way counterweight shaft (A5 -> B5). 4 main NPCs (Venn, Tobin, Vrisk, Nim) plus Snikk; 3 hidden encounters; 5 clues.
- Timed: an alarm escalation, a hunting party after 1 hour, and the ghost at midnight. Custom: Brass Sentinel. Ending: leave the spur carrying the Starglass.

## Book C: A Tithe for the Grey Lady (`book_c_tithe_for_the_grey_lady.pdf`, 8 pp.)
- Layout: single column. Headings are NOT numbered (place names only). Read-aloud is italic with a left rule and no fill. The timeline and NPC roster are ruled tables.
- Structure: a village hub (Fairground, inn, Reeve's Hall, chapel, dye yard), a 12-mile trip on the Drove Road (Hanging Stones ambush), then a 4-room barrow. Levels 1-3.
- Story: the dyer robbed a barrow and is framing a tinker. The reeve's daughter took the withheld harvest tithe to the barrow, and the spirit there holds her until the stolen goods return.
- World: 6 main NPCs, each with wants, knowledge and lies, plus the cousins; 3 hidden ambushes (hounds at midnight, the cousins, the gallery hounds); an 11-clue chain; a day-by-day timeline with a deadline at Day 2 dusk.
- Graph: a secret robbers' cut, a sealed door, and a one-way rubble slide. Custom: Barrow Hound. Ending: brooch, comb and cup laid on the bier, and Bryony brought home.
