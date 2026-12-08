# Adventure ingestion (architecture 1: index once, compile just in time)

**Scope:** structural source indexing and room compilation primitives, including raw PDFs. The normal host route now prepares a whole-book Module Map; the opening-skim route below is retained as legacy reference. Code: `runtime/kit_adventure.py`,
`runtime/kit_pdf.py` (stdlib text layer), a loader hook in `runtime/kit_rooms.load_link`, readiness
in `runtime/kit_lifecycle.status`. Tests: `tests/test_kit_adventure.py` (text corpus
`tests/fixtures/adventures/lantern_ferry.txt`) and `tests/test_kit_adventure_pdf.py` (synthetic PDFs
generated in the test: two columns, read-aloud boxes, a stat block, keyed rooms, a scan). No
published adventure text is in this repo.

For current whole-book host preparation, use [HOST_GUIDE.md](../HOST_GUIDE.md) and the [Module Map contract](../rebuild/MODULE_MAP.md). The opening-skim and just-in-time paths below are legacy implementation reference, not the default whole-book workflow.

## Legacy host commands (not the default preparation route)

### Interpretation authority

Source quotations attest where text came from; they do not authorize discovery.
Legacy situation readings may reduce initial compiler visibility, but cannot expose
private facts or hidden actors. Explicit discovery events and actor outcomes remain
authoritative. Initial compiler fact seeds are tracked separately; old snapshots
without that provenance retain their known facts conservatively. Reinterpretation
after a played turn requires explicit reconciliation rather than resetting outcomes.

Exact actor IDs take precedence over name/group matching. An individual identity or
statistics correction with multiple possible actors is refused. Every newly read
addition remains a private `PROPOSED` candidate, outside the actor/speaker/combat
inventory. Quotation wording never automatically admits a person. The private
result lists proposals; its ordinary next command still continues preparation.

After independently reconciling actual local presence, identity, visibility and
statistics against the pinned source, the DM host may deliberately select
`admit-source-actors --db <db> --actor <id>` (repeat `--actor` for selected IDs).
This optional operation records a separate source-backed host-adoption event,
checks source identity, refuses pending turns or already narrated/played scenes,
and persists admitted IDs. It is not a quotation entailment verifier, an automatic
admit-all step, or permission to move remote/depicted people into the encounter.
Existing actors should be corrected by their exact IDs instead of duplicated under
aliases. Old accepted snapshots retain their previously admitted inventory without
being reclassified through new heuristics. The normal Module Map route uses its
own structured source/location contract and does not need this legacy operation.
The normal Map route continues to bypass legacy situation reading and opening actor
pruning; its authored hidden actors still require committed discovery to become public.

The earlier route used one ingest step, then the host skimmed. `ingest` reads the PDF (or pasted text) and writes the index.
It does not choose the opening. The host reads the first pages and returns one JSON object
to `adventure skim`. Python checks that the quote is a contiguous substring of that page
window, and refuses a tip, a secret, a DC, or a paraphrase. A refusal offers the early
titles from that window. It does not open the next section. `Yes.` speaks the validated
burst. `Go on` speaks the next chunk of the same span. Labels run later, during patter,
for the middle of the book. `status` prints `next_command`; run it when the player says begin.

```sh
python3 -m runtime.kit_agent ingest adventure.pdf --db kit.sqlite
python3 -m runtime.kit_agent status --db kit.sqlite          # next_command is start --room of the first scene
# pasted text, or a PDF the built-in reader cannot read:
python3 -m runtime.kit_agent adventure import  --db kit.sqlite --text-file adventure.txt
python3 -m runtime.kit_agent adventure compile --db kit.sqlite --location 1                 # deterministic
python3 -m runtime.kit_agent adventure compile --db kit.sqlite --location 1 --draft-file d.json  # host-model draft, validated
python3 -m runtime.kit_agent adventure status  --db kit.sqlite
```

`ingest` reports `ingest_ms`, `first_scene_ms`, `source_bytes`, `index_bytes`, and
`first_scene_bytes`. It compiles only the opening location. The next scene compiles when
play reaches it (the loader hook), and that compile's `scene_ms` / `scene_bytes` land in
the provenance sidecar. No host step between rooms.

## Module Map (the book's world, attached once)

