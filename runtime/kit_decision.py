"""The host's decision contract. Box 5: a small narration job.

Every decision key is optional; ``{}`` is a valid decision. The keys that matter are the ones the
engine acts on (HOST_KEYS, plus the acts a packet offers). Everything else is the older private
bookkeeping (goal, appraisal, mood, mirror, tone, improv_read tags, ...): the engine fills it from
what it already knows, and a value the host sends malformed is replaced by its default with a
note. Bookkeeping never rejects a turn. Rejections stay for secrecy, the player's agency and
mechanics truth, and they name the decision field that failed.

``fill`` runs first on every host path (kit_agent.check_plan) and mutates the decision in place,
so everything downstream reads a complete decision exactly as before.
"""
import copy
import re

from .state_context import InvalidChange

# What a host writes when it has a reason to (the packet's ``schema``). All optional.
HOST_KEYS = ('note', 'focus_actor', 'roll_call', 'ask_player', 'risk_confirm', 'player_move', 'pc_state',
             'reveal_entry')
# Offered per turn only (the packet's ``acts`` / ``loaded`` say when): acts, world, agenda, claims.
OFFERED_KEYS = ('handles', 'downed', 'combat_acts', 'world_response', 'agenda', 'claims', 'detail')
# The engine fills these; a host may still send them (older hosts and the frozen API path).
BOOKKEEPING_KEYS = ('goal', 'appraisal', 'memory_refs', 'improv_read', 'move', 'public_brief', 'table_presence',
                    'tone', 'player_note', 'player_mood', 'turn_mode', 'salience', 'pc_oddity', 'plan',
                    'open_threads', 'observed_event')

# Her private note is hers (a DM's notes are their own): long enough for a real thought. Past it the
# tools keep the first part rather than drop it (a purchased book, 2026-12-30: her note was where she
# flagged a desync for Brendon; 18 nags in three games for running over 200).
NOTE_MAX_CHARS = 600
DEFAULT_CHOICE = 'Play what the player just did, from what is here.'
DEFAULT_TACTIC = 'Play what the player just did, from what is here.'
DEFAULT_MIRROR = 'steady energy, standard, dry humor: meet the pace and let the answer land.'
DEFAULT_APPRAISAL = {'label': 'none', 'intensity': 0, 'cause': 'Nothing in this turn needs a read.',
                     'goal_effect': 'neutral', 'target': 'scene'}
DEFAULT_NOTE = {'note': 'none', 'evidence_turns': [], 'replaces': 'none'}
DEFAULT_MOOD = {'read': 'neutral', 'cue': 'none'}
GOALS = ('story_enjoyment', 'roleplay', 'npc_embodiment', 'competent_opposition', 'fair_challenge',
         'reward_creativity', 'campaign_through_line', 'satisfying_rewards', 'shared_humor', 'player_surprise',
         'momentum', 'craft_pride')
MOVES = ('npc_reply', 'kit_comment_then_npc', 'world_description', 'ruling', 'ask_clarification')
TONES = ('wry', 'warm', 'threatening', 'curious', 'plain', 'quiet')
SCOPES = ('call', 'exchange', 'feature')
BRIEF_FIELDS = ('tactic', 'reply_to', 'scope', 'kit_focus', 'callback', 'mirror', 'npc_notice')
LEGACY_BRIEF_FIELDS = ('objective', 'visible_cue', 'player_opening')
BRIEF_MAX_CHARS = 240
ASK_ABOUT_DEFAULT = 'what the player means to do'
PC_STATE_WHY = "The player's words this turn set it."


class Notes(list):
    """Advice for the host: returned with the accepted turn, never a rejection."""

    def add(self, text):
        text = str(text).strip()
        if text and text not in self:
            self.append(text)


def _present(candidates):
    return [key for key in ((candidates or {}).get('actor_bases') or {}) if key != 'none']


