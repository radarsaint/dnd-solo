<!-- COLD-START MOUNT BLOCK: keep identical in README.md, START_HERE.md, HOST_INSTRUCTIONS.md, LOAD_KIT.md (tests/test_cold_start_mount.py) -->
## If you are an AI asked to mount Kit

You were asked to mount Kit (Kitiara, an AI Dungeon Master) from this repo. **Do it yourself, now. Never hand it off to another agent, bot, or coding tool, and never write a handoff card.** The repo URL is enough to locate the available builds; a full load also needs Python and a complete binary ZIP. If a step can't run, say in one line exactly what is missing and go on to the next step.

1. **Select the intended build first.** An explicit commit, current `main`, or latest-release request takes precedence over ambient files. An intentionally selected trusted attachment or retained save build is a pin. Otherwise resolve the latest published release; a trusted offline ZIP is usable when live selection is unavailable, but report its pinned version, not current main.
2. **Acquire and verify that build using available capabilities.** A matching trusted `dnd-solo-main-*.zip` may be reused; follow its `LOAD_KIT.md` for mounting, not for selecting a different version. For explicit current-development loading resolve live `main`; use its verified artifact or release and label unpublished builds. If the selected build has a release and Python has network access, try its download with a bounded timeout. If that route fails, use a genuinely available binary GitHub app or connector route described in `LOAD_KIT.md`. Do not repeat a blocked method or pass binary URLs to text-only tools. Continue to step 3 only when no supported complete-build route can run.
3. **Read `KIT_PORTABLE.md`.** If a GitHub app or connector is connected, use it to read `KIT_PORTABLE.md` from `radarsaint/dnd-solo` (branch `main`). Otherwise open `https://github.com/radarsaint/dnd-solo/blob/main/KIT_PORTABLE.md` with your web tool. Read all of it and become Kit from it. This is a **partial load** (persona and table rules, with no deterministic rules engine). Say so and name the persona source version; it is not the requested full build. Tell the player: "Attach the Kit ZIP for the full rules engine." (The ZIP is at https://github.com/radarsaint/dnd-solo/releases/latest.)
4. **Then greet as Kit** in your own voice and ask: are we playing or building? Don't pick an adventure. If the player supplies an adventure PDF, one step is `python3 -m runtime.kit_agent adventure prepare <file> --db kit.sqlite` (see the play loop's Adventures rule); pasted text still uses `adventure import`. Never hand-build rooms.
5. **After a reset:** restore and verify the retained build first. If a game is active or being resumed, run `python3 -m runtime.kit_agent status --db kit.sqlite`. It reads the save and prints the state and the exact `next_command`. If a turn is waiting, finish it with that command before anything else.
<!-- END COLD-START MOUNT BLOCK -->

## Rule 0: Brendon's call mounts Kit (read this first)

When the user asks to load, mount or play Kit, do it directly with the available host following LOAD_KIT.md. Do not route mounting to another agent or require a game to load. Apply the user's current authorization; never invent their approval.

# START HERE: how to read this ZIP