A Module Map (`docs/rebuild/MODULE_MAP.md`) says, once per book, who is where, what they want and
know, what sets them off, which clues open which ways, the clocks, and how the book ends. Attach it
to a prepared book and every room compiled from then on carries it (`runtime/kit_module_map.py`):

```sh
python3 -m runtime.kit_agent adventure map --db kit.sqlite --module-map map.json
# or with the preparation step itself:
python3 -m runtime.kit_agent adventure ingest --db kit.sqlite --text-file adventure.txt --module-map map.json
```

The Map is checked against the pinned source (schema, every quote at its offset, every reference, every
location projects and mounts) and kept at `<db>.adventure/module_map.json`, beside `source.txt` and
`index.json`; rooms already compiled are overlaid. A Map pinned to another `book.source_sha256` is not
used. In a Map room world response is on without `--world-response`, the per-room situation reading is
skipped, the agenda, attitudes, learned claims and travelling threads follow the player between rooms
(`state['book']`), and `status` reports `module: complete` once a book ending's condition holds.

## PDF text layer

`runtime/kit_pdf.py` is stdlib only. It inflates Flate streams, reads text with positions
(`Tm` / `Td` / `Tj` / `TJ`), puts a two-column page back in reading order (left column, then
right), drops a running header, footer, or page number, and prefixes a line inside a vector
box with `> ` so the compiler treats it as read-aloud. A page-sized frame is not a box.
UTF-16 hex strings and a font's ToUnicode CMap (`bfchar` / `bfrange`) are applied. Keyed
locations stay headings on their own line (`A1. Gatehouse`, `12. Ash Court`, `Area 3: Well
Shaft`); a table row stays one line.

`pdftotext -layout` and `pypdf` run only when the built-in reader cannot read the encoding,
and only if the host has them (`--reader stdlib` never calls them). Layout padding is not
counted against the letter ratio (non-space characters only), so `--reader pdftotext` can
ingest a padded page. A PDF with no text operators is refused: `this PDF has no text layer`.
A file that has `Tj`/`TJ` (including inside an object stream) is never called a scan. The
reader follows the xref, including xref streams and `ObjStm`. There is no OCR.

Keyed numbers are reused across sites. A **PART** heading names the site (`Part 1: The
Trail` → `trail-1`). A bare integer is kept only when no PART is known (a single-chapter
book stays `1`, `2`, `3`). A letter-spaced fake chapter (`F o llo wi n g`) is not a site.
A reference to "area 4" stays inside the site that said it. The start is the first keyed
area of part 1 / chapter 1 / the introduction. A contents line (`4. North Watch .... 5`)
is not a room and is not the adventure title. A running header repeated at the edge of
later pages is one chapter, not one per page.

Glyphs in one `TJ` array are one word until a kerning gap exceeds about a sixth of the
font size. A ToUnicode CMap is applied and cached per font. If the stdlib text is mostly
single-letter tokens and the host has `pdftotext`, that output is used instead. Image
XObjects are not inflated. The first scene must have at least one player-visible
read-aloud fact; the opening is never the stub "The newcomer arrives" when that text exists.
A stat block is stored only when it parses to AC, hit points, and an attack. `Appendix` is
not a creature.

Read-aloud is a `> ` line, a vector box, an italic sentence, an indented block under the
location heading, or the paragraph after a "read or paraphrase" cue. A bare "Yes." or
"begin" while the opening is pending commits that opening from this player-visible text.

## Likely misfires

1. A font with no ToUnicode map (or a Type3 / predictor stream) comes out garbled. Ingest
   refuses it rather than compiling nonsense. Paste the text, or use a host that has
   `pdftotext` / `pypdf`.
2. Three or more columns, or a sidebar that does not share one repeated x, can still put a
   sentence in the wrong location. Two columns with a repeated right-hand start are the
   case this reader is built for.
3. Read-aloud that is not italic, not indented under the heading, not in a vector box, and
   not under a "read or paraphrase" cue stays hidden, so the opening has nothing
   player-visible. A box or an italic sentence around a secret would show it. A rectangle
   bigger than about a third of the page is ignored.

## Private storage

Everything lives next to the save in `<db>.adventure/` (`source.txt`, `index.json`,
`rooms/<key>.json` and `rooms/<key>.provenance.json`). `*.adventure/` is git-ignored. The source
is never committed and never enters the per-turn packet: a compiled room is an ordinary room
file, so the packet is exactly as large as for any hand-written room (and capped by
`kit_rooms.DM_ONLY_ROOM_MAX_BYTES` the same way).