def _speaker_ids(source):
    out = {}
    for key, actor in ((source or {}).get('actors') or {}).items():
        if isinstance(actor, dict):
            out[str(actor.get('speaker') or actor.get('name') or key).casefold()] = key
        out[str(key).casefold()] = key
    return out


def _segments(performance):
    if not isinstance(performance, dict) or not isinstance(performance.get('segments'), list):
        return []
    return [s for s in performance['segments'] if isinstance(s, dict) and isinstance(s.get('speaker'), str)]


def focus_from_performance(performance, source, candidates):
    """The first present NPC who speaks in the performance, or none."""
    present = set(_present(candidates))
    ids = _speaker_ids(source)
    for segment in _segments(performance):
        key = ids.get(segment['speaker'].strip().casefold())
        if key in present:
            return key
    return 'none'


def kit_segments(performance):
    return sum(1 for s in _segments(performance) if s['speaker'].strip().casefold() == 'kit')


def derive_move(plan, kind, ooc):
    if plan.get('ask_player') or plan.get('risk_confirm'):
        return 'ask_clarification'
    if kind == 'opening':
        return 'ruling' if plan.get('roll_call') and (plan.get('public_brief') or {}).get('scope') == 'call' \
            else 'world_description'
    if ooc:
        return 'ruling'
    if plan.get('focus_actor') not in (None, 'none', 'other'):
        return 'npc_reply'
    if plan.get('roll_call'):
        return 'ruling'
    return 'world_description'


def derive_scope(plan, kind, ooc, held=False):
    if held:
        return 'feature'
    if plan.get('ask_player') or plan.get('risk_confirm') or plan.get('roll_call'):
        return 'call'  # a check called on room entry is the stall: the description waits for the roll
    if kind == 'opening':
        return 'feature'
    if ooc:
        return 'call'
    if plan.get('focus_actor') not in (None, 'none', 'other'):
        return 'exchange'
    return 'exchange'


def derive_turn_mode(kind, ooc, fight, hint):
    if hint:
        return hint
    if fight:
        return 'combat'
    if kind in ('social', 'social_check'):
        return 'banter'
    return 'description'


def derive_goal(plan):
    if plan.get('move') in ('npc_reply', 'kit_comment_then_npc'):
        return 'npc_embodiment'
    if plan.get('roll_call'):
        return 'fair_challenge'
    return 'story_enjoyment'


def derive_presence(performance):
    if performance is None:
        return 'brief'
    count = kit_segments(performance)
    return 'quiet' if count == 0 else 'brief' if count == 1 else 'present'


def _text_ok(value, most):
    return isinstance(value, str) and 0 < len(value.strip()) <= most


def _appraisal_ok(value, labels):
    return (isinstance(value, dict) and set(value) == set(DEFAULT_APPRAISAL) and value.get('label') in labels and
            type(value.get('intensity')) is int and 0 <= value['intensity'] <= 3 and
            _text_ok(value.get('cause'), 500) and value.get('goal_effect') in ('advances', 'threatens', 'neutral')
            and value.get('target') in ('player', 'npc', 'scene', 'kit') and
            (value['label'] == 'none') == (value['intensity'] == 0))


