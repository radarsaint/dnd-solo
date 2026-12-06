# Repository map

This is a navigation index, not a new authority or work queue. Start at [README](../README.md). For development use [CONTRIBUTING](../CONTRIBUTING.md), [COORDINATION](../COORDINATION.md) and [PROJECT_CONTROL](../PROJECT_CONTROL.md); for hosting use [LOAD_KIT](../LOAD_KIT.md) and [HOST_GUIDE](HOST_GUIDE.md). Live code, tests and source evidence establish implemented behavior. KRABS and accepted decisions establish product requirements.

## Tracked-file responsibility

| Location | Classification and purpose |
| --- | --- |
| Root guides (AGENTS routes tasks; HOST_INSTRUCTIONS is host-only), .editorconfig, .gitattributes, .gitignore, VERSION, requirements.txt | Active entry points, repository configuration, version and optional dependency declarations. PROJECT_BOOTSTRAP is a compatibility pointer to CONTRIBUTING. CHANGELOG is dated history; KIT_PORTABLE is generated. |
| .github/ | Active PR template and CI/publication configuration. |
| coordination/ | Active capability/authority and semantic cursor; CONTEXT_CHANGELOG is historical; HANDOFF_TEMPLATE is optional continuation reference. |
| runtime/ | Active executable implementation and data; validate claims against actual code/tests. |
| rooms/ | Existing room data; not evidence of complete published-adventure coverage. |
| assets/ | Active indexes; external licensed binaries are not included. |
| docs/ top-level | HOST_GUIDE, PLAY_CARD, CUSTOM_GPT_SETUP and LANDING_CARD are host instructions. LANDING_CARD is returned during adventure preparation and contains a separately identified legacy opening-skim path; PROJECT_UNDERSTANDING is durable semantic context; KIT_PROJECT_START_HERE is attachment routing; other top-level behavior references are engineering references, not universal instructions or work assignments. Completed repair reports are in `docs/history/`. |
| docs/architecture/ and docs/decisions/ | KRABS and accepted ADRs are design authority. Other specifications and dated plans are implementation/design references; versioned change records and retired-path pointers are historical. |
| docs/personality/ and docs/voice/ | dm-personality-core, kit-taste and live voice Markdown are runtime inputs; Mad Mage addendum is campaign-specific; other personality documents are research/development/history. |
| docs/rebuild/ | MODULE_MAP is the design contract; its compatibility checker calls the actual runtime validator and uses the tested examples under tests/fixtures/module_map; HANDOFF and GITHUB_RECOVERY are historical evidence. |
| docs/campaign/ | Campaign-specific design/reference, DM-only; not generic runtime requirements. |
| docs/audits/, docs/history/, docs/playtests/, docs/collab/, docs/data/ | Historical evidence, superseded instructions and archived provenance; not live queues. Discord collection/setup experiment retired to Git history; current archive research lives in BFDM. |
| docs/latency/, docs/testing/ | Engineering procedures and measurement references. |
| scripts/ | Engineering tooling; see [script usage](../scripts/README_FOR_GPT.md). kit_host is also used for distribution. cold_start_block and play_loop_block are canonical mirror sources; generated portable file is checked by build_kit_portable. |
| tools/ | Engineering harnesses, generators and demonstrations; verify current interfaces before using. |
| tests/ | Tests, fixtures, test scenarios and historical playtest evidence. Runtime fixture exceptions are identified in START_HERE. Original synthetic books/keys are test data, not private licensed books. |
| state/ | Historical/reference material; not live mutable runtime state or a second task queue. |

These classifications describe tracked path families, not a fixed file count; they are not a claim that every implementation has been re-certified. Keep files at stable paths unless a bounded change updates their consumers. Use Git history for old versions rather than creating duplicate operational guidance. Do not put personal saves, licensed adventures, private research archives, tokens or mutable databases in Git.

## Keep references current

A guide that describes an earlier implementation must identify the relevant version or point to current code. Resolve relative Markdown links when moving files. Source snapshots describe their pinned commit; the latest successful published release may be behind main. Use the owning issue/PR for continuation and the semantic cursor only for reviewed changes in project understanding.
