# Kit — current project state

Updated 6 December 2026. Current product orientation, not a second operational authority. Start with the task and live main; [COORDINATION.md](COORDINATION.md) defines authority. Git history preserves prior checkpoints.

## Current working arrangement (6 December 2026)

Claude and Codex are handling Python engineering; GPT handles research, design, documentation, independent review, project understanding and repository maintenance. Grok and Nagatha are inactive. This is a current allocation, not a standing provider dependency or an approval gate. Use actual authorization and available capabilities; coordinate overlapping Python work through its owning issue/PR and preserve unpublished work. Retain the independent blind-play methodology, not a dependency on its historical executor.

## Development baseline

The December whole-book rebuild is integrated on main through
[PR #223](https://github.com/radarsaint/dnd-solo/pull/223), merge `b5533ace`.
Claude's original 59 commits are preserved. The saved `fb72a8e` bundle was verified
before recovery. See [recovery provenance](docs/rebuild/GITHUB_RECOVERY.md).

The engine owns authoritative state and rules. The host owns interpretation,
judgment and narration. The player controls their character and their dice.
Kit's personality core and KRABS remain the product's behavioral references.

## What is implemented

- SQLite state, event ledger, pending turns, replay and committed consequences.
- Book ingestion and structural indexing, plus host-authored, validated Module
  Maps prepared in batches across a book.
- Map projection into rooms: NPC wants, knowledge, hooks, clues and exits.
- World response enabled by default for Map rooms and book state carried between rooms.
- A smaller optional decision contract; style feedback is advice, while secrecy,
  player control, mechanics truth and respect remain enforced.
- Complete source ZIP build/mount/verification and automatic GitHub releases.
- Three original adventure PDFs, answer keys and timed speedrun tooling.

Implementation is not complete-adventure acceptance. See the historical
[handoff](docs/rebuild/HANDOFF.md) for the exact saved checkpoint and known failures.

## Next work

1. Check live branches and open PRs for overlapping work. The historical fix-turn/fix-world branches were not in the recovered bundle; compare any later export if it becomes available. Their absence does not block independent authorized work on main.
2. Repair the failures observed in honest adventure runs: movement into Map places,
   consistent prepared/completed event text, dialogue, roll binding, clues, clocks,
   room playability and truthful ending detection.
3. Make book-wide Map state survive player save/resume; verify consequences after
   restart, travel and revisit.
4. Implement cross-room NPC movement and verify world continuity.
5. Repeat whole-adventure runs through the actual host and record every nudge,
   rejection, silence and timeout. Then assess the quality of the game with Brendon.

Version 1.0 requires all three synthetic books and the private benchmark's first
level played start to finish with zero nudges, plus a mountable build. A fast but
unsatisfying run does not meet the project's purpose.

## Evidence and useful development proposals

The December recovery passed 2,314 tests on actual Python 3.8 (7 skips), targeted source/secrecy/save checks and offline mounting. Later #234 passed 2,319 tests (7 skips) on Python 3.8 and 3.15; #235 separated task-first development from host context. #236 consolidated authority by domain; #237 removed duplicate Map implementation/fixtures and retained the executable contract. The later maintenance refactor through #244 passed full Python 3.8 and 3.15 suites, Windows host checks, context checks and cold mounting on exact main `0564d2f45a40195ac57930bf2319a603c2c1e8fd`; [release runtime-0564d2f4](https://github.com/radarsaint/dnd-solo/releases/tag/runtime-0564d2f4) matches the verified archive. This is development/distribution evidence, not real-play acceptance. All refactor implementation PRs through #244 are merged; #228 retains unverified independent-contributor acceptance, not a gate on product work.

Current product tasks and proposals live in GitHub; these are useful next actions, not a second queue:

- [#219 — preparation cache isolation](https://github.com/radarsaint/dnd-solo/pull/219): mutable JSON hard-link aliasing reproduced against current `kit_prep`; reader selection also needs a distinct cache key. Recover the focused fix and validate two-save Map preparation.
- [#222 — interpretation authority](https://github.com/radarsaint/dnd-solo/pull/222): reproduce visibility/identity failures on the current Map and applicable legacy paths; the older failed CI patch is not an automatic merge.
- [#156 — host command refusals](https://github.com/radarsaint/dnd-solo/pull/156): current CLI still has missing-field argparse errors. Recover structured refusal tests without reviving the historical split.
- [#212 — character source boundary](https://github.com/radarsaint/dnd-solo/pull/212): distinct product decision; compare current accepted source rules and tests before change.
- [#203 — Android host experiment](https://github.com/radarsaint/dnd-solo/pull/203): deferred; actual device/model/data flow and play unverified.
- [#151](https://github.com/radarsaint/dnd-solo/pull/151) / [#152](https://github.com/radarsaint/dnd-solo/pull/152): deferred historical CLI tests/split; recover only useful missing tests or justified maintenance. #154 is superseded by the existing lazy-regex implementation. No stack is a mandatory dependency.
- [#146](https://github.com/radarsaint/dnd-solo/issues/146)–[#149](https://github.com/radarsaint/dnd-solo/issues/149): requested public-safe combat, social, trap and companion scenarios. Extend current owning tests and evaluate actual host behavior; no scenario quality acceptance implied.
- #27/#28/#45/#46 retain product evaluation and dated regression evidence. #29's manual single-room agenda route is superseded; current preparation is whole-book.

The repository-operability refactor remains tracked in [#228](https://github.com/radarsaint/dnd-solo/issues/228). Current procedural authority is [COORDINATION.md](COORDINATION.md). The older recovery record describes its own checkpoint; follow each live issue/PR for current disposition. Ordinary authorized product development need not wait for the repository refactor or BFDM research.

No Samsung deployment, paid-model integration, Candy C completion or BFDM research promotion is implied. Runtime engineering truth lives here; historical source truth lives in `radarsaint/bfdm-corpus`; actual play determines product quality.