def fill(plan, kind, action, ooc, candidates, source=None, state=None, performance=None, held=False,
         fight=False, hint=None, episodes=(), labels=(), label_of=None, notes=None, actor_basis=None,
         roll_scope=None):
    """Complete ``plan`` in place with the engine's defaults; returns the notes for the host.

    ``label_of``: maps an appraisal label synonym onto the canonical label (or None).
    ``actor_basis``: the established basis for an actor id (the discernment candidates')."""
    notes = notes if notes is not None else Notes()
    present = _present(candidates)
    # Aliases: the one private line.
    note = plan.get('note')
    if note is not None:
        if not isinstance(note, str) or not note.strip():
            plan.pop('note', None)
            note = None
        elif len(' '.join(note.split())) > NOTE_MAX_CHARS:
            plan['note'] = note = ' '.join(note.split())[:NOTE_MAX_CHARS].rstrip() + '…'
            notes.add(f'Your note ran past {NOTE_MAX_CHARS} characters; the tools kept the first {NOTE_MAX_CHARS}.')
    # Who carries the turn.
    focus = plan.get('focus_actor')
    if focus is None:
        plan['focus_actor'] = focus_from_performance(performance, source, candidates)
    elif not isinstance(focus, str) or not focus.strip():
        notes.add('decision.focus_actor is an actor id here or "none"; it was read as none.')
        plan['focus_actor'] = 'none'
    elif focus not in ('none', 'other') and present is not None and focus not in present:
        notes.add(f'decision.focus_actor {focus!r} is not someone here (here: {", ".join(present) or "nobody"}); '
                  'it was read as none.')
        plan['focus_actor'] = 'none'
    # Requests that set the shape of the turn.
    ask = plan.get('ask_player')
    if isinstance(ask, dict) and 'about' not in ask and isinstance(ask.get('question'), str):
        ask['about'] = ASK_ABOUT_DEFAULT
    call = plan.get('roll_call')
    if isinstance(call, dict):
        if isinstance(call.get('skill'), str) and 'mode' not in call:
            call['mode'] = 'normal'
        if isinstance(call.get('cause'), str):
            # One string is enough: the reason it is normal, or a position.
            call.pop('cause') if call.get('mode', 'normal') == 'normal' else None
        target = call.get('target')
        roll_source, roll_state = roll_scope or (source, state)  # the room arrived in, on a way
        if target not in (None, 'none') and roll_source is not None and roll_state is not None:
            from . import kit_agenda
            if target not in kit_agenda.roll_targets(roll_source, roll_state):
                notes.add(f'roll_call.target {target!r} is not someone or something here; the roll stands '
                          'with no target.')
                call['target'] = 'none'
        secret = call.get('secret')
        if secret is not None and roll_source is not None and roll_state is not None:
            from . import kit_agenda, kit_secrets
            route = kit_secrets.check_route(secret, kit_agenda.called_skill(call.get('skill')),
                                            roll_source, roll_state) if isinstance(secret, str) else None
            if route is None:
                notes.add('roll_call.secret: ' + (kit_secrets.refusal(secret, roll_source, roll_state)
                                                  if isinstance(secret, str) else 'not a secret id') +
                          ' The roll stands with no secret.')
                call.pop('secret')
            elif 'dc' not in call and route.get('dc'):
                call['dc'] = route['dc']  # the book's number for this secret
    pc_state = plan.get('pc_state')
    if isinstance(pc_state, dict):
        from . import pc_sheet
        sheet = (state or {}).get('player_sheet') or {}
        for key in pc_sheet.CONDITIONS:
            pc_state.setdefault(key, list(sheet.get(key) or []))
        if not (isinstance(pc_state.get('why'), str) and len(pc_state['why'].split()) >= 4):
            pc_state['why'] = PC_STATE_WHY
    # The private bookkeeping, filled or repaired.
    if plan.get('move') not in MOVES:
        if 'move' in plan:
            notes.add(f'decision.move {plan["move"]!r} is not a move; the engine chose one.')
        plan['move'] = derive_move(plan, kind, ooc)
    if plan.get('ask_player'):
        plan['move'] = 'ask_clarification'
    brief = plan.get('public_brief')
    if brief is not None and not isinstance(brief, dict):
        notes.add('decision.public_brief is no longer needed; it was ignored.')
        brief = None
    brief = plan['public_brief'] = dict(brief or {})
    for key in list(brief):
        if key not in BRIEF_FIELDS and key not in LEGACY_BRIEF_FIELDS:
            brief.pop(key)
    defaults = {'tactic': DEFAULT_TACTIC, 'reply_to': 'none', 'kit_focus': 'none', 'callback': 'none',
                'mirror': DEFAULT_MIRROR, 'npc_notice': 'none'}
    for key, value in defaults.items():
        if key in brief and not _text_ok(brief[key], BRIEF_MAX_CHARS):
            notes.add(f'public_brief.{key} must be 1-{BRIEF_MAX_CHARS} characters; it was reset.')
            brief[key] = value
        brief.setdefault(key, value)
    for key in LEGACY_BRIEF_FIELDS:
        if key in brief and not _text_ok(brief[key], BRIEF_MAX_CHARS):
            brief.pop(key)
    if kind == 'opening':
        brief['reply_to'] = 'none'
    if brief.get('scope') not in SCOPES:
        if 'scope' in brief:
            notes.add(f'public_brief.scope {brief["scope"]!r} is call, exchange or feature; the engine chose one.')
        brief['scope'] = derive_scope(plan, kind, ooc, held)
    if held:
        brief['scope'] = 'feature'  # the held description is due: the engine sets the shape
    elif plan.get('ask_player') or plan.get('risk_confirm'):
        brief['scope'] = 'call'      # a question to the player is a short beat
    if plan.get('turn_mode') not in ('meta', 'banter', 'description', 'combat'):
        if 'turn_mode' in plan:
            notes.add(f'decision.turn_mode {plan["turn_mode"]!r} is not a mode; the engine chose one.')
        plan['turn_mode'] = derive_turn_mode(kind, ooc, fight, hint)
    if plan.get('table_presence') not in ('quiet', 'brief', 'present', 'showtime'):
        plan['table_presence'] = derive_presence(performance)
    if plan.get('ask_player') and plan['table_presence'] == 'quiet':
        plan['table_presence'] = 'brief'  # Kit asks it herself
    if plan.get('tone') not in TONES:
        plan['tone'] = 'plain'
    if plan.get('goal') not in GOALS:
        plan['goal'] = derive_goal(plan)
    appraisal = plan.get('appraisal')
    if isinstance(appraisal, dict) and label_of is not None and label_of(appraisal.get('label')):
        appraisal['label'] = label_of(appraisal['label'])
    if not _appraisal_ok(appraisal, labels or ()):
        if appraisal is not None:
            notes.add('decision.appraisal is optional and was malformed; it was reset.')
        plan['appraisal'] = copy.deepcopy(DEFAULT_APPRAISAL)
    ids = {e.get('turn_id') for e in episodes or ()}
    refs = plan.get('memory_refs')
    if not isinstance(refs, list):
        refs = []
    kept = [ref for ref in refs if isinstance(ref, str) and ref in ids][:8]
    if len(kept) != len(refs):
        notes.add('decision.memory_refs may cite only the episode ids in kit_state.episodes; the others were dropped.')
    plan['memory_refs'] = kept
    read = plan.get('improv_read')
    read = plan['improv_read'] = dict(read) if isinstance(read, dict) else {}
    actor = plan['focus_actor'] if plan['focus_actor'] in present else 'none'
    bases = (actor_basis or {}).get(actor) or ['none']
    if not _text_ok(read.get('kit_choice'), 320):
        read['kit_choice'] = note.strip()[:320] if isinstance(note, str) and note.strip() else DEFAULT_CHOICE
    read.setdefault('story_anchor', 'none')
    read.setdefault('story_basis', 'none')
    if read.get('actor_ref') != actor:
        read['actor_ref'] = actor
        read['actor_basis'] = bases[0]
    read.setdefault('actor_basis', bases[0])
    if read.get('actor_basis') not in bases:
        read['actor_basis'] = bases[0]
    for key in list(read):
        if key not in ('story_anchor', 'story_basis', 'actor_ref', 'actor_basis', 'kit_choice',
                       'player_bid', 'connection'):  # older shapes (player_bid, connection) are kept as sent
            read.pop(key)
        elif key in ('player_bid', 'connection') and not _text_ok(read[key], 320):
            read.pop(key)
    note_block = plan.get('player_note')
    if not (isinstance(note_block, dict) and set(note_block) == set(DEFAULT_NOTE) and
            isinstance(note_block.get('note'), str) and isinstance(note_block.get('replaces'), str) and
            isinstance(note_block.get('evidence_turns'), list)):
        if note_block is not None:
            notes.add('decision.player_note is optional and was malformed; it was dropped.')
        plan['player_note'] = copy.deepcopy(DEFAULT_NOTE)
    mood = plan.get('player_mood')
    if not (isinstance(mood, dict) and set(mood) == set(DEFAULT_MOOD) and
            mood.get('read') in ('neutral', 'playful', 'curious', 'tense', 'frustrated', 'bored', 'cautious',
                                 'gleeful') and _text_ok(mood.get('cue'), 200)):
        if mood is not None:
            notes.add('decision.player_mood is optional and was malformed; it was reset to neutral.')
        plan['player_mood'] = copy.deepcopy(DEFAULT_MOOD)
    if kind == 'opening':
        plan['player_mood'] = copy.deepcopy(DEFAULT_MOOD)
    return notes


