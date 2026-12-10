# Kit names the move

Status: proposal (2026-12-09). Owner: Claude. Review: Codex (#268). Decision: Brendon.

## The decision

> "We can't build this like a video game. It's not." (Brendon, 2026-12-09)

The engine stops reading intent out of the player's English. Kit (the model) reads what the
player said and names the move in a closed shape built from the room's own ids. The engine
validates it and does the deterministic work: dice, DCs, state, triggers, leak guards.

This is not new design. It is the #97 steer at the top of `runtime/kit_acts.py` ("the engine
no longer reads intent out of English to change the world on its own") and Brendon's
2026-10-13 decision that ended the word-matching combat parser (`runtime/kit_combat_acts.py`).
Those two finished the job for `handles`, `downed` and `combat_acts`. This doc finishes it for
the rest of the turn.

## Why now

The 1.0 beta gate (#28) is "no nudges". On the official starter adventure, natural lines
fail because a regex must predict the phrasing before Kit sees it:

- travel ("I follow the trail to the mountain"; flying, climbing, swimming, teleporting);
- a skill aimed at a creature (Animal Handling on a beast; Persuasion on a monster);
- following a person ("I follow the captain").

Each regex fix moves wording other suites pin, so fixes breed failures. Tabletop players say
anything. Taming, parley, sneaking, odd travel and plans are the game, not edge cases. An
encounter is never a combat until someone starts one.

## The shape

Every field follows the `kit_acts` pattern unchanged:

- **Offer** (`body['acts'][field]`, at prepare): what may be declared this turn, as ids, plus
  an optional router `hint`. A hint never fires anything by itself.
- **Declaration** (`plan[field]`): Kit's call. When a field is offered she must answer it, a
  declaration or `none`. She cannot narrate the thing happening and leave the field out.
- **Check**: validated against the offer. A bad id is an `InvalidChange` Kit can fix.
- **Resolution**: on the state before this turn, replacing the router's read (as
  `combat_acts` does at `_declare_existing`). The engine's outcome is appended as a
  `Narrator:` line after Kit's text, so no second model call is needed.

New fields:

| field | offered when | declaration | replaces |
|---|---|---|---|
| `go` | any non-combat turn with a known exit from here | `{"exit": <known exit id>, "how": walk\|climb\|swim\|fly\|magic\|other}` or `{"exit": "none"}` | `room_intent` → `exit`, `MOVING`, `TRAVEL_*`, `GOING_IN`, `RETRACING` |
| `check` | any non-combat turn | `{"skill", "target": <present actor/feature id or none>, "roll": <player's stated roll, verbatim, or null>}` | `kit_rolls.stated_skill` routing; a missing roll is a `roll_call` |
| `talk` | an actor is present | `{"to": <present actor id or none>}` | the `addressed` / `ADDRESS_WORDS` read |

Each field also takes `"ask"` (see below).

`roll_call` (Kit calls a skill on a target) already exists. The gap is resolution by skill:
Animal Handling on a creature resolves like Persuasion on a person, against the creature's
flat number, and moves its attitude.

`combat_acts` remains how a fight starts. An attack declared on a creature that isn't
hostile starts combat, so a fight is the player's choice and never a property of the room.

Anything else, no field: Kit narrates and nothing in state changes. "You do that." goes away.

## When Kit isn't sure, she asks

Some fuzz is real ambiguity, not a parsing gap, and a DM settles it by asking: "Up the trail,
or back toward town?", "Calm it, or grab it?" Any offered field may be answered with `ask`
instead of a declaration. Kit then puts the question in `ask_player`, the existing key, which
already commits nothing. The player's reply is the next turn, read against the same offer.

- Kit asks only when the answer would change the outcome and neither the situation nor the
  player settles it. She doesn't ask what is obvious, and never asks just to confirm. A DM
  who asks too often is a nudge machine too.
- This replaces the engine's dead ends. "This physical action needs a ruling beyond the test
  slice" becomes either Kit's ruling or Kit's question, never a refusal the player has to work
  around.
- The eval set scores this too: asking on a line that was clear counts as a miss, as does
  guessing on a line that wasn't.

## What stays deterministic

- Validation: the exit must be known and lead from here; a hidden exit is never offered; a
  target must be present and perceivable.
- All dice, DCs, the book's checks (#276), triggers and held read-aloud (#275).
- Leak guards on Kit's text.
- The router is kept as an offline fallback (no host model, tests) and as `hint`.

## Tests

- **Engine:** declaration → state, per field. These are deterministic and phrase-proof.
- **Phrasing:** an eval set of real player lines (starting with the Pinebrook, Mad Mage and
  unseen-book runs, later the BFDM corpus), scored on the move Kit names. This replaces
  regex unit tests that pin sentences.
- Existing suites that pin router wording are migrated field by field, not all at once.

## Order of work

1. `go`. It unblocks Pinebrook travel, and the router read becomes its hint.
2. Skill-by-target resolution, with Animal Handling against creatures.
3. `check` for stated rolls.
4. `talk`.
5. Retire router paths whose field is always offered.
