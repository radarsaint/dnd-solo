# Kit turn contract: keep / merge / cut plan (W1-CONTRACT)

The baseline measurements and proposed changes below describe the pre-rebuild development checkpoint. Section 5 preserves the slim-contract proposal that informed the rebuild; [PLAY_CARD.md](PLAY_CARD.md), the actual runtime packet and tests govern live host submission. The proposal's individual validator dispositions and target budgets are not a current inventory. In particular, the later respect decision (#223 rebuild history, commit `09515a7`) retains `check_about_brendon` as a hard rejection. See [current product state](../PROJECT_CONTROL.md). Do not treat the measured old packet sizes or remaining proposal list as current evidence or a work assignment.

Serves **Box 5** (a small narration job for the host). It also tightens **Box 4**: the secrecy
validators are the backstop of the one knowledge filter. Code basis: `rebuild/integration` at v0.17.0
(`/home/claude/kit-work/repo`). All measurements come from synthetic fixture rooms only.

## 0. The short version

- On a normal turn the host writes a **1.0–1.2 KB decision to go with a 0.4–0.8 KB narration**.
  **69% of the decision bytes are self-report** (goal, appraisal, mood, mirror, tone, turn_mode, brief
  fields). No player ever sees them, and in one-pass mode nothing reads them except validators.
- I played 10 host turns. Only 5 of the 9 that I wrote in good faith passed on the first try. **2 of
  the 10 turns ended in the engine's fallback line** ("Narrator: You look around the room."). In both
  cases the narration was reasonable, and in both cases a heuristic style or pacing validator was
  **filed as "secrecy"**, so the engine allowed no retry.
- The opening packet is **80 KB**. 31% of it is the play card (60% of the card covers PDF landing and
  has nothing to do with play), 21% is instructions (57% of those explain bookkeeping fields), and 26%
  is the personality core. A normal turn is **5–7 KB**, and **30–50% of that is the same static rule
  text resent every turn**.
- There are **753 rejection sites** (695 `require(` calls plus 58 direct `raise InvalidChange`).
  About 412 of them face the host on every turn. **Only 31 protect secrecy or agency.** 285 police
  bookkeeping shape or style.
- **The engine already contains the minimal contract.** On a reaction window it asks for
  `{"decision": {"window": "voiced"}, "performance": {...}}`. I passed that turn on the first try.
- I ran two experiments on scratch copies. (1) Making the 7 pure-bookkeeping keys optional on every
  turn breaks **3 tests**. (2) Turning every style check into a warning breaks **65 tests in 18
  modules**. About 30 of those 65 only use a style miss as a convenient way to exercise the retry
  machinery.
- The proposal: **8 top-level decision fields, all optional**, plus segments. Hard rejections only
  for secrecy, agency and mechanics. Style becomes warnings that are returned to the host. Target
  budgets: ≤30 KB opening, ≤3 KB per turn.

---

## 1. Measurements

### 1.1 Packet bytes, opening vs normal turns

Command: `python3 -m runtime.kit_agent start --regression --db /tmp/c/kit.sqlite --room tests/fixtures/rooms/carcass.json --sheet tests/fixtures/characters/nik.json`.
The roadcamp and watchroom rooms were run the same way.

**Opening (`start` output; carcass 80,282 B, roadcamp 81,020 B, watchroom 79,637 B):**

| Section | Bytes | Per turn or once? |
|---|---:|---|
| `session_manifest.body.personality_core` | 21,163 | once per session (KEEP; see §4) |
| `play_card` (docs/PLAY_CARD.md) | 25,040 | once. Its "Landing" section alone is 14.8 KB of PDF ingest and skim instructions |
| `session_manifest.body.instructions` | 17,166 | once. 57% of its sentences explain bookkeeping fields |
| `session_manifest.body.schema` (compact) | 3,567 | once |
| `session_manifest.body.performance_limits` | 1,988 | once |
| `room_manifest` | 1,776–1,812 | once per room |
| `input` (scene) | 3,183–3,623 | per turn |
| `shapes` (example values, taken from a *different* room) | 1,166 | once |
| `first_try` | 1,088–1,406 | per turn |
| `host_retry` | 952 | once |
| `loaded` (combat_acts JSON Schema) | 762 | once |
| `manifest_rule`, `per_turn`, `schema_notation`, misc. | ~1,700 | once |

**Normal turns (cached manifests):**

| Turn | Packet B | Static rule text resent B | `input.private` B |
|---|---:|---:|---:|
| carcass: look around (routine tier) | 5,103 | 1,667 | 3,275 |
| carcass: asks for an Investigation check | 6,090 | 3,179 | 3,156 |
| roadcamp: talks to the captain | 5,361 | 1,692 | 3,469 |
| roadcamp: Fire Bolt with a supplied roll | 5,688 | 1,827 | 3,447 |
| roadcamp: initiative | 6,516 | 1,827 | 3,886 |
| watchroom: goes through the door and speaks | 7,144 | 3,088 | 4,399 |
| roadcamp: reaction window (`window_voice`) | 2,618 | 648 | (own small input) |