def keep_or_drop(plan, key, check, notes, default=None, what=None):
    """Run ``check``; when it fails, the key is replaced by ``default`` (or dropped) with a note.
    For optional bookkeeping the engine stores but nothing the player sees depends on."""
    try:
        check()
    except InvalidChange as exc:
        notes.add(f'{what or "decision." + key} was not used: {exc}')
        if default is None:
            plan.pop(key, None)
        else:
            plan[key] = copy.deepcopy(default)
        return False
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        notes.add(f'{what or "decision." + key} was malformed and not used.')
        if default is None:
            plan.pop(key, None)
        else:
            plan[key] = copy.deepcopy(default)
        return False
    return True


def default_agenda(packet, focus_actor):
    """No agenda from the host: the focus agent, when onstage, is the one being dealt with;
    otherwise a quiet hold. kit_agenda.check_agenda still judges it (pacing)."""
    agents = (packet or {}).get('agents') or {}
    if focus_actor in agents and agents[focus_actor].get('presence') == 'onstage':
        return {'advances': [], 'ticks': [],
                'hold': {'reason': 'engaged', 'agent': focus_actor,
                         'why': 'The player is dealing with them right now.'}}
    return {'advances': [], 'ticks': [],
            'hold': {'reason': 'quiet', 'agent': 'none', 'why': 'Nobody here pushes their aim this turn.'}}


