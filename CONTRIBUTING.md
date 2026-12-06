# Develop Kit

Start with [current work](PROJECT_CONTROL.md), then [PROJECT_BOOTSTRAP.md](PROJECT_BOOTSTRAP.md)
for context and [the rebuild handoff](docs/rebuild/HANDOFF.md) for active implementation.
Inspect live main and existing branches before starting a repair.

## Set up

Clone the repository with full history: the context checks resolve historical
commits. Use Python 3.8 or newer and a virtual environment for optional helpers.
The runtime itself needs no package installation or model API.

```sh
git clone https://github.com/radarsaint/dnd-solo.git
cd dnd-solo
python -m venv .venv
```

Activate `.venv` using your shell's normal command. Install `requirements.txt` only
when you need the optional PDF/typo readers. Never run the legacy paid `play` path.
For consistent file and subprocess decoding, set `PYTHONUTF8=1` (PowerShell:
`$env:PYTHONUTF8 = '1'`). Git keeps repository text as UTF-8 with LF endings.

## Make a useful change

- Prefer one player outcome or concrete defect per branch and PR.
- Fix missing data and missing engine steps. Do not repair play by accumulating
  validators, prompt exceptions or additional host paperwork.
- Keep rules/state in the engine and judgment/voice in the host. Protect player
  agency, hidden knowledge and committed consequences.
- Keep personality changes in `docs/personality/`; generic contracts in
  `docs/architecture/`; book-prep contracts in `docs/rebuild/`.
- Use original synthetic fixtures. Never commit licensed book text, private maps,
  answer keys, saves, live databases or credentials.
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
source/secrecy contracts, complete tests and cold mounting. Main publishes a
commit-stamped source ZIP. A release is a reproducible development snapshot,
not evidence of satisfying play or installation on a particular device.

## Finish the work

Describe the problem, changed behavior, validation and remaining limits in the PR.
Update current control or the Project Brain when the change affects their claims.
Use the user's current authorization: routine reversible implementation and
verification should proceed; integrate verified work when authorized. Do not
invent approval, force-push, discard unpublished work or stop at an unused artifact.
Verify the resulting main/release when publication is part of the task.
