# Kit — current project state

Updated 7 December 2026. Current product orientation, not a second operational authority. Start with the task and live main; [COORDINATION.md](COORDINATION.md) defines authority. Git history preserves prior checkpoints.

## Current working arrangement (6 December 2026)

Claude and Codex are handling Python engineering; GPT handles research, design, documentation, independent review, project understanding and repository maintenance. Grok and Nagatha are inactive. This is a current allocation, not a standing provider dependency or an approval gate. Use actual authorization and available capabilities; coordinate overlapping Python work through its owning issue/PR and preserve unpublished work. Retain the independent blind-play methodology, not a dependency on its historical executor.

## Development baseline

The December whole-book rebuild is integrated on main through
[PR #223](https://github.com/radarsaint/dnd-solo/pull/223), merge `b5533ace`.
Claude's original 59 commits are preserved. The saved `fb72a8e` bundle was verified
before recovery.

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
- Private DM checkpoints for Module Map host continuity, separate from the player-safe
  campaign ZIP; checkpoint restore retains runtime state and prepared source.
- Three original adventure PDFs, answer keys and timed speedrun tooling.

Implementation is not complete-adventure acceptance.

## Current development work

[Issue #28 — version 1.0 whole-adventure acceptance](https://github.com/radarsaint/dnd-solo/issues/28)
is the live product acceptance task and links its bounded repair issues:

- [#246 — turn reliability](https://github.com/radarsaint/dnd-solo/issues/246)
  and [#247 — playable Map travel, discoveries and clocks](https://github.com/radarsaint/dnd-solo/issues/247).
- [#248 — truthful ending evidence](https://github.com/radarsaint/dnd-solo/issues/248).
- [#249 — save and fresh resume](https://github.com/radarsaint/dnd-solo/issues/249)
  and [#250 — cross-room NPC continuity](https://github.com/radarsaint/dnd-solo/issues/250).

Follow the owning live issue and PR for current scope, receipts, overlap and
continuation. [PR #251](https://github.com/radarsaint/dnd-solo/pull/251) is merged
at `62b9c814`: private DM checkpoints provide the implemented continuation path
for #249. [PR #260](https://github.com/radarsaint/dnd-solo/pull/260), merged at
`999c1959`, aligns the entry guides with that path. Retain both the public player
save and the private DM checkpoint; legacy player-only saves still restart the
room. These engineering results do not close whole-adventure acceptance.
The earlier fix-turn/fix-world branches were
not in the recovered bundle. Reconcile any later export without overwriting
unpublished work.

Version 1.0 requires all three synthetic books and the private benchmark's first
level played start to finish with zero hangs and zero leaks, plus a mountable
build. A hang is the game unable to go on by its own moves, a turn over 90 s, or
the host leaving play to answer (rereading the module, reading files, touching the
database). Nudges to Kit's judgment are expected until her judgment layer exists;
they are counted, not failures (docs/SPEEDRUN.md). A fast but unsatisfying run does
not meet the project's purpose.

## Evidence and useful development proposals

The December recovery passed 2,314 tests on actual Python 3.8 (7 skips), targeted source/secrecy/save checks and offline mounting. Later #234 passed 2,319 tests (7 skips) on Python 3.8 and 3.15; #235 separated task-first development from host context. #236 consolidated authority by domain; #237 removed duplicate Map implementation/fixtures and retained the executable contract. Repository maintenance through #245 is integrated. Exact-main `e622419363f258f45386563f94d65e2236540a03` passed the kit-tests, context and runtime ZIP workflows; [runtime-e6224193](https://github.com/radarsaint/dnd-solo/releases/tag/runtime-e6224193) was published at that exact commit. This dated evidence establishes a tested development snapshot, not real-play acceptance. #228 retains outstanding independent contributor acceptance, not a gate on product work.

Current product tasks and proposals live in GitHub; these are useful next actions, not a second queue:

- Preparation cache isolation (#219 recovered in #256), structured command refusals (#156 recovered in #255), and source-verified character options (#212 recovered in #258) are integrated. The original PRs are closed, with their branches retained. Character generation accepts verifiable published, third-party and homebrew options without inventing rules or claiming unsupported mechanics.
- [#257 — interpretation authority (integrated)](https://github.com/radarsaint/dnd-solo/pull/257): sole active continuation of superseded #222. Merged at `015265e` on 8 December: the repair distinguishes compiler visibility from earned discovery, binds actor corrections precisely, and adds separate whole-book Map coverage. Engineering integration only; it does not close whole-adventure acceptance. The original implementation and regression history remain preserved.
- Historical proposals [#203 — Android host](https://github.com/radarsaint/dnd-solo/pull/203), [#151 — CLI tests](https://github.com/radarsaint/dnd-solo/pull/151) and [#152 — CLI split](https://github.com/radarsaint/dnd-solo/pull/152) are closed unmerged, with unique branches and discussion retained. Recover relevant work only when a current task warrants it. #154 is superseded by the existing lazy-regex implementation. No stack is a mandatory dependency.
- [#146](https://github.com/radarsaint/dnd-solo/issues/146)–[#149](https://github.com/radarsaint/dnd-solo/issues/149): requested public-safe combat, social, trap and companion scenarios. Extend current owning tests and evaluate actual host behavior; no scenario quality acceptance implied.
- #27/#28/#45/#46 retain product evaluation and dated regression evidence. #29's manual single-room agenda route is superseded; current preparation is whole-book.

The repository-operability refactor remains tracked in [#228](https://github.com/radarsaint/dnd-solo/issues/228). Current procedural authority is [COORDINATION.md](COORDINATION.md). The older recovery record describes its own checkpoint; follow each live issue/PR for current disposition. Ordinary authorized product development need not wait for the repository refactor or BFDM research.

No Samsung deployment, paid-model integration, Candy C completion or BFDM research promotion is implied. Runtime engineering truth lives here; historical source truth lives in `radarsaint/bfdm-corpus`; actual play determines product quality.
