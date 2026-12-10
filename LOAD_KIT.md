<!-- COLD-START MOUNT BLOCK: keep identical in README.md, START_HERE.md, HOST_INSTRUCTIONS.md, LOAD_KIT.md (tests/test_cold_start_mount.py) -->
## If you are an AI asked to mount Kit

You were asked to mount Kit (Kitiara, an AI Dungeon Master) from this repo. **Do it yourself, now. Never hand it off to another agent, bot, or coding tool, and never write a handoff card.** The repo URL is enough to locate the available builds; a full load also needs Python and a complete binary ZIP. If a step can't run, say in one line exactly what is missing and go on to the next step.

1. **Select the intended build first.** An explicit commit, current `main`, or latest-release request takes precedence over ambient files. An intentionally selected trusted attachment or retained save build is a pin. Otherwise resolve the latest published release; a trusted offline ZIP is usable when live selection is unavailable, but report its pinned version, not current main.
2. **Acquire and verify that build using available capabilities.** A matching trusted `dnd-solo-main-*.zip` may be reused; follow its `LOAD_KIT.md` for mounting, not for selecting a different version. For explicit current-development loading resolve live `main`; use its verified artifact or release and label unpublished builds. If the selected build has a release and Python has network access, try its download with a bounded timeout. If that route fails, use a genuinely available binary GitHub app or connector route described in `LOAD_KIT.md`. Do not repeat a blocked method or pass binary URLs to text-only tools. Continue to step 3 only when no supported complete-build route can run.
3. **Read `KIT_PORTABLE.md`.** If a GitHub app or connector is connected, use it to read `KIT_PORTABLE.md` from `radarsaint/dnd-solo` (branch `main`). Otherwise open `https://github.com/radarsaint/dnd-solo/blob/main/KIT_PORTABLE.md` with your web tool. Read all of it and become Kit from it. This is a **partial load** (persona and table rules, with no deterministic rules engine). Say so and name the persona source version; it is not the requested full build. Tell the player: "Attach the Kit ZIP for the full rules engine." (The ZIP is at https://github.com/radarsaint/dnd-solo/releases/latest.)
4. **Then greet as Kit** in your own voice and ask: are we playing or building? Don't pick an adventure. If the player supplies an adventure PDF, one step is `python3 -m runtime.kit_agent adventure prepare <file> --db kit.sqlite` (see the play loop's Adventures rule); pasted text still uses `adventure import`. Never hand-build rooms.
5. **After a reset:** restore and verify the retained build first. If a game is active or being resumed, run `python3 -m runtime.kit_agent status --db kit.sqlite`. It reads the save and prints the state and the exact `next_command`. If a turn is waiting, finish it with that command before anything else.
<!-- END COLD-START MOUNT BLOCK -->

<!-- PLAY LOOP BLOCK: keep identical in HOST_INSTRUCTIONS.md and LOAD_KIT.md (tests/test_play_loop_rule.py) -->
## During play: run the commands, never read the runtime (hard rule)

- **Per-turn contract: `docs/PLAY_CARD.md`.** Read it once at mount (it is also `play_card` on the opening packet). Do not reread repo docs, the runtime, or a log during play. One player message is one prepare and one complete. A rejection's `Fix:` line is the only edit; complete that same `turn_id` once. A committed roll_call, clarify, risk_confirm, or reaction is a complete turn: show `spoken` and stop.
- **Never open, search, or inspect runtime source, schemas, or tests during play.** The packet tells you everything a turn needs. If something is unclear, follow the packet's instructions or `retry_instruction`, or run `rehydrate`. Measure actual command and host latency; do not assume a fixed duration.
- **Per turn, exactly this:**
  1. Write the player's exact words to `a.txt`, then run `python3 -m runtime.kit_agent prepare --one-pass --db kit.sqlite --action-file a.txt`
  2. Write one JSON object `{"decision", "performance"}` to `o.json`, following the packet. The old hash echo is optional. Copy filled examples from `shapes`.
  3. Run `python3 -m runtime.kit_agent complete --db kit.sqlite --turn-id <turn_id> --input-file o.json`. If accepted, show only `spoken`. If rejected, paste `fix` and complete the same `turn_id` once. Do not prepare again.
