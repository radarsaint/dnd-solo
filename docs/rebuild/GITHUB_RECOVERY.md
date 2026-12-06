# GitHub recovery — 6 December 2026

GitHub is again the shared home for Kit development. The December rebuild was
recovered without rewriting its commits from `kit-rebuild-fb72a8e.bundle`.

- Original rebuild head: `fb72a8e858b440eae40bf7a290aaabcd9db9eac3`.
- Base: `ef88afd94829a1677211d18452fe144cb48aa7ad`.
- Bundle SHA-256: `8ab25b703dbbcb70a3733348e17b23871120529d190074031e778b6cf6c0992c`.
- Shared branch: `rebuild/integration`; integration PR: #223.
- Original history: 59 commits, including the worker merges; 85 changed files.

## Authority for this recovery

Brendon explicitly asked Codex to restore GitHub as a functional working home,
exercise common-sense authority, and merge verified changes when appropriate.
For this task, old blanket instructions to stop before every merge are superseded.
This does not authorize force-pushing, deleting unpublished work, publishing
private book material, or treating failed checks as passing. Future work should
apply the authorization actually given for that task rather than requiring a
second approval merely because an older handoff says to stop.

## Continuing development

Read `HANDOFF.md` for the five-box architecture and remaining gameplay defects.
The restored bundle does not contain Claude's then-in-progress `fix-turn` and
`fix-world` branches. Obtain and compare any newer export before duplicating those
repairs. Save/resume of book-wide Map state and cross-room NPC movement are open.
Do not call this a completed DM or version 1.0 on the basis of repository recovery.

## Existing PR inventory

| PR | Work | Recovery disposition |
| --- | --- | --- |
| #223 | Whole-book rebuild | Current integration lane; preserve original history and verify Python 3.8 plus packaging. |
| #222 | Source authority and actor identity | Separate security/correctness proposal; previously failed full CI. Reconcile its requirements with the rebuild before porting changes. |
| #219 | Preparation cache isolation | Separate repair, not in the rebuild. Inspect against changed prep/cache code before integrating. |
| #212 | Remove SRD-only character restriction | Separate product change, not in the rebuild. Preserve for independent integration and validation. |
| #203 | Android loopback host | Separate host experiment. Device installation and real voice acceptance remain unverified. |
| #151, #152, #154, #156 | October CLI/performance stack | Not ancestors of main and not patch-equivalent by `git cherry`; preserve rather than silently closing as already merged. Reassess against the evolved runtime before reviving. |

No old branches are deleted by this recovery. GitHub Actions run the minimum
Python version and build/cold-mount the complete source ZIP. Gameplay quality is
tracked separately from those engineering checks.
