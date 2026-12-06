# scripts/ — development tooling (not for play)

These scripts are engineering tools, not instructions for a live play turn.
Development starts at [CONTRIBUTING](../CONTRIBUTING.md).

- `kit_host.py`: build, verify and mount the committed source tree; also used for host setup.
- `build_kit_portable.py`, `_foundry_publish.py`, `cold_start_block.md` and `play_loop_block.md`: generated persona publication and instruction mirror sources.
- `project_context_status.py`: optional semantic checkpoint check; see [its usage](README-project-context-status.md). No runtime change or automatic semantic judgment.
- `import_visual_assets.py` and `validate_manifests.py`: local asset indexing and validation.
- `blind_performance_review.py`, `handoff_trace.py`, `room_chain_walkthrough.py`, `watchroom_replay.py`: focused engineering/evaluation and regression evidence. Review the current interfaces before running.

Optional harnesses and generators live in `tools/`: `speedrun.py` is the whole-book evaluation harness, `kit_fuzz.py` / `kit_replay.py` support phrase regressions, `eval_moves.py` evaluates moves, and `build_srd_monsters.py` regenerates the SRD fixture from its recorded source. `verify_world_response.py` is an optional timed regression receipt, not a full suite or live-model test. Use the relevant unittest discovery pattern in CONTRIBUTING for routine changes; none of these optional tools is a startup requirement.

The old Discord archive setup/export and the retired batch runner/probe are historical, not runtime prerequisites.

The pre-#122 combat baseline generator is preserved in [Git history](https://github.com/radarsaint/dnd-solo/blob/2ae5e51ab2516286ba257179e4aaf3a9c7e3364a/scripts/combat_acts_main_golden.py). The fixture and its regression remain under `tests/`; do not regenerate it against current main.
