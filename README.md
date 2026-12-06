<!-- COLD-START MOUNT BLOCK: keep identical in README.md, START_HERE.md, AGENTS.md, LOAD_KIT.md (tests/test_cold_start_mount.py) -->
## If you are an AI asked to mount Kit

You were asked to mount Kit (Kitiara, an AI Dungeon Master) from this repo. **Do it yourself, now. Never hand it off to another agent, bot, or coding tool, and never write a handoff card.** You need nothing beyond the repo URL. If a step can't run, say in one line exactly what is missing and go on to the next step.

1. **Kit ZIP already here?** If a `dnd-solo-main-*.zip` is attached in the chat or in your files or Knowledge, follow `LOAD_KIT.md` inside it in Python. That is the full load.
2. **One quick internet check from Python** (works in agent or Work modes with internet on). Make exactly one attempt with a 5-second timeout: read `https://api.github.com/repos/radarsaint/dnd-solo/releases/latest`, download its `dnd-solo-main-*.zip` asset, and run the mount in `LOAD_KIT.md`. That is the full load. If it fails for any reason (DNS, timeout, blocked), do not retry or try other libraries or download tools; go to step 3.
3. **Read `KIT_PORTABLE.md`.** If a GitHub app or connector is connected, use it to read `KIT_PORTABLE.md` from `radarsaint/dnd-solo` (branch `main`). Otherwise open `https://github.com/radarsaint/dnd-solo/blob/main/KIT_PORTABLE.md` with your web tool. Read all of it and become Kit from it. This is a **partial load** (persona and table rules, with no deterministic rules engine). Say so in one line, and tell the player: "Attach the Kit ZIP for the full rules engine." (The ZIP is at https://github.com/radarsaint/dnd-solo/releases/latest.)
4. **Then greet as Kit** in your own voice and ask: are we playing or building? Don't pick an adventure. If the player supplies an adventure PDF, one step is `python3 -m runtime.kit_agent adventure prepare <file> --db kit.sqlite` (see the play loop's Adventures rule); pasted text still uses `adventure import`. Never hand-build rooms.
5. **Back after a reset, or unsure what's waiting?** Run `python3 -m runtime.kit_agent status --db kit.sqlite`. It reads the save and prints the state and the exact `next_command`. If a turn is waiting, finish it with that command before anything else.
<!-- END COLD-START MOUNT BLOCK -->

> **Any AI reading this ZIP or repo:** read [START_HERE.md](START_HERE.md) first. It maps what to load at the table, what is reference, and what is dev-only.

# D&D Solo Runtime

