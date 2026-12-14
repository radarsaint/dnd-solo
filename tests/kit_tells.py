"""Kit's second send when her moves played out (docs/rebuild/KIT_RULES_THE_TURN.md).

At the table a DM declares, sees the dice, and tells what happened. When Kit's declared acts
resolve into results she had not seen, complete hands them back (nothing
committed, the dice kept as they fell); she sends the same decision again with the results told.
This plays that second send through the real complete. It adds nothing to the runtime.
"""
import re

from runtime.kit_agent import PerformanceRejected


def complete_telling(bridge, turn_id, output):
    """complete(); if her moves played out into results she had not told, send again with them."""
    try:
        return bridge.complete(turn_id, output)
    except PerformanceRejected as shown:
        if not getattr(shown, 'untold', None):
            raise
        told = {**output['performance'], 'segments': list(output['performance']['segments']) + [
            {'speaker': 'Narrator', 'text': in_her_words(' '.join(shown.untold))}]}
        return bridge.complete(turn_id, {**output, 'performance': told})


def in_her_words(untold):
    """The results as she would tell them: the damage and totals, no dice notation (as her note asks)."""
    return re.sub(r'\b\d*d\d+(?:\s*[+-]\s*\d+)?\s*', 'extra ', untold)
