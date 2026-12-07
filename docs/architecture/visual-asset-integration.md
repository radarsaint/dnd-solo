# Visual Asset Integration

This document records the September 2026 visual-asset indexing pass and the accepted authority and reveal boundaries. The manifests and importer remain in Git; private pack availability, hydration and reveal-render completeness are separate matters. Ordinary development and whole-book preparation do not require this Mad Mage-specific pack.

## Architectural decision

Maps and ordinary artwork are related presentation resources, but they are not one authority system.

- `assets/maps/index.json` owns stable map identity and the DM/player map pairing used by the runtime.
- `assets/art/index.json` owns level/scene art and entity-reference art.
- `assets/handouts/index.json` owns reveal-gated handout sheets.
- published adventure text owns room contents, creatures, traps, objects, scripted conditions, and keyed facts.
- current runtime state owns changes caused by play.

Do not collapse those responsibilities together.

## What the project pass established

The completed project-library pass:

1. sorted canonical map files into numbered-level and Skullport collections;
2. preserved separate DM and player variants;
3. indexed one DM/player pair for every numbered level, Levels 1–23;
4. indexed three additional DM/player pairs for Skullport;
5. separated level/scene art from creature/NPC reference art;
6. separated handout/deck sheets from ordinary illustrations;
7. normalized obvious filename typos at the persistent destination without altering image content;
8. established stable reveal rules so uploaded art cannot leak hidden information;
9. bound each numbered level to a stable visual key in the project runtime;
10. identified the reveal/render pipeline as the next unfinished visual-system task.

## Repository layout

```text
assets/
├── maps/
│   ├── index.json
│   ├── levels/
│   └── skullport/
├── art/
│   ├── index.json
│   ├── levels/
│   └── creatures/
└── handouts/
    └── index.json
```

The manifests are the durable representation of the indexing work. Binary asset migration may happen independently, but it must preserve the stable IDs, roles, DM/player distinction, and repo-relative paths defined here.

## Indexed inventory (manifest entries, not public binary availability)

- 52 map files: 23 numbered-level DM/player pairs plus 3 Skullport DM/player pairs.
- 25 level/scene art files.
- 8 creature/NPC reference-art files.
- 2 handout/deck sheets.
- Level-specific scene art for Levels 20–23 is still pending additional uploads; their canonical map bindings are already complete.

## Map authority

### DM map

The DM map is private runtime topology and is authoritative for original spatial geometry:

- room placement;
- boundaries;
- adjacency;
- corridors;
- doors;
- secret passages;
- stairs;
- shafts;
- mapped gates;
- vertical relationships;
- printed scale.

When a canonical DM map exists, the runtime must not improvise a replacement layout.

### Player map

The player map is a presentation base, not the player's knowledge ledger.

An unlabeled player map can still contain unreached rooms or hidden geometry. Therefore player-map presentation must be gated by current knowledge/spatial state.

The eventual map renderer should derive visible topology from the player's reveal graph rather than simply displaying the complete player-map image.

## Division of factual authority

When visual assets, adventure source, and live state interact:

- **DM map:** original geometry.
- **Keyed adventure text:** room contents, creatures, traps, objects, encounter rules, scripted conditions.
- **Current campaign/spatial state:** physical changes produced by play.
- **Campaign/level behavior layer:** why the scene matters, active plans, reactions, consequences.
- **Visual manifests:** asset identity, path, semantic role, and reveal policy.

Artwork never creates canon by itself.

## Runtime resolution

For a location:

1. identify the level or hub from runtime state;
2. resolve its canonical map entry from `assets/maps/index.json`;
3. use the DM map for private geometry;
4. use the keyed source text for the contents of the active keyed area;
5. apply recorded spatial/campaign changes;
6. present only player-known topology.

For scene or level art:

1. resolve the current level;
2. inspect `assets/art/index.json`;
3. determine whether the depicted subject is legitimately perceivable;
4. reject any image that would reveal hidden information.

For creature/NPC art:

1. establish identity from source/state;
2. resolve the entity ID;
3. reveal only after legitimate encounter or knowledge.

For handouts:

1. establish the exact source/state reveal trigger;
2. determine whether one component or the entire sheet was earned;
3. reveal only the earned information.

## Extending the system

### New level art

Keep the binary in the authorized private pack, hydrate locally to `assets/art/levels/`, append a stable manifest entry, and preserve reveal gating. Do not commit licensed image bytes.

### New creature/NPC art

Keep the binary in the authorized private pack, hydrate locally to `assets/art/creatures/`, assign a stable entity ID, and index it by identity rather than presumed level.

### New handouts

Keep the binary in the authorized private pack, hydrate locally to `assets/handouts/`, define its reveal rule, and state whether the asset is atomic or a composite sheet.

### New or replacement maps

Map changes require more care because geometry is authoritative. Update the authorized private DM/player pair, hydrate its manifest paths locally, verify level/region identity, and update `assets/maps/index.json` without silently changing current campaign state.

## Do not redo this work

Future runtime work should assume these decisions are already made unless a source file proves otherwise:

- map variants are DM/player paired;
- all Levels 1–23 and all three Skullport regions have deterministic map identities;
- art is separated into level-scene and entity-reference roles;
- handouts have their own reveal-gated manifest;
- player maps are knowledge-gated;
- artwork is subordinate to source and current state;
- a second independent visual registry should not be created.

The original visual-system proposal was presentation: masking/cropping player maps to known topology and extracting individual cards/runes from composite sheets without leaking unrevealed information. This remains a reveal-safety requirement, not an automatic development priority; consult [current control](../../PROJECT_CONTROL.md).


## Generated campaign art

Newly generated art is governed by [`KIT_VISUAL_STYLE_SPEC.md`](KIT_VISUAL_STYLE_SPEC.md).

The two systems have different jobs:

- this document governs visual asset identity, authority, lookup, and reveal safety;
- the visual-style specification governs how newly generated art should look and how Brendon's house style is applied.

When Kit is asked for art during play, existing canonical art should be resolved first when appropriate. If new art is generated, it must use only player-safe facts, inherit Brendon's house visual language by default, and remain subordinate to source and current state. A generated image does not create canon by itself.

## Private binary asset pack

The September indexing pass packaged the visual bytes privately rather than committing them to the public repository. The recorded pack identity below is historical provenance, not evidence that this host has access to the archive today.

Private project-library asset pack:

`/Dnd solo/Private Asset Packs/dnd-solo-private-visual-assets.zip`

The pack contains all 87 currently indexed image files at the exact repo-relative paths referenced by the manifests, plus `SHA256SUMS.txt`. The archive SHA-256 is:

`d9cc62b2fba15c73b575a0903c6eb7866152ea3db9e99a31c0777263ca77b9ff`

Hydrate a checkout with:

```bash
python scripts/import_visual_assets.py /path/to/dnd-solo-private-visual-assets.zip
```

The importer verifies every file before copying it. The binary target directories are gitignored because this repository is public and the source visuals are licensed campaign material. Runtime code still sees the same repo-relative paths after hydration, so this does not change the map/art lookup contract.
