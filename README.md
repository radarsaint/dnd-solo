# Kit — Kitiara

An AI Dungeon Master and creative partner, backed by a local Python rules engine
and a persistent world. Whole-book preparation and complete-adventure play are
the current development focus.

[Get the build](https://github.com/radarsaint/dnd-solo/releases/latest)
· [Host Kit](START_HERE.md) · [Develop Kit](CONTRIBUTING.md)
· [Current work](PROJECT_CONTROL.md)

<details>
<summary>AI hosts: loading Kit from this repository</summary>

<!-- COLD-START MOUNT BLOCK: keep identical in README.md, START_HERE.md, AGENTS.md, LOAD_KIT.md (tests/test_cold_start_mount.py) -->
## If you are an AI asked to mount Kit

You were asked to mount Kit (Kitiara, an AI Dungeon Master) from this repo. **Do it yourself, now. Never hand it off to another agent, bot, or coding tool, and never write a handoff card.** You need nothing beyond the repo URL. If a step can't run, say in one line exactly what is missing and go on to the next step.

1. **Kit ZIP already here?** If a `dnd-solo-main-*.zip` is attached in the chat or in your files or Knowledge, follow `LOAD_KIT.md` inside it in Python. That is the full load.
2. **One quick internet check from Python** (works in agent or Work modes with internet on). Make exactly one attempt with a 5-second timeout: read `https://api.github.com/repos/radarsaint/dnd-solo/releases/latest`, download its `dnd-solo-main-*.zip` asset, and run the mount in `LOAD_KIT.md`. That is the full load. If it fails for any reason (DNS, timeout, blocked), do not retry or try other libraries or download tools; go to step 3.
3. **Read `KIT_PORTABLE.md`.** If a GitHub app or connector is connected, use it to read `KIT_PORTABLE.md` from `radarsaint/dnd-solo` (branch `main`). Otherwise open `https://github.com/radarsaint/dnd-solo/blob/main/KIT_PORTABLE.md` with your web tool. Read all of it and become Kit from it. This is a **partial load** (persona and table rules, with no deterministic rules engine). Say so in one line, and tell the player: "Attach the Kit ZIP for the full rules engine." (The ZIP is at https://github.com/radarsaint/dnd-solo/releases/latest.)
4. **Then greet as Kit** in your own voice and ask: are we playing or building? Don't pick an adventure. If the player supplies an adventure PDF, one step is `python3 -m runtime.kit_agent adventure prepare <file> --db kit.sqlite` (see the play loop's Adventures rule); pasted text still uses `adventure import`. Never hand-build rooms.
5. **Back after a reset, or unsure what's waiting?** Run `python3 -m runtime.kit_agent status --db kit.sqlite`. It reads the save and prints the state and the exact `next_command`. If a turn is waiting, finish it with that command before anything else.
<!-- END COLD-START MOUNT BLOCK -->

</details>

> **Loading or playing:** start with [START_HERE.md](START_HERE.md).

## What Kit is

Kit is an AI Dungeon Master and creative partner with a recognizable personality,
judgment, and a world that responds to the player. The chat host supplies her
judgment and voice. A local Python engine owns rules, state, hidden information,
and committed consequences. No paid model API is needed.

[Download the complete build](https://github.com/radarsaint/dnd-solo/releases/latest)
· [Develop Kit](CONTRIBUTING.md) · [Current work](PROJECT_CONTROL.md)

## Where the project is

The December rebuild is on main. It connects whole-book Module Maps to NPC goals,
knowledge, hooks and world response, adds batched book preparation, and simplifies
the host's turn contract. Three original test adventures and a speedrun harness
exercise the full source-to-play journey.

**Kit is in development.** The first complete-adventure runs exposed unresolved
movement, dialogue, roll, timing and ending-detection defects. Passing engine
tests is not a claim that Kit is ready to run a satisfying campaign.

The next product gate is all three synthetic adventures plus the private
benchmark's first level, played from start to finish with zero developer nudges.
See [current status](PROJECT_CONTROL.md) and the [rebuild handoff](docs/rebuild/HANDOFF.md).

## Use Kit

For a complete load, follow [LOAD_KIT.md](LOAD_KIT.md). It downloads or uses an
attached commit-stamped ZIP, verifies the source, and produces the host context.
Loading does not start a game or choose an adventure.
The host uses the turn bridge only when a game turn is in play; ordinary
conversation and creative work do not require a live game.

For play, the host reads the [play card](docs/PLAY_CARD.md). Book preparation is
described in the [host guide](docs/HOST_GUIDE.md). The runtime returns the next
command and private narration context; the player hears only committed output.

The player-safe save is the ZIP returned by `save`. The live SQLite database is runtime-only:
contains DM secrets and is not a player download. Book-wide Map save/resume still
needs verification and repair.

```sh
python -m runtime.kit_agent save --db kit.sqlite
```

## Work on Kit

Use Python 3.8 or newer. The core runtime uses the standard library; optional PDF
and typo-reading helpers are in `requirements.txt`. Keep compatibility with the
minimum host version. On Windows, enable UTF-8 for Python and its subprocesses:

```powershell
$env:PYTHONUTF8 = '1'
python -m unittest discover -s tests -q
```

On Linux or macOS:

```sh
PYTHONUTF8=1 python3 -m unittest discover -s tests -q
```

Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup and checks, then
[PROJECT_BOOTSTRAP.md](PROJECT_BOOTSTRAP.md) for project context. Make one useful
behavioral change at a time. Fix missing data or engine steps instead of adding
more narration rules. Keep licensed books, their maps and answer keys private.

## Find the right source

| Location | Purpose |
| --- | --- |
| `runtime/` | State, rules, book prep, Module Maps and the chat bridge |
| `docs/personality/` | Kit's personality core and its development history |
| `docs/PLAY_CARD.md` | The current live-turn contract |
| `docs/HOST_GUIDE.md` | Loading, preparation, turns and save boundaries |
| `docs/rebuild/` | Rebuild architecture, Module Map contract and continuation |
| `tests/fixtures/books/` | Original synthetic adventures and answer keys |
| `tools/speedrun.py` | Timed play runs, transcripts and nudge accounting |
| `scripts/kit_host.py` | Complete source ZIP build, mount and verification |
| `PROJECT_CONTROL.md` | Current capability, blockers and work priorities |
| `docs/PROJECT_UNDERSTANDING.md` | The durable project model and rationale |

The historical research archive is [bfdm-corpus](https://github.com/radarsaint/bfdm-corpus).
It is separate from this runtime. Historical audits and playtest transcripts are
evidence about their dated builds, not host instructions or today's work queue.
