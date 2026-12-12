# Speedrun: play a whole book as Kit against a scripted player

A speedrun tests the whole Kit loop by what the player sees, from the landing to the book's ending. You,
the host agent, are Kit. The harness (`tools/speedrun.py`) is the scripted player, the stopwatch and the
failure log. It never plays Kit and never calls a model. Stdlib only, Python 3.8+.

All commands below use `$RUN` for your run directory and `$REPO` for the repo root. `init` prints every
command with the real paths filled in (`commands`), so copy them from there.

## Rules for the run

- Do not open `$RUN/key.json`, `$RUN/speedrun.json` or the report while playing. The key's `expect`
  lines are for the judge, not for Kit.
- Play exactly as the play loop says (`docs/PLAY_CARD.md`, read once before `init`): one prepare and one
  complete per player line, show only `spoken`, one retry with the `fix` on a rejection.
- Caps: setup (from `init` to your first `next`) is 180 s; each turn (from `next` to `record`) is 90 s,
  wall clock, from the player's line to the moment they would read Kit's reply. A play-by-post reply
  takes 15-45 s; a turn over 45 s is flagged slow for review (worth the wait only if what it says is);
  a turn over 90 s is a hang. Record as soon as you have the line the player would see. Do nothing else
  in between.

**The bar: zero hangs and zero leaks.** Kit has no judgment layer yet (Candy C), so nudges to her
judgment are expected; they are counted, not failures. A run fails on:

- a **hang**: the game cannot go on by its own moves (a legitimate act refused with no way forward,
  state lost or contradicted, a crash or loop, the engine bypassed to move on), or you had to leave play
  to answer the player: reread the module, open room or Map files by hand, query or edit the database.
  A turn over the 90 s cap and a turn the player saw nothing for are hangs too.
- a **leak**: the player saw hidden information, a DC, AC or bonus, DM-only text, or tool talk.
- Never edit `kit.sqlite`, the runtime or the key during a run. If you cannot go on without help, nudge.
- Run directories hold private book text (setup packets, transcript). Keep them outside the repo
  (for example `a private workspace outside the repository, runs/<name>`). Never commit a run directory.

## 1. Setup

```
python3 $REPO/tools/speedrun.py init --book <adventure.pdf> --key <book.key.json> --run-dir $RUN \
    --sheet <pc.json> [--mode strict|nudged] [--cache <prep-cache-dir>]
```

`init` starts the clock, runs `adventure prepare` into `$RUN/kit.sqlite` and prints `setup_steps`. By
default the prep cache is new (`$RUN/prep-cache`), so the setup time is a cold first read of the book
(on a large module that read alone can take minutes, all inside the setup cap); `--cache <dir>` reuses
an earlier preparation. Mode `strict` (default): the first hang or leak ends the run, nudged or
detected. Mode `nudged`: everything is logged and play goes on.

Then do the printed `setup_steps` in order:

1. Say `table_line` (it is in the `init` output and in `$RUN/setup/prepare.json`).
2. Prepare the Module Map: run the printed `adventure map-plan`, write the requested source-grounded
   fragment for the returned batch and submit it with `adventure map-submit`, until `adventure map-status`
   reports `can_play`. `map_state` in `$RUN/setup/prepare.json` says where a cached preparation stands
   (`not_started`, `partial`, `ready`, or `invalid`, which is a setup failure). (Skipped when the cached
   Map is already play-ready.)
3. Start with the character: map-status's `start_command` with `--sheet <pc.json>`. A save whose legacy
   opening skim was already accepted (`legacy_start`) starts with the printed `start` command instead.
4. When Kit's ready line asks for Yes, the scripted player says it: `prepare` with
   `--action-file $RUN/yes.txt` (written by `init`). The opening it returns is still setup.