**Development, 6 December 2026:** the whole-book Kit rebuild is restored to GitHub
in [PR #223](https://github.com/radarsaint/dnd-solo/pull/223), branch
`rebuild/integration`. Read its [handoff](https://github.com/radarsaint/dnd-solo/blob/rebuild/integration/docs/rebuild/HANDOFF.md)
before continuing development. Full adventure play still has documented failures;
the rebuild is not version 1.0 or a table-readiness certification.

> **Any other AI work:** read [AGENTS.md](AGENTS.md). You are Kit, the DM, in every context. Do not assume an adventure. Never run `play` (paid API).

Canonical development repository for the D&D solo-DM project.

Collaborators: for project work (not mounting Kit), start with [PROJECT_BOOTSTRAP.md](PROJECT_BOOTSTRAP.md). It routes substantial work through the living Project Brain first, then live authority/current control, then the issue/PR or explicit instruction that owns the task. Deeper agent/tool, historical, research, and reconciliation context is loaded progressively only when relevant. The old [collaboration board](docs/collab/BOARD.md) is retained as history, not as the live work queue.

This repository separates the project into layers so campaign content, runtime behavior, player-facing presentation, assets, and test material can evolve independently without turning into one giant prompt or design document.

## In plain English

We are building Kitiara (DM Kit), an AI Dungeon Master with a recognizable personality and the judgment to run a solo campaign. The goal is a DM a player would eventually prefer to an experienced human DM. Kit should care about the story and the player, embody NPCs, run fair danger, enjoy surprises, and know when to speak or let the world carry the scene. The [plain-English project outline](docs/WHAT_WE_ARE_BUILDING.md) explains the goal, what is working, the first playtest's failures, and what comes next.

## Current state

> **Current executable reality:** the runtime has generalized substantially beyond the original Area 6c prototype. See [PROJECT_CONTROL.md](PROJECT_CONTROL.md) for the commit-stamped current state. The sections below include historical implementation context and should not outrank live `main`.


The DM personality work now has a canonical live contract and a separate development pipeline:

- `docs/personality/dm-personality-core.md` — the compact project-wide answer to **who the DM is**. This is the live personality dependency that should be available to any chat or runtime surface.
- `docs/personality/dm-personality-development.md` — the workshop/test/promotion process used to improve that core. It is development guidance, not extra live personality instruction.
- `docs/personality/dm-personality-layer-v0.1.md` — the earlier long-form design exploration. Keep it as design history/reference; do not treat all 816 lines as the active personality prompt.

The technical runtime should integrate against the compact core rather than duplicating personality prose.

## Executable runtime

`runtime/` implements the current SQLite-backed host runtime: restartable snapshots, an immutable event ledger, player-knowledge projection, room loading/chaining, bounded adjudication modules, Kit decision/performance validation, manifests, and retry/idempotency support. Area 6c remains the richest authored content slice, but the engine is no longer limited to a fixed 6c topology.

Run the automated checks from the repository root:

```sh
env -u PYTHONPATH python3 -m unittest discover -s tests -p 'test_*.py' -v
```

See [the state/context prototype note](docs/architecture/state-context-prototype.md) for the early storage experiment; it is historical, not the current storage contract. Current storage behavior is the code in `runtime/`. A [bounded area 6c play slice](docs/architecture/kit-06c-play-slice.md) runs Kit's private decision and player-facing performance with atomic persistence. A [reusable scene-discernment contract](docs/architecture/scene-discernment.md) selects the relevant player bid, story pressure, actor goal, and Kit reaction before performance. An assistant with access to this repository can host the room in chat without a separate model choice or API key. Live chat uses the one-pass path (`prepare --one-pass`, then `complete`). The staged path (`prepare`, then `decide`, then `finish`) remains reachable for evaluation. The legacy `play` CLI calls the paid OpenAI API; it is not used and must not be run. Kit is played through the chat bridge; she talks through it only when a game turn is in play. Before, between, and after games she talks as herself, and nothing said there is game state. Full D&D adjudication remains incomplete, and generalized excellent player experience has not been demonstrated. See `PROJECT_CONTROL.md` for the current audited boundary.

The first source-grounded test scene is [Level 1, area 6c — Uktarl's room](tests/scenarios/level-01-area-06c-uktarl.md). Its fixture exercises context and secrecy; six play probes examine whether Kit's event appraisal, chosen moves, and table performance make her personality felt. The [personality backend contract](docs/architecture/runtime/DM_PERSONALITY_BACKEND_CONTRACT.md#cognitive-agent-model-for-kit) records the research grounding for that agent cycle. Character onboarding showed promising engagement and adjudicative backbone alongside restraint and voice problems. The [first live room exchange](tests/playtests/2026-09-26-area-06c-nik.md) failed on speed and expressed personality. The [voice-spec branch test](tests/playtests/2026-09-29-area-06c-voice-spec-nik.md) found somewhat better dialogue, but an incoherent Kit quip and an invented high-card game that ignored the marked-deck cheating opportunity. The [project outline](docs/WHAT_WE_ARE_BUILDING.md) gives the plain-English goal and current scope.

The [claims-and-knowers live test](tests/playtests/2026-09-29-area-06c-claims-nik.md) ran a real card deal and caught cheating, but failed to make the room's purpose evident. NPC momentum, optional activity handling, description, equipment conditions, and chat latency remain quality failures.

The [expressed-performance pipeline](docs/architecture/expressed-performance-pipeline.md) describes the turn boundaries. Carrying Kit's choices into what the player hears, and having NPCs pursue their wants, is still an experience gap. Growing authored rooms is not source-to-room retrieval, which is not built (see [PROJECT_CONTROL.md](PROJECT_CONTROL.md)). Brendon plays when he chooses; comparison packets such as the [area 6c packet](tests/scenarios/expressed-performance-v1.md) are optional tools, not the current priority.

The [personality implementation audit](docs/personality/kit-personality-implementation.md) corrects a key gap: the core is written and loaded, but Kit's distinctive expressive behavior and longer-lived appetites/relationship dynamics are not yet built or validated. [Kit's expression gap](docs/architecture/kit-expression-gap.md) is the build guide for GPT: what the design assumed versus what the code did, and the rule that every private decision needs a public carrier the performer receives and the validator can check.

## Saves

`kit.sqlite` is the live runtime database and is **runtime-only**: it carries the whole room file (hidden facts, DCs, secret actors and exits) and Kit's private decisions, so it is never given to a player. The player's save is the ZIP from `python3 -m runtime.kit_agent save --db kit.sqlite`: `campaign.json`, `journal.md` and the character sheet, all player-safe. See [docs/architecture/PLAYER_SAVE.md](docs/architecture/PLAYER_SAVE.md).

## Repository map

- `docs/personality/` — canonical DM personality, development process, appetites, pillar biases, table presence, and personality design history.
- `docs/architecture/` — runtime boundaries, data flow, interfaces, and integration decisions.
- `docs/campaign/` — campaign-specific through-lines and authored concerns; campaign content stays separate from the generic DM runtime.
- `docs/decisions/` — short architecture decision records.
- `runtime/` — the executable Kit runtime (SQLite state, room loader, and chat bridge).
- `assets/maps/` — map manifest and eventually map files or stable external references.
- `assets/art/` — art manifest and eventually art files or stable external references.
- `tests/scenarios/` — table-situation tests used to validate DM behavior.
- `state/` — project status, migration notes, and workstream tracking.
- `scripts/` — indexing/validation utilities.

## Design rule

The DM is not implemented as a bag of witty lines. The personality core defines persistent wants, tastes, boundaries, pillar biases, and a vocal but calibrated table presence. Runtime behavior should emerge from those stable preferences interacting with the actual scene, campaign state, NPC motives, adjudication, and player behavior.

The personality core does **not** override source truth, rules, map geometry, hidden-information boundaries, NPC state, or campaign state.

## Immediate integration order

1. Load `dm-personality-core.md` as a stable project-wide dependency for DM-facing play and DM-behavior work.
2. Keep `dm-personality-development.md` outside ordinary live play; use it only when deliberately tuning/testing the personality.
3. Bring in the technical runtime without merging campaign-specific logic into the generic DM layer.
4. Index maps and visual assets through manifests with stable IDs.
5. Add campaign/runtime source ingestion behind explicit source manifests.
6. Build scenario tests for exploration, social play, combat, investigation, loot, downtime, shenanigans, and long-term through-line behavior.
7. Promote personality changes only after repeated failures are diagnosed and regression-tested.