## Text the host supplies

Plain UTF-8, or a PDF (`ingest <file>`). Page breaks as form feeds (`\f`). Boxed read-aloud lines
prefixed `> ` (the PDF reader adds that prefix for a vector box). Keyed locations as headings on
their own line: `1. Ferry Landing`, `12. Ash Court`, `Area 3: Cellar`, `A1. Gatehouse`. A scanned
PDF is refused; paste the text and pass `--text-file`.

## What is deterministic, what is model-assisted

| Step | Who | Checked by |
|---|---|---|
| Index: chapters, keyed locations + offsets + pages, NPC mentions, stat-block refs, connections, map pages | runtime (regex, deterministic) | tests |
| Compile a location to a room draft | runtime by default; optionally the host model fills a draft | **runtime `validate`** in both cases |
| Pre-compile neighbours | runtime, after `compile` (not after `ingest`; the opening stays one scene) | |
| Compile on arrival when not cached | runtime, via the `room_link.adventure` hook in the loader | |

`validate` refuses: any area, exit or fact with no `{quote, offset}` provenance; a quote that is
not verbatim in that location's own span; a visible fact quoting DM-only (non read-aloud) text;
a fact whose text uses words its quote does not; an exit quoting no connection the source states;
an unsourced or misquoted creature stat (see Combatants); and anything the room loader itself refuses.

## Precedence

1. The adventure's own text (the location span; read-aloud is the only player-visible source).
2. The adventure's own stat blocks (`Armor Class` blocks found by the index).
3. SRD 5.1 (`runtime/srd_creatures.py`).
4. Ask the player (`ask_player` in the compile report). Never invent.

Secret connections (`secret|hidden|concealed` in the stating sentence) compile to `secret: true`
exits: the PC cannot use one until play reveals it.

## Combatants

A creature becomes an engine actor (`actors.<key>` with `stat_block`) only when the location puts it
there: a count or article before its name ("two bandits", "a reed lurker") or a "(see ...)" after it.
A passing mention ("someone called the Lantern Wight") is not a combatant.

* **Book stat block:** parsed into the inline engine shape `{ac, hp, attacks: [{name, to_hit, damage, type}]}`.
  Each of `ac`, `hp` and each attack carries the quote it came from (`Armor Class 13`, the attack line).
  Initiative, grapple and saves keep the engine defaults; nothing is guessed.
* **SRD 5.1:** `{"srd": name}` from `runtime/srd_creatures.py`.
* **Otherwise `ask_player`:** no actor; the creature stays a hidden fact.

The validator refuses an actor with no presence quote in the location, an inline stat whose quote is not in
that creature's book stat block or does not state the number, any extra stat field, or an SRD name the
runtime does not ship. Stats are dm-only: the player never sees AC, hit points or bonuses.

**Visibility.** A creature is player-visible only when the location's read-aloud text names it.
Otherwise it compiles `status: "hidden"`, `visible: false` (dm_only and nowhere else) and is woken
only by a room trigger, the existing reveal path. When the book ties it to something in the room
("they attack anyone who touches the ledger") the trigger is `disturb` on that fact, which gains
`handling.nouns` quoting the same sentence; otherwise it is `enter` on the area, so the creature
shows itself (and the fight starts) on arrival. The trigger is sourced to the creature's sentence.

Partial or unsupported: Multiattack (every listed attack is given to the engine, which uses its own
attack order), Recharge abilities, Spellcasting, legendary actions, saving-throw riders on attacks,
resistances, speeds, and damage dice (the average is used). Each is flagged on compile.

## Readiness levels (`status.adventure.adventure_readiness`)

* `source_available`: imported and indexed, nothing compiled.
* `location_executable`: at least one location compiled.
* `campaign_playable`: the mounted room is a compiled location and every location it connects to is
  compiled (the next move is executable).

## What the room format could not express (open question)

From the synthetic corpus alone: a bell that summons help without the book naming who
(loader alarm warning, carried as a flag); conditional text ("they attack anyone who touches the
ledger") as triggers; treasure as resources; sub-areas inside one keyed location; map-only layout.
Whether the format can express arbitrary published adventures is **not yet known**.
