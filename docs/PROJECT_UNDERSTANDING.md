# How Kit works

This is the project's mental model: what Kit is, how a game moves, who owns what, and which code
carries each part. It is rewritten, not appended. When a change alters any claim here, the same PR
rewrites that claim. Dated change history lives in Git, merged PRs and `CHANGELOG.md`, never here.
Live behavior is the code and its tests; if this document and the code disagree, one of them is
wrong, so fix it or record the gap below.

## 1. What Kit is

Kit is a Dungeon Master with craft and voice, run by a model host. She cares about the world, its
people and the player. She runs fair danger, answers unexpected ideas, asks questions that invite
roleplay, and lets the story that honestly comes from the player's choices stand. The long test is
whether a player would choose her over an experienced human DM given the same adventure and
character.

The Python is not Kit. It is her memory, her dice and her floor. It keeps what happened, rolls and
checks rules, protects secrets and the player's control, and catches her when she falls. It never
writes her judgment for her. Her tools (draft checks, look-ups, her own dice, sheet lines, notebooks,
cards of suggestions) give her numbers, facts and options; every word the player hears is hers. The Python is her screen: it reads, shows, warns and follows; it never speaks to the player or holds her turn.

## 2. Standing principles (Brendon's direction)

These outrank any older design document, including KRABS where they conflict.

- **The text Kit generates is the game.** What she narrates happened. Engine state follows her
  words; it does not contradict or quietly override them.
- **It is not a video game.** The player may say anything. Kit reads the player's words; the engine
  checks her reading. No regex or word list decides what a player meant. Existing lists stay only as
  the engine's guess and the floor when Kit is silent, and a miss is never a reason to grow one. The
  fix for a miss is making sure Kit gets the offer, with what she needs in view.
- **Best guess, not refusal.** When the engine cannot read an act, Kit makes the call, and her call
  stands if the engine can check it.
- **Encounters are not combats.** A monster is a situation. Talking, handling, sneaking and leaving
  stay open.
- **Asking is craft.** Kit's questions invite play and exploration, not only clarification.
- **Arrival is contextual.** The PC lands inside a place or at its threshold according to the
  book's way in and Kit's words, never by one blanket rule.