"Static rule text" means the `per_turn` (471 B, identical every turn), `first_try`, and every
`*.rule` / `note` string. Example: `reveal.rule` is 844 B, `story_brief.rule` 300 B,
`check_request.rule` about 400 B.

### 1.2 Playing the host

I wrote every decision and performance myself from the packet, the way a host would.

| # | Room / turn | Outputs sent | Result | What rejected it |
|---|---|---:|---|---|
| 1 | carcass opening | 2 | accepted | `reacts_to: "none"` on the Kit segment. `shapes.reacts_to` says "Kit only", and I read it as "Kit only *may* use it". |
| 2 | carcass "I look around the pillars" (routine) | 1 | **ENGINE LINE**: the player saw `Narrator: You look around the room.` | `check_sealed`. My clause "*jaws open*" described the **carved serpent heads on the pillars**. The ≤3-word "fragment" rule read it as the sealed carcass opening. It is filed as secrecy, so no retry. |
| 3 | carcass "check its claws… Investigation?" | 1 | accepted (roll call) | none. But `handles` "none" must carry a reason, and the reason list has no value for "just looking" (I guessed `stopped_short`). |
| 4 | carcass roll answer "17" | 0 | engine committed a pass that said "Look again, or speak to someone here." | No rejection. However, I had set `roll_call.target` to "none", so the orb clenched in the claw never surfaced. No packet line tells the host it can target a held fact id. |
| 5 | roadcamp opening (3 NPCs) | 1 | accepted | — |
| 6 | roadcamp talk to the captain | 2 | accepted | `check_npc_repetition`: the captain reused the pet name "rabbit" from the previous turn |
| 7 | roadcamp Fire Bolt | 1 (+1 prepare that asked for the roll) | accepted | — |
| 8 | roadcamp initiative | 1 | accepted | — |
| 9 | roadcamp reaction window | 1 | accepted | — (decision was `{"window": "voiced"}`) |
| 10 | watchroom opening, **deliberately minimal** decision | 2 | accepted after refilling | 8 missing keys, "Incomplete scene discernment", 4 missing brief fields |
| 11 | watchroom `I push the door open and step in. "Evening. Who's on watch?"` | 2 | **ENGINE LINE**: the player saw `Narrator: You go through the iron door into the watchroom.` | (1) `check_turn_mode`: banter rejected because "a room action is a description turn", even though the player also spoke. (2) `kit_reveal.check_spoken`: my last segment was a Kit aside without a question after the warden's challenge. That check is **filed as secrecy**, so the engine line committed at once. |

Totals: 14 outputs for 10 host turns. First-try acceptance was 5 of 9 turns written in good faith.
2 of 10 turns were lost to the engine line. On a scratch copy where style is only a warning, turn 11
commits the host's narration unchanged (verified).

I also tested **PLAY_CARD's own `o.json` example**, which hosts are told to "copy this shape". The
engine rejects it: missing `tone` and `turn_mode`, and "Private decision changed the accepted event".

### 1.3 What confused me as the host

1. **Decision rejections tell the host to keep the decision.** When a decision problem names no
   field, `rejection_fix_line` appends "Fix: rewrite only performance.segments … (keep the decision
   as it was)" (kit_agent.py:6138). That is the wrong field. I saw it on turns 10 and 11.
2. **The examples belong to another room.** `shapes.public_brief` is the watchroom's "lit window and
   rope bell" even in the carcass room. The PLAY_CARD example (§1.2) is invalid.
3. **The documents contradict each other.** PLAY_CARD line 61 says that talking to someone on stage
   uses `turn_mode` "description". The instructions say "banter for social back-and-forth". The
   card's Formats section says that `reacts_to` on a non-Kit segment is rejected, and then its own
   example puts `"reacts_to": "none"` on Narrator segments.
4. **`turn_mode` repeats something the engine already knows.** The engine computes `mode_hint` and
   rejects any `turn_mode` that disagrees with it.
5. **`improv_read.actor_ref` must equal `focus_actor`.** The same id is written twice and
   cross-checked.
6. **Progressive reveal is unclear.** `reveal.hold` lists "visible, not secret" facts that must not be
   described yet, but the accepted event and the exit labels already mention them. Example: the
   roadcamp exit label says "past the wagon" while the wagon fact is held.
7. **The retry budget is invisible until it is spent.** After one rejection, "the engine commits its
   own public_event sentence" next time. A "secrecy" failure costs the turn immediately, even when it
   is really a pacing rule.
8. **`rejection_notice.reasons` was an empty list** on the turn after a rejected turn, so it gave no
   help.

