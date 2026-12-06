# Develop Kit

Start with [current work](PROJECT_CONTROL.md), then [PROJECT_BOOTSTRAP.md](PROJECT_BOOTSTRAP.md)
for context. The [rebuild handoff](docs/rebuild/HANDOFF.md) records historical evidence, not active assignments.
Inspect live main and existing branches before starting a repair.

## Choose the development route

Repository development does not require loading Kit or starting a game. Read [COORDINATION.md](COORDINATION.md) for authority and scope. Both routes below use the same GitHub issues, branches, PRs and verification requirements.

**Local Git / shell:** clone or fetch current main, inspect the relevant issue and overlapping PRs, create a task branch from the observed main SHA, make changes, run applicable tests, commit and push. Use the setup below when Python execution is needed.

**GitHub browser or connector:** inspect live main, record its SHA, read relevant files at that ref, inspect overlapping PRs and create a task branch. Edit files through GitHub or available repository tools, preserving unrelated content. Commit to the branch, open a PR and inspect its diff and exact-head checks. Local shell access is not required for documentation, review, issue maintenance or other changes supported by these tools. If tests cannot run locally, state that explicitly and use GitHub Actions for available verification; do not claim unperformed local tests. If an essential check cannot run anywhere available, leave that check blocked rather than bypassing it.

For either route, recheck main and the PR head before integration; resolve conflicts without overwriting other contributors' changes. Do not force-push shared work. After authorized integration, verify the merge and any required publication. The PR description or owning issue is the durable continuation record; no separate agent handoff is required.

## Set up (when using a local checkout)

Clone the repository with full history: the context checks resolve historical
commits. Use a recent Python for development and a virtual environment for optional helpers. Keep runtime compatibility with Python 3.8 for existing hosts.
The runtime itself needs no package installation or model API.

```sh
git clone https://github.com/radarsaint/dnd-solo.git
cd dnd-solo
python -m venv .venv
```

Activate it and enable UTF-8, including for Python subprocesses.

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = '1'
```

Linux or macOS:

```sh
source .venv/bin/activate
export PYTHONUTF8=1
```

Install `requirements.txt` only when you need the optional PDF/typo readers:
`python -m pip install -r requirements.txt`. The core runtime needs no install.
Never run the legacy paid `play` path. Repository text uses UTF-8 and LF endings.

## Make a useful change

- Prefer one concrete outcome or defect per branch and PR; repository maintenance need not change gameplay.
- Fix missing data and missing engine steps. Do not repair play by accumulating
  validators, prompt exceptions or additional host paperwork.
- Keep rules/state in the engine and judgment/voice in the host. Protect player
  agency, hidden knowledge and committed consequences.
- Keep personality changes in `docs/personality/`; generic contracts in
  `docs/architecture/`; book-prep contracts in `docs/rebuild/`.
- Use original synthetic fixtures. Never commit licensed book text, private maps,
  private answer keys, saves, live databases or credentials. Store private inputs,
  extracted text and working output under `.private/` or outside the checkout.
  The complete source ZIP includes every tracked blob; ignore rules do not remove
  already-tracked files or establish that a file is safe to publish.
- Preserve Python 3.8 compatibility and standard-library fallbacks. Do not add a
  framework or mandatory service to simplify a bounded local repair.

## Verify

Run the relevant regressions while developing. Before integration:

```sh
python -m unittest discover -s tests -q
python scripts/build_kit_portable.py --check
git diff --check
```

For source/prep/turn changes, also run the timed scenarios described in
[SPEEDRUN.md](docs/SPEEDRUN.md). A fixture or injected decision cannot certify a
real host's complete adventure. Use the independent key, keep private inputs
outside Git, and report every nudge and unfinished run.

For packaging changes, build and mount into a fresh directory:

```sh
python scripts/kit_host.py build --output dist/kit-check.zip
python scripts/kit_host.py mount --archive dist/kit-check.zip --destination .tmp/mount-check
```

CI checks the minimum and current Python versions, Windows host instructions,
source/secrecy contracts, complete tests and cold mounting. Check the [Actions tab](https://github.com/radarsaint/dnd-solo/actions) for the relevant commit and workflow. Main releases a commit-stamped source ZIP only after the exact main commit passes runtime CI. A release is a reproducible development snapshot,
not evidence of satisfying play or installation on a particular device.

## Finish the work

Describe the problem, changed behavior, validation and remaining limits in the PR.
Update current control or the Project Brain when the change affects their claims.
Use the user's current authorization: routine reversible implementation and
verification should proceed; integrate verified work when authorized. Do not
invent approval, force-push, discard unpublished work or stop at an unused artifact.
Verify the resulting main/release when publication is part of the task.
