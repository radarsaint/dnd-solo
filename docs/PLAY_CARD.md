# Play card

Read once at mount; never reread docs in play. Current book preparation: `docs/HOST_GUIDE.md`; `docs/LANDING_CARD.md` is the legacy opening reference. Rules: the packet's `instructions`.

## Checks

Map the player's intent to one skill. You pick it; never ask which, never say a DC. Anything hidden that is looked or listened for is Perception.

Athletics: climbing, jumping · Acrobatics: balancing, tumbling · Sleight of Hand: picking pockets, palming · Stealth: hiding, sneaking · Animal Handling: calming or reading an animal · Medicine: wounds, illness · Survival: tracking, navigation · Perception: noticing, spotting · Insight: reading a person's intent · Intimidation: threats, coercion · Deception: lying, bluffing · Persuasion: convincing, bargaining · Religion: gods, rites · Arcana: magic, spells · Nature: terrain, weather · History: past events, places · Investigation (fallback): deducing from clues or searching objects

## Rhythm

Patter never adds a round trip. A check ask is one line: `Feet or the door? Either way, roll me Perception.` Their next message is the answer and the roll (`The door. 14.`); `prepare` commits the prepared outcome and returns `spoken`.

## Turns

1. Player's words to `a.txt`; `python3 -m runtime.kit_agent prepare --one-pass --db kit.sqlite --action-file a.txt` (add `--table-talk` when they talk to you, not the room).
2. If it returns `spoken`, show it and stop (a bare `Yes.` on the waiting opening does this).
3. Else write `o.json`; `python3 -m runtime.kit_agent complete --db kit.sqlite --turn-id <turn_id> --input-file o.json`; show only `spoken`. Read any `notes`; they are advice.

Decision fields are optional subject to the packet's instructions. These are illustrative decision/performance shapes, not standalone complete submissions. Add the packet's actual `manifest` echo (`session` and `room` hashes) and obey the current turn constraints; use `rehydrate` when the packet is missing.

```json
{"decision": {}, "performance": {"segments": [{"speaker": "Narrator", "text": "Cold air moves through the place, and the light is poor."}, {"speaker": "Kit", "text": "Where do you look first?"}]}}
```

```json
{"decision": {"roll_call": {"skill": "perception"}}, "performance": {"segments": [{"speaker": "Kit", "text": "Where are you looking? Either way, roll me Perception."}]}}
```

On a rejection, change what `Fix:` names and complete the same `turn_id` once.

## One message

Tools first, then one message: `spoken`. No tool talk or bookkeeping. `player_move` in the packet is the engine's read of the move; send your own only if it read wrong.