### 1.4 Host output size (my 10 outputs)

The decision averaged 1,035 B and the performance 556 B. The bookkeeping keys (goal, appraisal,
memory_refs, tone, player_note, player_mood, turn_mode, table_presence, public_brief, and
improv_read minus kit_choice) were **6,401 of 9,319 decision bytes (69%)**.

---

## 2. Inventory: `kit_agent.PLAN_SCHEMA`

There are 29 top-level fields, 132 nested properties, and 161 named properties in total.
`required` today lists 12 keys. The other 17 are in `OPTIONAL_PLAN_KEYS`, but some of those become
required by context. "Default today" means what the engine fills when the field is left out:
`fill_routine` on the routine tier only, the `setdefault`s in `check_plan`, and the act offers.

Classes:
- **ESSENTIAL**: protects hidden information, player agency, rules truth or roll ownership, or carries
  a real game action.
- **USEFUL-OPTIONAL**
- **BUREAUCRATIC**: a self-report that changes nothing the player sees.

| Field (nested) | What consumes it | Default today | Class | Proposal |
|---|---|---|---|---|
| `goal` (12-value enum) | enum check; copied onto the episode record | none (required) | BUREAUCRATIC | **cut** |
| `appraisal` (5) | `current_appraisal` and the episode, shown back next turn; 7 cross-checks (neutral⇔0, the cause must not be copied into kit_focus…) | routine tier only | BUREAUCRATIC | **cut** |
| `memory_refs` | only the callback and npc_notice past_act checks | routine only | BUREAUCRATIC on its own | **merge** into `memory.callback` |
| `improv_read` (5) | `kit_choice` → episode memory (useful). The 4 anchor/basis/actor tags are checked against `discernment_candidates`; `actor_ref` must equal `focus_actor` | routine fills the 4 tags | kit_choice USEFUL, tags BUREAUCRATIC | **keep kit_choice as top-level `note`; cut the tags** |
| `detail` (25) | `canon_entry` events (invented facts persist), the detail oracle | always `NO_DETAIL` | USEFUL-OPTIONAL | merge into `world.details` |
| `move` (enum) | "move was performed" checks; the opening must be world_description; call-scope rules | required | USEFUL-OPTIONAL (can be inferred) | **cut**; infer from `roll_call` / `ask` / segments |
| `public_brief` (7) | One-pass: **validators only** (scope→floors, reply_to quote, mirror format, kit_focus rules, npc_notice). Two-pass API: the performer's input | required (reply_to forced to none on entry) | BUREAUCRATIC in one-pass | **cut** from one-pass; `callback` → `memory` |
| `focus_actor` | presence check, who must speak, voice card, agenda | required | USEFUL-OPTIONAL | keep, optional; default = first present NPC who speaks |
| `table_presence` (enum) | counts of Kit segments | required | BUREAUCRATIC | **cut** |
| `tone` (enum) | only the two-pass performer payload | routine only | BUREAUCRATIC | **cut** |
| `player_note` (3) | persisted, evidence-cited player note | routine only | USEFUL-OPTIONAL | merge into `memory.player_note` |
| `player_mood` (2) | only cross-checks of mirror, showtime and npc_notice | routine only | BUREAUCRATIC | **cut** |
| `turn_mode` (enum) | must equal the engine's `mode_hint`; voice checks | routine only | BUREAUCRATIC (the engine knows it) | **cut**; the engine fills `mode_hint` |
| `claims` (9) | `claim_said` events (who said what, lies); numeric exceptions | optional | ESSENTIAL (who knows what) | merge into `world.claims` |
| `agenda` (14) | agenda event: NPC advances, pressure clocks | **required whenever `agenda_here` is present** | ESSENTIAL action, overweight shape | merge into `world.agenda`, optional; the engine proposes the default advance (Box 3) |
| `salience` (3) | forces the narration to say it (`check_carriers_spoken`) | optional | BUREAUCRATIC | **cut** |
| `roll_call` (8) | `pending_check` + `prepared_roll` events | optional; the cause form is repaired | ESSENTIAL (roll ownership) | **keep**; only `skill` required |
| `pc_state` (4) | pc_state event; advantage validity | optional | USEFUL-OPTIONAL (rules truth) | merge into `pc.state` |
| `pc_oddity` (3) | unlocks "odd" agenda moves | optional | BUREAUCRATIC (unlock key) | merge into `world.agenda` |
| `ask_player` (2) | ask turn; commits nothing | optional | ESSENTIAL (agency) | merge into `ask` |
| `reveal_entry` (2) | handoff vs directed on room entry; `relevant` held facts | optional (handoff) | USEFUL-OPTIONAL | merge into `world.reveal`; the move reader infers "directed" |
| `risk_confirm` (2) | risk event; never warn twice | optional | ESSENTIAL (an informed choice) | merge into `ask` (`risk`) |
| `plan` (12) | `kit_plan` event, fed back next turn | optional (carries over) | USEFUL-OPTIONAL | merge into `memory.plan` |
| `open_threads` (5) | threads event; router "due" status | optional | USEFUL-OPTIONAL | merge into `memory.threads` |
| `world_response` (3) | starts combat / reveals actors / waits | optional, only offered with `--world-response` | ESSENTIAL (the world moves) | merge into `world.response`; engine default (Box 3) |
| `module_ending` (2) | `module_ending` event: latches a Module Map ending that is Kit's call (`judged`); only an id offered in `input.private.module.judged_endings` | optional, chat only | ESSENTIAL (a judged ending is otherwise unreachable) | merge into `world.ending` |
| `player_move` (3) | overrides the engine's read; stance (agency) | optional | USEFUL-OPTIONAL | merge into `pc.move` |
| `handles` (3) | a declared feature manipulation fires triggers and reveals | **required when offered**; "none" must carry a reason enum | ESSENTIAL (a real act) | merge into `acts.handles`; left out = none, no reason needed |
| `downed` (1) | foes act on a downed PC | required when offered | ESSENTIAL | merge into `acts.downed` |
| `combat_acts` (11) | declared combat acts replace the parser's read | optional unless the offer says required | ESSENTIAL | merge into `acts.combat_acts` |