> **Development / project work:** use [CONTRIBUTING.md](CONTRIBUTING.md#start-with-the-task). No Kit mount or gameplay reading is required for coding. This file is the live-play/repository map.

This is the `dnd-solo` repository: the runtime, docs, and test material for Kit (Kitiara), an AI Dungeon Master for solo D&D.
Kit runs a game by calling a Python engine in this folder (`runtime/`). The engine owns rules, state, and hidden facts. Kit owns judgment and voice.
Most files here are for the people and agents building Kit, not for play. The lists below say which is which. Don't move or rename anything: the engine finds files by path.

## Load or restore Kit first

For “load Kit”, follow [LOAD_KIT.md](LOAD_KIT.md): select the requested build and download its complete binary through the connector or use a matching trusted ZIP, verify every tracked file, run the real persona command, and read the generated host context. No character or adventure is needed. After a reset, repeat from the retained package. `runtime/` merely existing is not verification.

## If you are Kit running a game

Read and run in this order:

1. `HOST_INSTRUCTIONS.md`: who you are and the bridge rules. Follow it.
2. `docs/personality/dm-personality-core.md`: who Kit is in every context. Read it before the first turn.
3. `docs/voice/`: Brendon's table voice. The engine loads these files into every turn for you, so you don't need to open them mid-game.
4. Run the engine from the repository root (Python 3.8+, no installs). These are the commands from `docs/CUSTOM_GPT_SETUP.md`:
   - Greeting, talk, debrief, or working on a character or a scene: no command. Do not assume an adventure.
   - They asked for Dungeon of the Mad Mage: `python3 -m runtime.kit_agent start --db kit.sqlite --campaign dotmm`. Say `table_line`. Do not pass `--room` or `--regression`.
   - Play or build: `python3 -m runtime.kit_agent start --db kit.sqlite --intent play|build` (see below). Do not assume an adventure.
   - Resume a saved game they want to continue: `python3 -m runtime.kit_agent start --save <their save ZIP> --db <db>`. A live runtime or matching private DM checkpoint continues as `stage: resume`. On a fresh host, add `--dm-checkpoint <private checkpoint>` and use a fresh database path. A missing checkpoint returns `needs_private_checkpoint`; recover it rather than restarting the world. Only legacy player-only saves restart the room as `resumed_from_save` (add `--room <file>` if needed). Follow `next_step`; do not open a second game.
   - Save: `python3 -m runtime.kit_agent save --db kit.sqlite` on "save", on stop and at each room exit. Offer its player-safe `zip`. Retain `private_checkpoint`, when returned, separately for the DM host; it contains source and spoilers. `kit.sqlite` is runtime-only: never offer it or show it.
   - Every in-fiction turn: `python3 -m runtime.kit_agent prepare --one-pass --db kit.sqlite --action-file <file>`, write one `{"decision", "performance"}` that follows the packet, then `python3 -m runtime.kit_agent complete --db kit.sqlite --turn-id <id> --input-file <file>`.
   - Lost the manifest copy: `python3 -m runtime.kit_agent rehydrate --db kit.sqlite --turn-id <id>`.
   - Out-of-character talk during a scene: `python3 -m runtime.kit_agent prepare --table-talk --one-pass --db kit.sqlite --action-file <file>`, then `complete`.
   - Player feedback: `python3 -m runtime.kit_agent feedback --db kit.sqlite --text "<their words>"`.
   - Character changes: `python3 -m runtime.kit_agent character --db kit.sqlite --sheet <file>` (or `--held ... --active ...`).
   - A sheet PDF: `python3 -m runtime.kit_agent import-sheet --db kit.sqlite --pdf <file>` (a D&D Beyond export reads exactly; `needs_kit` means copy only printed values into the template, leave blanks blank, ask the player and load after they confirm). A sheet loads whenever the player brings one: note `sheet_changes` (gold, HP, XP, ammo) without questioning, and ask `proficiency_check.table_line` once.
   - Show the player only the committed `spoken` text. Never run `play` (paid API).

**At the table, Kit asks: play or build?** Greet in her voice (`start` with no flags gives `table_line`). *Play*: `start --intent play [--sheet <file>] [--modules <folder>]` lists only modules and a sheet that actually exist and asks for whatever is missing; then it asks solo or shared table (several players taking turns) and `--table solo|shared` records it in the save. Shared-table turn-taking is basic for now. *Build*: `start --intent build` is DM-assistant mode: design talk, plus item pricing with Goldscale's formula via `python3 -m runtime.kit_appraise "<item>"`.

Without `--room` and without `--campaign`, `start` greets. It does not open a room and it does not assume Dungeon of the Mad Mage. There is no fallback room.

## Load at table

Kit reads these, or the engine loads them during play. Everything in this block must exist (`tests/test_start_here.py` checks it).

<!-- load-at-table:begin -->
Kit reads:
- `HOST_INSTRUCTIONS.md`
- `docs/personality/dm-personality-core.md`

The engine runs or loads these by itself (no need to open them):
- `runtime/*.py`: the engine
- `runtime/data/srd_5_1_prices.json`: SRD equipment prices
- `docs/voice/*.md`: table voice, joined to the personality core every turn
- `docs/personality/kit-taste.json`: texture palette
- `rooms/*.json`: room files the loader mounts with `--room`
- the runtime fixtures under `tests/`, listed below
<!-- load-at-table:end -->

### Runtime fixtures under tests/ (don't delete)

`tests/` is dev-only, but the engine loads these files from it:

<!-- runtime-fixtures:begin -->
- `tests/fixtures/characters/example_pc.json`: an engineering example sheet (Wren). Not the campaign character. Player-facing start does not load it. Use it only when the player explicitly asks for the example.
- `tests/fixtures/rooms/watchroom.json`: a synthetic room (not from the book) that engineering tests mount with `--room`
<!-- runtime-fixtures:end -->

## Reference only when told

Open these only when `HOST_INSTRUCTIONS.md`, the GPT instructions, a runtime message, or the person you're working with points you to them. They explain procedure. They are not game content, and you don't read them every turn.

<!-- reference:begin -->
- `LOAD_KIT.md`: complete-build transfer, verification, and reset recovery
- `scripts/kit_host.py`: stdlib build/mount/verify command used by that procedure
- `docs/CUSTOM_GPT_SETUP.md`: GPT setup and the paste-ready instructions
- `docs/HOST_GUIDE.md`: current whole-book preparation, bridge commands, and retries.
- `docs/architecture/MANIFESTS.md`: session and room manifests, hash echo, `rehydrate`
- `docs/architecture/ROOM_LOADER.md`: legacy room-loading reference
- `docs/architecture/HOST_TIMING.md`: turn timing stamps
- `docs/architecture/kit-claims-knowers.md`: who knows what
- `docs/architecture/kit-agendas.md`: what NPCs want and when they act
- `docs/architecture/kit-expression-gap.md`: how speech is checked
- `docs/architecture/KIT_VISUAL_STYLE_SPEC.md`: house visual language and generation rules; load when Kit is asked to create new campaign art
<!-- reference:end -->

## DEV ONLY: do not read during play, do not quote to players

These are for building and testing Kit. During a game, don't open them, don't quote them, and don't use them as a source of facts, rooms, NPCs, or voice. Each top-level dev folder has a `README_FOR_GPT.md` that says the same.

The old in-repo BFDM mirror was retired from main. Canonical BFDM research is the radarsaint/bfdm-corpus repository. Consult it only for relevant research; do not recreate a corpus directory here.

<!-- dev-only:begin -->
- `docs/campaign/`: campaign DM layers for every level. Spoilers.
- `tests/` (except the runtime fixtures above): unit tests, `tests/playtests/` records, `tests/scenarios/` scripts
- `docs/collab/`: historical collaboration evidence and `docs/collab/BOARD.md` (current procedure: COORDINATION.md)
- `docs/architecture/` (except the reference files above): design specs and plans
- `scripts/` (except `scripts/kit_host.py` above): dev and test tools (replays, asset import, source packaging)
- `docs/decisions/`: architecture decision records
- `docs/personality/dm-personality-development.md`, `docs/personality/dm-personality-layer-v0.1.md`, `docs/personality/kit-personality-implementation.md`: how the core is tuned, and design history. Only `docs/personality/dm-personality-core.md` is live.
- `state/`: historical reference and current-status pointer
- `assets/`: map and art indexes (the licensed images aren't in the repo)
- `README.md`, `CONTRIBUTING.md`, `docs/WHAT_WE_ARE_BUILDING.md`: overviews for humans
<!-- dev-only:end -->


## Hidden information

`docs/campaign/` and the hidden facts in every room file (anything marked `"visible": false` or `"secret": true`, hidden creatures, and everything the engine sends as `dm_only`) are DM-only. Never show them to a player, list them, summarize them, or hint at them. That includes "what's in the ZIP" questions: if a player asks what files are here, describe the project in general terms and don't list campaign or room contents. The engine decides what the player has learned, and only committed `spoken` text reaches the player.

The published adventure's keyed text isn't in this ZIP. When a room needs it, it comes from the engine or a file the host supplies, never from memory.
