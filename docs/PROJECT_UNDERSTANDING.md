# Project Understanding — DM Kit / BFDM

This is the durable product rationale, not mandatory startup reading. Current development starts in CONTRIBUTING.md; COORDINATION.md defines authority by domain. Current product status and useful next work are in PROJECT_CONTROL.md. Dated implementation and coordination changes are preserved in Git history and their merged PRs rather than repeated here as a second progress log.

**December 2026 product state:** The whole-book rebuild (#223) connects host-authored Module Maps to existing world engines. First honest whole-adventure runs still failed; current open work includes remaining movement aspects (voluntary followers now travel via with_party declaration), narration/event consistency, dialogue, roll binding, clues, clocks, truthful endings, cross-room NPC movement beyond voluntary travellers, and whole-adventure acceptance. Private DM checkpoints (#251) preserve world state for Module Map games.

**Status:** canonical on `dnd-solo/main` after Brendon-approved merges of #113 and #117 on 2026-10-08.
**Canonical location:** `radarsaint/dnd-solo/docs/PROJECT_UNDERSTANDING.md`
**Last substantive refresh:** 2026-12-10 (dnd-solo #281 Kit declares with_party; prior #279 Kit declares go)
**Context reviewed against:** `dnd-solo/main @ 8ca44d55987f710947f1eb1b58a141caa81697b0`; `bfdm-corpus/main @ 667a8d21616abb156e0cc78f1f572ac2a22debaa`

**2026-12-10 Kit declares with_party (merged #281 / 8ca44d55987f710947f1eb1b58a141caa81697b0):** Kit can declare `with_party: {joins: [...], leaves: [...]}` so narration of attachment or departure sticks. A joiner must be here, seen and alive; a leaver must be travelling. Followers move with the PC through exits into the next room (and back), remain present and seen, and their card (name, stats, wants, knowledge) is merged into each room's source so the brief and other readers know them. The room left keeps no twin. A leaver stays where they left; if the book does not have them, the card stays tied to that room so a revisit still knows them. Campaign save does not yet carry travellers; resume should rebuild from the book rather than the player's save. Narrow accept of structured declaration making Kit's words stick for party members. Other movement and continuity aspects remain open. No change to North Star or KRABS.

**2026-12-10 Kit declares go (merged #279 / a89b81cd5dee213cdc0176127d8a906a0d43fd4f):** Out of combat, every turn with a known way out offers `go: {exit, how}`. Kit may declare it; the engine checks and resolves the move on the pre-turn state (as with combat_acts). If omitted, nothing changes. Lines that main would refuse with a pending ruling, when a way out exists, become turns offering go, with the original refusal as fallback if go is left out. A declared go must commit one move by the declared exit. On a purchased starter adventure, ordinary travel lines (e.g. heading up the trail) that previously dead-ended now succeed via Kit's declaration. First step toward best-guess-never-refuse. Narrow accept; other movement aspects remain open. No change to North Star or KRABS.

**2026-12-09 judged Module Map endings (merged #271):** Kit can declare a judged Module Map ending via decision.module_ending. No change to North Star or KRABS.

This document is the project's current semantic model. It does not replace live authority. For current executable facts, use live dnd-solo/main plus PROJECT_CONTROL.md. If sources change the meaning of this document, rewrite it to match the better model.