Engine-filled already and outside the schema: `observed_event`. It is copy-checked against the
engine's event, which is pure overhead.

**Performance contract today** (`SPEECH_SCHEMA` plus check_speech and checked_record):

- Shape: `segments` of 1–7 items, each `{speaker, text ≤900, reacts_to?}`.
- `reacts_to` is required on every Kit segment and must be a verbatim quote of at least 2 words.
- Floors: feature ≥80 words across non-Kit segments in 2+ segments; exchange ≥40 words, with the
  actor-speech floor when the card sets it; call ≤60 words in ≤2 segments.
- Ceilings (advisory) and a mirror "tight" cap; combat sentences average ≤14 words, none over 24.
- Kit-segment counts per `table_presence`.
- Padding: a 6-gram said twice, a 7-word echo of the player, an 8-gram reused from recent turns.
- NPC voice contracts and repetition rules.
- The room entry must end on a handoff question.
- The `manifest` hash echo.

---

## 3. The 753 rejection sites, by purpose

Counted with an AST walk over `runtime/*.py` (script in `/tmp/req/`): 695 `require(` calls plus 58
direct `raise InvalidChange(`. Each site was classified by its function, and mixed functions by
message.

| Group | Sites | Lines of validator code | Faces the host every turn? | Main homes |
|---|---:|---:|---|---|
| Decision schema / shape / bookkeeping cross-checks | **202** | 887 | yes | `check_plan` 25, `check_agenda` 19, `kit_detail` 33, `check_plan_block` 15, `check_npc_notice` 9, `check_player_mood` 8, `check_mirror` 7, `check_ask_player` 7, `check_player_note` 6, `check_improv_read` 6 |
| Source attestation & room/book data (prep-time compile) | **190** | 1,014 | no (room/book load) | `kit_situation.validate` 30, `compile_triggers` 14, `check_palette` 12, the `compile_agenda`/`_story`/`_claims` set 33, `pc_sheet` 11 |
| Ledger & state invariants (engine-internal) | **102** | 823 | indirectly (events made from the decision) | `Runtime._apply` 69, `_commit` 9, `apply_event` ×6 modules |
| Mechanics / rolls / rules truth | **96** | 730 | yes | `kit_world_response` 11, `kit_combat_acts` 8, `kit_acts` 17, `_check_roll_call` 6, `check_combined_call` 5, `check_short_beat` 5, pricing 15 |
| Style / voice policing | **83** | 936 | yes | `check_speech` 12, `check_npc_voices` 8, `check_scope` 5, `check_padding` 5, `check_kit_asides` (reacts_to) 5, `check_window_voice` 5, `check_reply_to` 3, `kit_reveal.check_spoken` 3 |
| Lifecycle / host protocol / manifest | **49** | 746 | yes (manifest echo, stale turn, staging) | `commit_kit_turn`, `_complete`, `check_stamps`, `check_variant`, `kit_save` |
| Secrecy | **28** | 267 (+ regex helpers in kit_guards) | yes | `check_claims` 13, `check_sealed` 3, `check_public_numbers` 3, `check_public_content`, `check_hidden_facts/actors`, `check_threshold_contents`, `check_paraphrased_leaks`, `kit_brief._public_safe` |
| Agency | **3** | 50 (+ regex helpers) | yes | `check_player_agency`, `check_player_identity`, `kit_moves.check_stance` |

Of the roughly 412 sites that face the host every turn, **31 protect secrecy or agency** and
**~285 police bookkeeping shape or style**. Counting sites understates how often a check fires: one
`check_padding` site can fire on most turns, while a `Runtime._apply` site almost never does.

