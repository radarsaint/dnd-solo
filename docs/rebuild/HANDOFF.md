# December rebuild — historical checkpoint and evidence

> **6 December recovery update:** the original rebuild history is now on GitHub
> at `rebuild/integration`, PR #223. See [GitHub recovery](GITHUB_RECOVERY.md) for
> provenance, branch/PR disposition and Brendon's current integration authority.
> Statements below that GitHub was not pushed describe the December 5 checkpoint.
> The old blanket stop-before-merge rule is superseded for the authorized recovery.

> **Current engineering evidence:** the recovered runtime passed 2,314 tests on
> actual Python 3.8 (7 skips), targeted source/secrecy/save checks, and an independently
> downloaded release mount. Minimum-version execution is no longer an unperformed
> task. Review requirements and real-host adventure acceptance remain separate.
> For current work and user authority use PROJECT_CONTROL.md and COORDINATION.md;
> December 5 workspace/branch descriptions below are historical checkpoints.

Historical record written by Claude during the December 4–5 rebuild. The sections below describe that checkpoint, not current instructions or assignments. For all present work use [PROJECT_CONTROL.md](../../PROJECT_CONTROL.md), [CONTRIBUTING.md](../../CONTRIBUTING.md) and live issues/PRs. Plain-English work log with every decision and result: Google Doc
"Kit Rebuild — Work Log" in Drive › Dm kit › Kit Rebuild — Claude.

## 1. Historical recovery location (superseded by GitHub main)

- Base: radarsaint/dnd-solo `main` at `ef88afd` (v0.17.0 + a gardener commit; same code as Drive ZIP
  dnd-solo-main-0a00f41a.zip).
- All rebuild work is on branch `rebuild/integration` in Claude's workspace. GitHub was NOT pushed (Brendon moved
  work off GitHub for now). To review or continue it, take one of these from the Drive folder "Kit Rebuild — Claude":
  - `kit-rebuild-<sha>.zip` — the full source tree at `rebuild/integration`.
  - `kit-rebuild-<sha>.bundle` — a git bundle of every rebuild commit (merges included). On a GitHub clone that has
    `ef88afd`: `git fetch kit-rebuild-<sha>.bundle rebuild/integration:rebuild && git checkout rebuild`.
  - `CHANGES-<sha>.txt` — commit list and diffstat.
- Merges into `rebuild/integration` are done only by the PM after the full suite passes. Nothing is merged to GitHub
  `main` without Brendon's explicit approval.

## 2. Why a rebuild (diagnosis, verified in code)

1. **The world was inert on real books.** The engines that make a world alive (agendas/NPC goals, claims/who
   knows what, story brief/hooks, open threads, triggers, attitudes, world response) existed and worked on
   hand-built rooms, but book ingest filled none of them, and world response was off by default. Every playtest
   stalled at the first encounter (old break-ledger R1).
2. **The host's per-turn job was enormous**: 80 KB opening packet, a 29-section / 161-field decision, ~750
   rejection points (only ~31 of the ~400 per-turn ones protected secrets or player agency). Each past failure
   had been "fixed" with another rule.
3. **Testing only covered the opening scene.**

## 3. Target architecture — the five boxes (every change says which box it serves)

1. **Prep (once per book):** the host reads the book and Python checks/merges a whole-book **Module Map**
   (places, exits, who is where, stats, awareness, wants/knows, triggers, clues/secrets, clocks, ending).
2. **World state:** one state; the save file is this state.
3. **Turn loop with the world in it:** read move → resolve rules → world moves every turn → player-view filter →
   narrate.
4. **One knowledge filter** between DM truth and player view.
5. **Small narration job** for the host.

Kept as-is (proven): SQLite event ledger/commit, hidden-info projection, player-owned dice (`kit_rolls`), combat
engine, move reader, PDF reader, personality core.

## 4. What landed (merge commits on `rebuild/integration`)

| Commit | Box | What | Key files | Report |
|---|---|---|---|---|
| 30524e2 | test | Speedrun harness: scripted player + stopwatch, caps (setup 180 s, turn 90 s), nudge log, transcript, report | `tools/speedrun.py`, `docs/SPEEDRUN.md`, `tests/test_speedrun_harness.py` | W1-HARNESS |
| 87fe130 | test | Three ORIGINAL synthetic adventures (single-column; two-column + front matter; town + travel) with answer keys and speedrun paths | `tests/fixtures/books/` (+ `src/` generator) | W1-BOOKS |
| 3c882b3 | 1,3 | Module Map overlay: projects a Map onto compiled rooms; world response ON for Map rooms; agendas/attitudes/learned claims/threads carry across rooms (knower-scoped); learning a claim reveals secret exits; being told a truth counts as learning; book-level ending detection (`status` → module complete) | `runtime/kit_module_map.py`, `docs/rebuild/MODULE_MAP.md` | W2-WORLD |
| e148408 | 1 | Book prep: host turns a PDF into a Map batch by batch (`adventure map-plan`, `map-submit`, `map-status`); start place comes from the Map; an NPC can speak her own want/hook | `runtime/kit_map_prep.py` (docstring = workflow) | W2-PREP |
| a68b921 | 5 | Slim turn contract: decision has 8 optional keys (engine fills the rest); only secrecy/agency/mechanics reject; style misses return as `notes`; `Fix:` names the failing field; play card is play-only and its examples are tested; landing text moved to `docs/LANDING_CARD.md`; opening packet ~30 KB | `runtime/kit_agent.py`, `docs/PLAY_CARD.md`, `docs/LANDING_CARD.md`, `docs/TURN_CONTRACT.md`, `tests/test_slim_contract.py` | W2-SLIM |
| 09515a7 | 5 | Brendon's "never make Brendon the punchline" rule restored to a HARD rejection (respect, not style; one retry) | `runtime/kit_agent.py`, `tests/test_kit_about_brendon.py` | — |

