# Compute router — engine classification

`runtime/kit_router.py` classifies turns deterministically from known state. The current integration is in `runtime/kit_agent.py`; regressions are in `tests/test_kit_compute_router.py` and `tests/test_kit_router_idioms.py`.

| Tier | Current routing |
| --- | --- |
| Consequential | Opening, due held description or story/thread pressure, active combat, non-quiet state changes, or an important NPC among available speakers. |
| Normal | A non-routine action kind, a possible declared act, or an available speaker, absent a consequential cue. |
| Routine | No higher-priority cue; the pending-check and beat event types are quiet on their own. |

Speech through a threshold can make an audible NPC an available speaker; quiet observation does not itself address the NPC. Consult the router and bridge tests for exact predicates.

**One contract, not three prompts.** The classification is retained in the pending turn's `body['compute']`. The current slim host packet does not expose the old tier-specific `compute` request or require a larger decision on consequential turns. See [runtime/kit_decision.py](../../runtime/kit_decision.py) and the bridge regressions. The engine fills omitted neutral bookkeeping according to the active contract; the host still owns judgment and performance subject to rules and knowledge boundaries. The router does not select a model or change its reasoning effort.

[Original PR4 plan and packet description (historical)](https://github.com/radarsaint/dnd-solo/blob/82ac648503102bb428563ce8b0ac55c1f02d96aa/docs/architecture/COMPUTE_ROUTER.md). Its older mandatory decision fields and packet sizes are not live host instructions.