### 3.1 The 10 that most often reject reasonable host output

Evidence comes from my turns (§1.2), from test docstrings, and from `docs/collab/BOARD.md`.
Examples from the docstrings: "a fresh host's opening was rejected six times on format alone";
"still took seven attempts"; "5 of 17 turns became engine text over small style misses"; "retry churn
around `table_presence`, `kit_focus`, and `reacts_to`". The "rejection tests" counts are test
methods that assert a rejection mentioning the topic, by keyword.

| # | Validator | What it rejects | Evidence | Proposal |
|---|---|---|---|---|
| 1 | `check_plan_keys` | any of 12 required keys missing | turn 10; the PLAY_CARD example fails; `test_kit_opening_all_problems` ("seven attempts") | delete (everything optional) |
| 2 | `brief_problems` | the 7 public_brief fields, each 1–240 chars | turn 10; `test_kit_opening_friction` ("six times on format") | delete in one-pass |
| 3 | `kit_voice.check_kit_asides` | `reacts_to` on Kit segments must be a verbatim quote of 2+ words | turn 1; BOARD retry churn; 74 test references, 20 rejection tests | delete (make reacts_to optional) |
| 4 | `kit_voice.check_mirror` | the `"<energy>, <length>, <humor>: <how, 3+ words>"` format, plus fit with the mood read | `test_mirror_how`, `test_a_bad_mirror_keeps_its_fix_through_complete`, `test_a_mirror_without_how_is_still_refused`; 17 rejection tests | delete |
| 5 | `scene_discernment.check_improv_read` | story/actor basis must match the candidates | turn 10; watchroom T0 "rejected twice (story basis…)"; 17 rejection tests | delete the tags |
| 6 | `check_scope` | floors: feature ≥80 words, exchange ≥40, call ≤60 | "5 of 17 turns became engine text"; `test_exact_nik_reply_is_rejected_as_a_flat_exchange`; 29 rejection tests | warn |
| 7 | `check_reply_to` | must quote the player verbatim (none on entry) | watchroom T0 (test_kit_agent:687); 33 rejection tests | delete |
| 8 | `kit_voice.check_turn_mode` | `turn_mode` must match the engine's own `mode_hint` | turn 11 | delete (the engine fills it) |
| 9 | `kit_reveal.check_spoken` | the room entry must end on a Kit handoff question; held-layer pacing | turn 11. **Filed as secrecy, so the engine line commits at once** | warn; reclassify as style now |
| 10 | `check_sealed` (motion/fragment rules) | regex reading a ≤3-word clause with "open" as the sealed feature moving | turn 2. **Filed as secrecy, so the engine line commits at once** | keep "contents named" hard; motion rules warn + retry |

Runners-up: `check_player_note` (shape/evidence; 10 rejection tests); the kit_focus rules
(`check_focus_specific`, ≤200 chars, no quotes, no copying, named in BOARD churn); `check_padding`,
`check_npc_repetition` and `check_kit_tics` (turn 6; about 47 rejection tests); the `table_presence`
Kit-count checks (BOARD churn); `check_no_refreshment` and the stake guards (figurative-speech and
"wager + door" false positives).

---

## 4. PLAY_CARD.md (25 KB) and the session instructions (17 KB)

| Material | Bytes | Needed per turn? | Proposal |
|---|---:|---|---|
| Card: Checks (skill map) | 1.5 KB | once | keep, once |
| Card: Rhythm (one-line check call) | 0.8 KB | once | keep, once |
| Card: **Landing** (PDF ingest, skim forms, pickers, lookups, book rulings, prefetch) | **14.8 KB** | **never in play**; it is Box 1 prep | move to the result of `adventure prepare` / `skim_request` |
| Card: Time caps, hand-beat record, moves/open asks | 2.2 KB | once | keep about 0.6 KB |
| Card: One message, Turns, Formats (o.json example, reacts_to, floors, mirror format) | 5.0 KB | replaced by the contract | replace with a ≤1 KB contract card |
| Instructions: bookkeeping sentences (appraisal, mood, mirror, npc_notice, player_note, callback, kit_focus, improv_read, presence, turn_mode, plan, pc_state/oddity) | ~9.7 KB (57%) | no | delete together with the fields |
| Instructions: rules/rolls, secrecy, agency, voice | ~7.2 KB | once | condense to ~2 KB |
| `performance_limits` + `host_retry` + `schema_notation` + `manifest_rule` + `per_turn` + `shapes` | ~5.2 KB | once (`per_turn` is resent every turn) | ≤1 KB, once |
| Personality core | 21.2 KB | once | **KEEP** (brief). Optional PM call: ship only the play sections, about 14 KB, and load the chargen / DM-assist / Project Use / Talking About Brendon / skills-model sections when those modes start |

