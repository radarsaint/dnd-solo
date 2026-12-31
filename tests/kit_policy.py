"""Test helper: validator probes that submit a rejected performance and expect it to raise.

Since Brendon's 2026-10-14 plan (step 2b), a rejected narration commits the engine's own
public_event sentence instead (kit_agent.ENGINE_LINE_AFTER_REJECTIONS, default 1), so through
the bridge nothing raises. A test that probes WHAT a validator rejects runs with that cap out of
reach, so the rejection still surfaces as an exception and nothing about the validator is
loosened. The engine-line policy itself is tested in test_kit_open_ask."""
from unittest import mock

from runtime import kit_agent


def rejections_raise(test):
    return mock.patch.object(kit_agent, 'ENGINE_LINE_AFTER_REJECTIONS', 10 ** 6)(test)


def notes_of(result):
    """The advice notes of an accepted call: a result dict's ``notes``, or a list of notes."""
    if isinstance(result, dict):
        return list(result.get('notes') or result.get('soft_warnings') or [])
    return list(result or [])


def assert_advised(test, pattern, result):
    """Style is advice: the call was accepted and a note names the miss."""
    test.assertRegex(' | '.join(map(str, notes_of(result))), pattern)
    return result


def decision_notes(runtime, turn_id, plan):
    """Run every decision check on a pending turn without fixing the plan; returns the notes."""
    body = runtime.pending_kit_turn(turn_id)['body']
    state = runtime.load()[1]
    return kit_agent.check_decision(runtime, plan, kit_agent.kit_memory(runtime, state, body['action'], True), body)


# A narration that states rules no runtime procedure backs: a mechanics miss, refused with one
# retry (style misses are only notes now). Machinery tests use it as their rejected performance.
RULES_MISS = {'segments': [{'speaker': 'Narrator', 'text': 'The rules are simple: highest card takes the pot.'}]}
# A decision the engine refuses: a roll call no die can be rolled for (decision.roll_call, a door).
# (Advantage from an item the tools read as not held was the sample; since the Kit-first loop that
# is the tools' reading, a note, and her call stands.)
MALFORMED_ROLL_CALL = {'skill': 'perception', 'mode': 'sideways', 'cause': {'kind': 'item', 'ref': 'brass spyglass'}}
