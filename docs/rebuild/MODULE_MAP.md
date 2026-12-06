# Kit Module Map v1: the contract between book prep and the world engines

Box served: **1 (Prep)**, feeding **2 (World state)** and **3 (Turn loop with the world in it)**.

Kit already has engines that make a place feel alive (agendas, claims, story brief, triggers, attitudes,
combat morale, timed procedures, world response). They work on hand-written rooms. On an ingested book
they get nothing to read, so nothing in the world wants anything. The **Module Map** is the one data
structure book prep must produce, once per book, so those engines run on that book **without changes to
the engines**. This document is the contract: what the engines read (A), the Map's shape and exactly how it
projects into today's per-room JSON (B), which fields must quote the book and which are DM reading (C), and a
worked example (D).

Files in this folder:

| File | What it is |
|---|---|
| `MODULE_MAP.md` | This contract. |
| `module_map.schema.json` | JSON Schema (draft-07) for the Map. |
| `module_map.example.source.txt` | A small, original, 4-location synthetic adventure (no published text). |
| `module_map.example.json` | The filled Map for that adventure (also printed in Appendix D). |
| `module_map_check.py` | Checks a Map (schema, spans, cross-references). With `--project REPO`, ingests the source with the repo's own compiler in a temp dir, projects the Map onto each compiled room, mounts it, and runs the engines. Read-only on the repo. The projector inside is a reference sketch that proves this contract, not production code. |

```
python3 docs/module_map_check.py docs/module_map.example.json docs/module_map.example.source.txt
python3 docs/module_map_check.py docs/module_map.example.json docs/module_map.example.source.txt --project repo
```

---

## 0. What ingest produces today (measured)

All three synthetic fixtures in `tests/fixtures/adventures/*.txt` (11 locations) and the example adventure in
this folder (4 locations) were run through `kit_adventure.import_adventure` + `compile_location` in a scratch
directory. Then the engines' own view functions were called on every compiled room, and on the hand-written
rooms (`tests/fixtures/rooms/*.json` and the historical regression fixture) for comparison.

| Engine input | 15 compiled rooms (3 fixtures + example) | 10 hand-written rooms |
|---|---|---|
| `agenda` (agents, clocks) | **0** | 0. No shipped room declares an agenda. Only tests build one in code (`tests/test_kit_agenda.py`). |
| `claims` (secrets, knowers) | **0** | 3 (three authored fixtures) |
| `story` purposes / hooks / thresholds | **0 / 0 / 0** | 1 / 2 / 1 |
| actor wants (`motive` / `immediate_goal`) | **0** real wants. Read-aloud speakers get the placeholder "Answer whoever speaks to them here." The brief shows "Unstated in the source". | 8 of 10 rooms |
| `world_response.offer` (needs a goal) | **0 actors offered** in every room | 8 rooms |
| `attitudes` | **0** | 1 (historical fixture) |
| combat morale (`combat.actors.*.retreat`) | **0** | 4 |
| triggers | 6 rooms, all compiler guesses: `on: enter` unless a "touches X" sentence matched; `surprise` never set; reveal line generic ("Thug reveals itself."). After the host's `kit_situation` reading, `project()` marks every trigger `_deferred` and `starts_combat: false`, so in practice none fires. | 2 (carcass, crypt) |
| `_timed_procedures` | only if the host volunteers one in the `kit_situation` reading | n/a |
| named NPCs who appear only in DM text | **not actors at all**. Example: the toll keeper and the miller's sister. The lantern ferry's ferryman is missing too. | n/a |
| secret exits | compiled with `secret: true`, but **unreachable**: no production code emits `reveal_exit` (only tests do) | none use one |
| book endings / clocks | **nothing** | nothing (no engine reads a book-level ending) |

So the facts are on the page (DM sentences become hidden `dm_N` facts), but no engine is told who wants
what, who knows what, what sets anyone off, or how the book ends.

Two more constraints shape the design:

* `kit_adventure.validate` / `_validate_source_topology` rejects any compiled or host-drafted room that adds a
  block ("draft adds unsourced room blocks"). The Map therefore cannot go through the draft path. It is
  applied as an **overlay after** the compile has been validated (see B.4, I1).
* The room is the unit of play state. `kit_rooms.SESSION_KEYS` carries only the character and session.
  `agenda` (clocks), `attitudes`, `claims.learned`, `known_facts`, `story`, `open_threads`, `triggers_fired`
  and `actors` are archived per room file and restored on return (`kit_rooms.mounted_state`). Anything
  book-wide in the Map projects per room today, and its live state does not cross rooms until engine step E1
  (B.5).

---

## A. Field table: what each engine reads

"After ingest today" values: **Yes**, **Partial**, **No**. "Dead" means the field is validated or passed through,
but no engine acts on it.

### A.1 Room skeleton (`kit_rooms`, `state_context`, `kit_reveal`)

| Room JSON field | Read by | What the player sees it do | After ingest today |
|---|---|---|---|
| `areas.<a>.name / called / arrival` | `kit_agent` labels, `kit_brief.brief` (about fallback) | Places are named. Arrival line. | Yes (name, called). No `arrival`. |
| `areas.<a>.outside / beyond / room_link` | `kit_rooms.stage/approaches`, `Runtime.mount_room`, `kit_adventure.ensure_compiled` | Walking from one book location to the next | Yes. One inside area `here`, plus a stub per neighbour. |
| `areas.<a>.tease {text, points_to, heard}` | `kit_brief.approach_frame/threshold_view`, `kit_rooms.tease_problems` | What you hear at a door before going in | No. Compiled stubs are `beyond`, so the approach stage never happens. |
| `areas.<a>.floor_level` | `kit_claims.default_dc` | Default DC 10 + floor/3 | No (defaults to 1) |
| `exits.<e>.areas / labels / name / aliases / go_text` | `kit_agent._exit_taken/_area_exit`, `Runtime._observe` | Moving by name | Yes (no `go_text`) |
| `exits.<e>.secret` | `Runtime._observe` (kept out of `known_exits`) | A hidden way, found by searching | Partial. The flag is set, but the way is **dead**: nothing emits `reveal_exit` in play (E2). |
| `facts.<f>.area / text / visible` | `Runtime.dm_only/_player_view`, `kit_reveal` | Description, and what is secret | Yes (`seen_N` visible, `dm_N` hidden) |
| `facts.<f>.layer` | `kit_reveal.layers` | Room entry: obvious things first | Yes |
| `facts.<f>.handling {nouns, parts, holds, look, move, ...}` | `kit_triggers.disturb_targets/handles_offer`, `kit_agent`, `kit_moves` | Touching, opening, moving things. Disturb ambushes. | Partial (nouns only, and only where a "touches X" sentence matched) |
| `facts.<f>.alarm {responders, arrives_in_rounds}` | `kit_rooms.alarm_problems` (mount check) and `dm_only` | none | **Dead.** No engine spawns responders. Ingest emits a RoomWarning instead. |
| `level_context.pressure_here` | `kit_brief.brief` (about), `state_context.context` | Kit knows what is going on here | No |
| `leak_phrases / leak_keywords` | `kit_guards` (performance leak rejection), `kit_brief._public_safe` | Secrets are not blurted out in narration | No |
| `numeric_facts` | `kit_guards`, `kit_prices` | Spoken amounts match the book | No (out of scope for Map v1. The text stays in facts.) |

### A.2 Actors (`state['actors']` is a deep copy of `source.actors`)

