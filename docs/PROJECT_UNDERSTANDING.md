# Project Understanding — DM Kit / BFDM

**6 December 2026 development update:** Claude's December 4–5 rebuild is restored
to main via merged PR #223 (b5533ace66a5cbd560cfb8063d20d87f80136a48), retaining all 59 original commits
from base `ef88afd` through `fb72a8e`. Its five-box design connects host-authored
whole-book Module Maps to existing world engines, carries book state between
rooms, and reduces the host narration contract. This addresses missing world
data and excessive host work rather than adding more narration validators.
First whole-adventure speedruns still failed; maps and passing unit tests do not
establish DM quality. `docs/rebuild/HANDOFF.md` names the remaining defects and
unpublished worker branches. Save/resume of book-wide Map state and cross-room NPC movement remain open. `PROJECT_CONTROL.md` and the recovery record identify
the current integration lane. The November main checkpoint below remains a dated
baseline, not a description of the December rebuild. No BFDM research or device
deployment is implied by restoring runtime development to GitHub. This restore does not certify table readiness or version 1.0.

**6 December 2026 maintenance:** Merged PR #224 (2880e76a979cf15ae6faf312a6c15e0843935764) modernizes active repository entry points, host guidance, current control, contributing instructions and the context checker to the whole-book architecture. Retired single-room prototype references are removed from active paths; superseded guides are marked historical. No gameplay rules or private source material changed. Product-level adventure defects remain open as documented in the handoff.

**6 December 2026 capability bootstrap:** Merged PR #225 (85fb738cf0b7114ff05ccae5104e546e94457e14) removes legacy named-agent ownership and routing from PROJECT_BOOTSTRAP, COORDINATION, the agent map and control. Startup and execution are now capability-based: a capable agent executes the authorized current task directly; a missing capability is a concrete blocker rather than an invented handoff to a named external executor. Historical playtest attribution remains evidence, not ownership. No gameplay mechanics changed. Full CI gated the release.

**Purpose:** living semantic Project Brain for humans and AI collaborators  
**Status:** canonical on `dnd-solo/main` after Brendon-approved merges of #113 and #117 on 2026-10-08. It is no longer a proposed side-branch draft.  
**Canonical location:** `radarsaint/dnd-solo/docs/PROJECT_UNDERSTANDING.md`  
**Sibling repository:** `radarsaint/bfdm-corpus`  
**Last substantive refresh:** 2026-12-06 (capability-based startup via #225 / 85fb738cf0b7114ff05ccae5104e546e94457e14 after #224 modernization; prior #223 restore)
**Context reviewed against:** `dnd-solo/main @ 85fb738cf0b7114ff05ccae5104e546e94457e14`; `bfdm-corpus/main @ f672fd8b65c64fc2c375b84af3331ee32ac5658d`

**2026-10-21 bounded update:** Brendon's mount-to-North-Star developmental handoff and explicit assignment of its repository integration to ChatGPT Work. Runtime/corpus audits retain the boundaries recorded below; this update does not re-certify them.

> This document is the project's current **semantic model**: what we are building, where we are, why we got here, what changed our thinking, how the major workstreams fit together, what we currently believe, what remains uncertain, and where the evidence points next.
>
> It exists so a capable fresh GPT can resume the project conversation without Brendon reconstructing the project by hand.

This document does **not** replace live authority.

For current executable facts, use live `dnd-solo/main` plus `PROJECT_CONTROL.md`.  
For current corpus/source/research facts, use live `bfdm-corpus/main` plus that repo's `PROJECT_CONTROL.md`.  
For proposed work, use the owning issue or PR.  
For player-facing quality, use current human/live evidence rather than architecture or test counts.

If those sources change the meaning of this document, this document should be **rewritten to match the better model**. Do not preserve an outdated interpretation merely because it has history behind it; Git, PRs, audits, and decision records preserve the history.

---

# 1. Living project brief

## 1.1 What we are building

The project is building **Kitiara ("Kit", "DM Kit")**, a persistent AI Dungeon Master and creative partner.

**KRABS v0.2.2 (`docs/architecture/KRABS.md` on current `dnd-solo/main`) is the canonical long-term Kit Reference Architecture & Behavioral Specification.** It defines what Kit is supposed to become and the contracts implementations must satisfy. Current runtime code may implement only part of KRABS, and later evidence may justify revising KRABS itself, but the runtime does not supersede KRABS merely by evolving beyond an early prototype.