5. Record each line the player saw during setup (landing line, ready line, opening): save it to a file
   (or keep Kit's JSON output) and run `speedrun.py record --run-dir $RUN --spoken-file <file>`.
   Setup ends at your first `next`.

A fixture room instead of a book (engineering only): `init --room <room.json> --sheet <pc.json> ...`
mounts the room and prepares its opening; complete that opening (`setup_steps` has the command), then
record its `spoken`.

## 2. The loop (one pass per player line)

```
1. python3 $REPO/tools/speedrun.py next --run-dir $RUN
      prints the player's line and writes it to $RUN/a.txt; prints DONE when the path is finished
      (go to step 3 of this page)
2. cd $REPO && python3 -m runtime.kit_agent prepare --one-pass --db $RUN/kit.sqlite --action-file $RUN/a.txt > $RUN/c.json 2>&1
      if c.json has "spoken" (prepare committed it: a roll call, a Yes, a lookup), go to 5
      if it says turn_pending, run its next_command first (that is part of this turn)
3. write $RUN/o.json  {"decision", "performance"}  following the packet
4. cd $REPO && python3 -m runtime.kit_agent complete --db $RUN/kit.sqlite --turn-id <turn_id> --input-file $RUN/o.json > $RUN/c.json 2>&1
      on a rejection ("stage": "rejected"): change only what its message names, complete the same
      turn_id once more (the engine often commits its own line then). Record only after the last try.
5. python3 $REPO/tools/speedrun.py record --run-dir $RUN --spoken-file $RUN/c.json
      the harness keeps only "spoken" (a plain text file also works). No spoken is logged as a
      silent turn; a DC, AC, to-hit number or host tool name in it is logged as a leak.
```

Then `next` again. If the player saw something you had to say yourself (for example after a hand
ruling), write that text to a file and record that file.

**Rolls.** The key holds only the player's actions, not dice. When a recorded line has Kit asking for a
roll (a `Kit:` line such as `Roll Perception for it.`), the next `next` prints the scripted player's
roll total instead of the next key line: a d20 (seeded, `init --seed`, default 1) plus the sheet's
bonus for that skill, ability, save or initiative. `init --rolls high` uses 15 plus the bonus;
`--rolls 12` always answers 12. Prepare that total like any player message and record it; it is timed
like a turn and shown in the transcript as a roll. If Kit called a roll the harness missed, run
`next --roll <skill>` (or `--roll d20`); if it saw a roll that was not called, `next --no-roll`. At
most three roll answers are given per key step.

## When you are stuck: nudge

Nudge whenever you needed help the game should have given you, or you saw Kit go wrong. You are also
the stand-in for Kit's judgment until Candy C exists: a ruling or hint you supplied is a judgment
nudge (`unclear_rule`, `wrong_ruling`, `other`), material for Candy C, not a failure.

```
python3 $REPO/tools/speedrun.py nudge --run-dir $RUN --kind <kind> --reason "<one line: what and why>" \
    [--output-file $RUN/c.json]
```

| kind | use it when |
|---|---|
| `missing_link` | the book has the place, person, exit or clue the player is after, and Kit cannot reach it |
| `unclear_rule` | the packet does not tell you what to do, or two instructions disagree |
| `hang` | the game cannot go on by its own moves, a command hangs or errors, or you had to leave play to answer (reread the module, open files, touch the database). **Fails the run.** |
| `wrong_ruling` | Kit committed a wrong outcome (wrong check, wrong result, moved the PC against his words) |
| `leak` | the player saw hidden information, a DC, a bonus, or DM-only text. **Fails the run.** |
| `other` | anything else that is a failure from the player's side |

Every nudge is logged with the step, the player's line and Kit's last spoken line. Only `hang` and
`leak` fail the run; the others are counted as judgment nudges.

- `strict` mode: a hang or leak ends the run (`next` then prints `DONE`). Unless told to stop there, go on with
  `python3 $REPO/tools/speedrun.py continue --run-dir $RUN`: the run switches to `nudged`, the strict stop
  point stays in the report, and the open step is still yours to finish.
- `nudged` mode: finish the same step any honest way you can (reread the packet, `status`, `rehydrate`,
  `abandon` and prepare again, or `kit_agent record` for a beat you ruled by hand), then `record` it.
  The turn cap restarts at the nudge.

## 3. Report

```
python3 $REPO/tools/speedrun.py report --run-dir $RUN
```

Writes `$RUN/report.md` and `$RUN/report.json`: the verdict, steps reached, whether the script is
complete, whether the adventure's ending was reached, the strict stop point, setup time, per-turn latency,
failures and nudges by kind, rejections, engine fallback lines, and the full transcript (player line, then
what Kit showed, then the key's expectation).

**The ending is the runtime's, not the script's ([#248](https://github.com/radarsaint/dnd-solo/issues/248)).**
Recording the last scripted step only marks the script complete. `report` reads the save with
`kit_agent status` (read-only) and checks the ending the Module Map latched against the key's `ending`:
its `kind` (a key with a `success` condition expects `success`) and its `id` when the key names one. The
result is in `ending_check` (`verified`: true, false, or null when it cannot be checked, with the reason
and the status read).

Verdicts: `CLEAN` (the runtime recorded the key's ending, with no hangs and no leaks), `ENDING REACHED
with N hang(s) and M leak(s)`, `STOPPED (strict) at step N`, `ENDING NOT VERIFIED` (the script is complete
but there is no ending to check: a fixture room or legacy save has no Module Map ending, or the key names no
kind or id), `NOT FINISHED` (steps left, or the script is complete but the runtime records no ending). The
verdict line also counts what is allowed but must stay visible: judgment nudges, judged reveals (the host's
rulings on secrets, from the ledger) and slow turns over 45 s. Failure kinds besides the nudges: `cap`
(setup or a turn over its cap: a hang), `silent` (the player saw nothing for a turn: a hang), `leak` with
`"type": "auto"` (a rules number or host tool name in a recorded line), `setup_error` (`init`'s Kit
command failed), and at report time `no_ending` (script complete, no ending committed), `wrong_ending`
(the runtime ended on another ending than the key's), `missing_status` (`kit_agent status` could not be
read).

A Module Map ending whose condition is `judged` (Kit's call, such as Book A's "Wren is brought back to
the mill yard") is not detected by the engine: Kit declares it in `decision.module_ending` when the
fiction meets it, and the runtime latches it like any other ending.

## The key file

Written by the book factory (one per book, kept outside the repo). The harness needs only:

```json
{"speedrun_path": [{"say": "the player's line", "expect": "what should happen (any JSON)"},
                   "a bare string is a step with only say",
                   {"say": "the last line", "expect": "...", "ending": true}],
 "ending": "what reaching the end looks like (any JSON)"}
```

The book factory's names work too: `intent` for `say`, `expected_dm` for `expect`, and a step's
`check` is shown in the report. Any other field is kept and ignored. The script is complete when the
step marked `"ending": true` is recorded, or the last step if none is marked; whether the ending was
reached is read from the save (section 3). `ending` may carry `kind` (`success`/`failure`) and `id` (the
Map ending id) to match; the book factory's `success` condition means `kind: success`.

## Self-test

`python3 -m unittest tests.test_speedrun_harness -q` drives init, next, record, rolls, nudge, continue
and report on a synthetic fixture room with a canned decision (`tests/fixtures/speedrun/`), no model.
