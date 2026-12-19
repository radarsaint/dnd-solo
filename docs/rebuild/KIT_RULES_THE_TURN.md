# Kit rules the turn

Design, 2026-12-13. Status: **agreed with Brendon, not built.** Steps 1–3 are the fix; step 4 is the refactor that follows.

**At the table:** the player hears the Python instead of Kit. Rolls she didn't prepare came back as engine
lines that leaked hidden facts, pushback came out as canned text, some rulings came out as silence, and the
engine's outcome was spliced into her lines as "Narrator:". Python-written "Kit:" lines in `runtime/` went from
4 (Nov 3) to 47 (Dec 13). Every "one voice" fix was a patch, and the count never went down.

**What a good DM does:** reads the player, decides what happens, calls the roll or doesn't, and tells it. The
rulebook, the module, the notes and the dice sit behind the screen and serve that judgment. A master DM
training a protégé hands over all of that *and the reasons*, so the protégé plays each moment the way an expert
would.

**Who owns it:** Kit judges and rules every turn. The Python is her mentor's screen and tools. It informs her
before she decides, does the bookkeeping she asks for, and checks her math. It never decides for her and never
speaks for her. (Brendon: "This is not a video game where Kit just does the speaking part. It's a bespoke
protégé mantle where we are making her an expert.")

## What the code does today (verified at main `6463316`)

- **Her first instruction is the video-game split.** `kit_decision.HOST_INSTRUCTIONS`, sent on every live
  one-pass turn, opens with *"The engine owns rules, dice, state and hidden information; you own the words."*
  It refuses *"resolving what the engine did not (a hit, damage, a success, …)"*. The staged path's
  `PRIVATE_INSTRUCTIONS` says *"The event has already been adjudicated; do not change its result."*
- **Even her ordinary turn starts from the engine's decision.** `prepare_turn` runs the adjudicator first. Her
  packet carries `accepted_public_event` (Book A: *"You go through the way to Mill Yard into the square."*)
  before she has read the player. The `go` act lets her overrule a move (`kit_acts`, the engine's read is a
  `hint`); nothing else works that way.
- **Early routes in `prepare` decide, commit and speak before she sees the turn.** Each is tagged in
  telemetry by `_answered` (counts are commits / places that set `spoken`):

  | Route | Today | What it knows (its value as a tool) |
  |---|---|---|
  | `roll_pushback` (`_open_ask_pushback`) | Python rules on skill fit (`kit_moves.rule_pushback`), speaks "I hear you, but…" (2/4) | which skill the stored act calls for, and why |
  | `roll_answer` (`_verified_roll_answer`) | resolves a bare roll, speaks the engine's result (3/5); legacy skim only | which open check a number answers |
  | `prepared_roll` (`_prepared_answer`) | speaks the band (2/2) | **her own** pass/fail lines from her roll call (#311) |
  | `knowledge_ask` (`_knowledge_lookup_ask`) | calls a knowledge check, speaks "Roll History." (1/1) | whether the question is beyond the character's baseline, which skill |
  | `engine_spoken` (`_speak_prepared_engine_line`) | speaks the engine's check call or fire ruling (1/2) | that the action is a check, or what fire does here |
  | `skim_release`, `skim_lookup`, `rescue_roll`, `fork_check`, `named_start` | read book text / crumbs aloud, commit (1–2 / 2–5); legacy skim only | the next read-aloud chunk, a page lookup, a crumb, a fork |
  | opening "Yes" (`_commit_pending_opening`) | commits the engine's read-aloud instead of her pending opening (1/3) | that the player is ready |
  | raised `PendingRuling` (CLI / `try_prepare`) | returns only `message`: hosts told to show `spoken` show nothing | the engine has no ruling: Kit must make one |
  | `sourced_play` | always returns None | nothing: dead code |

  In the long purchased-book run (103 lines, three saves) the live routes were: Kit's own turn 83,
  `prepared_roll` 14, combat windows 2 + 2, `engine_spoken` 2. The skim routes run only on legacy skim openings.
- **Splices.** `checked_record` added the engine's untold outcome to her lines as `Narrator:` (`untold_sentences`,
  `floor_before_call`); a bare roll echo got `Kit: What do you do?` appended; after repeated rejections
  `engine_line_record` speaks the engine's line in her place (0 times in that run).
- **She is never told what finishes the turn.** Nothing in the packet says, in plain words, what the player has
  to hear for the turn to be complete (the numbers, the hit, his HP). She finds out by being refused, or the
  engine adds it behind her.

## The turn, as designed

1. **The player acts.**
2. **Her tools lay it out, in plain English, read first.** One short block at the top of the packet:
   - *The rules here:* what the rules say about this kind of act (the relevant rule text, not a verdict).
   - *The book here:* what the module says about this place, person or thing (in scope, gated).
   - *Where things stand:* the state that bears on it (positions, HP, conditions, what's waiting).
   - *He can't know yet:* the hidden things in reach of this act.
   - *A good DM here:* the craft note for this kind of moment, with its reason (BFDM is the source).
   - *To finish this turn:* what the turn needs from her: if a roll is open, which roll and what it answers;
     if a result is settled, the numbers he must hear.
   The engine's reading of the act, where it has one, appears here as a **hint**, the way `go` already offers one.
3. **Kit judges and rules.** She decides what happens: whether a roll is needed and for what, what a result
   means here, what people do, what the place reveals. She declares it through her acts (`go`, `combat_acts`,
   `handles`, `roll_call`, `reveal`), and says it in her voice.
4. **Her tools do the bookkeeping she asked for and check her math.** Dice are rolled honestly, damage applied,
   the sheet updated, secrets gated. If her words and the ledger disagree, or a line would give away something
   hidden, the tool **offers** the correction in plain words. It is a safety net that rarely fires, because step 2
   already put it in front of her.
5. **Her ruling, her words and the state commit together** (`commit_kit_turn`, as today).
6. **The player's sheet** (HP, slots, conditions) shows beside her words, kept current by the tools. The sheet is
   the player's own record, not narration.

The dice are honest: Kit decides what is attempted and what a result means, and the roll is what it is. That is
the floor the Python owns.

## What changes

- **Her instructions** (`HOST_INSTRUCTIONS`, `PRIVATE_INSTRUCTIONS`, `play_card`): the first line becomes "You are
  the DM: you rule each turn; your tools inform you and keep the books." Refusal (3) becomes the tools'
  offer: a result she states must match the dice and the ledger.
- **The cue card** (step 2) is built from what the packet already holds (`dm_context`, `secrets`, `acts`,
  `open_ask`, `player_move`, the resolution's events) and the rules text the screen has, put into plain
  sentences at the top. It fits the opening budget, raised from 30 KB to 50 KB for it.
- **Early routes become tools.** None decides or speaks:
  - `prepared_roll` stays instant: the line is hers, written when she called the roll (`authored: 'kit'`).
  - `roll_pushback`: the skill-fit reasoning goes on her card ("the stored act is X; the rules tie it to Y
    because …"); she makes the call.
  - `knowledge_ask`: "beyond the baseline: a History check fits" goes on her card; she calls it or answers.
  - `engine_spoken`: the engine's read becomes the hint; she calls the roll or rules on the fire.
  - Raised `PendingRuling`: becomes her turn with the engine's question on her card (the `kit_ruling` pattern,
    which already does this for unresolved attempts).
  - Opening "Yes": sends the host to complete her pending opening, which already exists as her turn.
  - `sourced_play`: removed (dead).
  - Legacy skim routes: retired with the legacy skim path, or converted the same way (**Brendon decides**).
- **The engine's read becomes a hint on ordinary turns** (`accepted_public_event` → a hint she confirms or
  overrules), extending what `go` already does. This is the largest change. It comes last and is measured.
- **Splices are gone** (her untold numbers are on her card instead). The repeated-rejection fallback commits the
  events with her clean lines, never an engine line, and logs the turn so the cause gets fixed.
- **A backstop at the exits** (`try_prepare`, `prepare`, `complete`, `finish`, the CLI print): a line that did
  not come from her performance never leaves. In tests it fails loudly. In play it becomes her turn by the same
  `kit_ruling` path, never a second mechanism.

## Her toolset (Brendon, 2026-12-13: "do unto Kit as you would want done unto you")

Asked what tools a DM would want and how she would want them to work, this is the toolset to finish
**before she is tested at the table** (Brendon: "im not testing her until you have the tools for her").
Everything she reads is written for an intelligent reader: plain English, strong suggestions with
their reasons, never orders or shorthand; where a check is enforced, what happens is said as
information.

How every tool works:
- It never speaks for her and never changes her words without telling her.
- Nothing commits until she answers.
- Lookups and draft checks are cheap and commit nothing; most turns stay one model call.
- Only the real limits are limits: what is hidden, the dice, the player's own choices.

| # | Tool | What she gets | Status |
|---|---|---|---|
| 1 | One briefing, in the order she decides | The player's words; what is waiting (a roll, her question); what is fixed by the book or rules vs. hers to decide; the character's state; hidden things; suggestions. Session-wide rules once per session, not every packet. | Built: card (`runtime/kit_card.py`) with the player's exact words and "you are free to ask them"; everything on it is information, not orders; act rules once per session (T5, `act_rules`); a knowledge question's read (`knowledge_line`) |
| 2 | Look things up before committing | `look_up` answers at once, nothing commits: a hidden thing (built), what the book says about a place or person, a rule, the sheet, what she said before. | Built (T2, `runtime/kit_lookup.py`): hidden N, book names, `sheet`, `stats: X`, `said: word`, `notebook[: words]` |
| 3 | Dice she rolls herself | An honest roll she asks for (a monster's Stealth, a random table), logged. | Built (T6, `decision.roll`, `runtime/kit_dice.py`); her rolls are logged per turn and read by the claims gate (a roll below his passive opens a fingerprint) |
| 4 | Check a draft before it counts | She sends a draft; the tools say what would come back (a hidden name, an untold result) without it counting as a rejection. | Built (T1, `"draft": true`) |
| 5 | Declare what happens in plain words | "The goblin takes 7; the door opens; she is frightened": the tools keep the books and say plainly when it conflicts with the rules or the book. | Partly (acts, rulings, world response); results she has not told come back to her, never said for her (no splices) |
| 6 | The player's sheet beside her words | HP, slots and conditions shown to the player after each turn, so she never recites them. | Built (T3, `result['sheet']`) |
| 7 | Her notebook | Promises, open threads, NPC attitudes, what she has revealed: short on the card, searchable through look-ups. | Built (T7, `runtime/kit_notebook.py`, searchable through look_up) |
| 8 | Honest, specific feedback | When something comes back: her sentence quoted, one plain reason, what usually fixes it. Once. | Partly (T4): shared wrappers are plain briefings; single reasons are reworded as real play surfaces them (287 real turns had 8 refusals) |

Build order: T1 draft check, T2 look-ups, T3 sheet line, T4 feedback, T5 act rules once per
session, T6 dice, T7 notebook. Splices are removed first (an untold result comes back to her once,
then her lines stand and the gap is logged).

Status, 2026-12-15 (PR #312): T1-T7 built. The engine never speaks in her place: after her retry she
says less or her lines stand, else the turn comes back to her. Brendon's framing for every tool from
here (2026-12-15): "its the what. some of the how. she'll get the why later." A tool reports what is
true and enables what she can do; it never decides. The why comes later from the BFDM lessons through
a weighted algorithm, so each judgment point stays visible on her card and logged. Next: the callback
check and the remaining style refusals become information she reads; an audit of every tool against
those three tests.

## The tools are a heads-up display with buttons (Brendon, 2026-12-15)

> think of the py like a heads up display with buttons. theres what it shows her and how she can
> interact with it. she needs better ways to interact with it. all she needs is simple tools that work
> reliably to correct the py when its wrong or ask to see what she wants to see if the py gives her the
> wrong thing.

> correct it or ignore it. it might be flagging something that isnt even relevent to the turn. and make
> sure you label the buttons in plain english so she knows what they do.

> those ignores can also go to a list we can look at later that she records to help us catch where the
> py is getting it wrong

What the tools show her is plain English (her card). How she answers is a button: an exact field the
code acts on the same way every time. She never writes prose for the code to interpret; where she gives
a reason, it is stored and never parsed.

**Flags.** Everything the tools *think* (a read of the player's words, a roll they settled, who they
believe is present) reaches her as a numbered flag:

- one plain sentence saying what the tools noticed;
- a short list of what it might be, best guess first, each labelled by what happens if she picks it
  ("He goes down the ladder to the grinding floor");
- then two ignores: "Ignore this: it does not bear on this turn" and "Ignore this: the tools misread
  the player". Both change nothing at the table. The second goes on the misread list, which we read to
  find where the tools get it wrong.

She answers with `decision.flags`, for example `{"1": "c"}`. **Silence costs nothing:** an unanswered
flag means the tools do not act on their guess, and the turn is never refused for it. If the right
answer is not on the list, the act that does it (go, roll_call, reveals) is still hers to send, and an
act she sends outright wins over the flag.

**Built so far (PR #312):**

- *The move.* When the tools read the player's words as leaving, the flag lists the exits; for a way
  into another place it offers both "he goes to it and stops at the way in" and "he goes on inside"
  (arrival is contextual), then he stays, his words were unclear (ask him), and the two ignores. The
  offer is always built from where he stands, also when the rest of his words were read in the new
  place ("I go into the mill and study the flour").
- *A roll the tools call.* "The tools think this needs a Stealth roll from the player": call it, no
  roll is needed (she says what happens), or the two ignores. Left unanswered, her own words decide
  (the text is the game): if she told the player to roll, the roll stands; if not, there is none and
  her lines stand. It is never a refusal.

**Walls are not flags.** What the tools *guard* (a secret leaking, the player's own choices, who can
speak) still stops a turn. Those are the screen, not suggestions.

**Show me.** Every look-up answers in one shape: what it found, then the next things she could ask
for, by name, so she can browse instead of guessing.

Order: the move flag first (the Book A table test's worst moment), then settled rolls, then who is
present and attitudes, then the show-me shape.

## Passive scores are armor class (Brendon's strict rule)

In his words (2026-12-13):

> passive perception is you ac against an enemy who is attempting a secret stealth role
> passive insight is your ac against an enemy whi is attempting to decive you
> passive investigation is your ac against missing a clue. like a secret passage or a plot point.
> the bonus for the roll against. The harder it is to find, the bigger the roll. passive investigation requires dm judgment.

(First set down 2026-12-11 in the SECRETS-DESIGN doc, section 4.8; it was lost because it lived only there.)

- A passive is never a check. It is the number someone else's secret roll has to meet: the enemy's
  Stealth, the liar's Deception, the roll to miss a clue. Meet or beat it and the sneak stays hidden,
  the lie lands, the clue is missed; below it the character notices and the secret is earned.
- For a clue, Kit sets the bonus on that roll by judgment: the better hidden, the bigger the bonus.
  The tools roll honestly, compare and record; the roll and bonus never reach the player.
- A passive never wins on its own, never stands in for the player's own roll, and never raises it
  ("nik has a passive of 19 so it just counts as a win ... will take rolls the players should get to
  make away from the game"). When the player looks, the player rolls.
- Kit may always rule by judgment instead; the die is there when she wants one.

## Order of work (each step measured before the next)

1. Instructions and the cue card on the ordinary turn: the biggest lever with the smallest change.
2. The Map-live routes: `engine_spoken`, `roll_pushback`, `knowledge_ask`, raised rulings, opening "Yes".
   Delete the splices. Add the sheet line.
3. The backstop at the exits.
4. The engine's read as a hint on ordinary turns.
5. Retire the legacy skim routes (separate decluttering PR; can run alongside).

Tests change with each step. A test that pinned engine text asserts what her tools put in front of her, or
writes out an explicit Kit performance. No stand-ins that read engine text back as hers.

## Not proven by tests

What a real Kit does with the card, and the time it costs. Each step ends with a fresh host (not the agent who
wrote the step) playing Book A and the purchased book: whose words reached the player, how often the net fired,
and turns over 45 s.

## Decided (Brendon, 2026-12-13)

1. **Legacy skim routes are retired**, not converted, in their own decluttering PR, after confirming nothing
   current depends on them. That also retires skim's separate reveal notebook.
2. **The opening packet budget goes to 50 KB** to make room for the card. Each fresh-host run reports
   opening packet size and turn times, since the host reads the whole packet every turn.
3. **Steps 1–3 are the fix now. Step 4 (the engine's read as a hint everywhere) is the refactor that follows,**
   measured against steps 1–3 in play. The card has to be in front of her before she is handed every decision.

Superseded: the local WIP commit `fedf50b` on `root/only-kit-speaks` (a parallel "voice" stage with its own
checks). It put the engine's decision first and is not the design.