| a5a97c9 | 1,5 | Map opening: a Map start place with no boxed read-aloud opens (host narrates from the place + Map); front matter/cover art is never offered as a start | `runtime/kit_agent.py`, `runtime/kit_map_prep.py` | W3-OPEN |

## 5. Decisions (Brendon / PM)

- 1.0 = the three synthetic books + the first floor of the private Mad Mage book, each played start to finish with
  zero nudges, and a mountable ZIP. "Done is good"; improvements come after 1.0.
- World response ON by default for Map rooms. Style rules are advice (notes); secrecy, player agency and
  mechanics truth stay hard; the Brendon-punchline rule stays hard. Full personality core stays in the session.
  The paid-API two-pass path is frozen (Python never calls a model).
- Speedrun gate uses favorable rolls (`--rolls high`) so runs follow the key's path; random rolls later.
- Private books (Mad Mage, Pinebrook) are never committed; their Maps/keys live outside the repo. Synthetic books
  are allowed in the repo.
- No budgeting that lowers quality (all agents on the strongest model); pausing for usage limits is acceptable.

## 6. Commands and limitations recorded at the December 5 checkpoint

The old duplicate Map schema/example paths in this section describe that checkpoint. The live schema is `runtime/data/module_map.schema.json`; tested source and example are in `tests/fixtures/module_map/`. The [current Map contract](MODULE_MAP.md) links to their actual consumer.

- Full suite (Python 3.8-compatible code; verified here on 3.13 only): `python3 -m unittest discover -s tests -q`.
  Known: 11 failures in `test_project_context_status` come from a shallow clone's missing history (bookkeeping,
  not gameplay); on a full clone they may pass.
- Book prep (host workflow): see the module docstring of `runtime/kit_map_prep.py` and `docs/LANDING_CARD.md`.
- Speedrun: `docs/SPEEDRUN.md` (`python3 tools/speedrun.py init|next|record|nudge|report ...`).
- Module Map contract: `docs/rebuild/MODULE_MAP.md`, schema `docs/rebuild/module_map.schema.json`, checker
  `docs/rebuild/module_map_check.py`, worked example (original) `docs/rebuild/module_map.example.json`.

## 7. Recorded defects at the December 5 checkpoint

- Example book (The Millrace Toll, 4 places): played to its ending through the CLI (W2-WORLD).
- First honest speedruns of the three synthetic books from their PDFs (W3-RUN-A/B/C, host = Claude Opus): **none
  finished honestly** (the harness wrongly said the ending was reached). Setup 148–237 s (cap 180 s); first-try
  acceptance 29–57%. Shared root causes, now being fixed on two branches:
  - `rebuild/fix-turn` (W4-FIX-TURN): `complete` rebuilds event text differently from `prepare` ("room" vs place
    name, curly vs straight quotes) so honest talk turns are refused; a 2nd rejection can leave the player with
    nothing; names the player has already seen are refused as leaks; roll answers bind to the wrong scene;
    harness ending check.
  - `rebuild/fix-world` (W4-FIX-WORLD): moving to Map places doesn't work (move reader ignores Map exits; PC lands
    in a placeholder "Outside"); a Map place can fail to build while prep says playable; Map clues/secret exits
    ignore rolls; no clocks/timed events; move reader misreads talk/stealth as movement; prep friction (skim vs
    map-plan; DM-only box marked visible; raw DM text in "what the PC perceives" on unboxed books).
- Mad Mage (private): opens at the Map's start, host-narrated (W3-OPEN). Floor-one answer key being built
  privately; it will be independently reviewed before use.
- Still open after the fix wave: NPC cross-room movement (E4); saves keeping book-wide Map state; Kit-judgment
  endings; Python 3.8 run of the suite (only 3.13 here).

## 8. Historical proposed next tasks (verify live status first)

1. **Review** each merge in §4 against its report: correctness, Python 3.8 compatibility (run the suite under a
   real 3.8 — now verified during recovery), secrecy/agency regressions. Report findings; don't refactor.
2. **Saves keep book-wide Map state** (agendas, attitudes, learned claims, threads, clocks) through
   `kit_save`/`kit_resume`.
3. **Cross-room NPC movement (E4)** per `docs/rebuild/MODULE_MAP.md` §B.5.

Historical implementation constraints recorded at the checkpoint: no published book text, names or page refs
in code/tests/logs/repo; fix missing data or missing engine steps, never by adding validators or play-card rules;
Python 3.8 compatible; plain-English reports; integrate and verify according to the user's current authorization.