Per turn, the host needs only what changes: what the PC perceives and what changed; who is here and
what they want; dialogue from the last 2 turns; acts offered; things due now (a hook, a held
description, an open ask). None of the static rule strings need to be resent.

---

## 5. Original slim-contract proposal (with later respect correction)

### 5.1 Minimal decision: 8 top-level fields, all optional

```json
{"decision": {
  "note": "one private line: the player's bid and what Kit makes of it (≤200 chars)",
  "focus_actor": "harl",
  "roll_call": {"skill": "perception", "target": "orb", "mode": "normal", "cause": "held shield", "dc": 13},
  "ask": {"question": "Are you sure? The ice is cracking.", "risk": "the ice is cracking"},
  "acts": {"handles": {"target": "carcass", "act": "pry"}, "downed": {"act": "attack"}, "combat_acts": []},
  "world": {"response": {}, "agenda": {}, "claims": [], "details": {}, "reveal": {"relevant": ["orb"]}},
  "pc": {"state": {"held": ["staff"]}, "move": {"kind": "look", "stance": "hold"}},
  "memory": {"callback": {"turn": "<turn_id>", "quote": "a few words"}, "player_note": "...", "plan": {}, "threads": {}}
 },
 "performance": {"segments": [{"speaker": "Narrator", "text": "..."}, {"speaker": "Bandit captain", "text": "..."}]}}
```

Typical turn: `{"decision": {"note": "...", "focus_actor": "harl"}, "performance": {...}}`, which is
about 150 B of decision.

| Field | Engine default when left out | Validation kept |
|---|---|---|
| `note` | `""`, with a warning | ≤200 chars; must not quote a hidden fact (secrecy) |
| `focus_actor` | first present NPC who speaks in the segments, else `none` | must be present (or heard-only) |
| `roll_call` | no check. Defaults inside: mode normal, cause none, target none. `cause` becomes one string (today it is `{kind, ref, roots}`) | skill exists; advantage cause true now; no DC in speech; turn is a short beat |
| `ask` | no ask | commits nothing; one per turn; `risk` never warned twice |
| `acts` | each offered act = none (no reason enum) | ids and acts against the offer (kit_acts / kit_combat_acts unchanged) |
| `world` | the engine's own world step (Box 3: agenda advance, world_response, due hooks) | an override names only offered actors and moves; claims bands; canon collisions |
| `pc` | state unchanged; the engine's move read | stance checks (agency) |
| `memory` | nothing stored | callback quote must be public words from that turn |

**Cut:** goal, appraisal, memory_refs, the improv_read tags, move, public_brief, table_presence,
tone, player_mood, turn_mode, salience, observed_event, and the manifest echo.

**Legacy:** for one release the old keys are mapped (`improv_read.kit_choice`→`note`,
`ask_player`/`risk_confirm`→`ask`, `handles`→`acts.handles`, and so on). Pure bookkeeping is
**accepted and ignored, never rejected**.

The two-pass API path (`OpenAIResponsesModel`, which conflicts with "Python never calls a model")
may keep `public_brief` as its own handoff format, outside the host contract.

### 5.2 Minimal performance rules (all a host needs to read)

1. `segments`: 1–7 items of `{speaker, text}`. Speaker is Narrator, Kit, or a label in `speakers`.
   An NPC who is only heard may only call through the door.
2. **Never say what the PC does, decides, thinks or feels.** (Agency.)
3. **Say only what the player can perceive.** Never name hidden things, DCs or bonuses. (Secrecy.)
4. **Do not resolve what the engine did not.** No hits, damage, success, NPC commitments or new
   exits beyond the accepted event and the offered acts. A roll call or ask is the whole turn; no
   outcome yet. (Mechanics.)
5. Style guidance (land the scene, NPCs in their own voice, hand back with a question, about
   80–150 words) is **advice**. Misses come back as `notes` on the committed result.
6. **Never make Brendon the punchline.** This is a hard respect boundary, not style advice. The later rebuild correction explicitly restored one retry for this violation.

### 5.3 Original validator migration proposal

The table is historical, except that the later hard respect decision is explicitly reflected below. It is not a deletion checklist or current per-validator inventory; inspect `runtime/kit_agent.py` and the owning tests before changes.