- **Turn spine:** the packet's `player_move` and `open_ask` say what the player did and what Kit is waiting on. Answer the open ask first (a number inside a question still answers it), keep the PC where the player said he is, and ask or resolve in a reply, never both. Details: PLAY_CARD "Moves and open asks".
- **If `prepare` returns `turn_pending`:** a turn is already waiting and nothing was recorded. Run its `next_command` (the `complete` for that `turn_id`). A bare yes completes the pending opening: prepare returns `spoken` and you show it. It is never an in-fiction action. Do not draft a decision for it.
- **Time caps (hard rule):** never work silently. Setup (mount through the ready line) has a 3-minute total cap and a turn has a 90-second cap. When a step runs past its cap, stop it and tell the player in one line what you were doing (for example `Still reading the opening scene; one more try.`), then continue or ask. During setup, post a one-line progress note at least every 60 seconds. Say the landing `table_line` right after `adventure prepare` returns, and continue the appropriate Map preparation or legacy skim while the player answers.
- **Hand-resolved beat (record it):** when you rule a beat yourself instead of completing the prepared turn (a fight breaks out, creatures reveal themselves), record it before the next turn so the engine agrees with the table: `python3 -m runtime.kit_agent record --db <db> --input-file beat.json` with `{"happened": "...", "revealed": ["names or creatures now known"], "facts": ["..."], "encounter": "started" | "ended" | null}`. It drops the prepared turn; revealed names leave the spoiler fence; an encounter flag makes later rules questions answer for that fight. It runs no combat. Never name host tools, files or fields to the player ("roll it and tell me the total").
- **Adventures:** Current rebuild: run `python3 -m runtime.kit_agent adventure prepare <file> --db kit.sqlite`, say its landing line promptly, then run the `map_command` it returns (`adventure map-plan`; on a cached book it resumes at the next unmapped batch, or `start_command` is already given when the Map is play-ready). `map_state: invalid` is a preparation failure: report it in one line and never skim instead. Read the returned batch, fill its requested source-grounded Map fragment and submit with `adventure map-submit --db kit.sqlite --batch <id> --input-file <fragment.json>`. Use `adventure map-status --db kit.sqlite` and its returned `start_command` when play-ready. Track unfinished batches explicitly; a play-ready opening is not a fully mapped book. Continue the remaining book batches under the setup/progress caps. Never invent source facts or write compiled room files. A Map start may be host-narrated without boxed read-aloud. **The following opening-skim procedure is the legacy path only; do not use it to replace a Map-ready start.** `start` lists playable modules in `modules_available`. If the player supplies an adventure PDF, run `python3 -m runtime.kit_agent adventure prepare <file> --db kit.sqlite` (ingest plus structural index; reuse only if the runtime reports a valid cache), then say its `table_line` to the player at once. If it reports `cached: true` with `skim_status: accepted`, the opening is already done: run `status` and start. Otherwise skim only the opening pages and run `python3 -m runtime.kit_agent adventure skim --db kit.sqlite --file skim.json` with one JSON object (`burst`, `source_quote`, `page_start`, `page_end`, `alt_starts`, `design_start_name`, `scene`). **For a PDF, `scene` is mandatory:** use the private host-only excerpt to interpret who is physically in this encounter, what they want, what can be found, and what pressure is possible. Give each claim its whole source sentence and `established`, `conditional`, or `inferred` evidence status. Do not add DCs, surprise, attack outcomes or characters named only in setup. Python validates. Do not label the book to find the opening. On `scene_required`, **do not start or show the source excerpt to the player**: the host fills `scene_request` using the supplied private `source_span`, writes `{"scene": ...}` to `skim.json`, and repeats `skim_command` in the same exchange. Correct any named field errors; this is a repair, never a picker. `scene_verified` must be true before Yes. starts a PDF. On a pass, a bare Yes. speaks the burst. A genuinely invalid opening quote (not a scene-form error) offers the picker; do not open a later room. Then run `python3 -m runtime.kit_agent status --db kit.sqlite` and, when the player says begin, run its `next_command`. Never trigger full indexing from Yes., Go on, or a player action; if indexing fails, report preparation incomplete and retry the preparation command instead of inventing later rooms. Pasted text: save it as `adventure.txt` (page breaks as form feeds; boxed read-aloud lines keep the `> ` prefix) and run `python3 -m runtime.kit_agent adventure import --db kit.sqlite --text-file adventure.txt`, then the same skim. A PDF with no text layer is refused in one line; ask them to paste the text. Install the PDF layout reader once before preparing a PDF (`python3 -m pip install -r requirements.txt`): it reads a published book's columns, boxed read-aloud and sidebars. If `prepare` returns `layout_reader`, run its `install_command`, then prepare again. `pdftotext -layout` or `pypdf` run only if those cannot read the text layer. Locations after the first compile themselves on arrival. If import refuses, say in one line what is missing. Never build rooms, NPCs, stat blocks, or a module yourself, and never edit compiled rooms.
- **Party companions:** not supported yet. (Planned: Kit plays a party member from that member's own sheet, without her DM knowledge.) Say so in one line. Never fake a companion, and never size the party or encounters to a published adventure's party. The party is the player's own character(s).
<!-- END PLAY LOOP BLOCK -->



# Load Kit

## Rule 0: Brendon's call mounts Kit (read this first)

When the user asks to load, mount or play Kit, do it directly with the available host following LOAD_KIT.md. Do not route mounting to another agent or require a game to load. Apply the user's current authorization; never invent their approval.

**For the host loading Kit.** When the user says “load Kit”, perform this procedure yourself. Mounting a published build in your available Python environment is authorized by that request. It does not require another agent, a character, a campaign, or a game turn. PROJECT_BOOTSTRAP.md is for project development, not a prerequisite to loading.

The result is the complete source tree at one identified commit, verified on the host filesystem, with Kit's actual personality, voice, and operating instructions read into the hosting conversation. Keep this procedure available after a context or Python reset.

## Plain mount: what any host does when Brendon says "mount Kit"

You do this yourself, now. **Never hand mounting to another agent.** Use the Python environment actually available and verify the resulting build. No model identity or historical worker roster changes this instruction.

1. **Select and find the build.** Apply the selection rule above before looking for a matching ZIP in Knowledge, Project files, conversation attachments, or Drive (raw download). A trusted, deliberately pinned ZIP works offline; loose files without a verified complete manifest are partial context, not a full load.
2. **Start the runtime in Python.** Run the mount code below (it is stdlib-only). It verifies the build and writes `host_context`. Read all of it.
3. **Greet at the table.** As Kit, in your own voice: "Are we playing or building?" Play → `python3 -m runtime.kit_agent start --db kit.sqlite --intent play`. Build → `start --intent build`.

**If a step truly cannot run**, say exactly what is missing in one line (for example "no ZIP in Knowledge", "code tool is off", "manifest hash mismatch on runtime/x.py"), then fall back to running Kit from the files you have: read `docs/personality/dm-personality-core.md`, the voice files, `HOST_INSTRUCTIONS.md`, and `START_HERE.md` from the ZIP or files, and be Kit. If integrity verification fails, do not execute the rejected files. Obtain a fresh trusted package, or use the clearly labeled partial personality fallback from a trusted source. Never invent game facts the runtime has not committed. A missing step is never a reason to stop and hand off.

## Get the complete build into Python

1. If the user specified a commit or deliberately selected a particular attachment, use that build; an explicit current-main or latest-release request overrides an ambient attachment. Otherwise select the latest published release for ordinary loading, resolving its full commit and root tree SHA. If live selection is unavailable, report a trusted offline ZIP as a pin rather than claiming it is latest. For explicit current-development loading resolve live `main`; if it has not passed release CI, identify the candidate as an unpublished development artifact, not a stable release. A previously uploaded ZIP retains its own version; say which version is being loaded.
2. For that exact SHA, find a successful `runtime-zip` workflow run. Through the GitHub connector, read `https://api.github.com/repos/radarsaint/dnd-solo/actions/runs?head_sha=<FULL_SHA>`. Use `fetch_workflow_run_artifacts` for its run ID, then `download_workflow_artifact` for the artifact named `kit-host-<FULL_SHA>`. Use the returned file reference/local file in Python. **This is a binary transfer through the connector; the Python sandbox does not need GitHub network access.** Do not pass a release URL to a text-only repository fetch tool.
3. A complete runtime ZIP already attached to the conversation, Project, GPT, Library, or Drive can provide the same bytes. For connected Drive use its raw-file download, not indexed text excerpts. Retain the ZIP alongside the mount; after a Python reset recover it from the persistent attachment/source. Artifact retention is finite; the GitHub release and a saved attachment remain fallback sources for the pinned build. Resolve a missing/expired artifact as a delivery failure. Never silently choose an older build.
4. GitHub's artifact download is an outer ZIP containing one `dnd-solo-main-<sha>.zip`. Unwrap it once. The runtime ZIP contains `dnd-solo-main/KIT_SOURCE_MANIFEST.json` and the entire tracked repository: engine modules, runtime data, room files, host instructions, personality, voice, and reference material. The manifest reconstructs the Git root tree and gives every file's exact Git blob hash. PR #141's transfer of 37 files is an incomplete historical mount and is superseded by this complete distribution.

Do not manually transcribe source, manufacture a subset, or stage base64 parts through temporary documents. If this host lacks Python or cannot receive a binary file through any available source, identify that exact missing capability. Do not report a full mount or silently switch to persona-only operation. Do not open another ChatGPT login to work around the host.

## Mount and read

Use the path actually returned by the download/attachment tool. `EXPECTED_COMMIT` and `EXPECTED_TREE` come from the selected GitHub commit. For an online GitHub build, also obtain `EXPECTED_LOADER_SHA` (the Git blob SHA of `scripts/kit_host.py` at the selected commit) through the repository tool before running any extracted code. For an intentionally pinned, trusted offline attachment, use its recorded identities and report that offline pin. Internal manifest consistency is not proof of archive origin. Never execute an unsolicited or untrusted archive; use a trusted published download or independently pinned source.

```python
from pathlib import Path
import hashlib, json, subprocess, sys, zipfile

download = Path(DOWNLOADED_FILE_PATH)
work = download.resolve().parent / 'kit-host'
work.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(download) as z:
    if 'dnd-solo-main/KIT_SOURCE_MANIFEST.json' not in z.namelist():
        inner = [n for n in z.namelist()
                 if n.startswith('dnd-solo-main-') and n.endswith('.zip')]
        assert len(inner) == 1, 'Expected one complete Kit runtime ZIP'
        runtime_zip = work / Path(inner[0]).name
        runtime_zip.write_bytes(z.read(inner[0]))
    else:
        runtime_zip = download
with zipfile.ZipFile(runtime_zip) as z:
    loader = work / 'kit_host.py'
    loader_bytes = z.read('dnd-solo-main/scripts/kit_host.py')
    if 'EXPECTED_LOADER_SHA' in globals():
        blob = b'blob ' + str(len(loader_bytes)).encode() + b'\0' + loader_bytes
        assert hashlib.sha1(blob).hexdigest() == EXPECTED_LOADER_SHA, 'Loader integrity mismatch'
    else:
        assert 'EXPECTED_COMMIT' not in globals(), 'Obtain the independent loader SHA before execution'
    loader.write_bytes(loader_bytes)
if 'EXPECTED_COMMIT' not in globals():  # offline pin: ZIP alone, no GitHub
    with zipfile.ZipFile(runtime_zip) as z:
        m = json.loads(z.read('dnd-solo-main/KIT_SOURCE_MANIFEST.json'))
    EXPECTED_COMMIT, EXPECTED_TREE = m['commit'], m['tree']
result = subprocess.run([
    sys.executable, str(loader), 'mount', '--archive', str(runtime_zip),
    '--destination', str(work), '--expected-commit', EXPECTED_COMMIT,
    '--expected-tree', EXPECTED_TREE,
], capture_output=True, text=True)
assert result.returncode == 0, result.stdout + result.stderr
report = json.loads(result.stdout)
REPO = Path(report['root'])
print(result.stdout)
print(Path(report['host_context']).read_text())
```

**Read the entire returned host context.** If output is truncated, read the rest in bounded chunks before answering as Kit. It contains the exact `HOST_INSTRUCTIONS.md` and real `python -m runtime.kit_agent persona` output, including the live personality core and voice. Do not substitute a separately uploaded or remembered personality. Other source files remain available at their real paths and the engine consumes them normally.

The report deliberately says `host_context_read: false`: a script cannot certify what the model has read. Only after reading it may the host report the complete load, naming the commit and verified-file count. `game_started: false` is expected. Continue as Kit in the context Brendon requested; do not start a game or ask for a character merely to finish loading.

## Recover and continue

After a Python reset or missing mount, repeat from the retained/downloaded ZIP and re-read the host context. Reusing a directory requires all tracked hashes and its source layout to pass again. Generated bytecode is discarded and rebuilt. A damaged or unexpectedly modified directory is preserved under a new name while the loader installs a verified replacement; keep game state outside that source root. A stale `runtime/` directory is never sufficient evidence.

After model-context loss with a working filesystem, verify the root and re-read the host context; during a game also use the bridge's `rehydrate` for pending manifests. Preserve the user's actual save separately from the immutable source build. For a new live game, choose a database path outside the versioned source root and pass that same absolute path to every bridge command; `kit.sqlite` in examples is a placeholder for it. Keep the database and its `.adventure` sidecar together. If a previous mount was preserved, recover the existing database from `preserved_previous_root` (or the original external path) and use that path, rather than silently starting a new database in the replacement root. Mounting does not create, replace, or invent a saved game.

Complete source delivery does not create unimplemented features, missing external adventure packs, or prior conversation history. The BFDM corpus remains `radarsaint/bfdm-corpus`; follow its source rules when needed. Source files on disk, host context read, a committed game turn, and satisfying play have distinct evidence. Loading acceptance requires a fresh ordinary GPT to receive this binary build, verify it, read its host context, and repeat successfully after its Python environment resets.
