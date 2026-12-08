# Hosting Kit

## Load

Follow [LOAD_KIT.md](../LOAD_KIT.md) to verify and mount a complete source ZIP,
run the persona command, and read the generated host context. A load needs no
character or adventure and does not start a game. Without a runtime, the portable
persona is a partial load and must be described as such.

## Prepare the adventure the player supplies

Run `python -m runtime.kit_agent adventure prepare <book.pdf> --db kit.sqlite`.
Return the landing line promptly. Use the commands and shapes the runtime returns.
Never improvise rooms or expose private source excerpts to the player.

Whole-book Module Map preparation uses `adventure map-plan`, `map-submit`, and
`map-status`. The host interprets the supplied book in batches; Python validates,
merges and attaches the Map. Read `runtime/kit_map_prep.py`'s workflow when doing
engineering; at the table use the returned request rather than inspecting code.
Check `map-status` and use its returned `start_command` when play-ready. Keep unfinished batches explicit: opening readiness does not mean the entire book is mapped. The [Module Map contract](rebuild/MODULE_MAP.md) defines its contents.

An accepted Map chooses its start from the Map and can support a host-narrated
opening without boxed read-aloud. The legacy opening-skim workflow is described
in [LANDING_CARD.md](LANDING_CARD.md); it is not a substitute for whole-book prep.
These paths still have known defects recorded in [current control](../PROJECT_CONTROL.md).

## Run a turn

Read [PLAY_CARD.md](PLAY_CARD.md) once. Put the player's exact words in an action
file and call `prepare --one-pass`. If it returns committed `spoken`, show it.
Otherwise use its returned context and shapes to write a decision/performance
object and call `complete` for that turn ID. Show only committed `spoken`.
Follow a rejection's repair instruction on the same turn; do not invent an outcome.

The engine owns rules, private knowledge and state. The host supplies Kit's
judgment, the NPC performance and narration. Nothing in the docs authorizes
replacing a failed command with an uncommitted game consequence.

Use `status` after a reset and follow `next_command`. Use `rehydrate` if the host
lost a pending packet. Table talk uses the table-talk path instead of PC action.
No paid model call or standalone `play` command is part of this workflow.

## Stop and return

Run `save --db kit.sqlite` and offer the player-safe ZIP it names. Never offer the
live database; it contains DM-only source and decisions. For Module Map games,
retain the returned `private_checkpoint` separately in the DM channel. It contains
the runtime and prepared adventure, including spoilers and source material.
On a new host use `start --save <player ZIP> --dm-checkpoint <private checkpoint>
--db <fresh db>`. The same host can find a matching checkpoint automatically.
If it is missing, recover it before continuing the same world. Legacy player-only
saves restart the room; a live runtime or matching checkpoint preserves continuity.
See [the save contract](architecture/PLAYER_SAVE.md). Synthetic checkpoint tests
do not establish whole-adventure or real-host play acceptance.