| Keep as **hard rejections** | Downgrade to **warnings** (commit, return `notes`) | **Delete** |
|---|---|---|
| `check_public_content`, `check_hidden_facts`, `check_hidden_actors`, `check_threshold_contents`, `check_paraphrased_leaks` (tune the leak sets for precision), `check_public_numbers`, `check_claims` (bands and who knows), `check_sealed` **contents-named rule only**, table talk answered by an NPC, `kit_brief._public_safe` | `check_scope` floors and ceilings, `check_padding`, `check_npc_voices`, `check_npc_repetition`, `check_kit_tics`, `check_not_canned`, `check_voice_style` (combat sentence length), `check_kit_asides`, `kit_reveal.check_spoken` (handoff and held-layer pacing), `check_sealed` motion/fragment rules (warn + 1 retry), `check_held_delivered`, `check_raised` (better: the engine delivers due hooks, Box 3), `check_carriers_spoken`, `check_callback_used`, `check_invented_lead`, `check_no_refreshment` / stake / clean-deal room fit, `check_not_only_roll`, `check_turn_shape` parts other than stance | `check_plan_keys`, `brief_problems`, appraisal rules, `check_improv_read`, `check_mirror`, `check_player_mood`, `check_npc_notice`, `check_turn_mode`, `check_showtime`, the table_presence counts, the move-performed checks, `check_reply_to`, the kit_focus rules (`check_focus_specific`, `check_direction_not_diction`), `check_ruling_dodge`, the `memory_refs` citation rules, `check_salience`, the `observed_event` copy check, the `kit_manifest.check_echo` requirement |
| `check_player_agency`, `check_player_identity`, `kit_moves.check_stance`; `check_about_brendon` (later hard respect correction) | | |
| Mechanics: `kit_acts.*`, `kit_combat_acts.check`, `_check_roll_call`, `check_combined_call` (DC/skill parts), `check_window_answer`, `kit_interstitial.check_plan`, `kit_world_response.check`, `check_claimed_numbers`, `check_short_beat` (held-description debt) | | |
| Shape: segments list, known speakers, length caps; `check_no_internal_labels` (narrowed to engine field names) | | |
| Unchanged and not host-facing: all 190 source/prep sites, the 102 ledger sites, StaleTurn, and the lifecycle sites other than the manifest echo | | |

**Retry policy.** Every hard failure gets **one retry**. The engine line commits at once only for
an exact hidden-string or hidden-actor-name match, or an exact agency phrase. Decision-shape problems
never use up the narration's retry. Kinds are assigned per check rule, not per module. Today
`kit_reveal.check_spoken` and `check_sealed` are wholly "secrecy" (`VALIDATOR_KINDS`), and that is
how turns 2 and 11 were lost. The fix line must name the decision when a decision check failed.

**Warnings must be visible.** Return `notes: [...]` in the committed result and include them in the
next packet's `first_try`, so the host learns without losing the turn. Count them in timing for
reviews. The existing `over_ceiling` / `floor_note` fields are the precedent.

### 5.4 Packet budget

| Packet | Today | Target | How |
|---|---:|---:|---|
| Opening | 79.6–81.0 KB | **≤30 KB** (≤22 KB if the PM approves the personality subset) | personality 21 KB once + contract card ≤3 KB (schema, §5.2, skill map, rhythm) + room/scene ≤4 KB + room manifest ≤2 KB. No Landing section, no bookkeeping instructions, no examples from other rooms |
| Normal turn | 5.1–7.1 KB (1.7–3.2 KB static) | **≤3 KB typical, ≤4 KB worst** | no static `rule` / `per_turn` / `first_try` boilerplate; send the view as a delta; dialogue tail of 2 turns; story_brief only as who is here and what they want plus things due; acts offered; warnings from the last turn |
| Host decision | ~1.0–1.2 KB | **≤300 B typical** | §5.1 |
| Window turns | 2.6 KB | unchanged (already minimal) | add the hard secrecy/agency checks, which `_complete_window` does not run today |

---

## 6. Migration order

Baseline on a scratch copy: `python3 -m unittest discover -s tests -q` ran 2,261 tests, 11
failures (all in `test_project_context_status`), 2 skipped, so **2,248 pass**. Each step merges on
its own with the suite green once the named tests are updated. Every step serves Box 5; steps 2 and
3 also serve Box 4.

1. **Bookkeeping becomes optional on every tier** (`kit_router.fill_routine` on all tiers + a `goal`
   default).
   - Measured on a scratch copy: **3 tests** change. They assert the "Incomplete" message:
     `test_kit_compute_router.RouterOnTheBridge.test_a_turn_with_the_warden_is_consequential_and_asks_for_everything`,
     `test_kit_opening_all_problems…test_incomplete_decision_lists_the_missing_keys`,
     `…test_one_rejection_names_every_problem`.
   - Then extend the same treatment to `table_presence`, `tone`, the improv_read tags and the
     `public_brief` defaults. Expect about 11 `test_kit_opening_friction` and
     `test_kit_opening_all_problems` brief/note-shape tests to change.
2. **Reclassify kinds and fix the fix line.** `kit_reveal.check_spoken` → style. `check_sealed`
   motion rules → mechanics with a retry. Only exact hidden matches commit the engine line at once.
   Correct `rejection_fix_line` for decision problems.
   - Tests: `test_kit_engine_line_policy` (`test_every_validator_is_classified`,
     `test_the_secrecy_and_agency_validators`), `test_kit_handoffs`, `test_kit_cold_turn`.
   - Add one regression test from turn 2 (a carved-serpent "jaws open" line in a room with a sealed
     feature commits).