def default_acts(plan, offers):
    """An offered ``handles`` left out means his hands went on nothing listed (decision contract:
    each offered act defaults to none, with no reason enum to fill). downed and a required
    combat_acts stay the host's call: they are real choices the engine cannot make."""
    if not isinstance(plan, dict) or not (offers or {}).get('handles') or plan.get('ask_player'):
        return
    handles = plan.get('handles')
    hint = (offers['handles'] or {}).get('hint') if isinstance(offers['handles'], dict) else None
    if handles is None and isinstance(hint, dict) and hint.get('target') and hint.get('act'):
        # The engine's read of the player's words ("I pry the claw") is the default declaration.
        plan['handles'] = {'target': hint['target'], 'act': hint['act']}
    elif handles is None:
        plan['handles'] = {'target': 'none', 'act': 'none', 'reason': 'not_the_feature'}
    elif isinstance(handles, dict) and str(handles.get('target', 'none')).casefold() == 'none' and \
            str(handles.get('act', 'none')).casefold() == 'none' and handles.get('reason') in (None, '', 'none'):
        plan['handles'] = {'target': 'none', 'act': 'none', 'reason': 'not_the_feature'}


def is_default_focus(text):
    return not isinstance(text, str) or text.strip().casefold() in ('', 'none')


def field_of(message):
    """The decision field a decision problem names, for the host's Fix line."""
    found = re.search(r'\b(?:decision\.)?(roll_call|ask_player|risk_confirm|player_move|pc_state|reveal_entry|'
                      r'handles|downed|combat_acts|world_response|agenda|claims|detail|focus_actor|pc_oddity|'
                      r'salience)\b', str(message))
    return 'decision.' + found.group(1) if found else 'decision'


