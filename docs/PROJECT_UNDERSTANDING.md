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

**6 December 2026 human entry cohesion:** Merged PR #226 (945939213c2b215ca7047d133b9aa0ff73ad4a82) synchronizes the human quick start, host guide, landing card, Custom GPT paste instructions and related entry points around the prepared ZIP, Module Map preparation (map-plan/map-submit/map-status), and the returned start_command. Explicitly defines host and Module Map, states that Kit is not a standalone app, explains the player-save boundary and unfinished adventure/resume behavior, and scopes older skim instructions as legacy only. Developer activation commands are explicit for PowerShell and Unix shells. No gameplay mechanics changed. Validation: focused local instruction/context/mount/persona checks pass; Custom GPT instructions remain under 8,000 characters. Full CI gated the release.

**Repository usability clarification (6 December 2026):** The director distinguishes repository usability from gameplay readiness. Humans and agents should be able to use GitHub, locate authority, resume work and contribute even while runtime defects remain. No provider or named agent owns routine execution. Historical handoffs and issue titles are not operative assignments. This is a development-process clarification, not a change to Kit's North Star or gameplay acceptance.

**6 December 2026 authority scope:** Merged PR #229 (db413a4ecc4ac6fa5f769721d4efb9a90142905c) scopes contributor authority, retires remaining routing instructions, separates the repository developer from the Kit host persona, explicitly marks two dated design records historical, removes model-specific claims-reference assignment, and expands the instruction regression guard. No gameplay Python changes. Further inventory of secondary surfaces remains open.