| Actor field | Read by | What the player sees it do | After ingest today |
|---|---|---|---|
| `name, location, status, visible` | everything. `hidden` is left only by a trigger (`kit_rooms.later_stage_problems` refuses orphans). | Who is here | Partial. Statted creatures and read-aloud speakers only. **Named NPCs who appear only in DM text are missing.** |
| `motive`, `immediate_goal` | `kit_world_response.offer` (an actor is offered **only** with a goal), `kit_brief.brief` (present wants), `kit_claims.check_claims` (a lie, boast or bargain must cite the speaker's want), `kit_claims.npc_profile` | NPCs act on what they want. Lies have reasons. | No (a placeholder for speakers) |
| `goal_authority`, `goal_evidence` | `kit_world_response.offer` | Kit knows whether a want is the book's or her own reading | Only after a host `kit_situation` reading |
| `traits`, `communication_profile` | `kit_brief.brief` | Distinct NPC voice | No |
| `knowledge`, `secrets`, `dm_identity` | `Runtime.dm_only`, `kit_agent.threshold_hidden_words` (leak guard) | Secrets stay hidden at doorways | No |
| `retreat_condition` | `kit_brief.brief` (endings, when no story block) | Kit knows when they give up | No |
| `stats {abilities, skills, proficiency_bonus, domains, special}` | `kit_claims.npc_profile / npc_band / lie_lands`, `kit_attitude` | NPC Insight, Deception, whether they "know" or are "close" | No (defaults to 10s) |
| `stat_block` (inline or `{"srd": name}`) | `kit_combat.config`, `kit_rooms.fighter_problems`, `kit_triggers.pc_surprised` (stealth) | A fight runs on the engine | Yes for creatures. No for named NPCs. |
| `armed`, `guards` (exit ids) | `kit_rooms.fighters`, `kit_agent` | A guard blocks a way | No |
| `role: speaker` | `kit_agent` speakers | Can be addressed | Partial |

### A.3 Mechanic blocks

| Block / field | Read by | What the player sees it do | After ingest today |
|---|---|---|---|
| `triggers[] {id, on: {enter\|disturb}, actors, starts_combat, surprise, reveal, notice}` | `kit_triggers.compile_triggers/entered/disturb_trigger/pc_surprised`, `kit_agent._spring` | Ambushes, surprise rounds, "the thing in the tomb wakes up" | Partial: presence guesses only. `_deferred` + `starts_combat:false` after `kit_situation.project` (and for non-entry pressures in `kit_skim._stamp_beat`). |
| `claims.<c> {about, truth, source, exposure, roots, fact, holders, pc_check(s), pc_access, dc, concealer, conceal_skill, subject_words, learned_text, fingerprint, perception_details, anchored_version, granted_by, domains, npc_check}` | `kit_claims.claims_here/check_target/roll_target/gated_claim`, `kit_agent` (active check, then `claim_learned` + `reveal_fact`), `kit_agenda._unaware`, `kit_judgment` | Searching finds secrets. Passive Perception or Insight "shield". NPCs lie, hedge or guess by what they know. Kit's winks. | **No** |
| `story.<area> {about, purposes, hooks, thresholds, endings}` | `kit_brief.brief/due_hooks/check_raised/beat_event/threshold_events` | NPC raises the hook **unprompted** after `within_beats` (hard check). A threshold crossing shifts attitudes. Kit plays toward a purpose. | **No** (about = area name; endings = "The player leaves the scene.") |
| `attitudes {start, groups, social}` | `kit_attitude.level/social_roll/shift_event/attitudes_here` | NPCs warm up or turn. A group follows its leader. | **No** (all indifferent) |
| `attitudes.npc_checks` (`card_read`, `held_edge`) | `kit_attitude.triggered` | (card-game scenes only) | n/a. Dead for general books. |
| `agenda {every, pace, agents{kind, actor, areas, disposition, wants, roots, moves{does, roots, trigger, needs, ticks}}, pressures{segments, ticks_on, when_full, roots, areas}}` | `kit_agenda.agenda_here` (`must_advance`), `check_agenda` (hard: an overdue advance must happen), `agenda_event/apply_event`, `kit_brief` (pressures become thresholds) | **The world moves when the player stalls.** Clocks fill. Offstage factions act. | **No** |
| `combat.actors.<k>.retreat {when: damaged\|underling_down\|leader_gone, toward, exit, text}`, `combat.leader`, `combat.underlings` | `kit_combat.should_retreat/flee` | Enemies break and run. Underlings flee when the leader falls. | **No** |
| `combat.reach_order / loose_money / act` | `kit_combat` | (historical card-table fixture only) | n/a. Room-specific. |
| `_timed_procedures[] {id, kind: warn_and_return, actor, destination_unit, destination_room, after_rounds, evidence}` | `kit_timed_procedures.start/advance/synchronize`, then session `source_warnings`, then `warnings_here` in the destination room's packet | A guard runs to warn the next room and comes back. The next room **knows**. | Only via a host `kit_situation` reading |
| world response (offer built from actors) | `kit_world_response.offer/check/apply` | NPCs reveal themselves or start a fight by judgment | No (no goals). Also **off** unless `--world-response`. |
| open threads | `kit_threads` reads `state['open_threads']` only. The host plants them. | Planted hints get paid off | n/a. No source input. Note: room-scoped. |

---

## B. The Module Map

### B.1 Principles

1. **One file per book**, made once at prep, pinned to the exact source text (`book.source_sha256` = the
   ingested `source.txt`, the same text every `kit_adventure` offset points into).
2. **Two kinds of text, never mixed** (see C): `Sourced {text, src:{offset, quote}}` is published truth, where
   `text` sits inside `quote`. `Interp {text, basis:"interpretation", from:[spans]}` is the DM's reading,
   grounded on spans but worded by the host. All spans are checked **once at prep**. Play never re-checks them.
3. **Book-level ids.** Location ids are the index keys (`"1"`, `"2a"`, `"scene:road:A"`). Person, clue, clock,
   faction and encounter ids are unique across the book, so play state can be keyed book-wide later (E1).
4. **The Map is the authority on who is where and what they want.** The compiled room stays the authority on
   text, areas, exits and facts (already verified by `kit_adventure.validate`). The projection only adds to it,
   rebinds actors, and replaces the compiler's guessed triggers.
5. **Engines are not changed.** Where the engines cannot express something book-wide yet, the Map still
   carries it, and the projection does the best room-local thing. The missing engine step is listed (B.5).

### B.2 Shape (abridged; the schema is normative)

```jsonc
{
  "module_map_version": 1,
  "book": {"title", "source_sha256", "start": "<loc>", "situation": Text},
  "locations": {
    "<loc>": {
      "name": Sourced,                                  // the heading
      "connections": [{"to": "<loc>", "secret": bool, "src": Span, "found_by"?: "<clue>", "guarded_by"?: ["<person>"]}],
      "situation"?: Text,                               // what is going on here now
      "pace"?: int,                                     // an agenda advance is due every N turns here
      "scene"?: {"about"?: Text, "purposes"?: [{"what": Text, "for": Text}],
                 "hooks"?: [{"id", "by": "<person>", "text": Text, "primary", "within_beats"?, "delivered_when": Condition}],
                 "thresholds"?: [{"when": Text, "then": Text, "trigger"?: Condition, "shift"?: {"people", "by"|"to"}}],
                 "endings"?: [Text]}
    }
  },
  "factions": {"<id>": {"name", "wants": Text, "members": ["<person>"], "follows"?, "acts_in"?: "*"|["<loc>"],
                        "moves"?: {"<id>": Move}}},
  "people": {
    "<id>": {"name", "kind": "npc"|"creature", "location": "<loc>", "presence": Span, "count"?, "hidden": bool,
             "faction"?, "stats": {"srd", "src", "hp"?} | {"book", "src"} | null,
             "disposition"?, "wants"?: Text, "goal_now"?: Text, "traits"?: [Text], "voice"?: {"rhythm", "humor"},
             "attitude"?: {"start": Level, "why": Text}, "knows"?: {"<clue>": Band},
             "morale"?: {"flees_when": [...], "toward"?: "<loc>", "line"?: Text},
             "moves"?: {"<id>": Move}}
  },
  "encounters": {
    "<id>": {"location", "people": ["<person>"], "awareness": "ambush|alert|unaware|asleep|parley",
             "trigger": {"on":"enter","src"} | {"on":"disturb","feature":Span,"nouns":[..],"src"} | {"on":"none"},
             "starts_combat": bool, "surprise"?: {"stealth": int|null} | {"dc": Dc}, "reveal"?: Text, "leader"?,
             "on_combat_start"?: [{"kind":"warn_and_return","person","to":"<loc>","after_rounds","src"}]}
  },
  "clues": {
    "<id>": {"about": "<kind>:<thing>/<facet>", "truth": Sourced, "exposure": "hidden|perceivable|public",
             "found_at"?: [{"location", "how": "search|talk|recall|passive", "skills": [Skill], "dc"?: Dc, "words": [..]}],
             "known_by"?: {"<person>": Band}, "concealed_by"?: {"person", "skill"},
             "reveals_connection"?: {"from", "to"}, "learned_text"?: Text, "fingerprint"?: Text,
             "guard_words"?: [..], "leads_to"?: ["<loc>"]}
  },
  "clocks": {"<id>": {"segments", "ticks_on": Text, "when_full": Sourced, "scope": "book"|["<loc>"], "owner"?}},
  "endings": [{"id", "kind": "success|failure|other", "when": Condition, "text": Text, "where"?: ["<loc>"]}],
  "unresolved": ["what prep could not settle: Kit asks or plays around it, never invents it"]
}
// Move      = {"does": Text, "trigger": "stall|elsewhere|engaged|odd|any", "needs"?: ["<clue>"], "ticks"?: "<clock>"}
// Condition = exactly one of: said{by,any,challenge?} | clue_learned | person_damaged | attitude_at_most{person,level}
//           | clock_full | person_status{person,is} | location_reached | judged: Text | any[...] | all[...]
// Dc        = {"value": int, "src": Span}   (a number the book states; otherwise omit it: the engine default applies)
```

### B.3 How it projects (location `L`, compiled room `R`, its provenance sidecar `P`)

Inputs: the Map, `R` = `kit_adventure.compile_location(db, L)` output (already validated), and `P` =
`R.provenance.json` (`fields["facts.<id>"] = {offset, quote}`). Output: `R'`, a room the existing loader
(`kit_rooms.check_room`) mounts and the existing engines read. Everything below is implemented in
`module_map_check.py:Projector.project`.

**Resolving a span to a fact id.** The compiled fact whose cited sentence overlaps the span most wins. If no
compiled fact covers it (another location's sentence, or a sentence lost to the compile budget), add a hidden
fact `mm_<sha8 of quote>` = `{area: "here", visible: false, text: quote}`. That happens when a book-wide truth
must be a **root** in this room, for example a faction's want or a clock's consequence. Engines require
roots to cite this room's facts, actors or claims.

| Map | Room JSON in `R'` | Rule |
|---|---|---|
| `locations[L]` areas, exits, facts | unchanged from `R` | Compiled, already verified |
| `people[p]` with `location == L` | `actors[key]` | `key` = person id, plus `_n` per head when `count > 1`. The compiler's actor for the same creature (`slug(name)`, `_n`) is rebound and renamed, keeping its parsed `stat_block`. Compiled actors no person claims are dropped and listed in `_module_map.dropped_actors`. `status` = `hidden` if `hidden`, else `alive`. `visible` = not hidden. |
| `p.stats` | `actors[key].stat_block` | `{"srd": x}` becomes `{"srd": x.lower()}`, or the resolved SRD line with `hp` when `hp` is given. `{"book": n}` uses the compiler's parse (`kit_adventure.parse_stat_block`). `null` drops the stat block and sets `role: "speaker"` (a non-combatant). If the SRD line carries `abilities`, also set `actors[key].stats` for `kit_claims`. |
| `p.wants`, `p.goal_now` | `motive` = wants (or goal_now). `immediate_goal` = goal_now. `goal_authority` = `source` if the goal is Sourced, else `inferred`. `goal_evidence` = `[{unit:"book", offset, quote}]`. | This is what turns on `kit_world_response.offer` and the brief's wants. |
| `p.traits`, `p.voice` | `traits` (text list), `communication_profile` | |
| `p.knows` + `clues` | `knowledge` = truths of non-hidden clues known. `secrets` = truths of hidden ones. | Feeds `dm_only` and the leak guard |
| `p.morale` | `combat.actors[key] = {...resolved stat line, retreat: {when: flees_when, toward: exit_to(morale.toward), exit: same, text: line}}`. Also `retreat_condition` = line. | Only for statted people. `exit_to(loc)` = the exit whose stub area `room_link` names `loc`. |
| `encounters[e].leader` | `combat.leader`, `combat.underlings` | |
| `connections[].guarded_by` | `actors[key].guards = [exit id]` | Needs stats (the loader refuses an unstatted guard) |
| `encounters[e]` with `trigger.on != none` at `L` | `triggers[]: {id: e, on: {enter: "here"} or {disturb: fact(feature)}, actors, starts_combat, surprise, reveal: reveal.text}` | A Map encounter **replaces** any compiled trigger for the same actors. For a disturb trigger, the feature fact gets `handling.nouns` ∪ `nouns`. Never `_deferred`. `surprise.dc` uses `dc.value`. |
| `encounters[e].on_combat_start` | `_timed_procedures[]: {id: e_n, kind: warn_and_return, actor: first key of person, destination_unit: "book", destination_room: "adv-<sha8>-<slug(to)>", after_rounds, evidence: {unit: "book", offset, quote}}` | The runner must be in the encounter, so the fight includes them (`kit_timed_procedures.start` requires it). |
| `clues[c]` that has a `found_at` at `L`, **or** whose knower is at `L` | `claims[c]: {about, truth: truth.text, source: "adventure", exposure, roots, fact?, holders?, pc_check, pc_checks?, pc_access, dc?, concealer?, conceal_skill?, subject_words, learned_text?, fingerprint?, reveals_exit?}` | Found here: `fact` = fact(truth.src), and `pc_check(s)` / `subject_words` / `dc` come from that `found_at`. `pc_access` = `passive` if how is `passive`, else `roll`. Known here but found elsewhere: no `fact` (so it shows in every area of the room), `pc_check: insight`, `pc_access: roll`. `roots` = [fact] + holder keys. `holders` = knowers at `L` → band. `concealed_by` at `L` gives `concealer`/`conceal_skill` (DC = their flat 10 + skill). `reveals_connection` from `L` gives `reveals_exit: exit_to(to)` (inert until E2). |
| hidden clues' `guard_words` | `leak_phrases.phrases` | |
| `attitude.start` | `attitudes.start[key]` | `hostile` requires stats (the loader treats a hostile actor as a fighter) |
| `factions[f]` with members at `L` | `attitudes.groups[f] = {members: keys at L, follows}` | |
| `people[p].moves` (with wants or goal_now) | `agenda.agents[p] = {kind: npc or monster, actor: first key, disposition, wants, roots: [key], moves: {m: {does, trigger, roots: [key, fact(does span)], needs?, ticks?}}}` | A move whose `needs` names a clue this room does not carry is left out here |
| `factions[f]` acting at `L` (`acts_in` "*" or containing `L`, or a member here) | `agenda.agents[f] = {kind: faction, areas: ["here"], wants, roots: [member key or fact(wants)], moves}` | Acts from offstage when no member is present |
| `clocks[k]` with scope `book` or containing `L` | `agenda.pressures[k] = {segments, ticks_on, when_full, roots: [fact(when_full)], areas: ["here"]}` | `kit_brief` also lists it as a threshold |
| `locations[L].pace` | `agenda.pace = {"here": pace}` | `agenda.every` = 1 |
| `scene.about / purposes` | `story.here.about / purposes[{what, for, roots: []}]` | |
| `scene.hooks` | `story.here.hooks[{id, text, primary, by: key, within_beats (default 3), delivered_when, roots: [key]}]` | Hook text is said to the performer when overdue, so it must be public-safe. Prefer Interp wording without book jargon ("area 2"). |
| `scene.thresholds` | `story.here.thresholds[{when, then, roots: [], trigger?, shift? {actors, to\|by}}]` | `trigger` only if the condition is room-local (below). Otherwise the text alone goes in. |
| `scene.endings` + `endings[]` whose `where` contains `L` | `story.here.endings` (text, de-duplicated, at most 6) | |
| `locations[L].situation` | `level_context = {active_here: true, pressure_here}` | |
| always | `_module_map = {version, location, source_sha256, added_facts, dropped_actors}` | Marks a projected room (I2) |

**Conditions.** Room-local kinds map one-to-one onto `kit_brief` conditions:
`said` becomes `said` (person ids → actor keys at `L`), `clue_learned` becomes `claim_learned` (only if the clue is
projected into `L`), `person_damaged` becomes `actor_damaged`, `attitude_at_most` maps to itself, and `any`
maps to `any`. Book-level kinds (`clock_full`, `person_status`, `location_reached`, `all`, `judged`) have no
engine today. They project as text only (thresholds and endings). E3 adds the evaluator.

### B.4 Where the projection runs (prep and integration, not engine changes)

* **I1.** Apply the overlay **after** `kit_adventure.validate` passes, inside `compile_location` (and so inside
  `ensure_compiled` for later rooms), then re-run `kit_rooms.check_room`. The loader runs it again at mount.
  The draft validator stays as it is: it guards the compiled skeleton, and the Map's own spans were checked at prep.
* **I2.** A room with `_module_map` must skip the per-room `kit_situation` stage. `kit_situation.project`
  defers every trigger and overwrites goals, and the Map is the whole-book, checked-once replacement for that
  reading. Likewise `kit_skim._stamp_beat` (opening) must not prune Map actors or defer Map triggers. Both are
  one-line gates in prep code.
* **I3.** Context caps: `kit_rooms.check_context` allows `dm_only` 9,700 B and `claims_here` 3,150 B per area.
  The four projected example rooms are 4.7–8.0 KB whole, and all pass. On a big book, the projector must cap
  claims per room (found-here first, then known-here) and stop adding `mm_` facts past the cap.

### B.5 What today's engines cannot do even with a full Map (engine steps, smallest first)

The Map carries all of this data now, so each step below is a small engine change, not a new data source.

| # | Gap (verified in code) | Effect at the table | Smallest engine step |
|---|---|---|---|
| E1 | `agenda`, `attitudes`, `claims.learned`, `open_threads` are room-scoped (`kit_rooms.SESSION_KEYS`) | A book clock restarts in every room. A clue learned in room 2 does not satisfy a condition in room 3. A thread planted in room 1 vanishes in room 2. | Make these keys session-scoped. Map ids are already book-global (clue, clock and person ids). |
| E2 | No production code emits `reveal_exit` (only tests) | Secret doors and trapdoors can never be used | When a claim with `reveals_exit` is learned (the two `claim_learned` sites in `kit_agent`), also emit `reveal_exit` |
| E3 | No book-level condition evaluator; nothing detects the module's end | Kit cannot know the adventure is over, or that the barge has gone | Evaluate the Map's `endings[].when` (and book-level threshold triggers) each turn over session state. Put `ending_reached` in the private packet. |
| E4 | Actors exist per room file; `fled_toward` is recorded but the actor never shows up anywhere | NPCs cannot flee to, follow you to, or be summoned into another location ("she calls for the thugs" is narration only) | A book roster in session state keyed by person id, with live status and location, copied onto actors at mount |
| E5 | `world_response` is opt-in (`--world-response`) | Even with goals, NPCs only react when the flag is passed | Default it on when the room has `_module_map` (PM decision) |
| E6 | Only an active PC check marks a claim learned. An NPC saying the truth (`claim_said`, stance `truth`) does not. | Being told a secret does not count for hooks, `needs` or conditions | On `claim_said` with stance `truth` from a `knows` holder, also commit `claim_learned` |

Not modelled by any engine, so carried in the Map as data only: encounter `awareness` `unaware`/`asleep` (no
monster-surprise-by-PC path except `scene.pc_hidden`), fact `alarm` responders (dead field), and book endings
`judged` by Kit.

---

## C. Quoted source (checked once at prep) vs DM interpretation

The rule: **anything that changes a rules outcome, a hidden truth, or the map of the world must quote the
book. Anything about motive, voice, pacing or phrasing may be the host's reading, marked as such.** Numbers
are never invented: a stat, HP or DC either quotes the book or is left out (the engine default applies). That
follows Brendon's rules: no invented DCs, the engine's 10 + floor/3 default.

| Field | Must be `Sourced` / have `src` | May be `Interp` (host-authored, marked) | Never authored |
|---|---|---|---|
| location `name`, `connections` (+ `secret`) | ✔ | | invented exits |
| person `presence` (who is at which location), `count` | ✔ (span) | | invented people |
| person `hidden` | ✔ unless the read-aloud names them; a correction needs the presence span | | |
| `stats` binding (`srd` or `book` + `src` naming the creature), `hp` | ✔ (the number must appear in the quote) | | invented AC, HP, attacks |
| any `dc` | ✔ (`Dc.value` must appear in its quote) | | invented DCs (omit it instead) |
| encounter `trigger` (`enter` / `disturb` + `src`), `starts_combat` | ✔ (the sentence that says when they act) | `nouns` | "they attack on sight" without text |
| `awareness: ambush` + `surprise` | ✔ (book says hidden or lying in wait) | `alert / parley` | |
| `on_combat_start` (warn_and_return) | ✔ | | |
| `reveal` line | | ✔ (public-safe wording of a sourced event) | |
| `morale` | ✔ when the book states it | ✔ otherwise (DMG morale is DM judgment), with `line` | |
| `wants`, `goal_now` | either (Sourced: `text` inside the quote, `goal_authority: source`) | ✔ (`goal_authority: inferred`) | |
| `traits`, `voice`, `disposition` | either | ✔ | |
| `attitude.start` | either | ✔ for indifferent, friendly, unfriendly. `hostile` needs stats **and** a sourced hostile act or encounter. | |
| `knows` / `known_by` bands | ✔ when the book says who knows | ✔ otherwise. `close` / `anchored` are always interpretation. | |
| clue `truth` | ✔ always (a secret is published truth) | | invented secrets |
| clue `found_at.location` | must be where the truth's span sits, or where a knower is | `how`, `skills`, `words` | |
| `learned_text`, `fingerprint`, `guard_words` | | ✔ (must not say more than the truth) | |
| clock `when_full` | ✔ (the deadline or consequence the book states) | `segments`, `ticks_on` (pacing) | invented deadlines |
| moves `does` (people, factions) | either | ✔ | |
| hooks (`text`, `delivered_when`, `within_beats`) | either | ✔ (prefer in-world wording) | |
| thresholds `when` / `then` / `trigger` / `shift` | either | ✔ | |
| `endings[].when` + `text` | ✔ when the book states the outcome | `kind`, local scene endings | |
| `situation`, `about`, `purposes`, `pace` | | ✔ | |

**What "checked once at prep" means** (implemented in `module_map_check.py`, using the same rule as
`kit_adventure._quote_at_source_offset`): every `Span` quote matches the pinned source at its offset,
whitespace-insensitively. Every `Sourced.text` sits inside its quote. Every `Dc.value` and stats `hp` appears in its
quote. Every stats `src` names its creature. Every id cross-reference resolves. Every hidden person is woken by
an encounter trigger. Every primary hook is delivered by speech. Then each projected room must mount
(`kit_rooms.check_room`). After that, the Map is pinned by `source_sha256`, and play never re-verifies quotes.

At play, Interp stays private: it reaches Kit through `story_brief`, `agenda_here` and `world_response`
(with `goal_authority`), never the player-facing view, and never as "published truth".

---

## D. Worked example: *The Millrace Toll* (original synthetic, 4 locations)

Source: `module_map.example.source.txt` (pinned sha `14f9a2c7…`). Toll bridge (1), mill yard (2), grinding
floor (3, with a secret trapdoor to 4), sluice cellar (4). Two named NPCs appear only in DM text. Thugs
attack if the cart is opened, and one runs to warn the mill. A book stat-block eel lurks under the barge.
The barge leaves at dawn.

**Compiled today vs projected.** The output below is from `module_map_check.py … --project repo`, against the repo's own compiler and engines, unchanged:

| Location | Compiled today | After projection (engine views) |
|---|---|---|
| 1 Mill Bridge | 0 actors, nothing else | Toll keeper is an actor. World response offers him (goal_authority `source`). Agenda: him (ask_toll, turn_back, admit) plus the faction offstage. Clock `barge_departure`. 1 claim (he `knows`). Hook `toll` raised by beat 1. 2 endings. Attitude indifferent. |
| 2 Mill Yard | 3 actors (2 thugs hidden by guess, mastiff), presence-guess trigger | Thugs visible and **alert**. Trigger `cart_fight` (disturb cart): firing it starts a fight, and "The thug 1 leaves the fight." (warn_and_return, returns round 3). Retreat rules on both thugs. Searching the cart targets claim `abbey_grain_in_cart` (DC 13 from the book). Agenda `must_advance` true. |
| 3 Grinding Floor | 0 actors | The sister is an actor with 4 claims she `knows`. Hook `business` (a challenge) raised by beat 2. Thresholds, including a machine one (`actor_damaged` → shift to hostile). Agenda: stall move `keep_upstairs` (needs the trapdoor clue) and engaged `call_thugs`. Searching the floorboards targets `trapdoor_to_cellar` (carries `reveals_exit: way_4`, inert until E2). |
| 4 Sluice Cellar | eel hidden, `on: enter` guess (ambush on arrival) | Eel ambush moved to **wading in** (disturb the water, surprise by stat block stealth). Endings include the book's failure line. Faction clock in play. |

Projected excerpt, location 3 (blocks the engines read; facts and areas unchanged from the compile):

```json
{
 "actors": {"ilsa_marrow": {"name": "Ilsa Marrow", "status": "alive", "role": "speaker",
   "motive": "she wants strangers gone before the barge leaves at dawn",
   "immediate_goal": "Get this stranger out of the mill without a scene.", "goal_authority": "inferred",
   "secrets": ["the sacks hidden beneath it are stamped with the abbey seal", "She sold the abbey grain to a river trader",
               "A secret trapdoor under the loose floorboards drops to area 4.",
               "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."]}},
 "claims": {
  "trapdoor_to_cellar": {"about": "exit:floorboards/trapdoor", "truth": "A secret trapdoor under the loose floorboards drops to area 4.",
   "source": "adventure", "exposure": "hidden", "roots": ["dm_4", "ilsa_marrow"], "fact": "dm_4",
   "pc_check": "investigation", "pc_checks": ["investigation", "perception"], "pc_access": "roll",
   "subject_words": ["floor", "floorboards", "boards", "trapdoor", "hatch"], "holders": {"ilsa_marrow": "knows"},
   "learned_text": "Under the loose floorboards: a trapdoor, and the roar of water below.", "reveals_exit": "way_4"},
  "grain_sold_to_trader": {"about": "npc:ilsa_marrow/deal", "truth": "She sold the abbey grain to a river trader",
   "source": "adventure", "exposure": "hidden", "roots": ["dm_2", "ilsa_marrow"], "fact": "dm_2",
   "pc_check": "insight", "pc_access": "roll", "subject_words": ["grain", "trader", "sold", "abbey", "barge"],
   "holders": {"ilsa_marrow": "knows"}, "concealer": "ilsa_marrow", "conceal_skill": "deception"}},
 "attitudes": {"start": {"ilsa_marrow": "unfriendly"}, "groups": {"mill_gang": {"members": ["ilsa_marrow"], "follows": true}}},
 "agenda": {"every": 1,
  "agents": {
   "ilsa_marrow": {"kind": "npc", "actor": "ilsa_marrow", "disposition": "hostile",
    "wants": "she wants strangers gone before the barge leaves at dawn", "roots": ["ilsa_marrow"],
    "moves": {"call_thugs": {"does": "she calls for the thugs in area 2", "trigger": "engaged", "roots": ["ilsa_marrow", "dm_3"]},
              "keep_upstairs": {"does": "Offers flour, gossip, anything that keeps the stranger upstairs and off the loose boards.",
                                "trigger": "stall", "roots": ["ilsa_marrow", "dm_4"], "needs": ["trapdoor_to_cellar"]}}},
   "mill_gang": {"kind": "faction", "areas": ["here"], "disposition": "hostile",
    "wants": "Get the stolen abbey grain downriver before dawn.", "roots": ["ilsa_marrow"],
    "moves": {"hurry_loading": {"does": "The hired hands hurry another load of sacks toward the cellar.",
                                "trigger": "stall", "roots": ["ilsa_marrow", "mm_ec65346f"], "ticks": "barge_departure"}}}},
  "pressures": {"barge_departure": {"segments": 6,
    "ticks_on": "Each stretch of the night the stranger spends talking, searching or fighting.",
    "when_full": "The barge slips its rope and leaves on the morning current at dawn.", "roots": ["mm_e9118ae9"], "areas": ["here"]}}},
 "story": {"here": {
  "about": "The woman behind the theft, playing an innocent miller's sister until dawn.",
  "hooks": [{"id": "business", "text": "The woman on the stair asks what business a stranger has in a mill at this hour.",
             "primary": true, "by": "ilsa_marrow", "within_beats": 2, "roots": ["ilsa_marrow"],
             "delivered_when": {"said": {"by": ["ilsa_marrow"], "any": ["business", "this hour"], "challenge": true}}}],
  "thresholds": [
   {"when": "If anyone mentions the abbey, she calls for the thugs in area 2.", "then": "Ilsa stops pretending and shouts for the yard.", "roots": []},
   {"when": "Ilsa is hurt.", "then": "She drops the act entirely and fights or runs for the trapdoor.", "roots": [],
    "trigger": {"actor_damaged": "ilsa_marrow"}, "shift": {"actors": ["ilsa_marrow"], "to": "hostile"}}]}},
 "leak_phrases": {"phrases": ["abbey seal", "false bottom", "miller's sister pays", "paid to turn back", "river trader",
                              "secret trapdoor", "sold the abbey grain"]}
}
```

Location 2 adds:
`triggers: [{"id": "cart_fight", "on": {"disturb": "seen_1"}, "actors": ["thug_1","thug_2"], "starts_combat": true, "reveal": "The loaders drop their sacks and come at you."}]`,
`_timed_procedures: [{"id": "cart_fight_1", "kind": "warn_and_return", "actor": "thug_1", "destination_room": "adv-14f9a2c7-3", "after_rounds": 2, …}]`,
and `combat.actors.thug_N.retreat = {"when": ["damaged"], "toward": "way_3", "exit": "way_3", "text": "A hurt loader breaks for the mill door, shouting for the sister."}`.

Limits visible in this example: Ilsa's `call_thugs` can only be narrated, because the thugs are actors in room 2 (E4).
The barge clock restarts per room (E1). The trapdoor cannot be used even after it is found (E2). Nothing
notices the barge leaving or the grain coming home (E3). The example's `unresolved` list records what the book
does not give (no stats for the two named NPCs, the abbey off-map, no DC for the trapdoor).

### Appendix D: the full example Map (`module_map.example.json`, verbatim)

```json
{
 "module_map_version": 1,
 "book": {
  "title": "The Millrace Toll",
  "source_sha256": "14f9a2c74f490c90f58dba5fb55a45927b1e25ff10220f074e909a7d3e04eaaa",
  "start": "1",
  "situation": {
   "text": "The miller's sister has sold the abbey's grain and must get it downriver before dawn; a paid toll keeper and two hired hands keep strangers away.",
   "basis": "interpretation",
   "from": [
    {"offset": 1439, "quote": "She sold the abbey grain to a river trader, and she wants strangers gone before the barge leaves at dawn."},
    {"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}
   ]
  }
 },
 "locations": {
  "1": {
   "name": {"text": "Mill Bridge", "src": {"offset": 161, "quote": "1. Mill Bridge"}},
   "connections": [
    {"to": "2", "secret": false, "src": {"offset": 628, "quote": "The bridge leads to area 2."}},
    {"to": "4", "secret": false, "src": {"offset": 656, "quote": "A muddy path along the race runs down to area 4."}}
   ],
   "situation": {
    "text": "A paid gatekeeper turns back anyone who asks about the abbey grain.",
    "basis": "interpretation",
    "from": [{"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}]
   },
   "pace": 2,
   "scene": {
    "about": {
     "text": "A tired man taking tolls for honest crossers and bribes for keeping the curious away.",
     "basis": "interpretation",
     "from": [
      {"offset": 377, "quote": "Brannoc Vey, a tired toll keeper, sits in the booth."},
      {"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}
     ]
    },
    "purposes": [
     {
      "what": {"text": "He asks two copper of anyone who crosses.", "src": {"offset": 430, "quote": "He asks two copper of anyone who crosses."}},
      "for": {
       "text": "The toll is his cover and his living; the real pay is for turning the curious back.",
       "basis": "interpretation",
       "from": [{"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}]
      }
     }
    ],
    "hooks": [
     {
      "id": "toll",
      "by": "brannoc_vey",
      "primary": true,
      "within_beats": 1,
      "text": {"text": "The toll keeper asks the stranger for two copper to cross.", "basis": "interpretation", "from": [{"offset": 430, "quote": "He asks two copper of anyone who crosses."}]},
      "delivered_when": {"said": {"by": ["brannoc_vey"], "any": ["two copper", "toll"]}}
     }
    ],
    "thresholds": [
     {
      "when": {"text": "will admit it to anyone who pays his toll twice", "src": {"offset": 557, "quote": "He hates the work and will admit it to anyone who pays his toll twice."}},
      "then": {
       "text": "Brannoc owns up: the miller's sister pays him to turn askers back.",
       "basis": "interpretation",
       "from": [
        {"offset": 557, "quote": "He hates the work and will admit it to anyone who pays his toll twice."},
        {"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}
       ]
      }
     }
    ],
    "endings": [
     {
      "text": "The stranger pays and crosses to the mill yard.",
      "basis": "interpretation",
      "from": [{"offset": 430, "quote": "He asks two copper of anyone who crosses."}, {"offset": 628, "quote": "The bridge leads to area 2."}]
     },
     {"text": "The stranger takes the muddy path down toward the cellar.", "basis": "interpretation", "from": [{"offset": 656, "quote": "A muddy path along the race runs down to area 4."}]}
    ]
   }
  },
  "2": {
   "name": {"text": "Mill Yard", "src": {"offset": 706, "quote": "2. Mill Yard"}},
   "connections": [
    {"to": "3", "secret": false, "src": {"offset": 1177, "quote": "A door leads into the mill at area 3."}},
    {"to": "1", "secret": false, "src": {"offset": 1215, "quote": "The gate leads back to area 1."}}
   ],
   "scene": {
    "about": {
     "text": "Hired hands loading stolen grain in a hurry, with a dog to warn them.",
     "basis": "interpretation",
     "from": [{"offset": 824, "quote": "Two thugs load sacks onto the cart by lantern light."}, {"offset": 780, "quote": "A mastiff on a long chain watches the gate."}]
    },
    "endings": [
     {"text": "The stranger leaves the cart alone and goes into the mill.", "basis": "interpretation", "from": [{"offset": 1177, "quote": "A door leads into the mill at area 3."}]},
     {"text": "A fight over the cart.", "basis": "interpretation", "from": [{"offset": 877, "quote": "They attack anyone who opens the cart."}]}
    ]
   }
  },
  "3": {
   "name": {"text": "Grinding Floor", "src": {"offset": 1247, "quote": "3. Grinding Floor"}},
   "connections": [
    {"to": "4", "secret": true, "src": {"offset": 1610, "quote": "A secret trapdoor under the loose floorboards drops to area 4."}, "found_by": "trapdoor_to_cellar"},
    {"to": "2", "secret": false, "src": {"offset": 1673, "quote": "The door back to the yard leads to area 2."}}
   ],
   "scene": {
    "about": {
     "text": "The woman behind the theft, playing an innocent miller's sister until dawn.",
     "basis": "interpretation",
     "from": [
      {"offset": 1377, "quote": "Ilsa Marrow, the miller's sister, keeps watch from the stair."},
      {"offset": 1439, "quote": "She sold the abbey grain to a river trader, and she wants strangers gone before the barge leaves at dawn."}
     ]
    },
    "hooks": [
     {
      "id": "business",
      "by": "ilsa_marrow",
      "primary": true,
      "within_beats": 2,
      "text": {
       "text": "The woman on the stair asks what business a stranger has in a mill at this hour.",
       "basis": "interpretation",
       "from": [{"offset": 1377, "quote": "Ilsa Marrow, the miller's sister, keeps watch from the stair."}]
      },
      "delivered_when": {"said": {"by": ["ilsa_marrow"], "any": ["business", "this hour"], "challenge": true}}
     }
    ],
    "thresholds": [
     {
      "when": {"text": "If anyone mentions the abbey, she calls for the thugs in area 2.", "src": {"offset": 1545, "quote": "If anyone mentions the abbey, she calls for the thugs in area 2."}},
      "then": {
       "text": "Ilsa stops pretending and shouts for the yard.",
       "basis": "interpretation",
       "from": [{"offset": 1545, "quote": "If anyone mentions the abbey, she calls for the thugs in area 2."}]
      }
     },
     {
      "when": {"text": "Ilsa is hurt.", "basis": "interpretation", "from": [{"offset": 1377, "quote": "Ilsa Marrow, the miller's sister, keeps watch from the stair."}]},
      "then": {
       "text": "She drops the act entirely and fights or runs for the trapdoor.",
       "basis": "interpretation",
       "from": [{"offset": 1610, "quote": "A secret trapdoor under the loose floorboards drops to area 4."}]
      },
      "trigger": {"person_damaged": "ilsa_marrow"},
      "shift": {"people": ["ilsa_marrow"], "to": "hostile"}
     }
    ]
   }
  },
  "4": {
   "name": {"text": "Sluice Cellar", "src": {"offset": 1717, "quote": "4. Sluice Cellar"}},
   "connections": [
    {"to": "3", "secret": false, "src": {"offset": 2161, "quote": "A ladder climbs to area 3."}},
    {"to": "1", "secret": false, "src": {"offset": 2188, "quote": "The muddy path leads back up to area 1."}}
   ],
   "situation": {"text": "The barge slips its rope and leaves on the morning current at dawn.", "src": {"offset": 1978, "quote": "The barge slips its rope and leaves on the morning current at dawn."}},
   "scene": {
    "about": {
     "text": "The stolen grain, one rope away from leaving for good.",
     "basis": "interpretation",
     "from": [{"offset": 1811, "quote": "A flat barge loaded with sacks strains at its rope."}, {"offset": 1978, "quote": "The barge slips its rope and leaves on the morning current at dawn."}]
    },
    "endings": [
     {"text": "If it leaves, the abbey grain is lost.", "src": {"offset": 2046, "quote": "If it leaves, the abbey grain is lost."}},
     {
      "text": "The stranger cuts the barge loose from the gang, or holds it until dawn passes.",
      "basis": "interpretation",
      "from": [{"offset": 1811, "quote": "A flat barge loaded with sacks strains at its rope."}]
     }
    ]
   }
  }
 },
 "factions": {
  "mill_gang": {
   "name": "The miller's sister and her hired hands",
   "wants": {
    "text": "Get the stolen abbey grain downriver before dawn.",
    "basis": "interpretation",
    "from": [
     {"offset": 1439, "quote": "She sold the abbey grain to a river trader, and she wants strangers gone before the barge leaves at dawn."},
     {"offset": 1978, "quote": "The barge slips its rope and leaves on the morning current at dawn."}
    ]
   },
   "members": ["ilsa_marrow", "thug"],
   "follows": true,
   "acts_in": "*",
   "moves": {
    "hurry_loading": {
     "does": {
      "text": "The hired hands hurry another load of sacks toward the cellar.",
      "basis": "interpretation",
      "from": [{"offset": 824, "quote": "Two thugs load sacks onto the cart by lantern light."}]
     },
     "trigger": "stall",
     "ticks": "barge_departure"
    }
   }
  }
 },
 "people": {
  "brannoc_vey": {
   "name": "Brannoc Vey",
   "kind": "npc",
   "location": "1",
   "presence": {"offset": 377, "quote": "Brannoc Vey, a tired toll keeper, sits in the booth."},
   "hidden": false,
   "stats": null,
   "disposition": "neutral",
   "wants": {
    "text": "To be paid and left alone; he hates the work he is paid for.",
    "basis": "interpretation",
    "from": [{"offset": 557, "quote": "He hates the work and will admit it to anyone who pays his toll twice."}]
   },
   "goal_now": {"text": "turn back anyone who asks about the abbey grain", "src": {"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}},
   "traits": [{"text": "a tired toll keeper", "src": {"offset": 377, "quote": "Brannoc Vey, a tired toll keeper, sits in the booth."}}],
   "voice": {"rhythm": "Short, flat sentences; sighs before numbers.", "humor": "Gallows, when he has any."},
   "attitude": {
    "start": "indifferent",
    "why": {"text": "He takes coin from anyone and has no stake in strangers.", "basis": "interpretation", "from": [{"offset": 430, "quote": "He asks two copper of anyone who crosses."}]}
   },
   "knows": {"sister_pays_brannoc": "knows"},
   "moves": {
    "ask_toll": {"does": {"text": "He asks two copper of anyone who crosses.", "src": {"offset": 430, "quote": "He asks two copper of anyone who crosses."}}, "trigger": "any"},
    "turn_back": {
     "does": {
      "text": "Steps out of the booth and tells anyone asking about the abbey to go home.",
      "basis": "interpretation",
      "from": [{"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}]
     },
     "trigger": "stall"
    },
    "admit": {
     "does": {
      "text": "Admits who pays him, once the stranger has paid the toll twice.",
      "basis": "interpretation",
      "from": [{"offset": 557, "quote": "He hates the work and will admit it to anyone who pays his toll twice."}]
     },
     "trigger": "engaged",
     "needs": ["sister_pays_brannoc"]
    }
   }
  },
  "thug": {
   "name": "Thug",
   "kind": "creature",
   "location": "2",
   "count": 2,
   "presence": {"offset": 824, "quote": "Two thugs load sacks onto the cart by lantern light."},
   "hidden": false,
   "faction": "mill_gang",
   "stats": {"srd": "Thug", "src": {"offset": 824, "quote": "Two thugs load sacks onto the cart by lantern light."}},
   "disposition": "hostile",
   "wants": {
    "text": "Finish loading and get paid before dawn.",
    "basis": "interpretation",
    "from": [{"offset": 824, "quote": "Two thugs load sacks onto the cart by lantern light."}, {"offset": 1978, "quote": "The barge slips its rope and leaves on the morning current at dawn."}]
   },
   "attitude": {
    "start": "unfriendly",
    "why": {"text": "Hired muscle on a night job; strangers are trouble.", "basis": "interpretation", "from": [{"offset": 824, "quote": "Two thugs load sacks onto the cart by lantern light."}]}
   },
   "knows": {"abbey_grain_in_cart": "knows"},
   "morale": {
    "flees_when": ["damaged"],
    "toward": "3",
    "line": {
     "text": "A hurt loader breaks for the mill door, shouting for the sister.",
     "basis": "interpretation",
     "from": [{"offset": 1068, "quote": "When a fight starts here, one thug runs to warn the miller's sister in area 3 and comes back 2 rounds later."}]
    }
   }
  },
  "mastiff": {
   "name": "Mastiff",
   "kind": "creature",
   "location": "2",
   "presence": {"offset": 780, "quote": "A mastiff on a long chain watches the gate."},
   "hidden": false,
   "stats": {"srd": "Mastiff", "src": {"offset": 780, "quote": "A mastiff on a long chain watches the gate."}},
   "disposition": "hostile",
   "wants": {"text": "Guard the gate and the cart from strangers.", "basis": "interpretation", "from": [{"offset": 780, "quote": "A mastiff on a long chain watches the gate."}]},
   "moves": {
    "bark": {
     "does": {
      "text": "Barks and strains at the chain whenever a stranger nears the cart.",
      "basis": "interpretation",
      "from": [{"offset": 780, "quote": "A mastiff on a long chain watches the gate."}]
     },
     "trigger": "any"
    }
   }
  },
  "ilsa_marrow": {
   "name": "Ilsa Marrow",
   "kind": "npc",
   "location": "3",
   "presence": {"offset": 1377, "quote": "Ilsa Marrow, the miller's sister, keeps watch from the stair."},
   "hidden": false,
   "faction": "mill_gang",
   "stats": null,
   "disposition": "hostile",
   "wants": {
    "text": "she wants strangers gone before the barge leaves at dawn",
    "src": {"offset": 1439, "quote": "She sold the abbey grain to a river trader, and she wants strangers gone before the barge leaves at dawn."}
   },
   "goal_now": {
    "text": "Get this stranger out of the mill without a scene.",
    "basis": "interpretation",
    "from": [{"offset": 1439, "quote": "She sold the abbey grain to a river trader, and she wants strangers gone before the barge leaves at dawn."}]
   },
   "traits": [
    {"text": "Watchful; keeps the high ground of the stair.", "basis": "interpretation", "from": [{"offset": 1377, "quote": "Ilsa Marrow, the miller's sister, keeps watch from the stair."}]}
   ],
   "voice": {"rhythm": "Polite questions that close doors.", "humor": "None she lets show."},
   "attitude": {
    "start": "unfriendly",
    "why": {
     "text": "Every stranger tonight is a threat to the sale.",
     "basis": "interpretation",
     "from": [{"offset": 1439, "quote": "She sold the abbey grain to a river trader, and she wants strangers gone before the barge leaves at dawn."}]
    }
   },
   "knows": {"abbey_grain_in_cart": "knows", "grain_sold_to_trader": "knows", "trapdoor_to_cellar": "knows", "sister_pays_brannoc": "knows"},
   "moves": {
    "call_thugs": {"does": {"text": "she calls for the thugs in area 2", "src": {"offset": 1545, "quote": "If anyone mentions the abbey, she calls for the thugs in area 2."}}, "trigger": "engaged"},
    "keep_upstairs": {
     "does": {
      "text": "Offers flour, gossip, anything that keeps the stranger upstairs and off the loose boards.",
      "basis": "interpretation",
      "from": [{"offset": 1610, "quote": "A secret trapdoor under the loose floorboards drops to area 4."}]
     },
     "trigger": "stall",
     "needs": ["trapdoor_to_cellar"]
    }
   }
  },
  "sluice_eel": {
   "name": "Sluice Eel",
   "kind": "creature",
   "location": "4",
   "presence": {"offset": 1863, "quote": "A sluice eel (see the Sluice Eel stat block) hides under the barge and strikes at anyone who wades into the water."},
   "hidden": true,
   "stats": {"book": "sluice eel", "src": {"offset": 1863, "quote": "A sluice eel (see the Sluice Eel stat block) hides under the barge and strikes at anyone who wades into the water."}},
   "disposition": "hostile",
   "wants": {
    "text": "Strike at whatever enters the water.",
    "basis": "interpretation",
    "from": [{"offset": 1863, "quote": "A sluice eel (see the Sluice Eel stat block) hides under the barge and strikes at anyone who wades into the water."}]
   }
  }
 },
 "encounters": {
  "cart_fight": {
   "location": "2",
   "people": ["thug"],
   "awareness": "alert",
   "trigger": {
    "on": "disturb",
    "feature": {"offset": 721, "quote": "Grain sacks are stacked against a cart with a broken axle."},
    "nouns": ["cart", "axle"],
    "src": {"offset": 877, "quote": "They attack anyone who opens the cart."}
   },
   "starts_combat": true,
   "reveal": {"text": "The loaders drop their sacks and come at you.", "basis": "interpretation", "from": [{"offset": 877, "quote": "They attack anyone who opens the cart."}]},
   "on_combat_start": [
    {
     "kind": "warn_and_return",
     "person": "thug",
     "to": "3",
     "after_rounds": 2,
     "src": {"offset": 1068, "quote": "When a fight starts here, one thug runs to warn the miller's sister in area 3 and comes back 2 rounds later."}
    }
   ]
  },
  "mill_parley": {"location": "3", "people": ["ilsa_marrow"], "awareness": "parley", "trigger": {"on": "none"}, "starts_combat": false},
  "eel_strike": {
   "location": "4",
   "people": ["sluice_eel"],
   "awareness": "ambush",
   "trigger": {
    "on": "disturb",
    "feature": {"offset": 1736, "quote": "Cold spray fills a stone cellar where the millrace pours through a sluice."},
    "nouns": ["water", "millrace", "sluice"],
    "src": {"offset": 1863, "quote": "A sluice eel (see the Sluice Eel stat block) hides under the barge and strikes at anyone who wades into the water."}
   },
   "starts_combat": true,
   "surprise": {"stealth": null},
   "reveal": {
    "text": "Something long and grey erupts from under the barge.",
    "basis": "interpretation",
    "from": [{"offset": 1863, "quote": "A sluice eel (see the Sluice Eel stat block) hides under the barge and strikes at anyone who wades into the water."}]
   }
  }
 },
 "clues": {
  "sister_pays_brannoc": {
   "about": "npc:brannoc_vey/paymaster",
   "truth": {
    "text": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain.",
    "src": {"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}
   },
   "exposure": "hidden",
   "found_at": [{"location": "1", "how": "talk", "skills": ["insight"], "words": ["sister", "pays", "paid", "abbey", "grain", "bribe"]}],
   "known_by": {"brannoc_vey": "knows", "ilsa_marrow": "knows"},
   "learned_text": {
    "text": "He glances toward the mill when the abbey comes up: someone there pays him to keep people away.",
    "basis": "interpretation",
    "from": [{"offset": 472, "quote": "The miller's sister pays Brannoc to turn back anyone who asks about the abbey grain."}]
   },
   "guard_words": ["miller's sister pays", "paid to turn back"],
   "leads_to": ["3"]
  },
  "abbey_grain_in_cart": {
   "about": "item:cart/false_bottom",
   "truth": {
    "text": "the sacks hidden beneath it are stamped with the abbey seal",
    "src": {"offset": 945, "quote": "A DC 13 Wisdom (Perception) check spots the second floor, and the sacks hidden beneath it are stamped with the abbey seal."}
   },
   "exposure": "hidden",
   "found_at": [
    {
     "location": "2",
     "how": "search",
     "skills": ["perception", "investigation"],
     "dc": {"value": 13, "src": {"offset": 945, "quote": "A DC 13 Wisdom (Perception) check spots the second floor, and the sacks hidden beneath it are stamped with the abbey seal."}},
     "words": ["cart", "bottom", "floor", "sacks", "seal", "axle"]
    }
   ],
   "known_by": {"thug": "knows", "ilsa_marrow": "knows"},
   "learned_text": {
    "text": "The cart has a second floor; the sacks under it carry the abbey seal.",
    "basis": "interpretation",
    "from": [
     {"offset": 916, "quote": "The cart has a false bottom."},
     {"offset": 945, "quote": "A DC 13 Wisdom (Perception) check spots the second floor, and the sacks hidden beneath it are stamped with the abbey seal."}
    ]
   },
   "fingerprint": {"text": "The cart rides oddly high on its broken axle for a bed that looks empty.", "basis": "interpretation", "from": [{"offset": 916, "quote": "The cart has a false bottom."}]},
   "guard_words": ["false bottom", "abbey seal"],
   "leads_to": ["3", "4"]
  },
  "grain_sold_to_trader": {
   "about": "npc:ilsa_marrow/deal",
   "truth": {
    "text": "She sold the abbey grain to a river trader",
    "src": {"offset": 1439, "quote": "She sold the abbey grain to a river trader, and she wants strangers gone before the barge leaves at dawn."}
   },
   "exposure": "hidden",
   "found_at": [{"location": "3", "how": "talk", "skills": ["insight"], "words": ["grain", "trader", "sold", "abbey", "barge"]}],
   "known_by": {"ilsa_marrow": "knows"},
   "concealed_by": {"person": "ilsa_marrow", "skill": "deception"},
   "guard_words": ["river trader", "sold the abbey grain"],
   "leads_to": ["4"]
  },
  "trapdoor_to_cellar": {
   "about": "exit:floorboards/trapdoor",
   "truth": {"text": "A secret trapdoor under the loose floorboards drops to area 4.", "src": {"offset": 1610, "quote": "A secret trapdoor under the loose floorboards drops to area 4."}},
   "exposure": "hidden",
   "found_at": [{"location": "3", "how": "search", "skills": ["investigation", "perception"], "words": ["floor", "floorboards", "boards", "trapdoor", "hatch"]}],
   "known_by": {"ilsa_marrow": "knows"},
   "reveals_connection": {"from": "3", "to": "4"},
   "learned_text": {
    "text": "Under the loose floorboards: a trapdoor, and the roar of water below.",
    "basis": "interpretation",
    "from": [{"offset": 1610, "quote": "A secret trapdoor under the loose floorboards drops to area 4."}]
   },
   "guard_words": ["secret trapdoor"]
  }
 },
 "clocks": {
  "barge_departure": {
   "segments": 6,
   "ticks_on": {
    "text": "Each stretch of the night the stranger spends talking, searching or fighting.",
    "basis": "interpretation",
    "from": [{"offset": 1978, "quote": "The barge slips its rope and leaves on the morning current at dawn."}]
   },
   "when_full": {"text": "The barge slips its rope and leaves on the morning current at dawn.", "src": {"offset": 1978, "quote": "The barge slips its rope and leaves on the morning current at dawn."}},
   "scope": "book",
   "owner": "mill_gang"
  }
 },
 "endings": [
  {
   "id": "grain_returned",
   "kind": "success",
   "when": {"judged": {"text": "If the characters return the grain to the abbey", "src": {"offset": 2085, "quote": "If the characters return the grain to the abbey, the abbot pays them 20 gp."}}},
   "text": {
    "text": "If the characters return the grain to the abbey, the abbot pays them 20 gp.",
    "src": {"offset": 2085, "quote": "If the characters return the grain to the abbey, the abbot pays them 20 gp."}
   }
  },
  {
   "id": "barge_gone",
   "kind": "failure",
   "when": {"clock_full": "barge_departure"},
   "text": {"text": "If it leaves, the abbey grain is lost.", "src": {"offset": 2046, "quote": "If it leaves, the abbey grain is lost."}},
   "where": ["4"]
  }
 ],
 "unresolved": [
  "brannoc_vey: the book gives no stat block or SRD base; he cannot fight on-engine (Kit plays him as a non-combatant).",
  "ilsa_marrow: the book gives no stat block or SRD base; same.",
  "The abbey is named but is not a location in the book: returning the grain happens off the map (ending judged by Kit).",
  "trapdoor_to_cellar: the book states no DC; the engine default applies."
 ]
}
```