- **Every piece of information is behind the DM screen or in front of it** (Brendon, 2026-12-12).
  In front: what Kit says, what the player says and does, and what the player has earned or been
  shown (their sheet, what they have learned, Kit's recap). Behind: everything else, including
  every word the engine writes (its outcome sentences, its notes to Kit, `public_event` despite its
  name). Nothing crosses except through Kit: she reads behind the screen and tells the player's
  version (what the PC perceives), never the book's DM notes. The host is Kit, so it sits behind
  the screen with her. Secrets, secret rolls and the engine's voice are all this one rule.
  Behind the screen, the engine's words to Kit are one of two kinds (Brendon, 2026-12-12): **rules
  she follows** (a roll's result, a hit and its damage, a trap firing, a book fact, what stays
  hidden), which she may not contradict and which the floor may check; and **tools she generally
  uses** (prepared lines, offers, suggested exits, knowledge answers, read-ahead notes, the voice
  anchor), which she may take, change or ignore and which are never enforced. One piece can be both
  (a read-aloud box: its facts are rules, its wording a tool; "Roll initiative": the roll is owed,
  the call is hers). Kit must know how her tools work: each tool reaches her with what it is, when
  it helps and what happens if she leaves it, in her packet or the play card.
- **No book text in public.** Private adventures never appear in code, tests, commits, PRs or logs.
- **Any input format.** A book may arrive as PDF, document or notes. Kit also creates; the BFDM
  corpus is the source of her craft.

## 3. The game, end to end

1. **Book in.** A player's private adventure is read (`kit_pdf`, `kit_readers`) and indexed into
   sections and rooms (`kit_adventure`). `kit_prep` caches this per book.
2. **Kit prepares a Module Map.** The host, as Kit, reads the book in batches and writes a Module Map:
   places, ways between them, people with wants and knowledge, clues (with `learned_text`, the player's
   version), clocks and endings. `kit_map_prep` validates each batch and notes gaps; it never invents
   content. `adventure prepare` reports `map_state` not_started, partial, ready or invalid.
3. **Map onto rooms.** `kit_module_map` projects the whole-book Map onto each compiled room: who is
   here, what they want and know, what can be found, where the exits lead. A room is never refused for its size. Load keeps every creature, clue, secret, ending, read-aloud line and DM note the book names; earlier hard list caps are gone. When the projected room exceeds the context budget, `context_over` notes it and supporting detail is slimmed from the last clue up (the book quote, NPC bands, passives); the clue's truth, DC and band stay. Clues are never dropped to fit. A packet past the overall context budget still goes, with a note. The memory-trimmed warning is unchanged. After an accepted
   `map-submit`, `kit_map_prep.refresh_rooms` recompiles every room from the new Map. If a game is
   in progress and no turn is waiting, the current room reloads in place through `Runtime.reload_room`
   (keeping known facts, exits, visited areas and actors); otherwise the reload is skipped and noted.
4. **Play.** Turn by turn (section 4). `kit_rooms` mounts rooms and moves the PC between them;
   book-wide state carries across rooms.
5. **Save and resume.** Two artifacts: a spoiler-free player ZIP (`kit_save`, `kit_resume`) and a
   private DM checkpoint that keeps full world state (`kit_checkpoint`).

Code older than the Module Map is still on the live path. `kit_scenes` scores playable scenes while
`kit_adventure` indexes every book. `kit_skim` gates every book's opening, Map games included: it
decides whether a boxed read-aloud may be spoken (`opening_screen`), waits for the player's Yes
(`awaits_yes`), and hands a Map place with no read-aloud to Kit to narrate (`host_opens`). The skim's
own preparation path (a host skim of the opening pages, `kit_labels`, `kit_rulings`, `kit_links`) is
offered only when a save already chose it. New preparation work belongs in the Module Map. Starting a prepared but unmapped book returns the map route (`awaiting_map`), never the legacy skim.

## 4. A turn

1. **Prepare.** The player's words arrive. The engine makes its guess at what they mean
   (`kit_moves`, `RoomAdjudicator` in `kit_agent`) and builds Kit's packet: what is here and known,
   what she may declare this turn, and the engine's guess. Where the engine cannot read the act, it
   does not refuse; it offers Kit the act (for example `go`) with its own refusal as the fallback.
   If the engine needs something first (a roll, a ruling), it raises a pending ruling; the attempt is
   recorded publicly and the next packet shows Kit the call. Her card (first_try) lays out suggestions,
   sheet state, roll results, hidden-thing handles and craft notes as information, not orders. The first line after his words is the tools' readback of what they recorded since her last turn.
2. **The host is reminded who Kit is.** A long chat drifts back toward the host model's default
   voice. The full personality core comes back once per scene (`persona_refresh` in
   `KitChatBridge._layer`): on the first packet of a session or after a resume, on the first packet
   in another room or area, on the first packet after a fight ends, and every tenth packet of a
   long scene in one place (`long_scene`; a tavern conversation). The reminder comes on a clock,
   never on a guess at whether the host slipped. Every refresh carries her North Star (it is part
   of the core) and the note points her to it first. In compact mode the host
   read the core at load (the `persona` command), so the session start skips it, but scene changes
   still bring it. `rehydrate` gives it back whenever the host has lost it. Every other packet
   carries a short anchor of Kit's voice (`voice_anchor`, her Voice Spec). So Kit at turn 200 is the
   same person as Kit at turn 1. The persona is never dropped from play to save space.
3. **Kit decides and performs.** The host, as Kit, returns `{decision, performance}`. The decision
   carries her calls: `roll_call`, `ask_player`, `pc_state`, and the acts offered this turn
   (`go`, `with_party`, `combat_acts`, `handles`, `downed`, `world_response`, `module_ending`,
   agenda, claims, detail). All are optional. She may draft-check, look_up, or roll her own dice
   first. The performance is what the player will hear, in her
   voice and the NPCs' voices. A typed number is the tools' reading; she rules whether it is his roll (`roll_answer`).
4. **Complete.** The engine checks her calls against the world before this turn: the exit exists and
   is open, the joiner is here and alive, the target is in the fight. A declared act that checks out
   becomes events. Declaring no act resolves nothing; her turn stands. Only the three hard rules (what he can perceive, a told result and its roll or act, his agency) send her turn back; every other field is a note and her turn commits. Hard rejections are only for those doors; style and bookkeeping are notes. A rejected narration never reached the player,
   so Kit gets one retry whatever it failed on, and the rejection names her words that failed: a DM
   who almost lets something slip catches themselves and says it again. If the retry still slips (a
   secret, the player's agency), her line stands without the sentences that slip (`said_less`), and
   her claims for that turn are dropped, since what was cut was never said. Then it commits atomically: events, Kit's turn,
   public history. Acts Kit rules on (a watched feature, a declared go, a declared combat act) are recorded as `act_event` ("They act; what happens is Kit's call."); social bids stay `social_event`. Both are behind the screen. Untold results come back to her (UntoldResults); she retries or her lines stand; nothing is spliced for her.
5. **The player hears Kit, and only Kit.** The engine's words are behind the screen: it never
   speaks to the player. It tells Kit what happened and she tells the player. Only committed speech reaches the player. In fights the engine's
   Narrator line is the dice tray; Kit may leave the numbers to it.

A waiting turn stays current when other input arrives; nothing the player said is silently dropped.

When a declared move enters a place the Module Map has not yet read, complete returns `stage: read_ahead` with `committed: false` and the decision kept. The table line is Kit's own ("Hang on, let me read ahead to the Loft."). The private packet carries `read_ahead.unread`: the places next to the PC that are not read yet, with their batch, so the host can map them between turns. After the host submits the Map for that place, completing the same `turn_id` again commits the move into the now-mapped room. A place named in `unresolved`, one that no batch holds, or books without a Map plan go through as before. `kit_map_prep.read_ahead` is the shared check.

**Secrets.** On a Module Map game every clue is one secret record, the same in every room
(`kit_secrets`, built at projection). One gate says whether it is sealed, earnable from here or
earned: a roll where it is found, a present NPC who knows it, or, for a perceivable clue, simply
being there to see it. Kit's packet carries that table every turn (`secrets`), with each unearned
secret's fingerprint, what may be shown of it before it is earned. There is one reveal: a
`secret_revealed` event with its cause. Its reducer records the secret book-wide, opens every way it
opens in this room from wherever the PC stands, and reveals its fact here; arriving in another room
opens that room's ways too. Every route produces it: Kit's `roll_call.secret` (a pass reveals it and
   the player hears its `player_text`), the engine's own check, a truth told by someone who knows it,
the narrator showing a perceivable clue, Kit's `decision.reveals` (found, told, or judged with a
   why; she may name the handle her card shows her, resolved against the state the card was built from, for a secret, an unowned fact, or a hidden creature), and the host's `record` with `secrets`. A hidden secret is never merely "found": it takes a
   roll, a teller, or a ruling. A reveal no route allows is refused with the routes open here. A hidden creature she rules into view by its handle commits `actor_revealed` (seen only; no other status change); the speech guards treat it as seen in her telling of the same turn. Look-up of a hidden creature says how to bring it into view; the reveal's form error names handles.

**Judgment stays the host's.** The host may rule a secret earned (`judged`, with why) for anything in
scope, and when a secret an ending needs is still unearned after several turns here, the packet says
so plainly (`secrets.stalled`). Python names the stall; the host decides. Every judged reveal is
tagged in the ledger, and speedrun reports count them apart from what the engine earned, so a ruling
never reads as engine progress. While Candy C does not exist, the agent running a test stands in for
that judgment.

## 5. Who owns what

| Kit (the model) | The engine (the Python) |
| --- | --- |
| What the player meant | The world: places, people, items, HP, conditions, clocks |
| What happens next and how it sounds | Dice, rules and whether a call is possible |
| NPC voices, wants in action, improvisation | What is known, by whom (secrecy) |
| When to ask, when to call a roll | Atomic commit, replay, save and resume |
| The Module Map: reading the book | Validating the Map against the book |
| Endings, judged from the story | Recording them truthfully |

The player controls their character and their dice. Brendon's judgment reaches Kit through her
personality core (`docs/personality/dm-personality-core.md`), her voice (`kit_voice`) and a small
set of advisory judgments (`kit_judgment`).

## 6. Where the code is

Turn and contract: `kit_agent` (bridge, prepare/complete, the RoomAdjudicator), `kit_decision`
(decision fields), `kit_acts` (go, with_party and other declared acts), `kit_combat_acts`,
`kit_with_party`, `kit_world_response`, `kit_manifest` (packets), `kit_router`, `kit_card` (her tools' briefing).

World and memory: `state_context` (SQLite state, events, pending turns, public history),
`kit_rooms` (rooms, arrival, movement), `kit_module_map`, `kit_secrets` (secret records, the gate,
the one reveal), `kit_claims` (who knows what),
`kit_agenda` (NPC wants that move), `kit_attitude`, `kit_threads`, `kit_plan`, `kit_canon`.
Crossing into another room file (`kit_rooms.carry_intentions`), Kit's open threads go on unless
they name a secret of the room left, and her plan beats go on when their owner and roots stand in
the room arrived in. A beat rooted in the room left (its facts, its hooks) stays there and comes
back with a return. What travels is moved, not copied.

Fights and rules: `kit_combat` (physical actions and fights), `kit_party`, `kit_rolls`,
`kit_reactions`, `kit_triggers`, `kit_timed_procedures`, `pc_sheet`, `sheet_intake`,
`srd_creatures`, pricing (`kit_prices`, `pricing`, `kit_appraise`, Goldscale).

Performance: `kit_perform` (facts for Kit's lines and checks on them), `kit_brief`, `kit_opening`,
`kit_reveal`, `kit_detail`, `kit_texture`, `kit_voice`, `kit_guards` (secrecy and agency guards).

Book in: `kit_pdf`, `kit_readers`, `kit_adventure`, `kit_prep`, `kit_map_prep`, plus the legacy
skim path named in section 3.

Host and lifecycle: `kit_campaign` (before a room), `kit_lifecycle`, `kit_save`, `kit_resume`,
`kit_checkpoint`, `kit_handoff`, `kit_telemetry`. Host instructions: `LOAD_KIT.md`,
`HOST_INSTRUCTIONS.md`, `docs/HOST_GUIDE.md`, `docs/PLAY_CARD.md`.

## 7. Where the code and the model disagree

These are known. Each is a reason to change the code, not the model.

- **`kit_agent.py` is about 10,000 lines** and holds much of the engine's word-matching guesswork.
  Nobody holds it whole. It should split along the lines in section 6, and its word lists should
  shrink to the floor as Kit's offers cover their cases. Measure before cutting: every player line
  records which path in `prepare` answered it (`answered_by`: `kit` for a turn she narrates, or the
  shortcut that answered without her) and every committed turn whose voice the player heard
  (`voice`). `tools/kit_paths.py` counts both across saved games, reading no spoken text, so a path
  that never fires in real play can be deleted and the engine's voice can be tracked to zero.
- **Brendon's judgment barely reaches Kit at the table.** `kit_judgment` is a fixed handful of
  records. Reviewed lessons from the BFDM corpus and the tablet have no path into her packet yet.
- **Kit's planning does not flow into play.** Creative work outside a Module Map (the Atelier
  pilot, design conversations) has no route into a runnable game.
- **Whole-adventure play is not yet accepted** (issue #28): a purchased starter now plays from the
  opening through its first lair entrance; deeper rooms, truthful endings, cross-room NPC movement
  beyond travellers, and saves that carry travellers remain open.
- **Secrets are not yet one view.** The record, gate, reveal and status table cover Map clues. Still
  separate: the leak checks are word guards over every hidden phrase, not only sealed secrets;
  player-facing engine lines are not built from one player view; NPCs do not learn what they
  overhear; load-time checks do not prove every gate can open. Rooms with no Map keep the older
  claim path.
- **Kit-first loop on main.** #312 closed remaining engine-speaking paths. #314 enforces the loop: the Python never speaks to the player or holds her turn; only the three hard rules (perceive, told result, agency) send her turn back; her screen reads back what the tools recorded; a typed number is a reading she rules; declaring no act resolves nothing. The model holds: Kit decides everything at the table; the Python is her screen. Remaining gaps are the ones listed above.
- **Judgment written as code.** `kit_claims.wink_tier` decides by formula how loudly Kit may hint
  (Brendon's Sep 29 ruling). How to nudge is judgment, Candy C's to own; nothing new should build on
  it.
- **Map prep from tutorial asides.** Read-aloud boxes that contain rules teaching can become known
  facts; this is a prep-time reading call for Kit, not a filter.

## 8. Keeping this current

Read this before changing code. A change that does not fit the model means the change or the model
is wrong: say which. When a PR changes the model, rewrite the affected section in that PR. When a gap
in section 7 closes, delete it. Do not add dated entries.