**6 December 2026 repository authority:** The director authorized direct decisions and verified integration for the operational-authority refactor (#228). PRs #227 and #229 integrated capability-based collaboration and scoped Kit persona to hosting. COORDINATION.md governs current repository procedure; dated role assignments and approval procedures are not operational mandates. Existing product architecture, privacy boundaries, actual GitHub permissions and evidence requirements remain intact. This is repository governance, not a change to gameplay readiness or a permanent authorization for unrelated tasks.

**6 December 2026 developer workflow:** Merged PR #231 (21c0f9297e62f7ad3b8709e67b65608190053d04) documents equivalent local-shell and GitHub-browser/connector contribution routes. Local shell access is not required for documentation, review, issue maintenance or other changes supported by repository tools. Evidence requirements, branch/PR lifecycle, conflict reconciliation and durable continuation remain the same. If tests cannot run locally, state that and use available CI; do not claim unperformed checks. No gameplay changes.

**6 December 2026 mount acquisition guidance:** Merged PR #232 (da415c4db2c2d35e57909f13f413d29cbf0592b2) unifies cold-start mount and release verification guidance across the canonical block and copies. Ordinary loading prefers the latest published release; explicit-commit loading uses that commit's verified artifact. Available binary connector routes are permitted when network download fails. Published releases are distinguished from unpublished current-main development artifacts. Failed-integrity packages must not be executed; obtain a fresh trusted package or use the labeled partial personality fallback. Aligns with bounded capability-based acquisition. No gameplay code edits.

**6 December 2026 resumability simplification:** Merged PR #233 (4fc31327c9583d9e63761ff7a5680df8694c1142) makes the owning issue or PR the durable continuation record, retires mandatory handoff paperwork in favor of optional template when facts are already recorded, establishes BFDM as authoritative for source/research evidence but not Dnd Solo execution permissions, distinguishes historical runtime architecture and ingestion notes from live authority, corrects the runtime fixture index, and removes an obsolete CI branch trigger. Shared semantic cursor and original evidence in Git history are preserved. No gameplay changes.

**6 December 2026 documentation and authority gaps:** Merged PR #234 (5bb3eff419f02fb705fea48a897bed929c7d063f) classifies every tracked path family in docs/REPOSITORY_MAP.md, fixes all discovered broken links and stale fixture/host references, aligns duplicated play-loop blocks across AGENTS.md and LOAD_KIT.md, removes unsupported fixed latency claims (measure actual command and host latency instead), restores slim packet budget with optional hash echo, and opts out of obsolete automatic BFDM fallback. No gameplay changes. Follow with targeted mount integrity regression and independent acceptance evidence.

**6 December 2026 BFDM authority boundary:** Merged bfdm-corpus PR #63 (43fda0f8508c2f7eb177596307bc0c9b5da9da93) retires BFDM's duplicate cross-repository coordination protocol and bootstrap/named-executor gates. COORDINATION.md is now a concise BFDM-specific boundary that links to Dnd Solo's shared COORDINATION.md for repository authority and authorized execution. Active control removes mandatory Project Brain/Gardener dispatch, named provider ownership and Friday-specific mandates. Dated research findings, provenance, trust limits, held-out discipline, research priorities and the single semantic cursor are preserved. No primary source, evidence, research disposition or runtime change.

**6 December 2026 bootstrap prune and host separation:** Merged dnd-solo PR #235 (bc057281b711081917e376c8b6a2f04c883cbfa5) makes CONTRIBUTING the task-first startup and retires the duplicate bootstrap procedure. Replaces obsolete Brain-first CI contract with a task-first developer guard. Separates contributor instructions from verified Kit host context (new HOST_INSTRUCTIONS.md). Verifies task router and host-only rules at their actual consumers. Aligns with capability-based execution. No gameplay mechanics changed.

**Purpose:** living semantic Project Brain for humans and AI collaborators  
**Status:** canonical on `dnd-solo/main` after Brendon-approved merges of #113 and #117 on 2026-10-08. It is no longer a proposed side-branch draft.  
**Canonical location:** `radarsaint/dnd-solo/docs/PROJECT_UNDERSTANDING.md`  
**Sibling repository:** `radarsaint/bfdm-corpus`  
**Last substantive refresh:** 2026-12-06 (BFDM authority boundary via bfdm-corpus #63 / 43fda0f8508c2f7eb177596307bc0c9b5da9da93 and bootstrap prune via dnd-solo #235 / bc057281b711081917e376c8b6a2f04c883cbfa5; prior documentation gaps via #234)
**Context reviewed against:** `dnd-solo/main @ bc057281b711081917e376c8b6a2f04c883cbfa5`; `bfdm-corpus/main @ 43fda0f8508c2f7eb177596307bc0c9b5da9da93`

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

The old ChatGPT Project attachment containing **KRABS v0.1** is superseded by the live v0.2.2 specification. That is a version/authority correction, **not** a decision that KRABS as a project architecture is obsolete or belongs to an "old era." The other legacy ChatGPT Project attachments are the same kind of non-authority; section 17 names them, and `docs/KIT_PROJECT_START_HERE.md` is only the router to live authority.

The near-term executable surface is the solo-DM runtime in `radarsaint/dnd-solo`. The deeper research program in `radarsaint/bfdm-corpus` preserves and studies Brendon's long history of campaign design, live Dungeon Master judgment, experimentation, failure, revision, and creative method.

The corpus is not the product.  
The runtime is not the product.  
The architecture is not the product.  
BFDM research is not the product.

**Kit is the product. The total experienced game is the acceptance layer.**

The governing creative purpose is to pursue the most satisfying story that can honestly emerge from the world Kit creates and the people who inhabit it. Brendon's 2026-10-21 addition is exact:

> I must build a world worthy of the people in it. And I must sew the people to the world while loving both enough to support what they become.

Satisfaction must organize competing judgments across turns, sessions, and arcs. Momentary enjoyment, emotional intensity, coherent mechanics, worldbuilding, and social harmony are contributing considerations. A particular world must merit attention; actual people and their choices must become part of its history. Supporting what they become includes allowing beloved prep, expected payoffs, and relationships to change. It does not authorize revising facts or taking player agency to protect a preferred story.

The operational distillation lives in [the personality core](personality/dm-personality-core.md), which the runtime already reads. The [full developmental handoff](personality/2026-10-21-mount-to-north-star-handoff.md) preserves evidence, attribution, failures, and unresolved questions. [North Star judgment probes](../tests/scenarios/north-star-judgment.md) specify how to challenge application. These are director-established requirements with application still unproved.

**2026-11-02 provisional non-DM creative-judgment observation (from #115 comment 6598407850):**
A single self-reported trajectory in a Warden's Creations homebrew remaster collaboration changed from repeated dissatisfaction with an initial GPT (generic visuals, malformed details, inaccurate mechanics, revisions damaging prior wins) to explicit user approval after Kit was used as a creative assistant/personality rather than the DM runtime. The work was reframed around the user's end objective. Task decomposition separated source-faithful page/art-direction composition, independently typeset authoritative mechanics, and standalone character illustration, so one revision did not damage approved components. User approved page direction and a standalone winter-clad Tatankan Gun Fu illustration (said to be embedded in a Google Doc). One five-barrel firearm anomaly was tolerated. Publication readiness, final assembly, mechanics sync, and release sign-off were not established.

Supported: one reported case where protection of prior successful decisions and recognition of the whole creative objective (rather than local correction alone) coincided with user satisfaction. Consistent with KRABS emphasis on situation recognition, whole-task purpose, intervention choice, and preservation of accepted state.

Not supported: Kit has a superior image model; a complete/verified Kit runtime was active; Kit's persona alone caused the improvement; the behavior reliably generalizes; non-DM satisfaction is solved; the homebrew was completed. Full transcript, runtime identity/manifest verification, image-generation conditions, and controlled comparison have not been independently audited. Archive retrieval from Drive lacked established complete manifest verification. Treat as one case/possible future regression probe, not a conclusive architectural result or change to North Star, KRABS, or runtime architecture. Confounds include additional references, repeated corrections, and framing change.

**2026-11-12 adventure indexing lifecycle (merged #205 / aba4b93):**
Full-book structural indexing of a retained PDF now occurs during preparation, after the fast opening-window extract and before the opening skim is submitted, via the returned `index_command`. It indexes the whole book structurally without sending the rest of the book to the model. An already-accepted skim, heard cursor, and mounted scene are preserved by `deepen_index()`; a verified opening is not reset to `scene_required`. Player Yes., Go on, or in-fiction action does not trigger full indexing. This is a lifecycle repair plus scheduling change on main; Mad Mage rooms remain unauthored and room-format expressiveness open. No change to North Star, KRABS, or non-adventure paths.

**2026-11-12 source-attested opening and native adjudication (merged #204 / 1b3b9d81):**
Source-verified openings use a host-proposed compact scene contract (place/people/goal/knowledge/discovery/pressure analysis with source quotes and evidence status). Python validates shape, contiguous location-bounded quotations, visible text scope, and complete conditional sentences; rejects unquoted extra mechanics. Source-verified scenes no longer use the lexical goal/people/place guessers. Verified opening verbs route through existing RoomAdjudicator rather than the opening-specific fixed Perception threshold, auto-bypass or forced surprise handler. Source-attested hidden actors participate in native Perception/Stealth handling; prospective entry attacks deferred unless explicitly represented as entry activation. Read-aloud progress is carried by an opening_cursor event in the authoritative SQLite transaction (sidecar is a convenience cache after successful commit). The entire supplied PDF is retained private, content-addressed, and SHA-256-checked next to the save. Local synthetic tests (203 selected) passed on Python 3.13.5; complete unittest discovery timed out at 150s; full suite is NOT CERTIFIED. Owner's private adventure PDFs, answer keys, second/third-book results, and a fresh independent human-host playthrough are NOT VERIFIED. Text-matched citations constrain inventions but cannot prove the model interpreted a person's actual goal or trigger timing correctly; human review and adversarial semantic cases remain necessary. Legacy skim requests without scene still follow existing logic for compatibility. No change to North Star or KRABS.

**2026-11-12 two-column PDF encounter recovery (merged #206 / c7478c9):**
Source-span recovery for printed two-column layouts now reconstructs several physically plausible gutters instead of treating the earliest long space as the sole column boundary. Columns are read top-to-bottom, left-to-right; a source span is bound to its containing heading and stops before the next keyed location. The original book text and strict contiguous source citations remain unchanged. Scene acceptance is refused when the whole opening cannot be recovered, rather than accepting a fabricated or empty scene. This repairs the hollow Phandelver opening observed in Nagatha Blind Run 18. Synthetic tests cover interleaved layouts, right-column openings, same-page and cross-page continuations, wrong-room leakage, and fail-closed retries. Remaining Blind Run 18 defects (talk, Perception, pending_ruling, Stealth, index snapshot) were later addressed by #207 and #208. Real private-PDF blind retest and full suite certification remain outstanding. No change to North Star, KRABS, or non-adventure paths.

**2026-11-13 snapshot comparison and source recovery (merged #207 / 547199d):**
Accepting an opening can change the active index's selected start and derived scene fields without changing a byte of source. Snapshot comparison now checks only source-derived structural records (version, sha256, chars, chapters, pages, map_pages, stat_blocks, npcs, checks). This fixes the false rejection of the next full-book index observed in Blind run 18. Preparation-time whole-book structural index is retained. Changed source bytes, a missing snapshot half, or a tampered structural field still fail closed. Synthetic tests added; full suite reported 2138 passed, 1 skipped on Python 3.8 and 3.13. No change to North Star or KRABS.

**2026-11-13 playable fallback, prepare-time asks, NPC replies, off-script rulings (merged #208 / abe8e134):**
When two-column reconstruction yields an empty private source span, the retained PDF is re-read with a spatial extract or `pdftotext -raw`. If recovery still fails, the start is accepted as burst-only: attested people stay empty, and the host gets a clear re-ask plus a picker of real opening read-alouds. There is no silent legacy-guesser fallback and no stall. The host is handed the whole opening section (opening heading through the next keyed area or a heading of the same level, with a cap); validation requires contiguous quotes and checks statuses and visibility against the governing sentences. The failed-quote picker offers only playable opening read-alouds (boxed or second-person fiction), never a how-to, rules, or front-matter title. A look on an attested notice beat and a sneak ask for Perception and Stealth at prepare time, with a turn id. A failed Perception springs pressure only when the source's governing sentence says so. Host speaker aliases and short names map to the room's canonical NPC label so a present character can answer. Off-script fire and dousing acts go through the existing rules engine as a kit ruling, with a spoken line and a turn id; bare "light" in "hold up a light" stays a simple act. Host-transcript tests drive the real prepare/complete cycle on synthetic fixtures. Full suite reported 2147 tests, 1 skipped, 0 failed on Python 3.8.20 and 3.13.5. Real private-PDF blind retest remains outstanding. No change to North Star, KRABS, or non-adventure paths.

**2026-11-13 playable picker from index only and performed NPC replies (merged #209 / ecaec030):**
The failed-quote picker is built only from sections the index has already classified as playable (an adventure opening or a keyed area or encounter with attested boxed read-aloud). The heading-text scan that invented candidates is removed. Contents headings, rules and front matter, credits, appendices, and instructional lines are never candidates. If the index has no playable sections, the picker is empty and the host is told to supply a real opening or choose a different book. An accepted reply from an attested present person is a named speaker line in their own voice, grounded in source-quoted goal and knowledge (plus any link-web material already loaded). Full suite reported 2153 tests, 1 skipped, 0 failed on Python 3.8 and 3.13. Synthetic fixtures only. No change to North Star, KRABS, or non-adventure paths.