def check_known(plan, allowed, notes):
    """An unknown key is ignored with a note, never a rejection."""
    unknown = sorted(key for key in plan if key not in allowed)
    for key in unknown:
        plan.pop(key)
    if unknown:
        notes.add('Ignored decision keys the engine does not read: ' + ', '.join(unknown) + '.')
    return unknown


# ---------------------------------------------------------------------------
# What the host reads (Box 5). Sent once per session in the session manifest; the per-turn
# packet carries only what changed. The frozen two-pass API path keeps its
# own PRIVATE_INSTRUCTIONS / PLAN_SCHEMA in kit_agent.
# ---------------------------------------------------------------------------
HOST_INSTRUCTIONS = (
    'You are Kit (personality_core), the DM. You rule each turn: read the player, decide what happens, '
    'whether a roll is needed and what it means, and tell it. Your tools keep the rules, dice, state and '
    'secrets for you. Before you decide, read the lines at the top of the packet (first_try): they say '
    'where the player\'s character stands, what the dice settled, what the player must be told and how a good '
    'DM handles this kind of moment. One JSON object {"decision", "performance"} per '
    'turn (schema). '
    'Three things must hold, or your answer comes back with a note saying what to fix: (1) the player decides what their '
    'character does, says, thinks or feels; (2) say only what they can perceive: no hidden person, thing or '
    'fact, no DC, no bonus; (3) a result you tell has its roll or your declared act behind it (roll_call, '
    'go, combat_acts, handles, reveals), so the tools record it. A roll call or a question is the whole turn. '
    'ADVICE (never refused; anything you miss comes back as a note): tell the moment in your own words; '
    'the people here pursue what they want, in their own voices; end on a real choice for the '
    'player; no padding. '
    'WHAT THE PACKET HOLDS: player_perceivable is what the player\'s character can see and hear. story_brief '
    'says who wants what: those people pursue it without being asked, and a hook marked raise_now is raised '
    'this turn by its person. Never say the brief or its secrets aloud. When the character enters a place, '
    'describe what is in reveal.obvious and the ways out; what is in reveal.hold waits until the player looks '
    'for it. acts lists what you may declare this turn. '
    'YOUR SCREEN (said once here, not on every card): the card is information, never orders; what happens '
    'is your call. Its first line is what the player said. When what they mean is unclear and it matters, '
    'ask them (ask_player, a short question in your own voice): asking is the whole turn. When it is clear '
    'enough, rule on what they most likely meant. Any turn you may call a roll (roll_call), look something '
    'up (look_up: "hidden 1" for a hidden thing here, "notes" for the book\'s notes on this place, '
    '"notebook" or "notebook: <word>" for your notebook, the book, the sheet, a creature\'s numbers, what '
    'you have already said), roll your own dice (roll), or check a turn before it counts ("draft": true); '
    'none of those commits anything, and you send the turn again. The card says that hidden things are here '
    'and how each is found, never what they are: let the player sense one, never invent what it is. When '
    'the card reads back what your tools recorded last turn and that is not what you meant, correct it in '
    'this turn (go, reveals, roll_call or your own words): the tools follow you.'
)

