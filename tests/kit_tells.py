"""Kit's second send when her moves played out (docs/rebuild/KIT_RULES_THE_TURN.md).

At the table a DM declares, sees the dice, and tells what happened. When Kit's declared acts
resolve into results she had not seen, complete hands them back (nothing
committed, the dice kept as they fell); she sends the same decision again with the results told.
This plays that second send through the real complete. It adds nothing to the runtime.
"""
import re

from runtime.kit_agent import PerformanceRejected


def complete_telling(bridge, turn_id, output, sent=None):
    """complete(); if her moves played out into results she had not told, send again with them.
    `sent`, a list, receives the output that was last sent (what a replay must repeat)."""
    sent = sent if sent is not None else []
    sent.append(output)
    try:
        return bridge.complete(turn_id, output)
    except PerformanceRejected as shown:
        if not getattr(shown, 'untold', None):
            raise
        told = {**output['performance'], 'segments': list(output['performance']['segments']) + [
            {'speaker': 'Narrator', 'text': in_her_words(' '.join(shown.untold))}]}
        sent.append({**output, 'performance': told})
        return bridge.complete(turn_id, sent[-1])


def in_her_words(untold):
    """The results as she would tell them: the damage and totals, no dice notation (as her note asks),
    and never deciding what the player character thinks or feels (the engine's own line may)."""
    told = re.sub(r'\b\d*d\d+(?:\s*[+-]\s*\d+)?\s*', 'extra ', untold)
    return re.sub(r'\bYou (think|feel|decide) back on\b', 'Back come', told)


def kit_calls_the_roll(bridge, prepared, skill=None):
    """Kit's turn on a knowledge question beyond the character's background: she calls the roll
    herself (roll_call) in her own line. The engine no longer calls it for her (2026-12-14)."""
    from test_kit_agent import RecordingModel
    read = None
    for line in prepared.get('first_try') or ():
        found = re.search(r'A ([A-Z][a-z]+(?: [A-Z][a-z]+)?) check is the book', line)
        if found:
            read = found.group(1)
    skill = skill or (read or '').casefold().replace(' ', '_')
    assert skill, 'her card names no knowledge check: %r' % (prepared.get('first_try'),)
    plan = RecordingModel().plan(prepared['input']['private'])
    plan.update(move='ruling', focus_actor='none', table_presence='present', turn_mode='meta')
    plan['improv_read'].update(actor_ref='none', actor_basis='none')
    action = str((prepared['input'].get('private') or {}).get('player_action') or '')
    plan['public_brief'].update(reply_to=' '.join(action.split()[:6]) or 'none', scope='call')
    plan['roll_call'] = {'skill': skill, 'mode': 'normal', 'target': 'none',
                         'cause': {'kind': 'position', 'ref': 'none', 'roots': []}}
    said = 'Roll %s.' % skill.replace('_', ' ').title()
    output = {'decision': plan, 'performance': {'segments': [
        {'speaker': 'Kit', 'text': said, 'reacts_to': plan['public_brief']['reply_to']}]}}
    return complete_telling(bridge, prepared['turn_id'], output)


def she_goes(packet):
    """Kit's stand-in confirms the move the tools read in the player's words: whether he goes is
    hers to say (go), never the engine's default. {} when the tools read no move."""
    hint = (((packet.get('input') or {}).get('private') or {}).get('acts') or {}).get('go', {}).get('hint')
    return {'go': {'exit': hint}} if hint else {}


def answer_roll(bridge, total, plan=None, roll_answer=None):
    """He types a number while her check waits (Kit-first loop): the tools read it on her screen
    with her prepared line; she answers as a host would, telling that line, and the turn commits.
    Returns (packet, committed result)."""
    packet = bridge.prepare(total, one_pass=True)
    assert 'spoken' not in packet, 'nothing reaches the player before Kit'
    reading = next((line for line in packet.get('first_try') or () if line.startswith('They typed')), '')
    prepared = re.search(r'your prepared line for it: "(.*)"\. In roll_answer', reading, re.S)
    plan = dict(plan or {'note': 'his roll, as the tools read it'})
    if roll_answer:
        plan['roll_answer'] = roll_answer
    said = [{'speaker': 'Kit', 'text': part.split(': ', 1)[1] if part.startswith(('Kit: ', 'Narrator: ')) else part}
            for part in (prepared.group(1) if prepared else 'The roll lands.').split('\n') if part.strip()]
    return packet, bridge.complete(packet['turn_id'], {'decision': plan, 'performance': {'segments': said}})
