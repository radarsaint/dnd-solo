# The Kit-first loop

Brendon's design, talked through on 2026-12-19. It replaces the order in which the Python
read the player, decided the move and the roll, sometimes spoke to the player, and only then
handed Kit a turn it had already shaped.

**At the table:** in free play the player heard the tools instead of Kit ("That one needs the
DM's call", "I can't run that room yet"), and more than half of Kit's refused turns were refused
for reasons that were not a real problem at the table.
**What a good DM does:** she reads the player, glances at her screen, decides and tells it. The
screen holds the book, the rules and the dice, and it keeps up with her.
**Who owns it:** Kit decides everything at the table. The Python is her screen: it reads, shows,
warns and follows.

## The loop

1. Kit presents the room. The Python has already pulled up what is in it.
2. The player replies. The Python reads his words as a heads-up display: what he is doing, where he
   is going, what roll may apply, what he is picking up on. It shows each reading to Kit with how
   sure it is. It may warn her of rules. It never asks the player anything and never holds up a
   turn.
3. Kit decides and composes her answer.
4. The Python reads her answer and follows it: where he is now, what she rolled, what she revealed,
   what the world did, and what she is setting up. That becomes the game. When it is unsure what she
   meant, it takes its best reading and shows it on her next screen with lower certainty; she
   corrects it in a word and play goes on.
5. The player reads her and acts. Repeat.

The Python follows the player for his character and Kit for everything else.

## What may send her turn back

Only three things:

- **Agency:** her words decide what the player's character does, says or feels.
- **Perceivable only:** her words tell him something hidden that he has not earned.
- **A told result needs its roll or act:** she tells the outcome of an uncertain act with no roll
  or declared act behind it.

Everything else is a note to her, and her turn counts. Her narration keeps one retry before her
lines stand (Brendon, 2026-12-12).

## Reading

The Python reads with a language model, not word lists, because the suite has to run in any host
that mounts it. For 1.0 the reader is the host model: the Python asks it to fill one fixed reading
form (where he is or goes, what he does, what roll may apply, what Kit revealed and set up, each
with how sure it is). The form is the contract. Whatever fills it, her screen reads the same.

## Built in this order

1. Before her turn: every ruling the Python would have said to the player is a reading or a rules
   warning on her screen, and the turn is hers. Only a host setup step (no sheet loaded) stays
   with the host.
2. After her turn: only the three doors refuse; every other check is a note.
3. Reading her answer: her declared fields are the reading; where she narrated what she did not
   declare, the Python's best reading is shown on her next screen with its certainty.
4. The reading form, filled by the host model.

Where it stands (branch refactor/kit-first, PR #314):

- Step 1 done (ba0ab0b).
- Step 2 done (3efe624). `DOOR_FIELDS` in runtime/kit_agent.py names the decision fields whose
  checks guard a door; any other field is set aside with a note and her turn commits.
- Step 3, first part (54599d1, df8b341). The first line of her screen reads back what the tools
  recorded since her last turn: where he is, what he now knows, a roll the tools resolved (with
  its total and result), a roll still waiting, and whether the world moved. The part still to
  build is the reading of what she narrated but did not declare.
- Her retry stands whole (df8b341). Nothing from a refused send is kept against her, and a field
  she drops is dropped. Before this, a reveal she withdrew was carried into every retry until
  the turn hung.
- Places by name (9771d1f, 571b6eb). go "to" may name a place he knows, one step away or more.
- Where he is this turn is where her go puts him (7f500f8): her roll is judged there.
- A number he types is a reading (d65913d). The tools show her what they make of it (his roll for
  the check she called, sure or not sure, pass or fail, her prepared line), and her roll_answer
  rules it: roll, mine, or not_a_roll. Before this, the Python answered a waiting roll on its own.

Each step is measured on kitbench with the Book A keys against the numbers before it: turns sent
back, tool readings she corrected, and whether games finish.