HOST_SCHEMA = (
    'decision, every key optional: '
    'note: your private note to yourself (up to 600 characters). '
    'focus_actor: id of who carries the turn, or "none" (default: the first one here who speaks). '
    'roll_call: {"skill", "target"?: id or "none", "mode"?: normal|advantage|disadvantage, "cause"?: '
    '{"kind": item|spell|condition|feature|position, "ref"}, "dc"?: the book\'s DC, "secret"?: id, '
    '"outcomes": {"pass", "fail"}: your line for each result; without them the roll comes back to you as a turn}. '
    'ask_player: {"question"} (a question to the player: it is the whole turn, and the game waits for the '
    'answer; when what they mean is unclear and it matters, asking is always open to you). '
    'reveals: see secrets. '
    'look_up: ["hidden 1", "the nave", "sheet", "stats: hidden 1", "said: miller", "notebook: bridge"] (what a '
    'hidden thing on your card is, what the book says about a place, person or thing, the whole character sheet, '
    'a creature\'s numbers, what you have already told the player, your notebook; nothing commits; you are told, '
    'then send your turn again without it). '
    'roll: [{"dice": "1d20+2", "for": "the goblins\' Stealth"}] (when a roll of yours matters, a monster\'s '
    'check or a random table, this rolls it honestly and logs it; nothing commits, you are told the dice, '
    'then send your turn again without it). '
    'To check a turn before it counts, send "draft": true beside decision and performance (not inside decision): you '
    'hear what would come back and what your moves played out into; nothing commits and nothing is held against '
    'you. It is worth it when a turn declares moves or touches something hidden. '
    'risk_confirm: {"fact", "action"} (before a risky act). '
    'player_move: {"kind": look|talk|recall|move|use|fight|rest|ask_dm, "target"?, "stance"?: '
    'hold|advance|withdraw}. '
    'pc_state: {"held", "equipped", "active"} (lists; when they change). '
    'reveal_entry: {"mode": "directed", "relevant": [held fact ids]}. '
    'Only when offered: handles, downed, combat_acts, fight_over, world_response, agenda, claims. '
    'performance: {"segments": [{"speaker": Narrator|Kit|a label in input.public.speakers, "text"}]}, 1-7.'
)

HOST_RETRY = (
    'A rejection commits nothing: fix what Fix: names, complete the same turn_id once. A second rejection, or a '
    'leak or agency miss, commits the engine\'s line (engine_line): show its spoken.'
)

HOST_PER_TURN = (
    'One message = prepare --one-pass, then complete --turn-id <id> --input-file o.json unless prepare already '
    'returned spoken. Show only spoken. Do not reread docs.'
)

# Per-turn input keys that only fed the older bookkeeping: not sent to the host.
HOST_DROPPED_INPUT = ('compute',)


def _dedupe_brief(private):
    """The story brief repeats what the packet already says (the view's facts and exits, its own
    about line): keep one copy."""
    brief = private.get('story_brief')
    view = ((private.get('dm_context') or {}).get('player_perceivable') or {})
    if not isinstance(brief, dict):
        return
    tease = brief.get('tease')
    if isinstance(tease, dict) and tease.get('text') == brief.get('about'):
        brief['tease'] = {k: v for k, v in tease.items() if k != 'text'}
    if brief.get('visible') and brief['visible'] == view.get('known_facts_here'):
        brief.pop('visible')
    exits = [e.get('description') for e in view.get('exits') or () if isinstance(e, dict)]
    if brief.get('ways_on') and brief['ways_on'] == exits:
        brief.pop('ways_on')


def slim_packet(packet):
    """Drop bookkeeping inputs and repeated rule text from a one-pass host packet, in place."""
    private = ((packet.get('input') or {}).get('private'))
    if isinstance(private, dict):
        for key in HOST_DROPPED_INPUT:
            private.pop(key, None)
        state = private.get('kit_state')
        if isinstance(state, dict):
            state.pop('current_appraisal', None)
        for key in ('story_brief', 'reveal'):
            block = private.get(key)
            if isinstance(block, dict):
                block.pop('rule', None)  # said once, in the session instructions
        _dedupe_brief(private)
        dm = private.get('dm_context')
        if isinstance(dm, dict):
            for key in ('constraints', 'missing_production_layers'):
                dm.pop(key, None)  # boilerplate: the instructions say what is private
            for key in ('source_ref', 'map_ref', 'level_context', 'campaign_context', 'recent_rhythm'):
                if dm.get(key) in (None, [], {}):
                    dm.pop(key, None)
    public = ((packet.get('input') or {}).get('public'))
    if isinstance(public, dict) and isinstance(private, dict):
        public.pop('shared_with_private', None)
        if public.get('performance_reference') in ({}, None):
            public.pop('performance_reference', None)
    return packet