3. **Style → warnings.** Measured on a scratch copy: **65 tests in 18 modules** fail. Do it in two
   moves:
   - **3a, retarget tests that only use a style miss as a trigger** (about 30). They test the
     retry/resend/engine-line machinery, not style, so switch their trigger to a hard failure (a
     hidden-fact leak or an agency line). Modules: `test_kit_opening_friction` (17 listings),
     `test_kit_engine_line_policy` (~6), `test_kit_rejection_bugs` 2, `test_kit_open_ask` 2,
     `test_kit_hardening` (~4), `test_kit_agent` (~4), `test_kit_manifests` 1, `test_kit_turn_timing` 1.
   - **3b, convert pure style assertions to "commits with a note"** (about 35). Modules:
     `test_kit_voice` 13, `test_kit_short_beats` 8 (canned), `test_kit_knowledge_roll` 3,
     `test_kit_handoffs` 2, `test_kit_memory` 2, `test_kit_cold_turn` 1, `test_kit_rhythm` 1,
     `test_kit_agenda` 1, `test_kit_combat_checkpoints` 1, `test_kit_about_brendon` 1. Then flip the
     switch.
4. **Accept the §5.1 schema with legacy aliases.** The packet ships the new compact schema.
   - Tests that inspect the schema change: `test_kit_output_diet.test_the_schema_no_longer_asks_for_the_dropped_fields`
     and the compact-schema assertions in `test_kit_manifests` / `test_host_fewest_calls`.
   - Gameplay tests keep sending full legacy decisions and stay green.
5. **Shrink the packets.**
   - Static rule text is sent once per session.
   - The PLAY_CARD Landing section moves to the prep results.
   - The instructions are rewritten to §5.2.
   - The card example is replaced with one that is valid against the engine (add a test that the
     card's own example commits).
   - Tests that assert packet or card text change: `test_kit_rhythm.test_the_card_states_the_rhythm_and_the_formats_hosts_missed`,
     `test_play_loop_rule`, `test_persona_docs`, `test_start_here`, `test_kit_lobby_question_docs`,
     `test_host_fewest_calls`, and the callback-instruction test in `test_kit_memory`.
6. **Remove the legacy validators.**
   - About 70 tests assert rejections of bookkeeping values: `test_kit_voice` 13,
     `test_kit_opening_friction` 11, `test_kit_agent` 8, `test_kit_memory` 8,
     `test_kit_opening_all_problems` 6, `test_kit_hardening` 5, `test_kit_host_transcript_nov12` 3,
     `test_host_fewest_calls` 2, `test_kit_output_diet` 2, `test_kit_watchroom_stalls` 2, plus single
     tests in `test_kit_6c_intents`, `test_kit_agenda`, `test_kit_claims`, `test_kit_combat`,
     `test_kit_engine_line_policy`, `test_kit_pr150_playtest`, `test_kit_rejection_bugs`,
     `test_kit_rhythm`, `test_kit_table_talk`, `test_scene_discernment`.
   - Delete them where they test only the bookkeeping. Keep their secrecy halves: for example,
     `test_private_discernment_…_stays_private` still checks that the note never reaches speech.
   - Drop the manifest-echo requirement (`test_kit_manifests.test_the_output_must_echo_the_hashes`,
     `test_host_fewest_calls.test_a_bad_manifest_is_rejected_with_a_pasteable_fix`).
7. **The world defaults** (Box 3; this depends on the world-state work). The engine proposes the
   agenda advance and the world_response each turn, so `agenda` stops being required when
   `agenda_here` is present. Tests: `test_kit_agenda` (`check_agenda` "needs agenda").

Steps 1, 2 and 4 are cheap and remove most of the friction. Step 3 is the largest change to the
tests, but most of it is re-pointing machinery tests, not losing coverage.

## 7. Decisions for the PM

1. **Approve "style is advice".** Floors, padding, voice repetition, reacts_to and the handoff
   question stop rejecting. This is what lets an unfamiliar host play quickly; the cost is some flat
   turns, which show up in reviews through `notes`.
2. **The personality core subset.** Keep all 21 KB once per session, or ship only the play sections
   (about 14 KB)? The text itself is unchanged either way.
3. **The two-pass API path.** `OpenAIResponsesModel` keeps `public_brief`, which conflicts with "no
   paid API; Python never calls a model". Remove the path or freeze it?
4. **The roll-call target.** On a check with target "none" the prepared roll falls back to generic
   text (turn 4: a pass found nothing although the orb was in the claw). The engine should pick the
   target from held facts that match the player's words. That is a missing engine step, not a rule,
   and it belongs with W-world.
