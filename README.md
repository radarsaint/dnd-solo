# Kit — Kitiara

An AI Dungeon Master and creative partner, backed by a local Python rules engine
and a persistent world. Whole-book preparation and complete-adventure play are
the current development focus.

**Development build:** full-adventure play and complete save/resume are unfinished.

[Get the build](https://github.com/radarsaint/dnd-solo/releases/latest)
· [Try Kit](#try-kit) · [Develop Kit](CONTRIBUTING.md)
· [Current work](PROJECT_CONTROL.md)

<details>
<summary>AI hosts: loading Kit from this repository</summary>

<!-- COLD-START MOUNT BLOCK: keep identical in README.md, START_HERE.md, AGENTS.md, LOAD_KIT.md (tests/test_cold_start_mount.py) -->
## If you are an AI asked to mount Kit

You were asked to mount Kit (Kitiara, an AI Dungeon Master) from this repo. **Do it yourself, now. Never hand it off to another agent, bot, or coding tool, and never write a handoff card.** The repo URL is enough to locate the available builds; a full load also needs Python and a complete binary ZIP. If a step can't run, say in one line exactly what is missing and go on to the next step.

1. **Kit ZIP already here?** If a `dnd-solo-main-*.zip` is attached in the chat or in your files or Knowledge, follow `LOAD_KIT.md` inside it in Python. That is the full load.
2. **Acquire the intended complete build using available capabilities.** For ordinary loading use the latest published release; for an explicit commit use that commit's verified artifact or release. If Python has network access, try the release download with a bounded timeout. If that route fails, use a genuinely available binary GitHub app or connector route described in `LOAD_KIT.md`. Do not repeat a blocked method or pass binary URLs to text-only tools. Continue to step 3 only when no supported complete-build route can run.
3. **Read `KIT_PORTABLE.md`.** If a GitHub app or connector is connected, use it to read `KIT_PORTABLE.md` from `radarsaint/dnd-solo` (branch `main`). Otherwise open `https://github.com/radarsaint/dnd-solo/blob/main/KIT_PORTABLE.md` with your web tool. Read all of it and become Kit from it. This is a **partial load** (persona and table rules, with no deterministic rules engine). Say so in one line, and tell the player: "Attach the Kit ZIP for the full rules engine." (The ZIP is at https://github.com/radarsaint/dnd-solo/releases/latest.)
4. **Then greet as Kit** in your own voice and ask: are we playing or building? Don't pick an adventure. If the player supplies an adventure PDF, one step is `python3 -m runtime.kit_agent adventure prepare <file> --db kit.sqlite` (see the play loop's Adventures rule); pasted text still uses `adventure import`. Never hand-build rooms.
5. **After a reset:** restore and verify the retained build first. If a game is active or being resumed, run `python3 -m runtime.kit_agent status --db kit.sqlite`. It reads the save and prints the state and the exact `next_command`. If a turn is waiting, finish it with that command before anything else.
<!-- END COLD-START MOUNT BLOCK -->

</details>

> **AI host instructions:** start with [START_HERE.md](START_HERE.md).

## Try Kit

Kit runs inside an AI conversation that can read files and execute Python.
There is no standalone game app in this repository. You supply the AI chat;
Kit supplies the personality, instructions and rules engine. Kit itself does not
call a paid model API.

1. Open [the latest build](https://github.com/radarsaint/dnd-solo/releases/latest).
   Under **Assets**, download the file named `dnd-solo-main-<code>.zip`.
   The automatically generated **Source code** downloads are not the prepared Kit package.
2. Attach that ZIP to an AI chat with file access and Python execution.
3. Ask: **“Load Kit from the attached ZIP, following LOAD_KIT.md inside it.”**
   The AI should verify the package and load Kit itself. It should not send you
   away to another agent or start an adventure you did not choose.
4. Once loaded, tell Kit whether you want to talk, build something, or play.
   For play, supply your adventure and character. Adventure books are not bundled.

If the AI cannot run Python or read the ZIP, it can use the portable personality,
but must tell you the full rules engine is not loaded. The detailed procedure
for the AI is [LOAD_KIT.md](LOAD_KIT.md).

**This is a development build.** Complete adventure play still has known failures
in movement, dialogue, rolls, timed events and recognizing when an adventure is
finished. Save/resume of the whole adventure also needs repair. The latest
download is a tested source package, not a claim that Kit is a finished DM.

## How Kit works

Your AI chat is the **host**: it interprets your words, plays Kit and the NPCs,
and writes narration. The Python engine tracks rules, private information and
the consequences that have actually happened.

Kit uses the turn bridge only when a game turn is in play. Ordinary conversation
and creative work do not require a running game.

The current rebuild prepares an adventure-wide set of structured notes called a
**Module Map**: places, connections, people, what they want, what they know and
what can happen. The engine uses those notes to make the world respond as you play.

## Save and return

Ask Kit to save and keep the ZIP she offers. The host uses
`python -m runtime.kit_agent save --db kit.sqlite` to create that player-safe file.
The live `kit.sqlite` database is **runtime-only**: it includes DM secrets and
private decisions. It is not the file to share as a player save.

Whole-adventure save/resume remains unfinished. Do not rely on it to preserve
every NPC goal, clue and ongoing event yet.

## Help build Kit

The immediate goal is to complete the three original test adventures and the
private benchmark's first level without developer intervention. Actual play
determines whether the result is worth playing; passing tests alone cannot do that.

- [Current work and known defects](PROJECT_CONTROL.md)
- [Developer setup and checks](CONTRIBUTING.md)
- [Historical rebuild evidence and recorded defects](docs/rebuild/HANDOFF.md)

The core runtime uses Python's standard library. Optional PDF and typo-reading
helpers are listed in `requirements.txt`. Development checks cover Python 3.8
compatibility, Python 3.15, Windows host instructions and complete package loading.
Public releases wait for the exact main commit's runtime CI to pass.

## Repository guide

Use the current task, not a folder's name or a dated record, to choose the relevant source.

| Location | Responsibility |
| --- | --- |
| `PROJECT_BOOTSTRAP.md`, `COORDINATION.md`, `CONTRIBUTING.md` | Development entry, procedural authority and contribution workflow |
| `PROJECT_CONTROL.md`, `docs/PROJECT_UNDERSTANDING.md` | Current work and durable project understanding |
| `README.md`, `START_HERE.md`, `AGENTS.md`, `LOAD_KIT.md`, `docs/CUSTOM_GPT_SETUP.md` | Orientation and scoped host/setup instructions |
| `docs/HOST_GUIDE.md`, `docs/PLAY_CARD.md`, `docs/LANDING_CARD.md` | Host procedure; the runtime packet governs the actual turn |
| `runtime/`, `rooms/` | Executable rules, schemas, data and explicitly selected room fixtures |
| `docs/personality/dm-personality-core.md`, `docs/personality/kit-taste.json`, `docs/voice/` | Canonical persona and voice material; dated personality design notes are references |
| `docs/architecture/KRABS.md`, `docs/decisions/`, `docs/rebuild/MODULE_MAP.md` | Architectural requirements and current Map design contract |
| Other `docs/architecture/` and top-level `docs/` | Technical references, dated designs, repair records and experimental plans; verify against code |
| `docs/campaign/`, `assets/` | Campaign design/spoilers and asset indexes; not a generic adventure dependency; licensed binaries are external |
| `docs/history/`, `docs/audits/`, `docs/playtests/`, `docs/collab/`, `docs/data/`, `state/`, `CHANGELOG.md` | Historical evidence and dated notes, not active assignments |
| `docs/rebuild/` other than current Map contract | Recovery evidence, examples, schema and validation tools |
| `coordination/` | Machine-readable authority pointers, semantic review cursor and optional continuation template; changelog is historical |
| `tests/` | Engineering tests, synthetic fixtures, evaluation records and provisional research inputs; only the runtime fixture exceptions in START_HERE are host-loadable |
| `scripts/`, `tools/`, `docs/testing/`, `docs/latency/`, `docs/SPEEDRUN.md` | Build, delivery, validation, research and evaluation tools/references; not normal turn instructions |
| `KIT_PORTABLE.md`, `scripts/cold_start_block.md`, `scripts/play_loop_block.md` | Generated portable fallback and canonical mirrored instruction blocks |
| `.github/`, root configuration files, `VERSION`, `requirements.txt` | CI, repository settings, version and optional dependencies |

Current code, tests and live task state settle implementation questions; dated references do not establish completion. Keep private inputs outside the tracked tree. The build contains every tracked file.

Historical research lives in [bfdm-corpus](https://github.com/radarsaint/bfdm-corpus).
Development can be done through a local checkout or GitHub's browser and repository tools; no Kit mount is required. Historical audits and transcripts describe their dated builds. Current work starts
from [PROJECT_BOOTSTRAP.md](PROJECT_BOOTSTRAP.md), not an old agent roster or playtest.
