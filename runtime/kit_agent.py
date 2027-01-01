"""Kit play bridge: mount a conforming room file, adjudicate the turn, record a private decision, and check the public performance.

Any conforming room file mounts through the room loader (runtime/kit_rooms.py) when a room
is named. Player-facing start with no room does not mount one and does not assume a
campaign (runtime/kit_campaign.py). Dungeon of the Mad Mage is opened only when the
player asks for it. Regression fixtures are engineering-only and never a default
game. The model chooses and performs a DM move. Accepted turns
may also commit checked model proposals (canon, claims, agenda, and related state). The
model does not write storage except through those checked commits.
"""
if __name__ == '__main__' and not __package__:
    # Run as a script (python3 runtime/kit_agent.py): re-enter as the package module so the
    # relative imports below work, exactly like python3 -m runtime.kit_agent.
    import os as _os
    import runpy as _runpy
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    _runpy.run_module('runtime.kit_agent', run_name='__main__', alter_sys=True)
    raise SystemExit(0)
import argparse
import contextlib
import contextvars
import hashlib
import copy
import dataclasses
import json
import os
import re
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path


class _LazyUrllib:
    """urllib.request (and with it http.client and ssl) loads only when the API model path
    runs. A chat host never uses it, and importing it cost every CLI call ~15 ms (latency PR).
    ``urllib.request`` / ``urllib.error`` behave as before, including for mock.patch."""
    def __getattr__(self, name):
        import importlib
        return importlib.import_module('urllib.' + name)


urllib = _LazyUrllib()

from . import _lazy
from . import state_context
from . import kit_attitude
from . import kit_with_party
from . import kit_brief
from . import kit_flags
from . import kit_reactions
from . import kit_save
kit_combat = _lazy.module('.kit_combat', __package__)  # lazy: only combat, attacks and spells need it
from . import kit_resume
from . import sheet_intake
from . import kit_combat_acts
from . import kit_rolls
from . import kit_triggers
from . import kit_reveal
from . import kit_handoff
from . import kit_acts
from . import kit_telemetry
from . import kit_lifecycle
from . import kit_claims
from . import kit_decision
from . import kit_manifest
from . import kit_router
from . import kit_agenda, kit_plan, kit_threads, pc_sheet, kit_world_response
from . import kit_detail
from . import kit_judgment
from . import kit_prices
from . import kit_campaign
from . import kit_rooms
from . import kit_texture
from . import kit_guards
from . import kit_interstitial
from . import kit_voice
kit_moves = _lazy.module('.kit_moves', __package__)  # the turn spine: moves, open ask, speaking contract
from .scene_discernment import IMPROV_READ_SCHEMA, check_improv_read, discernment_candidates
from .state_context import (ASKED_EVENT_PREFIX, CONTEXT_BUDGET_BYTES, HostSequenceError, InvalidChange,
                            PLAYER_NOTE_MAX_EVIDENCE, PROJECT_ROOT, Runtime,
                            StaleTurn, VOICE_MAX_BYTES, load_voice, personality_core_text,
                            check_player_note_text, encode, require)
from .state_context import HELD_KINDS as _HELD_KINDS


# Regression fixture. Not the player-facing default. The CLI mounts it only with
# --room and --regression. Python callers that pass this path are engineering tests.


class EngineInterstitial(Exception):
    """The adjudicated turn stops at an engine checkpoint (INTERSTITIAL_KIND): it commits as
    is, with no model packet (bridge.prepare, KitAgent.turn)."""
    def __init__(self, revision, resolution):
        super().__init__(resolution.public_event)
        self.revision = revision
        self.resolution = resolution


class WindowAnswer(Exception):
    """The player replied to an open reaction or flourish window: Kit reads the reply in a tiny
    model call (stage window_answer) and her decision carries the structured choice."""
    def __init__(self, revision, waiting):
        super().__init__(waiting.get('kind'))
        self.revision = revision
        self.waiting = waiting


class PendingRuling(Exception):
    """The room slice cannot establish this outcome without more game machinery.

    `attempt` marks an in-fiction attempt the table refused (combat, a spell effect, an
    unsupported physical act), as opposed to a host input problem such as a
    missing modifier. The bridge records attempts in public history."""
    def __init__(self, message, attempt=False):
        super().__init__(kit_moves.player_safe(message))
        self.attempt = attempt


# A fight stopped at a checkpoint (kit_combat): the turn commits without Kit (bridge.prepare).
INTERSTITIAL_KIND = 'combat_interstitial'
# The turn after a flourish handoff: the player described their kill.
FLOURISH_KIND = 'combat_flourish'
FLOURISH_RULE = ('The player described their kill (player_description). It is canon only for how their '
                 'character looks doing it, never for outcomes: {target} is {outcome} and stays so, and nothing '
                 'they wrote changes what happened. Yes-and it into consequences: how it looked, and how the '
                 'room reacts. The accepted event (what the others then do) follows your narration.')


class RollNeeded(Exception):
    """The act needs the PC's own d20 and none was stated or pinned. Players roll in Avrae and
    the engine never rolls for them (docs/architecture/LET_IT_RIDE.md): ``resolve`` calls the check
    instead, the act waits in the pending check, and the player's roll resolves it. ``reason`` is
    the public line naming what ended a standing result, if one did."""
    def __init__(self, skill, target='none', reason=''):
        super().__init__(f'{skill} roll needed')
        self.skill, self.target, self.reason = skill, target, reason


# Let It Ride: an established result stands while the PC keeps at the same endeavor. Acts that
# keep at it (sneaking on, looking about, a check, a call); any other act ends the attempt.
STANDING_KEEPS = ('stealth', 'threshold_look', 'observe', 'inspect_feature', 'check', 'called_check',
                  'check_request', 'check_called', 'opening')
STANDING_RULE = ('Let it ride: the PC is still at the same endeavor, so the standing result holds. Never '
                 'reroll it or call it again unless circumstances materially change (new observers, a new '
                 'area, a different approach, a complication); the engine calls that roll, the player rolls it.')
# What the PC does differently from sneaking (the PC's own verbs; "openly", "loudly").
DIFFERENT_APPROACH = re.compile(r'\b(?:run|running|sprint\w*|dash(?:es|ed|ing)?|rush(?:es|ed|ing)?|charg(?:e|es|ed|ing)|'
                                r'hurr(?:y|ies|ied|ying)|loud\w*|openly|strid(?:e|es|ing)|stomp\w*)\b', re.I)


@dataclass(frozen=True)
class Resolution:
    kind: str
    public_event: str
    events: list
    handoff: dict = None  # telemetry seam (kit_triggers.handoff_trace): what took the floor and why
    offers: dict = None   # act fields Kit may declare this turn (runtime/kit_acts.py), e.g. handles


# The accepted event is bounded at 500 characters (check_plan; card turns use
# CARD_EVENT_MAX_CHARS). A social event is
# a restatement of the player's declared words, so Kit's appraisal and the
# performer react to what was actually said instead of a generic placeholder.
EVENT_MAX_CHARS = 500
# A card turn reports every card played until the player acts again (up to a round and
# a half at a five-seat table, plus the showdown), so it gets a longer bound.
CARD_EVENT_MAX_CHARS = 1200
# Kinds whose accepted event may run to CARD_EVENT_MAX_CHARS: a card round, a combat round
# (the PC's act and every NPC turn after it), and a physical act with its consequences.
LONG_EVENT_KINDS = ('card_', 'combat_', 'physical_')
# Words an unlabelled roll may carry and still answer Kit's called check ("Deal, 2d20kh1 ...").
CALLED_ROLL_CHATTER_WORDS = 4
RITUAL_EXTRA_SECONDS = 600  # a ritual adds 10 minutes to the casting time
_TYPOGRAPHIC = str.maketrans({'‘': "'", '’': "'", '“': '"', '”': '"'})


def _spoken_words(action):
    """The player's words, normalized, for a table-talk record. Not a public echo."""
    words = ' '.join(str(action or '').translate(_TYPOGRAPHIC).split()).replace('"', "'")
    room = EVENT_MAX_CHARS - len(TABLE_TALK_PREFIX) - 2
    if len(words) > room:
        cut = words[:max(0, room - 3)]
        cut = cut[:cut.rfind(' ')] if ' ' in cut else cut
        words = cut.rstrip(' ,;:') + '...'
    return words


def social_event(action):
    """Public line for a social bid. The player's words stay in the evidence, not here.

    Lookup and off-script turns must not come back as 'You declare: \"...\"'.
    """
    return 'They speak to the room.'


def act_event(action):
    """Public line for an act Kit rules on (a watched feature, a declared go, a combat act): the
    player did something and nothing changed from the words alone. Never the social line: Kit's
    notes would say the PC spoke when they acted. The player's words stay in the evidence."""
    return 'They act; what happens is Kit\'s call.'


# Host-declared table talk (prepare --table-talk): the player talking to Kit, not the PC to
# the room. It is answered in meta mode and never resolved; NPCs do not hear it.
TABLE_TALK_PREFIX = 'Table talk to Kit: '


TABLE_TALK_NOTE = ('Table talk: the player is talking to you, Kit, not the PC to the room. Nothing was '
                   'resolved. Answer as yourself in meta mode (Kit speaks; move ruling, or ask_clarification '
                   'to ask back; no NPC hears or answers). Hidden facts stay hidden.')


KNOWLEDGE_NOTE = ('Knowledge question the character\'s background covers: no roll. Answer it in a '
                  'sentence or two from host_facts (section and party facts; never a spoiler_fence name), '
                  'then hand the turn back. If the line also moves the character, say that in a few words '
                  'too. Never repeat the player\'s words back.')


def table_talk_event(action):
    """Public record of a table-talk line: the player's words to Kit, never 'You declare'."""
    return TABLE_TALK_PREFIX + '"' + _spoken_words(action) + '"'


def table_talk_resolution(action):
    """The host marked this message as table talk. No adjudication: no check, ruling, toll,
    card call, or NPC reaction; the room's state does not change."""
    return Resolution('social', table_talk_event(action), [
        {'type': 'beat', 'tags': ['table_talk'],
         'evidence': f'Host marked table talk: {action}. Out of character, answered by Kit; '
                     'no world state changed and no NPC heard it.'}])


# Engine bookkeeping labels that must never reach the player (the knowledge-question echo:
# 'Narrator: Table talk to Kit: "<the player's words>"').
INTERNAL_LABELS = re.compile(r'\btable[ -]talk(?: to kit)?\s*:', re.I)
TABLE_TALK_HANDOFF = "Kit: Tell me a bit more about what you're after, or what you do."


def check_no_internal_labels(spoken):
    """HARD: an engine label ('Table talk to Kit:') is bookkeeping, never player-facing."""
    found = INTERNAL_LABELS.search(spoken or '')
    label = found.group(0) if found else kit_moves.internal_label(spoken)
    if label:
        raise InvalidChange(f'Internal label: "{label}" is engine bookkeeping and never reaches '
                            'the player. Answer the player in your own words; do not repeat their line.')


KNOWLEDGE_ROLL_NOTE = ('Knowledge roll made (%s tier; the bar is never shown). Answer in 1-3 sentences what '
                       'the character recalls, scaled to the tier in host_facts.knowledge.outcomes: low is '
                       'common knowledge or a half-remembered rumor, never silence; middle adds one useful '
                       'detail; high may add a real lead. Stay consistent with the book and the setting, '
                       'improvise where it is silent, never say a spoiler_fence name, then hand the turn back. '
                       'Never answer with only the roll.')
# Skills a player rolls to recall what they know (Investigation recalls only on a knowledge question).
RECALL_SKILLS = frozenset({'history', 'arcana', 'religion', 'nature'})
ROLL_ECHO = re.compile(r"^\W*(?:(?:kit|narrator)\s*:\s*)?you roll(?:ed)? [a-z _']+:?\s*\d+\W*$", re.I)


def is_knowledge_roll(pending):
    """Whether this waiting check is a knowledge check: one Kit called for a knowledge question,
    a recall skill rolled about something the player asked, or any skill rolled on a knowledge
    question."""
    pending = pending or {}
    if pending.get('reason') == 'knowledge' or pending.get('called_turn') == 'knowledge':
        return True
    asked = pending.get('asked')
    if not asked or pending.get('action'):
        return False
    from . import kit_perform
    return pending.get('skill') in RECALL_SKILLS or kit_perform.is_knowledge_question(asked)


def check_not_only_roll(spoken):
    """HARD: a reply that only restates the roll ('You roll History: 12.') answers nothing."""
    lines = [line for line in (spoken or '').splitlines() if line.strip()]
    # The speaking contract's bare-result class (runtime/kit_moves.py) covers every shape of it:
    # "You roll History: 12.", "15.", "Initiative: 14.", "Perception 15".
    if lines and (all(ROLL_ECHO.match(line.strip()) for line in lines) or kit_moves.bare_result(spoken)):
        raise InvalidChange('Roll echo: the reply only restates the roll. Say what the roll gets them '
                            '(what they recall, find, or manage), then hand the turn back.')


def knowledge_recall_line(facts, tier, question=''):
    """The engine's answer to a rolled knowledge check if Kit's narration fails: something for
    every tier (never silence, never only the roll), a topic-matching current-section fact on a
    middle or high roll (fence-checked), then a handoff."""
    facts = facts or {}
    if tier in ('middle', 'mid', 'high'):
        fence = [str(term).casefold() for term in facts.get('spoiler_fence') or () if term]
        words = {w[:5] for w in re.findall(r"[a-z]{4,}", (question or '').casefold()) if w not in _STOP}
        heard = {' '.join(str(x or '').split()) for x in list(facts.get('visible') or ()) + list(facts.get('party') or ())}
        for line in facts.get('section') or ():
            text = ' '.join(str(line or '').split())
            if not text or text in heard or INTERNAL_LABELS.search(text) or any(t in text.casefold() for t in fence):
                continue
            if words & {w[:5] for w in re.findall(r"[a-z]{4,}", text.casefold())}:
                return f'Kit: That stirs something. {_full_stop(text)} What do you do?'
        if tier == 'high':
            return ('Kit: The old tales come back clearly, and you know they were told as warnings, not '
                    'bedtime stories. Nothing you have seen yet bears them out. What do you do?')
        return ('Kit: A few old tales come back to you, more than tavern talk but nothing you could '
                'swear to. What do you do?')
    return ("Kit: Nothing solid comes back to you, just tavern talk you never paid much mind. "
            'What do you do?')


def knowledge_answer_line(facts):
    """The engine's no-roll answer to a knowledge question the character's background covers:
    one or two current-section facts about the party or place (never a fenced later name),
    then a handoff. None when the gate is not a baseline or no such fact exists."""
    facts = facts or {}
    decision = facts.get('knowledge') or {}
    if decision.get('gate') != 'baseline':
        return None
    fence = [str(term).casefold() for term in facts.get('spoiler_fence') or () if term]
    picked = []
    for line in list(facts.get('party') or ()) + list(facts.get('section') or ()):
        text = ' '.join(str(line or '').split())
        if not text or text in picked or INTERNAL_LABELS.search(text):
            continue
        if any(term in text.casefold() for term in fence):
            continue
        picked.append(_full_stop(text))
        if len(picked) == 2:
            break
    if not picked:
        return None
    return 'Kit: No roll needed; you know this much. ' + ' '.join(picked) + ' What do you do?'


# Table talk addressed to Kit rather than the room: answered, never resolved as a check.
_SKILL_NAMES = '(?:' + '|'.join(sorted((s.replace('_', ' ') for s in pc_sheet.SKILLS), key=len, reverse=True)) + ')'
OOC_MARKER = _lazy.regex(r'^\s*[(\[]?\s*(ooc\b|out[- ]of[- ]character)|\brules question\b', re.I)
# Natural table talk needs no prefix: a message addressed to Kit by name, or a question
# about the rules themselves (their nouns, not in-world verbs like sneak or grab).
KIT_ADDRESS = _lazy.regex(r"^\W*(?:(?:hey|ok|okay|so|um|and)\W+)?kit\b|\bkit\s*[,?]|,\s*kit\W*$", re.I)
RULES_NOUNS = _lazy.regex(r"\b(rules?|dc|modifiers?|advantage|disadvantage|bonus action|reactions?|saving throws?|"
                         r"proficien\w*|spell slots?|initiative|passive \w+|concentration|(?:short|long) rest|"
                         r"hit points|armou?r class|cantrips?|how does \w+(?: \w+)? work|allowed to|"
                         # skill questions (Kit's working model of skills, docs/voice): "what's the
                         # difference between Insight and Investigation?", "why didn't Perception
                         # tell me?", "why can't I use Investigation instead of Perception?"
                         r"difference between \w+ and \w+|skill (?:swaps?|substitut\w*|checks? work)|"
                         r"(?:use|roll) \w+(?: \w+)? (?:instead of|for this)|"
                         r"why (?:didn't|did not|doesn't|does not|can't|cannot|won't|wouldn't) (?:my )?"
                         + _SKILL_NAMES + r")\b", re.I)
# Looking away from whatever is in front of you: the room, the rest of it, elsewhere.
OBSERVE = _lazy.regex(r"\b(look|looks|looking|glance|scan|survey|take in|gaze|peer|what else)\b[^.?!]{0,30}"
                     r"\b(around|room|else|rest of|elsewhere|away|here|walls?)\b|\bwhat else\b"
                     # A plain look at a visible feature is free description, no roll (table call 2).
                     r"|\b(?:look|looks|looking|glance|glances|gaze|gazes)\s+(?:up |over |closer )?at\b"
                     r"|\bwhat'?s (?:interesting|here|notable)\b"
                     # Going over what is plainly there (6c baseline V9: "I check the table"), and
                     # walking into the room the PC is already in (V6): free description, no roll.
                     r"|\b(?:check|checks|search|searches|go through|goes through|look over|rummage)\b[^.?!]{0,20}"
                     r"\b(?:table|room|floor|bodies|body|spill|wreckage|mess)\b"
                     r"|\b(?:head|heads|walk|walks|go|goes|step|steps|come|comes)\s+(?:on\s+)?(?:in|into|toward|towards)\b"
                     r"[^.?!]{0,15}\b(?:6c|room|chamber)\b")
# A read of the whole group, not one speaker's words (call 3's clue invites it).
GROUP_READ = _lazy.regex(r"\bsomething(?:'s| is)? (?:off|wrong|strange|weird|not right)\b|\bwhat'?s off\b"
                        r"|\b(?:study|studying|size up|sizing up|read|reading|scrutini[sz]e)\s+(?:them|the (?:four|table|"
                        r"players|group|gamblers|lot of them))\b|\bsize them up\b", re.I)
# Rolls a player makes in conversation, and what each outcome means for the NPC addressed.
SOCIAL_CHECK_SKILLS = ('deception', 'persuasion', 'intimidation', 'performance', 'athletics')
SOCIAL_OUTCOMES = {
    'deception': ('{who} believes you.', '{who} does not believe you.'),
    'persuasion': ('{who} comes around to it.', '{who} is not moved.'),
    'intimidation': ('{who} backs down.', '{who} does not scare.'),
    'performance': ('{who} is taken in by the act.', '{who} is not taken in.'),
    'athletics': ('You overpower {who}.', '{who} holds firm against you.'),
}
# Words inside quotation marks are speech; a threat or a noun spoken aloud is not a physical act.
# Double or single quotes (the 6c baseline's V7: 'Ten gold just to walk through a room?'
# inside single quotes was read as walking out the door). Apostrophes in words never open one.
QUOTED_SPEECH = _lazy.regex(r'"[^"]*"|' + r"(?:(?<=^)|(?<=[\s(\[:;,.!?\u2014-]))'(?=\S)[^\n]*?(?<=\S)'"
                           r"(?=$|[\s)\].,!?;:\u2014-])")
# A stealthy approach needs a Stealth ruling; it must never pass as a free, unopposed exit.
STEALTH_INTENT = _lazy.regex(r'\b(sneak|sneaks|sneaking|creep|creeps|creeping|tiptoe|tiptoes|tiptoeing|'
                            r'stealth|stealthily|unnoticed|unseen)\b|\bslip(s|ping)? (past|by)\b')
# Perception at a threshold, not movement (watchroom T1: a peek through the door gap was read as
# walking out through it): peek, peer, look or watch through, listen at, an eye or ear to the
# gap, cracking the door. Going through, in, or past is still movement (MOVE_THROUGH).
THRESHOLD_LOOK = _lazy.regex(
    r"\b(?:peek|peeks|peeking|peeked|peer|peers|peering|eavesdrop\w*|listen|listens|listening|listened)\b"
    r"|\b(?:eye|eyes|ear|ears)\s+(?:up\s+)?(?:to|against)\b"
    r"|\b(?:look|looks|looking|glance|glances|watch|watches|watching|see|sees)\s+(?:in\s+)?(?:through|in\b|into|past)"
    r"|\b(?:crack|cracks|cracking|cracked)\s+(?:the|it|that)\b")
# A refusal to go in ("not going in yet, just peeking"): the movement words are negated, so a
# look from the threshold stays a look (PR 145 playtest bug 7).
NOT_ENTERING = _lazy.regex(r"(?:\bnot|n't|\bnever)\s+(?:\w+\s+)?(?:go|going|step|stepping|walk|walking|enter|"
                          r"entering|head|heading|move|moving|cross|crossing)\b")
# Taking up a place at a doorway ('I back up to the door', 'I stand in the doorway').
BACK_TO_DOOR = _lazy.regex(r"\b(?:back|backs|backing|backed|step|steps|stepping|stepped|move|moves|retreat\w*|"
                          r"stand|stands|standing|wait|waits|edge|edges)\b(?:\s+(?:up|back|away))?\s+"
                          r"(?:to|in|at|into|by|toward|towards)\s+(?:the\s+)?(?:door|doorway|threshold|entrance)\b")
PERCEIVING = _lazy.regex(r"\b(?:look|looks|looking|glance|glances|peer|peers|peering|peek|peeks|peeking|gaze|gazes|"
                        r"watch|watches|watching|listen|listens|listening|scan|scans|survey|surveys|sniff|sniffs|"
                        r"smell|smells)\b")
THRESHOLD_GAP = _lazy.regex(r"\b(?:gap|crack|keyhole|opening|chink|doorway|threshold|door|doors|hinges?|grille|grate)\b")
MOVE_THROUGH = _lazy.regex(
    r"\b(?:go|goes|going|went|step|steps|stepping|stepped|walk|walks|walked|slip|slips|slipped|move|moves|head|heads|"
    r"pass|passes|enter|enters|entered|run|runs|ran|squeeze|squeezes|duck|ducks|push|pushes)\b(?:\s+[\w']+){0,2}?"
    r"\s+(?:through|in|inside|into|past|out)\b|\b(?:enter|enters|entered)\b")
# The player asking for a check (watchroom T1/T3): Kit decides whether one applies and which
# (Brendon: the player never picks the skill and never rolls first). Never a social declaration.
CHECK_REQUEST = _lazy.regex(
    # The PC asks for themselves ("Can I roll...", "Should we check..."): never an NPC asked to
    # do something ("Dealer, can you check my hand?"); a save is the noun ("make a save"), never
    # the verb ("Can I save him?").
    r"\b(?:can|could|may|do|should|shall|would|might|must)\s+(?:i|we)\s+"
    r"(?:\w+\s+){0,4}?(?:roll|rolls|check|checks|test|(?:a|an|the|my|\w+ing)\s+(?:\w+\s+)?save|saving throw)\b[^?]*\?"
    r"|\b(?:is|would) (?:that|this|there) (?:a|an) (?:\w+\s+)?(?:check|roll)\b[^?]*\?"
    r"|\bdo i (?:need|get|have) (?:to )?(?:make |roll )?(?:a|an) (?:\w+\s+)?(?:check|roll)\b", re.I)
# 'Can I investigate the door?', 'Let me search the lid', 'Time to search the chest': asking
# to search is a search.
CHECK_ASK = _lazy.regex(r"^\s*(?:can|could|may|might)\s+i\b|^\s*let\s+me\b|^\s*time\s+to\b|^\s*i(?:'d| would)\s+like\s+to\b")
# Neutral: the act happens where the PC is. Never 'You go ahead.', which reads as moving him on
# (fullrun-01: the PC had said he stays back).
SIMPLE_ACT_LINE = 'You do that.'
DETECT_MAGIC_SECONDS = 600  # Detect Magic: concentration, up to 10 minutes
# 'regular casting, no ritual', 'not as a ritual', 'without the ritual': a slotted casting
# (#150 retest: read as a ritual, 10 minutes passed).
NOT_RITUAL = _lazy.regex(r"\b(?:no|not|never|without|skip\w*|rather than|instead of)\s+(?:\w+\s+){0,2}?ritual\b|"
                        r"\bnon-?ritual\b|\britual\s*(?:\?|:)?\s*no\b|"
                        r"\b(?:regular|normal|ordinary|standard|slotted|using a slot|with a slot|spend(?:ing)? a slot)\b")
# A sentence that asks ("Could I grab the spear before he moves?", "Is there anywhere to
# hide?") declares nothing; asked_away drops those sentences before a physical reading.
ASKING = _lazy.regex(r"(?:(?<=^)|(?<=[.!?]))\s*(?:can|could|may|might|would|will|should|shall|is|are|was|were|"
                    r"do|does|did|what|where|who|whom|how|which|why|when|any)\b[^.?!]*\?", re.I)


HEALING = _lazy.regex(r"\b(?:potion of healing|healing potion|cure wounds|healing word|lay on hands|"
                     r"heals?|healed|healing|regains?|regained)\b", re.I)
HEAL_AMOUNT = _lazy.regex(r"\b(?:for|of|regains?|regained|heals?|healed|:|=)\s*`?\*{0,2}(\d{1,3})\b"
                         r"|\b(\d{1,3})\s*(?:hit points?|hp)\b", re.I)
RESTING = _lazy.regex(r"\b(?:i|nik)\s+(?:just\s+)?(?:wait|waits|rest|rests|lie still|lay still|sleep|"
                     r"let (?:it|the \w+) wear off|take a (?:short|long) rest)\b|\b(?:short|long) rest\b", re.I)


def _rest_seconds(text):
    """Seconds of rest or waiting the words name, else None."""
    if re.search(r'\blong rest\b', text, re.I):
        return 8 * 3600
    if re.search(r'\bshort rest\b', text, re.I):
        return 3600
    found = re.search(r'\b(\d{1,2}|an?|one|two|three|four|five|six|seven|eight)\s+(hours?|minutes?|rounds?)\b',
                      text, re.I)
    if not found:
        return None
    words = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8}
    count = int(found.group(1)) if found.group(1).isdigit() else words[found.group(1).casefold()]
    unit = found.group(2).casefold()
    return count * (3600 if unit.startswith('hour') else 60 if unit.startswith('minute') else 6)


def _duration(seconds):
    if seconds >= 3600 and seconds % 3600 == 0:
        return f'{seconds // 3600} hour{"s" if seconds != 3600 else ""}'
    if seconds >= 60:
        return f'{round(seconds / 60)} minute{"s" if seconds >= 120 else ""}'
    return f'{seconds} seconds'


PLAYER_LINE_MAX = 4000  # characters in one player message
UNSUPPORTED_RULING = 'This physical action needs a room/rules ruling beyond the test slice.'


def asked_away(words):
    return ASKING.sub(' ', words)
# Short beats (plan update #3): a heavy turn may open on just a fitting check call, and the
# engine holds the description for the roll; the next turn delivers it scaled to the result.
STALL_KINDS = _HELD_KINDS
HELD_RULE = (
    'Kit opened this turn on a check; the roll is in. Deliver the held description now, in full and '
    'not another call: what anyone would notice always lands, and the roll scales the rest (a high '
    'roll adds what the check found, per accepted_public_event; a low one gets the plain view).')
HELD_NO_ROLL_RULE = (
    'Kit opened last turn on a check and the player did not roll. The held description is still owed: '
    'deliver it now, in full, as the plain view (what anyone would notice), and answer this move too. '
    'No new check call until it is delivered.')
# The held description is delivered when the narration shows at least this many of the held
# area's own visible things (fixture-free: the cue words come from the room's facts).
HELD_CUES_NEEDED = 2
_CUE_STOP = frozenset('''about above after again along also around away back been before behind being below
beside between beyond both down each from have here into just like more most near none only other over
past same some someone something still such than that their them then there these they this those
through under very what when where which while with within without would your stands sits hangs lies
over over'''.split())
SHORT_BEAT_LINE = ('A short beat is a whole turn: one real reaction plus a narrowing question or an '
                   '"are you sure?" before a risky act (ask_clarification, scope call). Do not pad it.')
STALL_LINE = ('Heavy turn: you may open on just a fitting check call (scope call, roll_call set, a sheet '
              'skill); the engine holds the description for the roll. Only an earned check: would you call '
              'it if the answer were instant? If not, describe now. Not while a due hook must land.')

# Host loop, in the packet. A plain GPT has no worker to keep warm: one message is one prepare
# and one complete. Measured 2026-10-04: the engine is ~0.3 s; retries are the wait.
def _with_patter_labels(runtime, result):
    """A clarify or a roll can carry the next section's label pass. The player already has a line."""
    try:
        if not str(runtime.source().get('id') or '').startswith('adv-'):
            return result
        from . import kit_labels
        request = kit_labels.patter_request(runtime.path)
    except Exception:
        return result
    if not request:
        return result
    return {**result, 'label_request': request}


def play_card_text():
    """docs/PLAY_CARD.md, verbatim, so the opening packet and the file cannot drift."""
    return (Path(__file__).resolve().parents[1] / 'docs' / 'PLAY_CARD.md').read_text(encoding='utf-8')


PER_TURN = (
    'One message = one prepare + one complete. Do not reread docs. '
    'a.txt -> prepare --one-pass --action-file a.txt -> o.json '
    '{"decision","performance","manifest":{"session":"<hash>","room":"<hash>"}} '
    '-> complete --turn-id <id> --input-file o.json -> show spoken. '
    'On reject, paste fix, same turn_id, once. '
    'roll_call, clarify, risk_confirm, reaction: that commit is the whole turn. '
    'Yes on a waiting opening returns spoken. Shapes on the opening are the examples.')

FIELD_SHAPES = {
    'manifest': {'session': '<session_manifest.hash>', 'room': '<room_manifest.hash>'},
    'public_brief.mirror': 'steady energy, standard, dry humor: meet the even pace and let the answer land.',
    'player_note': {'note': 'none', 'evidence_turns': [], 'replaces': 'none'},
    'player_note_real': {'note': 'Tests NPCs with direct questions before trusting them.',
                         'evidence_turns': ['this_turn'], 'replaces': 'none'},
    'player_mood': {'read': 'neutral', 'cue': 'none'},
    'player_mood_quoted': {'read': 'curious', 'cue': 'look around the landing'},
    'public_brief': {
        'tactic': 'Let the lit window and the rope bell carry the beat.',
        'reply_to': 'none', 'scope': 'feature',
        'kit_focus': 'Hold the bell and the lit window; do not invent who is inside.',
        'callback': 'none',
        'mirror': 'steady energy, standard, dry humor: meet the even pace and let the answer land.',
        'npc_notice': 'none'},
    'reacts_to': 'Kit only: 2+ words quoting a public line (the player on npc_reply); other speakers use "none"',
    'feature_floor': 'at least 80 words across non-Kit segments, in at least 2 segments',
    'kit_segment': {'speaker': 'Kit', 'text': 'Where next?', 'reacts_to': 'the landing stays wet'},
}


def stall_check(plan, action_kind):
    """Kit's first commit on a heavy turn is only a check call (room entry, a first look,
    a way through); the description is held for the roll."""
    return (action_kind in STALL_KINDS and plan.get('public_brief', {}).get('scope') == 'call'
            and bool(plan.get('roll_call')))


def check_short_beat(plan, body, state):
    """A stall calls a real sheet-skill check, never twice before the roll, never in place of a
    due hook; and the roll turn delivers the held description, not another call."""
    if stall_check(plan, body['kind']):
        require(kit_agenda.called_skill(plan['roll_call'].get('skill')) is not None,
                'A stall check on a heavy turn calls a skill check the roll can answer (e.g. Perception)')
        require(not ((state.get('pending_check') or {}).get('held')),
                'A held description is already waiting on the roll; deliver it before calling another')
        require(not body.get('story_due'),
                'A due hook lands this turn; do not stall it behind a check')
    if body.get('held_description') and body.get('roll_call_policy', 'deliver') == 'deliver':
        require(plan['public_brief']['scope'] == 'feature',
                'The held description is due now: describe the place in full (feature scope), '
                'scaled to the roll; not another call')
        require(not plan.get('roll_call'),
                'A held description is owed; deliver it before calling another check')


def held_cues(source, state, area, threshold=None):
    """The held area's own visible things, as cue words: the room's visible facts there (and
    through a threshold the check looked across), its name, and who is there."""
    areas = {area}
    if threshold:
        areas |= set(((source.get('exits') or {}).get(threshold) or {}).get('areas') or ())
    texts = [fact.get('text') or '' for fact in (source.get('facts') or {}).values()
             if fact.get('area') in areas and fact.get('visible')]
    texts += [(source.get('areas') or {}).get(key, {}).get('name') or '' for key in areas]
    texts += [actor.get('name') or '' for actor in (state.get('actors') or {}).values()
              if actor.get('location') in areas and actor.get('visible', True)]
    words = {w for text in texts for w in re.findall(r"[a-z]{4,}", text.casefold()) if w not in _CUE_STOP}
    return sorted(words)


def check_held_delivered(held, spoken):
    """HARD: the turn a held description is due actually describes the held place."""
    if not held:
        return
    text = spoken.casefold()
    found = [cue for cue in held.get('cues') or () if re.search(r'\b' + re.escape(cue[:-1] if len(cue) > 5 else cue), text)]
    require(len(found) >= min(HELD_CUES_NEEDED, len(held.get('cues') or ())),
            f"The held {held['kind']} description is due: describe the place itself (what anyone there "
            f"would notice: e.g. {', '.join((held.get('cues') or [])[:6])}), not just this move")


def _answer_total(text, skill):
    """The total in an answer-and-roll line ("The door. 14", "Perception 14", an Avrae line)."""
    bare = roll_total(text)
    if bare is not None:
        return bare
    found = [roll for roll in kit_rolls.rolls(text) if roll.label not in ('attack', 'initiative')]
    if found and (found[0].label in (None, skill) or skill in (text or '').casefold().replace(' ', '_')):
        return found[0].total
    if re.search(r'\b(?:room|area|dc)\s+\d+', text or '', re.I):
        return None
    tail = re.search(r'(?<![\w.])(\d{1,2})\s*[.!]?\s*$', (text or '').strip())
    if tail and not re.search(r'\b(?:room|area)\s+$', (text or '')[:tail.start()], re.I):
        return int(tail.group(1))
    named = re.search(r'\b' + re.escape(skill).replace('_', r'[\s_]+') + r'\s+(\d{1,2})\b', text or '', re.I)
    return int(named.group(1)) if named else None


def roll_total(action):
    """The total in a bare or stated roll line, or None."""
    text = action.translate(_TYPOGRAPHIC).strip()
    bare = re.fullmatch(r'(?:i\s+)?(?:rolled|roll|got)?\s*(?:an?\s+)?(\d{1,2})\s*[.!]?', text, re.I)
    if bare:
        return int(bare.group(1))
    stated = kit_rolls.rolls(text)
    return stated[0].total if stated else None



def _roll_certainty(text, skill):
    """How sure the tools are that a typed number is the waiting roll: "sure" for a bare number
    or a roll line ("12", "I rolled 12", "Perception 14"); "unsure" for a number inside other words."""
    plain = str(text or '').translate(_TYPOGRAPHIC).strip()
    if re.fullmatch(r'(?:i\s+)?(?:rolled|roll|got)?\s*(?:an?\s+)?\d{1,2}\s*[.!]?', plain, re.I):
        return 'sure'
    if re.search(r'\b(?:i\s+)?(?:rolled|got)\s+(?:an?\s+)?\d{1,2}\b', plain, re.I):
        return 'sure'  # he says it is a roll ("Perception? I rolled a 15.")
    stated = kit_rolls.rolls(plain)
    if len(stated) == 1 and (stated[0].label == skill or stated[0].label is None and len(plain.split()) <= 4):
        return 'sure'
    return 'unsure'


def _reading_resolution(reading, action, kind='called_check'):
    """Her turn for a typed number the tools read as a roll. Placed as the tools read it when they
    are sure, and as table talk (the check still waiting) when not; her roll_answer moves it."""
    if reading['certainty'] == 'sure':
        return Resolution(kind, reading['public'], list(reading['as_roll']))
    return Resolution('feature_act', act_event(action), [_not_a_roll_beat(reading)])


def _not_a_roll_beat(reading):
    # Tagged as table talk: the called check stays owed and the next number still answers it.
    return {'type': 'beat', 'tags': ['table_talk', 'not_a_roll'],
            'evidence': 'Player said: %s. Kit ruled it is not the roll; the %s check still waits.'
                        % (reading.get('said') or '', str(reading.get('skill') or '').replace('_', ' '))}


ROLL_ANSWERS = ('roll', 'mine', 'not_a_roll')


def roll_answer(plan, reading):
    """What she ruled about the tools' reading: roll (resolve it as read), mine (his roll, the
    outcome is hers to rule), not_a_roll (the check still waits). Left out, a sure reading stands
    and an unsure one is not taken as a roll. Any other word is read the same way, with no refusal."""
    said = str((plan or {}).get('roll_answer') or '').strip().casefold().replace(' ', '_').replace('-', '_')
    if said.startswith('not') or said in ('no', 'none', 'false'):
        return 'not_a_roll'
    if said in ('mine', 'hers', 'kit', 'judged', 'ruled'):
        return 'mine'
    if said:
        return 'roll'
    return 'roll' if reading.get('certainty') == 'sure' else 'not_a_roll'


def _roll_if_she_says(body, plan):
    """The turn's events as her roll_answer rules the tools' reading of his number."""
    reading = body.get('roll_reading')
    if not reading:
        return body
    answer = roll_answer(plan, reading)
    if answer == 'roll':
        events, public = list(reading['as_roll']), reading['public']
    elif answer == 'mine':
        events = [{'type': 'beat', 'tags': ['roll_ruled_by_kit'],
                   'evidence': 'Player rolled %s for %s; Kit rules the outcome herself.'
                               % (reading.get('total'), str(reading.get('skill') or '').replace('_', ' '))},
                  {'type': 'pending_check', 'check': None,
                   'rolled': {'skill': reading.get('skill'), 'total': reading.get('total')},
                   'evidence': 'The called check is rolled; Kit rules the outcome.'}]
        if reading.get('kind') == 'prepared':
            events.append({'type': 'prepared_roll', 'clear': True, 'evidence': 'Kit ruled it herself.'})
        public = reading['public']
    else:
        events, public = [_not_a_roll_beat(reading)], act_event(body.get('action') or '')
    return {**body, 'events': events, 'public_event': public, 'roll_answer': answer}

CHECK_REQUEST_RULE = (
    'The player asks for a check. Kit decides the skill (the player never picks it and never rolls '
    'first; a skill they named is a request, never the call). DCs stay hidden. '
    'One line does both: ask what they are focusing on, and call the skill. '
    '"Feet or the door? Either way, roll me Perception." A question alone is another round trip. '
    'Do not ask which skill. Or decline in a line and resolve from what is plain. '
    'The player\'s next message is the answer and the roll together; your tools read their number and show it to you with your prepared outcome, and your roll_answer rules it.')


# A room feature the file declares (a fact's ``handling``: a tub, a chest, a well) is acted
# on by its own nouns. Getting into it means landing on whatever is stored in it.
def _feature_entry(nouns):
    return re.compile(r'\b(climb|get|sit|lie|lay|jump|hop|step|lower|slide|settle|bathe|soak|lounge)'
                      r'\w*\b[^.]*?\b(in|into)\b[^.]*?\b(?:' + nouns + r')\b')
# Handling a feature takes a hands-on verb whose own object is the feature, at most four words
# on ("I search the old chest", "I crouch by the tub", "I look inside the chest", "what's in
# the tub?"). A look or a watch toward it ("I look at the chest", "his eyes flick toward the
# chest") is free description, never the feature's handling (watchroom playtest).
def _feature_handled(nouns):
    gap = r"(?:\s+(?!(?:toward|towards|at|or|and|while|whether)\b)[\w'-]+){0,4}?\s+"
    return re.compile(
        r"\b(?:search|searches|inspect|inspects|examine|examines|check|checks|open|opens|rummage|rummages|"
        r"crouch|crouches|kneel|kneels|squat|squats|lean over|leans over|bend over|bends over)\b" + gap +
        r"(?:" + nouns + r")\b"
        r"|\b(?:look|looks|peer|peers|reach|reaches|feel|feels)\s+(?:\w+\s+)?(?:in|inside|into|under|beneath|behind)\b"
        + gap + r"(?:" + nouns + r")\b"
        r"|\bwhat(?:'?s| is) (?:in|inside|under)\b" + gap + r"(?:" + nouns + r")\b"
        r"|\banything (?:in|inside|under)\b" + gap + r"(?:" + nouns + r")\b")


SOCIAL_WORDS = _lazy.regex(
    r'\b(ask|say|tell|talk|speak|offer|bargain|propose|accuse|call out|sit|greet|hello|wait|listen|'
    r'wager|help|deal|promise|refuse|decline|pay|flirt|wink|smile|laugh|bow|introduce|threaten|'
    r'intimidate|join|bet|watch|observe|nod|shrug|thank|insist|warn|demand|charm|compliment|stare|'
    r'glare|question|doubt|mock|tease|chat|banter|gossip|joke|toast|cheer|praise|admire|comment|remark|'
    r'apologi[sz]e|haggle|challenge|chuckle|grin|sigh|whistle|hum)(s|es|d|ed|ing)?\b')
# Harmless table gestures and postures: the PC's own body at rest or at play, never an act on
# the room or on someone. A posture verb ("lean back", "kick back", "stretch"), or any verb
# whose own object is the PC's own body part ("clean my nails", "crack my knuckles").
GESTURE = _lazy.regex(
    r"\b(?:lean|leans|leaning|relax|relaxes|stretch|stretches|yawn|yawns|settle|settles|slouch|slouches|lounge|"
    r"lounges|sprawl|sprawls|fidget|fidgets|kick(?:s|ing)? back|put(?:s|ting)? (?:my|his|her) feet up|"
    r"raise(?:s|d)? a toast|cross(?:es)? (?:my|his|her) (?:arms|legs))\b"
    # Showing empty hands: "I hold up empty hands", "Nik raises his open palms".
    r"|\b(?:hold|holds|holding|raise|raises|raising|show|shows|showing|spread|spreads)\s+(?:up\s+)?"
    r"(?:my|his|her|their|both|empty|open)\s+(?:\w+\s+)?(?:hands|palms)\b"
    r"|\b\w+\s+(?:my|his|her|their)\s+(?:\w+\s+)?(?:nails|fingernails|knuckles|fingers|ears|whiskers|nose|"
    r"chin|neck|feet|legs|arms|hair|beard|eyebrows?|brow|shoulders|teeth|lips)\b")


# A feature is moved only as the verb's own object ("tip the heavy tub over"), not as a place
# something moves toward ("move my chair closer to the tub").
def _feature_moved(nouns):
    return re.compile(r"\b(?:tip|tips|overturn|overturns|flip|flips|lift|lifts|move|moves|push|pushes|shove|"
                      r"shoves|tilt|tilts|drag|drags|roll|rolls)\s+(?:(?!(?:to|toward|towards|near|by|beside|"
                      r"next|closer|over|up|against|from|into|onto)\b)[\w'-]+\s+){0,3}(?:" + nouns + r")\b")


@dataclass(frozen=True)
class RoomWords:
    """What the router needs from the room file: the nouns of its handled features (fact id
    by noun) and the words naming the exits the PC can take from here (exit id by word)."""
    features: tuple = ()
    exits: tuple = ()
    inward: tuple = ()  # exits from an outside area into the room: what "I step in" takes

    def feature_in(self, words):
        """The feature the words are about: the one named first ("I look inside the chest
        beside the sarcophagus" is the chest), the longer noun on a tie. Not file order."""
        best = None
        for noun, fact in self.features:
            found = re.search(r'\b' + re.escape(noun) + r's?\b', words)
            if found and (best is None or (found.start(), -len(noun)) < best[0]):
                best = ((found.start(), -len(noun)), noun, fact)
        return best[1:] if best else None


EXIT_STOPWORDS = {'the', 'a', 'an', 'to', 'of', 'into', 'and', 'way', 'back', 'out'}


def room_words(source, state):
    """RoomWords for the PC's area, from the room file alone."""
    source, state = source or {}, state or {}
    area = state.get('area')
    # A feature's ``parts`` (the carcass's claw) name it as surely as its nouns do.
    # A hidden feature (an unfound trapdoor) is not there for the router until it is found.
    known = set(state.get('known_facts') or ())
    features = tuple((noun.casefold(), key) for key, fact in (source.get('facts') or {}).items()
                     if isinstance(fact, dict) and fact.get('area') == area and fact.get('handling') and
                     (fact.get('visible') or key in known)
                     for noun in list(fact['handling'].get('nouns') or ()) + list(fact['handling'].get('parts') or ()))
    exits, called_words = [], []
    place = (source.get('areas') or {}).get(area) or {}
    here_words = set(re.findall(r"[a-z]+", ' '.join(str(place.get(f) or '') for f in ('name', 'called')).casefold()))
    for key in state.get('known_exits') or ():
        edge = (source.get('exits') or {}).get(key) or {}
        if area not in edge.get('areas', ()):
            continue
        own = [word for word in re.findall(r"[a-z]+", str(edge.get('name') or '').casefold())
               if word not in EXIT_STOPWORDS]
        # A word of the place the PC stands in names none of its exits: in the Mill Yard, "the
        # mill" is not the way to Mill Bridge (#247). Kept only when it is all the name has.
        for word in [word for word in own if word not in here_words] or own:
            exits.append((word, key))
        for word in edge.get('aliases') or ():
            word = str(word).casefold()
            if word and word not in EXIT_STOPWORDS:
                exits.append((word, key))
        # The area it leads to names it too ('I head into the cellar', #150 fuzz), unless
        # that word already names another exit.
        for there in edge.get('areas', ()):
            called = ((source.get('areas') or {}).get(there) or {}).get('called') if there != area else None
            for word in re.findall(r"[a-z]+", str(called or '').casefold()):
                if word not in EXIT_STOPWORDS and len(word) > 3:
                    called_words.append((word, key))
    exits += [(word, key) for word, key in called_words
              if not any(word.rstrip('s') == w.rstrip('s') for w, k in exits + called_words if k != key)]
    inside = set(kit_rooms.room_areas(source)) if source.get('areas') else set()
    inward = tuple(key for key in state.get('known_exits') or ()
                   if area not in inside and area in ((source.get('exits') or {}).get(key) or {}).get('areas', ()) and
                   inside & set(((source.get('exits') or {}).get(key) or {}).get('areas', ())))
    return RoomWords(features, tuple(exits), inward)


# Leaving by an exit named as the verb's object, at most three words on: "I take the stair
# down", "I duck through the tunnel", "I slip out the back door". Further off, the exit is
# where something else happens ("I take the key from the door").
EXIT_OBJECT_VERBS = (r'take|takes|use|uses|climb|climbs|duck|ducks|crawl|crawls|slip|slips|descend|descends|'
                     r'ascend|ascends|squeeze|squeezes|pass|passes|run|runs|hurry|hurries|go|goes|walk|walks')


def _exit_object(words, exit_words):
    names = r'doors?' + (r'|(?:' + exit_words + r')s?' if exit_words else '')
    return re.search(r'\b(?:' + EXIT_OBJECT_VERBS + r')\b(?:\s+[\w\']+){0,3}?\s+(?:' + names + r')\b', words)


# Going back the way the PC came, with no exit named (the exit chooser takes the one they came
# in by). Narrow on purpose: "I go back to the table" is not leaving.
RETRACING = _lazy.regex(r"\b(?:retrace[sd]?|retracing)\b|\bback the way (?:i|we) came\b|"
                       r"\b(?:go|head|walk|turn)s? back (?:out|the way)\b")
GOING_BACK = _lazy.regex(r"\b(?:back|return|returns|retrace[sd]?|retracing|the way (?:i|we) came|came in)\b")


# Moving, in any tense: "Nik steps through the iron door", "she went out" (watchroom playtest).
MOVING = _lazy.regex(r"\b(?:make for|makes for|leave|leaves|leaving|left|go|goes|going|went|walk|walks|walked|walking|move|moves|"
                    r"moved|moving|step|steps|stepped|stepping|"
                    # with an exit named: "I cross the bridge to the mill yard" (#247)
                    r"cross|crosses|crossed|crossing|travel|travels|travelled|traveled|travelling|traveling|"
                    r"makes? (?:my|our|his|her|their) way)\b")
# Going in with no exit named: "I step in", "Nik goes inside". The exit chooser takes the
# one exit from here that leads into the room.
GOING_IN = _lazy.regex(r"\b(?:go|goes|went|step|steps|stepped|walk|walks|walked|head|heads|come|comes|move|moves|"
                      r"hop|hops|hopped|duck|ducks|ducked|pop|pops|popped|slip|slips|slipped)"
                      r"\s+(?:on\s+|right\s+|back\s+)?(?:in|inside)\b(?!\s+(?:the|a|an|my|his|her)\b)")
# The PC's own open hand is not an act on the room: "I keep my hands open".
_OPEN_EXIT = (r"\b(?:open|opens|opening)\b(?:\s+[\w']+){0,2}?\s+(?:the\s+)?(?:{names})\b"
              r"|\b(?:the\s+)?(?:{names})\b(?:\s+[\w']+){0,1}?\s+(?:open|wider)\b"
              r"|\b(?:hands?|palms?|arms?)\s+open\b"
              # Knocking at an exit is announcing oneself, not an act on the room.
              r"|\b(?:knock|knocks|knocked|knocking|rap|raps|rapped|tap|taps|tapped)\b(?:\s+[\w']+){0,2}?"
              r"\s+(?:on|at)\s+(?:the\s+)?(?:\w+\s+)?(?:{names})\b")


def _opens_an_exit(words, exit_words, strip=False):
    """Opening an exit here (or one's own hands), never passing through it. Exits in this
    model are passable; going through is the exit route, checked first. With ``strip`` the
    words come back without that phrase, so the rest of the action still routes."""
    names = r'doors?' + (r'|(?:' + exit_words + r')s?' if exit_words else '')
    pattern = re.compile(_OPEN_EXIT.replace('{names}', names))
    return pattern.sub(' ', words) if strip else bool(pattern.search(words))


def _bare_name(edge):
    """An exit's name without its article: 'the iron door' -> 'iron door'."""
    return re.sub(r'^(?:the|a|an)\s+', '', str((edge or {}).get('name') or '').casefold().strip())


ADDRESS_WORDS = _lazy.regex(r"\b(you|you're|your|yours|yourself|y'all)\b")
SEATING = _lazy.regex(r"\b(?:take|takes|taking|took)\s+(?:a|the|that|an empty|the empty|my|his|her|their)\s+"
                     r"(?:seat|chair|stool|place)\b|"
                     r"\b(?:move|moves|scoot|scoots|pull|pulls|drag|drags|shift|shifts|edge|edges|slide|slides|"
                     r"turn|turns)\s+(?:my|his|her|their|the|a)\s+(?:chair|stool|seat)\b|\bpull(?:s)? up a chair\b|\b(?:sit|sits|sat|sitting) down\b")
GEAR_SET = _lazy.regex(r"\b(?:sling|slings|slung|stow|stows|strap|straps|set|sets|lay|lays|put|puts|rest|rests|hang|"
                      r"hangs)\b[^.?!]{0,30}\b(?:shield|weapon|sword|axe|bow|crossbow|staff|pack|rapier|mace)\b"
                      r"[^.?!]{0,30}\b(?:on(?:to)? (?:my|his|her|their) back|aside|down|away|against|by (?:my|his|her|their)"
                      r" (?:chair|feet|side)|at (?:my|his|her|their) feet|under the (?:table|chair))\b")
# Harmless acts that need no ruling: they happen as declared (PR 145 playtests).
SIMPLE_ACT = _lazy.regex(r"\b(?:(?:hold|holds|holding|raise|raises|raising|lift|lifts|lifting)\s+(?:up\s+)?(?:my\s+|his\s+|her\s+|their\s+|a\s+|the\s+)?"
                        r"(?:light|lantern|torch|candle|lamp|staff)|light\s+(?:up|a|my|the)\b|crouch\w*|kneel\w*|"
                        r"squat\w*|wait\w*|lean\w*|tap|taps|tapped|tapping|knock\w*|sweep\w*|brush\w*|wipe\w*|"
                        r"dust\w*|sniff\w*|nod\w*|shrug\w*|stand\w*|sit|sits|sat|back\s+up|backs\s+up|"
                        r"hop\w*|step\w*|walk\w*|pace\w*|circle\w*)\b")
# A search, investigation or check is never a simple act, even with a step or a walk in it
# ('I walk the wall and search it for seams'): it goes to Kit's call (#150 playtest).
SEARCH_INTENT = _lazy.regex(r"\b(?:search\w*|investigat\w*|examin\w*|inspect\w*|prob(?:e|es|ing)|"
                           r"rummag\w*|scour\w*|check\w*\s+(?:\w+\s+){0,4}?for|check\w*\s+(?:each|every|all|its)\b|checking\s+(?!on\b|in\b|out\b|my\b)\w+s\b|check\w*\s+(?:the|it|that|behind|under|inside|around)\b|feel\w*\s+(?:\w+\s+){0,3}for|"
                           r"(?:look|looks|looking)\s+for|"
                           # #150 retest 2: hunting, going over, poking around, studying, sifting,
                           # looking behind; search intent anywhere in the sentence.
                           r"hunt\w*\s+(?:\w+\s+){0,3}?for|go(?:es|ing)?\s+over\s+(?:\w+\s+){1,4}?(?:inch by inch|carefully|closely|for)|"
                           r"inch by inch|poke\w*\s+(?:around|about|through)|pok(?:e|es|ing)\s+(?:at|into)\s+(?:the|a)\b|"
                           r"rifl(?:e|es|ing)\s+through|sift\w*|comb\w*\s+(?:through|over)|pore\w*\s+over|"
                           r"stud(?:y|ies|ying)\s+(?:\w+\s+){0,4}?(?:closely|carefully|for)|stud(?:y|ies|ying)\s+(?:the|it|its|each|every)\b|"
                           r"scrutini\w*|(?:look|looks|looking|peer\w*|peek\w*)\s+(?:behind|beneath|underneath|under)\b|"
                           r"pat\w*\s+(?:\w+\s+){0,3}?down|pat(?:s|ting)?\s+down|test\w*\s+(?:\w+\s+){0,4}?for|once-over|"
                           r"prod\w*|listen\w*\s+for\s+(?:a\s+)?hollow|look\w*\s+closely|"
                           r"for\s+(?:any\s+|a\s+|the\s+)?(?:traps?|seams?|gaps?|hidden\b|secret|catch|latch|lever|draft|"
                           r"compartments?|anything\s+(?:hidden|odd|unusual|out of place|loose))|srch|"
                           r"run\w*\s+(?:my|his|her)\s+(?:hands?|fingers?|palms?)\s+(?:along|over|across)\s+(?:\w+\s+){0,4}?(?:for|seams?|gaps?|cracks?|hunting|looking|feeling))\b")
# An act on a thing in the room, declared by the PC ("I yank the manacles off the wall",
# "Wait, before I roll, I pry the stone loose"): Kit rules it as an ordinary turn and may
# call a check. It beats talk words around it ("wait") (#150 retest 3).
OBJECT_ACT = _lazy.regex(r"(?:^|[.!;,]\s*|\band\s+)i\s+(?:\w+ly\s+)?(?:yank|pull|rip|tear|wrench|pry|prise|lift|heave|push|"
                        r"drag|kick|twist|turn|pour|cut|tie|throw|toss|dig|scrape|wedge|jam|pound|hammer|unscrew|"
                        r"shake|rattle|tug|smash|break|force|climb|grab|pick up|scratch|wipe|rub|press|pull on|"
                        r"burn|ignite|douse|extinguish)"
                        r"(?:s|ed|ing)?\b[^.!?]*?\b(?:the|a|an|some|this|that|those|these|its|each)\b")
# Off-script fire or dousing: a playable ruling, not a silent pending_ruling.
# "Light" is only a fire-making verb when a flame or fuel is the object, so
# "I hold up a light" stays a simple act.
BURN_ACT = _lazy.regex(
    r"(?:^|[.!;,]\s*|\band\s+)(?:i\s+)?(?:\w+ly\s+)?(?:"
    r"burn|ignite|douse|extinguish|set\s+fire\s+to|"
    r"set\s+(?:the|a|an|this|that)\s+\w+(?:\s+\w+){0,2}\s+on\s+fire|"
    r"light(?:s|ed|ing)?\s+(?:the|a|an|some|this|that)\s+"
    r"(?:fire|torch|lamp|lantern|candle|brazier|wagon|cart|fuse|kindling)"
    r")\b")
# A thing in the room the act is aimed at, not a person: an article and a noun.
AIMED_AT_THING = _lazy.regex(r"\b(?:the|a|an|this|that|those|these|each|every)\s+(?:\w+\s+){0,2}?\w{3,}")
# Refusals stay only for exploits and impossibilities (and attempts on a person, which
# need the fight or social machinery): stealing, pocketing, killing everyone, wishing.
EXPLOIT = _lazy.regex(r"\b(?:steal|steals|stealing|pocket|pockets|pocketing|all (?:the )?(?:gold|treasure|loot)|"
                     r"every(?:thing|one)|instantly|automatically|infinite|wish|teleport\w*|fly|flies|levitat\w*|"
                     r"kill\w*|dead|dies|falls dead)\b|"
                     r"\b(?:him|them|guard|warden|man|woman|dealer|orc|goblin|person|throat|neck|heart)\b")
PHYSICAL_VERBS = r'(steal|pocket|grab|pick up|smash|break|hide|climb|force|open|disarm|burn|ignite|douse|extinguish)'
# A declared physical act: "I grab the ring", "I quickly open the door". When an NPC has
# just asked the player something, only this shape still counts as physical; a verb
# inside an answer ("I was hoping to find something to steal") is speech.
DECLARED_PHYSICAL = _lazy.regex(r'(^|[.!;]\s*)(i|i\s+\w+ly)\s+' + PHYSICAL_VERBS + r'\b')


def npc_addressed_player(spoken):
    """True when an NPC line in a public turn asks the player something or speaks to them."""
    for line in (spoken or '').splitlines():
        speaker, _, text = line.partition(':')
        if is_npc_speaker(speaker) and (
                '?' in text or ADDRESS_WORDS.search(text.translate(_TYPOGRAPHIC).lower())):
            return True
    return False


# A clause the player negates ("I don't search the rubble", "not going in yet", "I won't
# attack") says what does not happen: it is dropped before routing (#150 fuzz: negation).
NEGATED = _lazy.regex(r"\bwithout\s+(?:stepping|going|walking|moving)\s+(?:in|inside|through)\b|\b(?:i\s+)?(?:don't|dont|do not|won't|wont|will not|am not|i'm not|not)\s+"
                     r"(?:going\s+(?:to\s+)?|gonna\s+|yet\s+)?(?!only\b|just\b)[a-z]+\b(?:\s+(?:in|through|out|inside|"
                     r"the\s+\w+|it|yet))*(?:\s+yet)?", re.I)
# Plain looks the router missed (#150 fuzz): 'What do I see?', 'Lookin around', 'Describe
# the floor', 'I eye the flagstones', 'I listen at the lid'.
PLAIN_LOOK = _lazy.regex(r"\bwhat\s+do\s+i\s+see\b|\blookin'?\b|^\s*describe\b|\bi\s+eye\b|"
                        r"\blisten\w*\s+at\b|\bwhat\s+(?:does|do)\s+(?:the\s+)?[\w ]+\s+look\s+like\b|"
                        r"\b(?:i|and)\s*look\s+(?:at|over)\b")


_PASSAGE_WORDS = _lazy.regex(r"\b(?:door|doors|doorway|arch|archway|threshold|gate|passage|corridor|hall|"
                            r"tunnel|stair|stairs|opening|gap|entrance|exit|room|chamber)\b")


def _moves_through_exit(words, room):
    """MOVE_THROUGH, but 'go through the goblin beds looking for…' (pr150d T14) is going
    through a heap of things, not through a way out: only 'in/into/inside/out', 'enter', or
    'through/past' a door, passage or named exit is movement."""
    exit_words = {word for word, _ in (room.exits if room else ())}
    for match in MOVE_THROUGH.finditer(words):
        if not re.search(r'\b(?:through|past)\s*$', match.group(0)):
            return True
        after = ' '.join(words[match.end():].split()[:5])
        if _PASSAGE_WORDS.search(after) or any(re.search(r'\b' + re.escape(w) + r's?\b', after) for w in exit_words):
            return True
        if not re.search(r'\b(?:the|a|an|these|those|this|that)\b', after):
            return True  # 'I go through' with nothing named: the way on
    return False


def _acts_on_a_thing(words, room):
    """A hands-on act aimed at something that is not a door or exit ('I push on the seam …,
    then peek down the tunnel', pr150d T20): the act is the turn, the peek rides along."""
    exit_words = {word for word, _ in (room.exits if room else ())}
    for match in OBJECT_ACT.finditer(words):
        noun = re.split(r'\b(?:to|on|at|against|into|of|with|for|so|and|but|then|,)\b|[,.;!?]',
                        words[match.end():])[0].split()[:2]
        if not noun or noun[0] in ('eye', 'eyes', 'ear', 'ears', 'face', 'cheek', 'hand', 'hands', 'palm'):
            continue  # an eye to the crack: perceiving, not handling
        aimed = ' '.join(noun)
        if not THRESHOLD_GAP.search(aimed) and not _PASSAGE_WORDS.search(aimed) and \
                not any(re.search(r'\b' + re.escape(w) + r's?\b', aimed) for w in exit_words):
            return True
    return False


def room_intent(action, addressed=False, room=None):
    """Conservative routing; unrecognized text remains conversation or clarification.

    Only the narration outside quotation marks decides whether an action is
    physical, a check, or combat, so quoted speech ("pay up or I'll kill you")
    routes as a social bid instead of a pending physical ruling.

    `addressed` is True when the previous public turn had an NPC ask the player a
    question or speak to them. Then an unquoted reply that is not clearly a physical
    act is the player answering, i.e. social speech (playtest 03: Nik's plain answer
    to the dealer's question was refused as an unsupported physical action). Combat,
    stealth, exits, and the room's named checks still route as before.

    `room` (RoomWords) carries the room file's own words: its handled features and its
    exits' names. Without it only general words route (a door, "out").
    """
    text = action.translate(_TYPOGRAPHIC)
    room = room or RoomWords()
    if is_ooc(text) or kit_lifecycle.is_confirmation(text):
        return 'social'
    quoted = bool(QUOTED_SPEECH.search(text))
    words = QUOTED_SPEECH.sub(' ', text).lower().replace(' thru ', ' through ').replace('ilook ', 'i look ')
    words = NEGATED.sub(' ', words)
    words = re.sub(r"\b(?:hands|palms|arms)\s+(?:open|wide)\b|\bopen\s+(?:hands|palms|arms)\b", ' ', words)
    words = re.sub(r"\bchek", 'check', words).replace('trapz', 'traps')
    # A readied stance ("ready to cast", "poised to strike") is not the act itself.
    words = re.sub(r"\b(?:ready|readying|readied|prepared|poised|set)\s+to\s+(?:cast|attack|strike|fire|shoot|"
                   r"fight|swing|throw)\b", ' ', words)
    violent = re.compile(r'\b(attack|attacks|stab|stabs|shoot|shoots|kill|kills)\b')
    # A capitalized name mid-sentence is someone ("I attack Uktarl"), in any room.
    names = tuple(word.casefold() for word in re.findall(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z'-]+)",
                                                          QUOTED_SPEECH.sub(' ', text)) if word != 'I')
    if any(kit_combat.aimed_attack(words, verb, names) for verb in violent.finditer(words)) or \
            re.search(r'\b(initiative|fireball)\b', words) or (
            # The target follows the cast ("cast fire bolt at the goblin"); "toss a stone into the
            # thicket, ready to cast" is an object thrown at a place, not a spell at someone.
            re.search(r'\bcast\b(?:\s+[\w-]+){0,4}?\s+(at|on|against|into)\s+(him|her|them|the|it|his)\b', words)
            and not re.search(r'\b(?:detect magic|light|identify|mending|prestidigitation|guidance)\b', words)):
        return 'combat'
    if re.search(r'\b(cast|casts|casting)\b', words) or re.search(r'\bdetect(?:s|ing)?\s+magic\b', words) and \
            not re.match(r"\s*(?:is|does|do|can|could|would|will|what|how|has)\b", words) and '?' not in words:
        # 'Detect Magic, not as a ritual' names the spell without 'cast' (#157, pr150d T7).
        return 'spell'  # a spell aimed at nobody (Detect Magic, Light...) is not combat
    early = asked_away(words)
    if SEARCH_INTENT.search(early) and not addressed and not _moves_through_exit(early, room) and \
            not GOING_IN.search(early) and not re.search(r'\b' + PHYSICAL_VERBS + r'\b', early) and \
            not OBJECT_ACT.search(early) or (SEARCH_INTENT.search(words) and not quoted and not addressed and
                                            CHECK_ASK.search(words)):
        # Search, examine or investigate anywhere in the sentence beats a move, a gesture or
        # talk around it ('run my fingers along the mortar, hunting for a catch', 'head over to
        # the door, checking it for traps'), and a handled feature's free look: a bid for a
        # check (docs/INTENT_PRECEDENCE.md). Going through or in first stays a move.
        return 'search'
    exit_named = bool(room.exits) and re.search(
        r'\b(?:' + '|'.join(re.escape(word) for word, _ in room.exits) + r')s?\b', words)
    if (THRESHOLD_LOOK.search(words) or PERCEIVING.search(words)) and NOT_ENTERING.search(words) and \
            (THRESHOLD_GAP.search(words) or exit_named) and (room.exits or room.inward) and \
            not _acts_on_a_thing(words, room):
        return 'threshold_look'
    if THRESHOLD_LOOK.search(words) and (THRESHOLD_GAP.search(words) or exit_named) and \
            not MOVE_THROUGH.search(words) and (room.exits or room.inward) and not _acts_on_a_thing(words, room):
        # Looking or listening through a gap, or down a named exit ('I peer down the stair
        # into the hall'), from where the PC stands: perception, not movement (#97 p2b).
        return 'threshold_look'
    if STEALTH_INTENT.search(words) or (
            re.search(r'\b(quietly|silently|softly)\b', words) and
            re.search(r'\b(walk|move|step|go|leave|head|edge|slip)\w*\b', words) and
            re.search(r'\b(door|past|out)\b', words)):
        return 'stealth'
    feature = room.feature_in(words)
    exit_words = '|'.join(re.escape(word) for word, _ in room.exits)
    named_exit = re.search(r'\bdoors?\b', words) or (exit_words and re.search(r'\b(?:' + exit_words + r')s?\b', words))
    if BACK_TO_DOOR.search(words) and not MOVE_THROUGH.search(words) and not RETRACING.search(words) and \
            (room.exits or room.inward):
        # Backing up to a doorway is taking a place at it, not leaving through it (PR 145
        # bug 18: 'I step back to the door and look over the chest' walked out of the room).
        return 'observe'
    if MOVING.search(words) and (named_exit or (re.search(r'\bout\b', words) and not feature)) or room.inward and GOING_IN.search(words) \
            or re.search(r'\b(head|heads|charge|charges|barge|barges|burst|bursts|continue|continues)\b', words) and named_exit \
            or named_exit and _exit_object(words, exit_words) or RETRACING.search(words) \
            or named_exit and re.search(r'^\s*back\s+(?:through|out|in)\b|\bpush(?:es)?\s+(?:through|past)\b', words):
        return 'exit'
    if feature:
        nouns = re.escape(feature[0]) + 's?'
        if _feature_moved(nouns).search(words):
            return 'move_feature'
        if _feature_entry(nouns).search(words):
            return 'enter_feature'
        if _feature_handled(nouns).search(words) and not ADDRESS_WORDS.search(words):
            # The 6c baseline's contradictory tub rule: a question about what is in a feature
            # went to Kit's invention oracle while the room forbade inventing the contents. The
            # file keys the contents (the feature's ``holds`` fact) and a plain look at a
            # visible feature is free (call 2), so a look or question into it resolves here,
            # from the file, with no invention.
            return 'inspect_feature'
        if re.search(r'\b(look|looks|looking|glance|glances|peer|peers|gaze|gazes)\b', words) and \
                not SOCIAL_WORDS.search(words):
            return 'observe'  # a look toward the feature, not into it: free description
    if OBSERVE.search(words):
        return 'observe'
    if SEATING.search(words) or GEAR_SET.search(words):
        # Sitting down, or slinging, stowing, or setting gear aside, is table business, not a
        # physical ruling ("I sling my shield onto my back and take the seat."): the decision's
        # pc_state records the gear.
        return 'social'
    door_business = bool(named_exit) and _opens_an_exit(words, exit_words)
    if door_business:
        # Opening a passable exit without going through it, from the threshold or with
        # speech ("I ease the door open, stay on the threshold, and hold up empty hands.
        # 'Easy.'"), is table business: every intent is kept in the restated event
        # (watchroom playtest), and the PC stays where they are.
        words = _opens_an_exit(words, exit_words, strip=True)
    # A question is not a declared act (watchroom T3: "Is there anywhere to hide? Could he
    # reach the bell?" stalled as a physical ruling): only the declared sentences count.
    declared = asked_away(words)
    physical = (re.search(r'\b' + PHYSICAL_VERBS + r'\b', declared) or
                (re.search(r'\btake\b', declared) and
                 re.search(r'\b(coins?|ring|gear|key|cards|deck|treasure)\b', declared)))
    if physical and (not addressed or DECLARED_PHYSICAL.search(words.strip()) or
                     re.search(r'(^|[.!;]\s*)i\s+take\b', words.strip())):
        # Aimed at a thing in the room, it is an ordinary turn Kit rules (she may call a
        # check); only exploits and attempts on a person stay refused (#150 retest 2b).
        return 'unsupported_action'
    if OBJECT_ACT.search(declared) and not quoted:
        return 'unsupported_action'  # the engine's handlers first, then Kit's ruling (ordinary_attempt)
    if SEARCH_INTENT.search(declared) and not quoted and not addressed and not door_business:
        # A search ('I walk the wall and search it for seams', 'pace, feeling for gaps') is a
        # bid for a check: Kit calls one or declines (#150 retest: these were refused as
        # needing the DM's call; at f5e0a7d they were simple acts with no roll).
        return 'search'
    if PLAIN_LOOK.search(words) and not quoted and not ADDRESS_WORDS.search(words):
        return 'observe'
    if kit_moves.NOTICE_OBJECT_RE.search(words) and kit_moves.notice_intent(words) and not quoted and \
            not ADDRESS_WORDS.search(words):
        # Scanning or watching for someone hidden is a look ("I scan the thickets for anyone
        # watching"): Perception, never talk, even though 'watching' is also a social word.
        return 'observe'
    if re.match(r"\s*(?:what|how)\s+an?\b|\s*(?:wow|huh|ooh|hmm|ah|oh)\b[^a-z]*$", words):
        return 'social'  # an exclamation ('What a strange place.')
    if '?' in words and not quoted and not addressed and not door_business and declared.strip() and \
            not SOCIAL_WORDS.search(declared) and not ADDRESS_WORDS.search(declared):
        # Talk, an act and a question in one message ("Matching set. I look over the helm.
        # Does it glow?"): the declared act goes through and Kit answers the question in the
        # same turn (PR 145 playtests: the whole message was read as speech).
        if PERCEIVING.search(declared):
            return 'observe'
        if SIMPLE_ACT.search(declared) and not SEARCH_INTENT.search(declared):
            return 'simple_act'
    if re.search(r'\b(attack|attacks|stab|stabs)\b', declared) and AIMED_AT_THING.search(declared) and not quoted:
        return 'unsupported_action'  # a strike at a thing ('I attack the brazier'): Kit's ruling
    if quoted or door_business or '?' in words or SOCIAL_WORDS.search(words) or ADDRESS_WORDS.search(words) or \
            GESTURE.search(words) or violent.search(words):
        # A violent verb that reached here is aimed at nobody: an idiom or a gesture
        # ("shoot the breeze", "kill time"), which is table talk, not a strike.
        return 'social'
    if addressed:
        return 'social'  # an answer to the question the NPC just asked
    if PERCEIVING.search(words):
        # A look or listen with no physical verb is free perception, never a physical ruling
        # ('I peer ahead.', 'I listen.'): a pending ruling must not stall a plain look (#97 p2b).
        return 'observe'
    if SIMPLE_ACT.search(words) and not SEARCH_INTENT.search(words):
        return 'simple_act'
    if re.match(r"\s*(?:hey|hi|hello|greetings)\b", declared) and not re.search(r'\b' + PHYSICAL_VERBS + r'\b', declared) \
            or re.search(r"\bnever\s*mind\b", declared):
        return 'social'  # a greeting or a retraction: nothing to rule
    if re.match(r"\s*(?:hmm+|right|okay|ok|well|alright|so|huh|interesting)\b[\w ,']*[.!]?\s*$", declared) and \
            not re.search(r"\bstop\b|\d", declared) and not AIMED_AT_THING.search(declared) and \
            not re.search(r'\b' + PHYSICAL_VERBS + r'\b', declared):
        return 'social'  # 'Hmm.', 'Right then.': nothing acted on, nothing to rule
    return 'unsupported_action'


def ordinary_attempt(action, source=None, state=None):
    """True when an act the engine has no ruling for is an ordinary attempt on a thing in
    the room, which Kit rules as a turn (she may call a check), not a refusal: aimed at an
    object, not an exploit, an impossibility or a person (#150 retest 2b)."""
    if is_ooc(action) or ((state or {}).get('combat') or {}).get('status') in ('running', 'awaiting_initiative'):
        return False  # in a fight the fight's machinery rules, not a free attempt
    words = asked_away(QUOTED_SPEECH.sub(' ', action.translate(_TYPOGRAPHIC)).lower())
    people = {w for name in actor_speakers(source or {}).values() for w in str(name).casefold().split()
              if len(w) > 2 and w not in ('the', 'and')}
    if people & set(re.findall(r"[a-z'-]+", words.replace("'s", ' '))):
        return False  # aimed at someone here
    return bool(AIMED_AT_THING.search(words)) and not EXPLOIT.search(words)


def detect_magic_line(auras):
    """The public Detect Magic line: for auras on objects the PC can see, a count, the
    schools and a vague area; for hidden ones only that more magic is near that the PC cannot
    place (no count, school, object or location). Kit gets the rest privately."""
    shown = [a for a in auras if not a.get('hidden')]
    hidden = len(shown) < len(auras)
    parts = []
    if shown:
        count = sum(a['count'] for a in shown)
        schools = sorted({a['school'] for a in shown if a['school']})
        areas = list(dict.fromkeys(a['area'] for a in shown if a['area']))
        parts.append(f"You sense {'a magical aura' if count == 1 else f'{count} magical auras'} within 30 feet"
                     + (f" ({', '.join(schools)})" if schools else '')
                     + (f", from {' and '.join(areas)}" if areas else '') + '.')
    if hidden:
        parts.append('You sense magic within 30 feet' + (' as well' if shown else '') +
                     ', but nothing you can see carries it, and you cannot pin it to a place.')
    return ' '.join(parts)


def detect_magic_auras(source, area):
    """Every magical aura Detect Magic senses in ``area``: one entry per fact the room marks
    magical, with its school, how many objects carry it, what they are and where (from
    the fact's optional "magic_objects"; else one aura, placed by the fact alone)."""
    auras = []
    for key, fact in ((source or {}).get('facts') or {}).items():
        if not (isinstance(fact, dict) and fact.get('area') == area and fact.get('magic')):
            continue
        objects = fact.get('magic_objects') if isinstance(fact.get('magic_objects'), dict) else {}
        count = objects.get('count')
        # Counted in public only when the room says the objects can be seen (magic_objects
        # "visible": true, or a visible fact with no objects), placed only by a vague "area"
        # ("the east alcove"); anything else (a ring buried in bones, unmarked objects) is
        # sensed but never named, counted or located (#150 retest: leak).
        shown = objects.get('visible') is True if objects else fact.get('visible') is True
        area_hint = objects.get('area') if shown and isinstance(objects.get('area'), str) else ''
        auras.append({'fact': key, 'hidden': not shown, 'area': area_hint.strip(),
                      'school': fact['magic'].strip().casefold() if isinstance(fact['magic'], str) else None,
                      'count': count if type(count) is int and count > 0 else 1,
                      'what': str(objects.get('what') or '').strip(), 'where': str(objects.get('where') or '').strip(),
                      'text': fact.get('text', '')})
    return auras


def _clean_sentence(text):
    """One whole, player-facing sentence: capitalised, at least four words, ends a sentence."""
    text = ' '.join(str(text or '').split())
    return bool(re.match(r"^[\"'(]?[A-Z]", text)) and len(text.split()) >= 4 and \
        text.endswith(('.', '!', '?', '."', ".'")) and not INTERNAL_LABELS.search(text)


def perceivable_lines(runtime):
    """What the player has perceived here: the read-aloud heard so far (kit_perform)."""
    from . import kit_opening, kit_perform
    try:
        data, beat = kit_opening._load(runtime)
        if not beat:
            return ()
        heard = tuple(kit_perform._heard_quotes(beat, (data or {}).get('burst') or ''))
        if heard:
            return heard
        # The source-checked read-aloud burst the opening speaks, sentence by sentence.
        from . import kit_skim
        burst = (data or {}).get('burst') or ''
        return tuple(line for line in (kit_skim._sentences(burst) or ()) if line) if data.get('status') == 'accepted' else ()
    except Exception:
        return ()


INITIATIVE_PENDING_LINE = ('The fight is on and initiative is pending. Kit takes your initiative roll and '
                           'runs the order from there. No turn was committed.')


class RoomAdjudicator:
    def __init__(self, perception=None, insight=None, roll=None, sleight_of_hand=None, source=None,
                 npc_roll=None, kit_dice=None):
        self.perception = perception
        self.insight = insight
        self.roll = roll
        self.npc_roll = npc_roll  # the NPC's behind-the-screen d20 (tests); else seeded
        self.kit_dice = kit_dice  # die(sides) for the dice Kit rolls herself (tests seed it); else honest
        self.sleight_of_hand = sleight_of_hand
        self.source = source  # the mounted room's source; prepare_turn refreshes it every turn
        self.last_said = ''   # Kit's last public line, for the exit in view (one resolve)

    def mount(self, source):
        """Point this adjudicator at the room mounted now. This is the only room-derived
        state it holds: router words, features, exits, procedures, tolls, attitudes and the
        fight config are all read from ``self.source`` on each call, and the texture palette
        cache is keyed by room id."""
        self.source = source

    def resolve(self, action, revision, state, addressed=False, last_said='', choice=None):
        """``choice``: Kit's structured read of the reply to an open reaction or flourish window
        ({'react': <id>|'decline'|'unclear', 'cast_in_avrae'?, 'slot_level'?} or {'flourish':
        'describe'|'new_action'|'unclear'}); the engine checks it is legal and never reads intent."""
        self.last_said = last_said or ''
        self.choice = choice
        # The open-ask gate: an ask the engine left open (a reaction window, the damage of a hit on
        # his turn, a called check) takes this message as its answer before anything reads it as a
        # new deed. A message with no answer in it, or an explicit cancel, yields the ask.
        answered, state, yielded = self._open_ask(action, revision, state)
        if answered is not None:
            return self._offer_downed(answered)
        if yielded is not None and yielded.get('final') is not None:
            return self._offer_downed(yielded['final'])
        try:
            result = self._resolve_open(action, revision, state, addressed, choice)
        except PendingRuling:
            if yielded is None or not yielded['resolution'].public_event:
                raise
            # The yield itself is a committed turn (the round ran on); the rest of the words had
            # no ruling of their own, so they add nothing (Kit voices them).
            return self._offer_downed(yielded['resolution'])
        if yielded is not None:
            first = yielded['resolution']
            result = dataclasses.replace(result, public_event=f'{first.public_event} {result.public_event}'.strip(),
                                         events=list(first.events) + list(result.events))
        return result

    def _resolve_open(self, action, revision, state, addressed, choice):
        book = kit_triggers.book_check(self.source or {}, state) if not is_ooc(action) else None
        if book and not state.get('pending_check'):
            total = kit_triggers.check_roll(action, book['check']['skill'])
            if total is not None:
                # The book asked for this roll before its moment ("tell me the total"): the
                # number answers it, even before the engine has called it.
                return self._book_check_outcome(Resolution('observe', '', []), book, state.get('area'),
                                                total, action, revision, state)
        try:
            try:
                if (choice or {}).get('go'):
                    # Kit named the exit (kit_acts go): the words are not read again.
                    result = self._go_declared(choice['go'], action, revision, state)
                else:
                    result = self._resolve(action, revision, state, addressed)
            except RollNeeded as needed:
                result = self._call_roll(needed, action, revision, state)
        except PendingRuling as exc:
            # A physical act the engine has no ruling for, where a known feature a room trigger
            # watches is in reach ('I climb onto the carcass', 'I push it open', 'I heave the
            # stone slab aside'), is Kit's ruling, not a refusal: she declares handles or none.
            near = str(exc).startswith(UNSUPPORTED_RULING) and not is_ooc(action) and \
                (self.source or {}).get('triggers') and kit_triggers.disturb_targets(self.source, state)
            if near:
                # Not hands-on ('I take a step toward the claw'): Kit's to voice, nothing to
                # declare (no offer; #97 review P1-E).
                result = self._feature_act(action, self._handles_offer(action, state, None))
            elif (offered := self._declare_instead(exc, action, revision, state)):
                # In a running fight on his turn, Kit declares the deed (combat_acts, #122).
                return offered
            elif str(exc).startswith(UNSUPPORTED_RULING) and ordinary_attempt(action, self.source, state):
                # An ordinary attempt on a thing in the room is Kit's turn to rule (#150 retest 2b).
                result = self._kit_ruling(action, state)
            elif (offered := self._go_instead(exc, action, state)):
                # Words the engine cannot read, with a way out of here: Kit says whether he goes
                # (kit_acts go). Left undeclared, he stays: her turn stands (docs/rebuild/KIT_FIRST_LOOP.md).
                return offered
            else:
                raise
        if state.get('standing_check') and result.kind not in STANDING_KEEPS and \
                not any(e.get('type') == 'standing_check' for e in result.events):
            # The PC turned to something else (spoke up, fought, bet): the attempt is over.
            result = dataclasses.replace(result, events=list(result.events) + [
                {'type': 'standing_check', 'check': None,
                 'evidence': f'The standing {state["standing_check"]["skill"]} result ends: the PC turned '
                             f'to something else ({result.kind}).'}])
        waiting = (state.get('combat') or {}).get('awaiting') or {}
        if waiting.get('kind') == 'flourish_window' and (choice or {}).get('flourish') == 'new_action' and \
                not any(e.get('type') == 'combat_state' for e in result.events):
            # Kit read a new act during the flourish: the flourish is passed and the round runs on after it.
            fight = self._fight(action, revision, state)
            if any(e.get('type') == 'move' for e in result.events) and fight.fight:
                # He left the area with the new act (d1c): nobody is in his reach any more.
                fight.break_contact('they left the area')
            public, events = fight.pass_flourish()
            kind = INTERSTITIAL_KIND if (fight.fight or {}).get('awaiting') else result.kind
            # The round he leaves behind resolves where it happened: its events land before his move.
            moves = [e for e in result.events if e.get('type') == 'move']
            rest = [e for e in result.events if e.get('type') != 'move']
            result = dataclasses.replace(result, kind=kind, public_event=f'{result.public_event} {public}'.strip(),
                                         events=rest + list(events) + moves)
        if (self.source or {}).get('attitudes') and not is_ooc(action):
            # Behind the screen: an NPC may notice what the PC is doing (runtime/kit_attitude.py).
            hidden = kit_attitude.check_events(self.source, state, action, revision,
                                               lambda skill, words: self._pc_score(skill, words, state),
                                               self.npc_roll)
            if hidden:
                result = dataclasses.replace(result, events=list(result.events) + hidden)
        if (self.source or {}).get('_opening_verified') and result.public_event == 'They speak to the room.' \
                and not is_ooc(action):  # a rules question to Kit is table talk, never a call across the road
            # The source-attested people, not guessed prose, determine whom a
            # conversation can address. An unrevealed NPC is never treated as a
            # cooperative visible speaker; the host still resolves their response.
            mentioned = None
            for key in (self.source.get('_opening_people') or ()):
                actor = (state.get('actors') or {}).get(key) or (self.source.get('actors') or {}).get(key) or {}
                name = str(actor.get('name') or '').strip()
                state_actor = (state.get('actors') or {}).get(key) or {}
                if (name and name.casefold() in str(action or '').casefold() and
                        state_actor.get('status') != 'hidden' and
                        state_actor.get('visible', True)):
                    mentioned = name
                    break
            # Speech already in the player's declaration was spoken. Never ask
            # the player to repeat it; Kit's next reply can be the NPC's answer
            # when that answer is justified by this scene and the actor's goals.
            already_spoke = bool(QUOTED_SPEECH.search(action.translate(_TYPOGRAPHIC)))
            if mentioned:
                public = ('You address %s.' if already_spoke else
                          'You address %s. What do you say?') % mentioned
            else:
                where = (self.source.get('_opening_place') or '').strip()
                place = ' across the %s' % where if where else ''
                public = ('You call out%s.' if already_spoke else
                          'You call out%s. What do you say?') % place
            result = dataclasses.replace(result, public_event=public)
        if (self.source or {}).get('_opening_verified') and result.kind == 'observe' and not (
                state.get('pending_check') or kit_rolls.stated_skill(action)):
            hidden = [key for key in (self.source.get('_opening_people') or ())
                      if key not in (self.source.get('_opening_staged_people') or ())
                      and (state.get('actors', {}).get(key) or {}).get('status') == 'hidden']
            discoveries = list(self.source.get('_opening_discoveries') or ())
            notice_holds = bool((self.source.get('_opening_notice') or {}).get('holds')) or bool(
                discoveries)
            if hidden or notice_holds:
                # A look at a source-attested notice beat goes through the one skill picker
                # (runtime/kit_moves.py): looking for anything hidden is Perception, never the
                # Investigation fallback (fullrun-01 T4). The player rolls: a passive never
                # answers a look (Brendon, 2026-12-13: passives are armor class).
                from . import kit_moves
                skill, _why = kit_moves.pick_skill(action)
                result = self._call_roll(RollNeeded(skill), action, revision, state)
        if (self.source or {}).get('triggers'):
            result = self._offer_handles(result, action, state)
            # Only arrival fires on the engine's own read; a disturbance needs Kit's declared
            # handles (runtime/kit_acts.py), resolved at commit by declared_handling.
            # No trigger in this scene: a look does not invent a fight.
            fired = kit_triggers.entered(self.source, state, result)
            if fired and isinstance(fired[0].get('check'), dict) and not state.get('pending_check'):
                result = self._call_book_check(result, fired[0], action, revision)
            elif fired:
                result = self._spring(result, *fired, action, revision, state)
        if result.kind != 'exit' and choice is None:
            result = self._also_named_move(result, action, state)
        if result.kind == 'exit' and (choice is None or set(choice) == {'go'}):
            result = self._also_after_entry(result, action, revision, state)
        if result.kind in ('observe', 'threshold_look') and BACK_TO_DOOR.search(QUOTED_SPEECH.sub(' ', action).lower()):
            key = self._threshold_exit(action, state)
            if key:
                # Backing up to a doorway is a position the PC now holds (PR 145 playtest bug 18).
                result = dataclasses.replace(result, events=list(result.events) + [
                    {'type': 'pc_position', 'at_exit': key,
                     'evidence': f'Player declared: {action[:200]}. Resolution: the PC stands at that doorway.'}])
        return self._offer_roll(self._offer_go(self._offer_fight_over(
            self._offer_combat_acts(self._offer_downed(result), action, state), state), action, state))

    @staticmethod
    def _offer_roll(result):
        """A roll the tools called for the player's act reaches Kit as a flag (runtime/kit_flags.py):
        call it, rule without it, or ignore it (Book A rerun, 2026-12-15: "Roll Stealth for it"
        came back to her as a line she had to say)."""
        if result.kind != 'check_called':
            return result
        called = next((e.get('check') for e in result.events if e.get('type') == 'pending_check' and e.get('check')), None)
        if not called or not called.get('skill'):
            return result
        return dataclasses.replace(result, offers={**(result.offers or {}), 'roll': {'skill': called['skill']}})

    # What main's parser says when it cannot read a deed: in a running fight on his turn these
    # become Kit's declaration (combat_acts), not a pending ruling (#122). A missing roll stays an ask.
    UNREAD = (UNSUPPORTED_RULING, 'Who are you attacking, and with what?', 'The room file gives no ruling')

    def _declare_instead(self, exc, action, revision, state):
        """A deed main's parser could not read, on his turn in a running fight: nothing is
        resolved from the words; the turn offers combat_acts and Kit must declare it (her
        declaration wins; an object or environment act she declares is the ruling). Declaring
        none, or leaving the key out, means nothing is resolved: her turn stands as she told it
        (docs/rebuild/KIT_FIRST_LOOP.md)."""
        if is_ooc(action) or (self.choice or {}).get('combat_acts') is not None or \
                not str(exc).startswith(self.UNREAD):
            return None
        fight = state.get('combat') or {}
        if fight.get('status') != 'running' or fight.get('awaiting') or fight.get('pc_down'):
            return None
        offer = kit_combat_acts.offer(self.source, state)
        if not offer or not self._fight(action, revision, state).pc_turn_now():
            return None
        event = {'type': 'beat', 'tags': ['combat_declare'],
                 'evidence': f'Player declared: {action}. Resolution: Kit declares the combat acts '
                             '(combat_acts); nothing changed from the words alone.'}
        # What the tools made of his words is a reading on her screen; declaring nothing resolves
        # nothing and her turn stands (docs/rebuild/KIT_FIRST_LOOP.md).
        return Resolution('feature_act', act_event(action), [event],
                          offers={'combat_acts': {**offer, 'tools_read': player_message(str(exc))}})

    def _go_offer(self, state):
        """The known exits from where the PC stands, {id: label}, or None. Standing at a threshold
        (an outside area), the way in is labelled as the way in: "Into <place> (he is outside it
        now)". The room file's own label there can read "The way back to <place>", which Kit took
        for leaving and asked about four turns running (Book A long run, the landing)."""
        source = self.source or {}
        area, exits = state.get('area'), source.get('exits') or {}
        areas = source.get('areas') or {}
        start = source.get('starting_area')
        outside = bool((areas.get(area) or {}).get('outside')) and start in areas and start != area
        offer = {}
        for key in state.get('known_exits') or ():
            edge = exits.get(key) or {}
            if area in edge.get('areas', ()):
                label = str((edge.get('labels') or {}).get(area) or edge.get('name') or key)
                if outside and start in edge.get('areas', ()) and not edge.get('secret'):
                    label = 'Into %s (they are outside it now)' % ((areas.get(start) or {}).get('name') or start)
                offer[key] = label
        return offer or None

    def _offer_go(self, result, action, state):
        """Out of a fight, offer go (kit_acts; docs/rebuild/KIT_NAMES_THE_MOVE.md): Kit says whether
        the PC leaves and by which known exit, however he put it. The engine's read is the hint;
        at commit her declaration replaces it (declare). When the engine read a move, it reaches
        her as a flag (runtime/kit_flags.py): she picks the exit, another exit or that he stays,
        or ignores it; unanswered, he stays (Book A table test, 2026-12-15: "I step out" moved him
        into the loft though she left go out and her words kept him where he was)."""
        moved = next((e.get('exit') for e in result.events if e.get('type') == 'move'), None)
        had = (result.offers or {}).get('go')
        if had and moved and had.get('from', state.get('area')) != state.get('area'):
            # "I go into the mill and study the flour": the rest of the words were read in the
            # new place, and that read offered the new place's exits, so the engine's own move
            # was never put to her (Book A rerun, 2026-12-15). The move is from here.
            had = None
        # Offered whatever the tools read his words as (table talk included): a misread never takes
        # her go away; the hint is the reading. In a fight it is offered only beside fight_over: the
        # fight ends in her story, and the move out goes with it.
        fighting = _in_a_fight(state, result)
        if self.choice or had or result.kind == INTERSTITIAL_KIND or \
                fighting and not (result.offers or {}).get('fight_over'):
            return result
        exits = self._go_offer(state)
        if not exits:
            return result
        offer = {'exits': exits, 'hint': moved if moved in exits else None,
                 'from': state.get('area'), 'ends': self._exit_ends(state, exits),
                 **({'after_fight': True} if fighting else {})}
        places = self._known_places(state)
        if places:
            offer['places'] = places
        areas = (self.source or {}).get('areas') or {}
        doors = [key for key in exits
                 if any(area != state.get('area') and (areas.get(area) or {}).get('room_link')
                        for area in (((self.source or {}).get('exits') or {}).get(key) or {}).get('areas', ()))]
        if doors:
            # These lead into another place: whether he stops at its way in or goes on inside is
            # hers to say (arrival is contextual), so the flag offers both.
            offer['doors'] = doors
        return dataclasses.replace(result, offers={**(result.offers or {}), 'go': offer})

    def _go_instead(self, exc, action, state):
        """Words the engine has no ruling for, out of a fight, with a known way out of here: the
        turn offers go with the engine's answer as its fallback. Nothing changes from the words."""
        if is_ooc(action) or self.choice or not str(exc).startswith(self.UNREAD) or _in_a_fight(state):
            return None
        exits = self._go_offer(state)
        if not exits:
            return None
        event = {'type': 'beat', 'tags': ['go_declare'],
                 'evidence': f'Player declared: {action}. Resolution: Kit says whether they leave (go); '
                             'nothing changed from the words alone.'}
        places = self._known_places(state)
        return Resolution('feature_act', act_event(action), [event],
                          offers={'go': {'exits': exits, 'hint': None, 'tools_read': player_message(str(exc)),
                                         'ends': self._exit_ends(state, exits),
                                         **({'places': places} if places else {})}})

    def _exit_ends(self, state, exits):
        """{exit id: [the far place's id and name]} for the offered exits, so go "to" can name the
        place one step away as she says it (Book A bench: "to": "Mill Yard", one hop off, was
        refused as no known place in all six runs)."""
        source = self.source or {}
        areas, edges = source.get('areas') or {}, source.get('exits') or {}
        ends = {}
        for key in exits or ():
            for area in (edges.get(key) or {}).get('areas', ()):
                if area != state.get('area'):
                    ends[key] = [area, str((areas.get(area) or {}).get('name') or area)]
        if state.get('rooms') and ends:
            # A doorway into another room he knows answers to that room's own name too.
            try:
                routes = kit_rooms.known_routes(source, state)
            except (InvalidChange, OSError, ValueError, KeyError):
                routes = {}
            for room_id, route in routes.items():
                if len(route['hops']) == 1 and route['hops'][0]['exit'] in ends:
                    ends[route['hops'][0]['exit']] += [room_id, route['name']]
        return ends

    def _go_declared(self, decl, action, revision, state):
        """Kit declared the PC leaves by a known exit (kit_acts go, checked against the offer): he
        goes, unless the exit is blocked."""
        if decl.get('to'):
            return self._go_walk(decl, action, revision, state)
        key = decl['exit']
        require(key in (self._go_offer(state) or {}), f'go.exit {key} does not lead from here')
        blocked = self._exit_blocked(key, state, revision)
        if blocked:
            return blocked
        event = {'type': 'move', 'exit': key, **({'into': True} if decl.get('into') is True else {}),
                 'evidence': f'Player declared: {action[:300]}. Kit declared go {key} ({decl.get("how") or "walk"}).'}
        return self._still_sensing(Resolution('exit', self._exit_text(key, state, 'go'), [event]), key, state)

    def _known_places(self, state):
        """Places he has been, more than one way on, with the known way to each
        (runtime/kit_rooms.known_routes): {room id: {label, hops}}."""
        if not state.get('rooms') or not self.source:
            return {}
        try:
            routes = kit_rooms.known_routes(self.source, state)
        except (InvalidChange, OSError, ValueError, KeyError):
            return {}
        places = {}
        for key, route in routes.items():
            if len(route['hops']) < 2:
                continue  # one way on is an exit, offered as one
            through = route['through']
            places[key] = {'label': '%s, back the way they know%s.' % (
                route['name'], ', through ' + ' and '.join(through) if through else ''), 'hops': route['hops'],
                'name': route['name'], 'through': through}
        return places

    def _go_walk(self, decl, action, revision, state):
        """Kit's words walk him to a place he knows (go "to"): the first step is the move, the rest
        ride on it and the commit walks them, mounting each room (runtime/state_context.py)."""
        place = self._known_places(state).get(decl['to'])
        require(place, f'go.to {decl["to"]} is not a place they know the way to from here')
        first, rest = place['hops'][0], place['hops'][1:]
        blocked = self._exit_blocked(first['exit'], state, revision)
        if blocked:
            return blocked
        event = {'type': 'move', 'exit': first['exit'], **({'into': True} if first.get('into') else {}),
                 'then': [dict(hop) for hop in rest], 'to': decl['to'],
                 'evidence': f'Player declared: {action[:300]}. Kit declared go to {place["name"]} '
                             f'({decl.get("how") or "walk"}), by the way they know.'}
        text = 'You go back to %s%s.' % (place['name'], ', through ' + ' and '.join(place['through'])
                                         if place['through'] else '')
        return Resolution('exit', text, [event])

    def _offer_combat_acts(self, result, action, state):
        """On his turn in a running fight, offer combat_acts (runtime/kit_combat_acts.py): Kit
        may declare the turn's acts, entry by entry, and at commit they replace the engine's
        read of the words (declare). Left out, the engine's own read stands."""
        if is_ooc(action) or (self.choice or {}).get('combat_acts') is not None:
            return result
        fight = state.get('combat') or {}
        if fight.get('status') != 'running' or fight.get('awaiting') or \
                not any(e.get('type') == 'combat_state' for e in result.events):
            return result
        offer = kit_combat_acts.offer(self.source, state)
        if not offer:
            return result
        return dataclasses.replace(result, offers={**(result.offers or {}), 'combat_acts': offer})

    # An explicit cancel of the open ask ("forget the damage", "never mind the roll").
    _CANCEL_ASK = re.compile(r"\b(?:cancel|never\s*mind|forget\s+(?:it|that|about\s+it|the\s+(?:roll|damage|check))|"
                             r"scratch\s+that|skip\s+(?:it|that|the\s+(?:roll|damage|check))|no\s+roll)\b", re.I)
    # A cancel aimed at the roll itself ("never mind the damage", "skip the roll", "damage, forget
    # it"): it cancels even with a number in the message. A loose one ("scratch that, it was 6
    # damage") does not beat the amount the message states, and "no damage to the prisoner" is
    # about someone else, not the roll.
    _CANCEL_THE_ROLL = re.compile(
        r"\b(?:cancel|never\s*mind|forget(?:\s+about)?|scratch|skip|no|drop)\s+(?:the\s+|that\s+|my\s+|this\s+)?"
        r"(?:damage\s+)?(?:roll|damage|dmg|check)\b(?!\s+(?:to|on|for|against|from)\b)|"
        r"\b(?:roll|damage|dmg|check)\s*[,:;-]?\s*(?:cancel(?:led)?|"
        r"never\s*mind|forget\s+(?:it|that)|scratch\s+that|skip\s+(?:it|that))\s*(?:[.!;,]|$)", re.I)
    # Never damage (Nagatha's #127 re-review): a d20, a check, save or skill, an ability, a natural.
    # A message with one of these and a number re-asks: a missed answer only re-asks, a wrong one kills.
    _NOT_DAMAGE = re.compile(
        r"(?<![a-z])d20\b|\bnat(?:ural)?\b|\bchecks?\b|\bsav(?:e|es|ing)\b|\bthrows?\b|\bto[- ]?hit\b|\binit\b|"
        r"\b(?:" + '|'.join(pc_sheet.ABILITIES) + r")\b|\b(?:strength|dexterity|constitution|intelligence|wisdom|"
        r"charisma)\b|\b" + _SKILL_NAMES + r"\b", re.I)
    # A number that is a count, a distance, coins or a time, not a roll.
    _UNIT_AFTER = (r"(?!\s*(?:ft\b|feet|foot|'|squares?|steps?|paces?|yards?|gp\b|gold|coins?|sp\b|cp\b|pp\b|%|"
                   r"x\b|times|minutes?|rounds?|turns?|hours?|days?|of\b|more\b|potions?|arrows?|bolts?|darts?))")
    _NUMBER = re.compile(r"(?<![\w.+-])(\d{1,3})(?![\w.]\w|\w)" + _UNIT_AFTER, re.I)
    # The number the message names as its roll: "6 total", "a total of 6", "rolled a 6", "got 6",
    # "damage 6", "dmg: 6".
    _NAMED_TOTAL = re.compile(r"(?<![\w.+-])(\d{1,3})\s+total\b|\btotal(?:\s+(?:of|is|was))?\s*[:=]?\s*(\d{1,3})\b", re.I)
    _AFTER_ROLLED = re.compile(r"\b(?:rolled|rolls|got|damage|dmg)\b\s*(?:(?:a|an|me|is|was|of)\s+)?[:=]?\s*`?"
                               r"(\d{1,3}|[a-z]+(?:-[a-z]+)?)\b(?![\w.]\w)" + _UNIT_AFTER, re.I)
    # Words a message that is just its number may carry ("It's 6.", "That's 6 points", "Six!").
    _FILLER = frozenset("i it its it's was is that thats that's ok okay so um uh just a an the for total points pts "
                        "deal deals dealt did do roll rolled got yeah yes oh hmm me my and lol haha ha heh alright right "
                        "sure well fine cool ah er erm huh wow welp yep yup k kk".split())

    def _open_ask(self, action, revision, state):
        """(answer, state, yielded): ``answer`` is the Resolution of the open ask this message answers,
        else None. A yielded ask comes back as {'resolution', 'final'}: the yield's own Resolution,
        to put before the message's own, and ``final`` when nothing else may resolve this turn; then
        ``state`` is the state after the yield, for the message to resolve on."""
        if not isinstance(action, str) or not action.strip() or is_ooc(action) or not self.source:
            return None, state, None
        narration = QUOTED_SPEECH.sub(' ', action.translate(_TYPOGRAPHIC))
        cancel = bool(self._CANCEL_ASK.search(narration))
        current = state.get('combat') or {}
        waiting = current.get('awaiting') or {}
        if waiting.get('kind') == 'reaction_window' and kit_combat.config(self.source):
            # The window's answer is Kit's structured read (choice); the engine checks it is legal.
            resumed = self._resume_checkpoint(action, revision, state)
            if resumed:
                return resumed, state, None
        pending = current.get('pending') if isinstance(current.get('pending'), dict) else {}
        if pending.get('needs') == 'damage' and pending.get('holds_turn') and not waiting and \
                current.get('status') == 'running' and kit_combat.config(self.source):
            amount, extra, doubt, kind = self._damage_answer(action, state, pending)
            if self._CANCEL_THE_ROLL.search(narration):
                cancel = True
            elif amount == 0:
                return self._zero_damage(action, revision, state, pending), state, None
            elif amount:
                return self._answer_damage(action, amount, revision, state, pending, extra, kind), state, None
            elif doubt or (not cancel and '?' in narration):
                # A question, or a number that may be a roll but is not read as this damage: Kit
                # answers it and the ask stays open (a missed answer only re-asks).
                return self._ask_stays_open(action, revision, state, pending, doubt), state, None
            return (None,) + self._yield_damage(action, revision, state, pending, cancel)
        if state.get('pending_check') and not waiting:
            check = state['pending_check']
            if cancel and not check.get('held'):
                after = copy.deepcopy(state)
                after.pop('pending_check', None)
                clear = {'type': 'pending_check', 'check': None,
                         'evidence': f"The player called off the {check['skill']} check called on turn "
                                     f"{check['called_turn']}."}
                return None, after, {'resolution': Resolution('called_check', '', [clear]), 'final': None}
            if not cancel:
                called = self._resolve_called(action, revision, state)
                if called:
                    return called, state, None
        return None, state, None

    def _damage_answer(self, action, state=None, pending=None):
        """(amount, ignored, doubt, kind) for the open damage ask. ``amount`` is the damage the message
        reports, read only where it is plainly the roll: an Avrae damage field, a stated amount
        ("4 piercing damage"), a dice expression's total ("1d4 (4) + 2 = 6", never a d20), a number
        named as the total or right after rolled/got/damage/dmg, or a message that is just the
        number ("6!", "six", "It's 6."). ``ignored`` counts further damage rolls (only the first
        counts; a labelled extra field of the same Avrae block, "Damage (Sneak Attack)", adds to it).
        An explicit damage field or "N damage" wins over save, DC and check words. ``doubt``: no amount, but a number that might be a roll (a bare d20 line, a check,
        save or natural, a question, a bare number among other words that are no deed): the ask
        stays open. A labelled to-hit or an initiative is a new attack: (None, 0, False). With a question in the message
        only a dice line or a stated "N damage" answers."""
        # Two damage fields run together on one line are two fields ("Damage: ... = 4 Damage: ... = 3").
        text = re.sub(r'(?<=\S)[ \t]+(?=\**damage\b[^:\n]{0,30}:)', '\n', action.translate(_TYPOGRAPHIC), flags=re.I)
        words = QUOTED_SPEECH.sub(' ', text)
        plain = kit_rolls.without_dice(re.sub(r'[*`_~]+', '', words))
        numbers = [m for m in self._NUMBER.finditer(plain)]
        try:
            stated = kit_rolls.damage(text)
            if kit_rolls.attack_total(text) is not None or kit_rolls.initiative(text) is not None:
                # A labelled to-hit or initiative is a new attack (it yields and waits); a bare d20
                # line could be that or a check, so the ask stays open. A stated damage with no to-hit
                # label ("sneak attack 4 damage") is the damage, never a new deed.
                said = re.search(r'\bto[- ]?hit\b|\binit(?:iative)?\b', words, re.I) or \
                    (not stated and re.search(r'\battack', words, re.I))
                if said or not stated:
                    return None, 0, not said, None
            found = kit_rolls.avrae(text)
            kind = kit_rolls.damage_total(text)[1]
        except InvalidChange:
            return None, 0, False, None
        # An explicit damage field or "N damage" wins over save, DC and check words (Thunderwave's
        # "CON Save" line, "he failed his save"); only then do those words mark a number as no damage.
        read = self._stated_damage(words, found, state, pending)
        if read is not None:
            return read + (kind,)
        rolled = bool(numbers) or bool(re.search(r'\d', words))
        if rolled and self._NOT_DAMAGE.search(words):
            return None, 0, True, None
        totals = kit_rolls.dice_totals(text)
        if totals:
            return max(totals[0], 0), len(totals) - 1, False, None
        if re.fullmatch(r'\s*-\s*\d{1,3}\s*[.!]?\s*', plain):
            return 0, 0, False, None  # a negative total is a roll of 0
        if '?' in words:
            return None, 0, rolled, None
        named = [int(m.group(1) or m.group(2)) for m in self._NAMED_TOTAL.finditer(plain)]
        rest = re.findall(r"[a-z']+", re.sub(r'\d+', ' ', plain.casefold()))
        spelled = [w for w in rest if self._spelled(w)]
        if not named:
            for m in self._AFTER_ROLLED.finditer(plain):
                value = int(m.group(1)) if m.group(1).isdigit() else self._spelled(m.group(1))
                if value:
                    named.append(value)
            if named and len(numbers) + len(spelled) > len(named):
                return None, 0, True, None  # "I rolled a 4 and a 2": which one?
        if named:
            return (named[0], 0, False, None) if len(named) == 1 else (None, 0, True, None)
        if len(numbers) + len(spelled) == 1 and all(w in self._FILLER or self._spelled(w) for w in rest):
            value = int(numbers[0].group(1)) if numbers else self._spelled(spelled[0])
            return value, 0, False, None
        if not numbers or self._deed(plain):
            return None, 0, False, None  # no number, or a deed with a number in it: the ask yields as before
        return None, 0, True, None

    # "Damage: ...", "wagon-side cutthroat: CON Save: ...", "Hex: 1d6 (4) = 4": (who, label, value).
    _FIELD_LINE = re.compile(r'^\s*(?:(?P<who>[^:\n]{1,40}?):\s*)?(?P<label>[^:\n]{1,40}?)\s*:\s*(?P<value>.+)$')
    _MAIN_DAMAGE = re.compile(r'damage(?:\s*\(\s*crit!?\s*\))?', re.I)
    # A field that is never extra damage on the hit, whatever its dice.
    _NOT_RIDER = re.compile(r'\b(?:to[- ]?hit|hit|dc|save|check|init(?:iative)?|effect|heal(?:ing)?|temp|meta|attack|'
                            r'roll|advantage|ac|hp|level|slot|duration|range)\b', re.I)
    # A named rider on the damage line: "plus 4 damage from hex", "+ 4 necrotic from Hex", "extra 2 damage".
    _RIDER = re.compile(r"(?:\bplus\b|\+|\b(?:extra|additional|bonus)\b)\s*(\d{1,3})(?:\s+[a-z]+)?\s+(?:damage|dmg)\b"
                        r"(?:\s+from\s+([a-z][a-z' -]*))?|"
                        r"(?:\bplus\b|\+|\b(?:extra|additional|bonus)\b)?\s*(\d{1,3})(?:\s+[a-z]+)?(?:\s+(?:damage|dmg))?"
                        r"\s+from\s+([a-z][a-z' -]*)", re.I)

    @staticmethod
    def _field_total(value):
        """(total, the rest of the field) of a damage field's value, or (None, '')."""
        found = re.search(r'=\s*(-?\d{1,3})\b', value) or re.match(r'\s*(-?\d{1,3})\b(?!\s*d\d)', value)
        return (int(found.group(1)), value[found.end():]) if found else (None, '')

    def _riders(self, text):
        """([(rider name or None, amount)], other numbers left) in the words after a damage roll."""
        riders = [((m.group(2) or m.group(4) or '').strip() or None, int(m.group(1) or m.group(3)))
                  for m in self._RIDER.finditer(text)]
        left = re.findall(r'(?<![\w.])\d{1,3}\b', self._RIDER.sub(' ', text))
        return riders, len(left)

    @staticmethod
    def _rider_key(name):
        return re.sub(r"[^a-z]", '', (name or '').casefold()) or None

    def _sum_riders(self, riders):
        """(total, notes) of a hit's riders. A rider of one name counts once (Hex and Hunter's Mark
        do not stack on one hit): the first counts, any other of its name is said to be ignored."""
        seen, total, notes = {}, 0, []
        for name, amount in riders:
            key = self._rider_key(name)
            if key and key in seen:
                shown = seen[key][0]
                notes.append(f"{shown} doesn't stack: one {shown} roll counts ({seen[key][1]}); the other is ignored.")
                continue
            if key:
                seen[key] = (name[:1].upper() + name[1:], amount)
            total += amount
        return total, notes

    def _stated_damage(self, words, found, state, pending):
        """(amount, ignored, doubt) when the message states its damage explicitly, else None.

        Main damage: an Avrae Damage (or Damage (CRIT!)) field, else a stated "N damage". The same
        hit's riders add to the first main roll: a labelled extra field of the block ("Damage (Sneak
        Attack)", "Hex", "Hunter's Mark", any non-d20 dice field that is not a to-hit, DC, save,
        check or effect) and a named rider on the damage line ("plus 4 damage from hex"). Further main
        rolls, and stray numbers after the total, are ignored and said. A roll of 0 or less is 0.
        ``doubt`` (a reason) instead when the roll names another target than the held hit's, or
        says it missed: the ask stays open."""
        clean = re.sub(r'[*`_~]+', '', words)
        mains, riders, left, whos, field_riders = [], [], 0, [], []
        for line in clean.split('\n'):
            field = self._FIELD_LINE.match(line)
            if not field:
                continue
            label, value = field.group('label').strip(), field.group('value')
            if self._MAIN_DAMAGE.fullmatch(label):
                total, rest = self._field_total(value)
                if total is None:
                    continue
                mains.append(total)
                if field.group('who'):
                    whos.append(field.group('who'))
                more, stray = self._riders(rest)
                riders += more if len(mains) == 1 else []
                left += stray
            elif re.match(r'damage\s*\(', label, re.I) or \
                    (not self._NOT_RIDER.search(label) and kit_rolls.dice_totals(value) and
                     not re.search(r'(?<![a-z])d20\b', value, re.I)):
                total, rest = self._field_total(value)
                if total is not None and len(mains) <= 1:
                    name = re.sub(r'^damage\s*\(\s*|\s*\)$', '', label, flags=re.I).strip()
                    riders.append((name, total))
                    field_riders.append((name, total))
                    more, stray = self._riders(rest)
                    riders += more
                    left += stray
        if not mains:
            stated = [amount for amount, _ in kit_rolls.damage(words)]
            more, _ = self._riders(kit_rolls.without_dice(clean))
            # A rider (a labelled extra field, or "N damage from X") is also in the stated list: it
            # is not the hit's own roll.
            for _, amount in more + field_riders:
                if amount in stated:
                    del stated[stated.index(amount)]
            named = [name for name, _ in more + field_riders if name]
            if not stated and (more or riders):
                # Nagatha's 79196b5 review (Low): a rider alone is not the hit's damage. The ask stays
                # open rather than land the rider as the whole hit (a missed answer only re-asks).
                shown = named[0] if named else 'extra'
                return None, 0, (f"That {shown} roll is extra damage on the hit, not the hit's own damage "
                                 "roll. Send the hit's Damage roll (with the extra roll, if you like).")
            if not stated:
                return None
            mains, riders = stated, riders + [r for r in more if r not in riders]
        whos += [t for _, _, t in (found or {}).get('damage') or () if t]
        reason = self._other_target(clean, whos, state, pending)
        if reason:
            return None, 0, reason
        if re.search(r'\bmiss(?:es|ed)?\b\s*!', clean, re.I):
            return None, 0, 'That roll says it missed.'
        extra, notes = self._sum_riders(riders)
        ignored = len(mains) - 1 + left
        if notes:
            amount = max(mains[0] + extra, 0)
            ignored = ' '.join(notes + ([f'Only the first damage roll counts ({amount}); the other '
                                         + ('one is' if ignored == 1 else f'{ignored} are') + ' ignored.']
                                        if ignored else []))
        return max(mains[0] + extra, 0), ignored, False

    def _other_target(self, clean, whos, state, pending):
        """The reason the damage is not this hit's: it names a foe other than the held target."""
        fight = (state or {}).get('combat') or {}
        target = (pending or {}).get('target')
        if not target or not self.source:
            return None
        foes = [key for key in (fight.get('hp') or {}) if key != 'pc']
        named = self._named_foes((clean + '\n' + '\n'.join(whos)).casefold(), foes)
        if not named or target in named:
            return None
        labels = kit_combat.labels(self.source)
        other = sorted(named)[0]
        return (f'That damage names the {labels.get(other, other).lower()}, but your hit was on the '
                f'{labels.get(target, target).lower()}.')

    # Dice terms in a roll line: '1d6 (6)', '2d4 (3, 1)', '[piercing]', '= 6', '+ 2'.
    _DICE_TERMS = re.compile(r'\b\d*d\d+\b(?:\s*\([^)]*\))?|\[[^\]]*\]|[=+-]\s*-?\d+\b|\(\s*\d+(?:\s*,\s*\d+)*\s*\)', re.I)

    def _named_foes(self, text, foes):
        """The foes the words name (Nagatha's 79196b5 review: a bare number is no foe's name, so
        '**Damage**: 1d6 (6) = `6`' never names 'giant rat 6'). Dice terms go first; a name counts only
        where a word of it appears, and a number in a name only right after that word ('Bandit 2' typed
        out still names Bandit 2). Where one foe's name sits inside a longer match of another ('bandit'
        in 'bandit 3'), only the longer one counts."""
        text = self._DICE_TERMS.sub(' ', text)
        found = []
        for key in foes:
            for name in kit_combat._names(self.source, key):
                if not re.search(r'[a-z]', name):
                    continue  # '6', '2': a bare number names nobody
                for match in re.finditer(rf'(?<![\w-]){re.escape(name)}(?![\w-])', text):
                    found.append((key, match.start(), match.end()))
        kept = {key for key, start, end in found
                if not any(other != key and o_start <= start and end <= o_end and (o_end - o_start) > (end - start)
                           for other, o_start, o_end in found)}
        return kept

    @staticmethod
    def _spelled(word):
        found = kit_rolls.number_words(word)
        return found[0][0] if len(found) == 1 and found[0][1:] == (0, len(word)) and \
            not word.isdigit() and word.casefold() not in ('a', 'an') else None

    # A deed: the message opens on his own verb ("I back off", "I want to retreat", "drink it"),
    # not on a roll, a cancel or table words ("Round 2: 6", "Never mind the captain. 6.").
    _DEED_OPEN = re.compile(r"^\W*(?:(?:ok|okay|so|then|now|and|first)\W+)*(?:i\s+(?:(?:want|try|going|am going|"
                            r"will|'ll|’ll)\s+(?:to\s+)?)?)?([a-z]+)", re.I)
    _NOT_A_DEED = frozenset("round turn total damage dmg roll rolled rolls got it it's its that that's thats nat natural no "
                            "never cancel scratch oops ok okay wait hmm um uh yeah yes plus the a an so for and "
                            "or my".split())

    def _deed(self, text):
        opened = self._DEED_OPEN.match(text)
        word = opened.group(1).casefold() if opened else ''
        return bool(word) and word not in self._NOT_A_DEED and not self._spelled(word)

    def _answer_damage(self, action, amount, revision, state, pending, ignored=0, kind=None):
        """The damage roll his held hit was waiting on: it lands on that target, then his turn ends
        and the round runs on. A second damage roll in the message is said to be ignored."""
        # The fight reads the amount read here, never the message again (a second roll in it, a
        # run-together field, a labelled extra field): "N <type> damage".
        text = f"{amount} {kind + ' ' if kind else ''}damage"
        fight = self._fight(text, revision, state)
        act = {'kind': 'attack', 'target': pending['target'], 'weapon': pending.get('weapon'), 'area': False,
               **({'spell': pending['spell']} if pending.get('spell') else {})}
        fight.trace.append(f"open ask answered: {amount} damage for the {pending.get('weapon') or 'blow'}")
        if isinstance(ignored, str):
            fight.lines.append(ignored)  # riders that do not stack, and any further roll
            fight.trace.append(f'open ask: {ignored}')
        elif ignored:
            fight.lines.append(f'Only the first damage roll counts ({amount}); the other '
                               + ('one is' if ignored == 1 else f'{ignored} are') + ' ignored.')
            fight.trace.append(f'open ask: {ignored} further damage roll(s) in the message ignored')
        public, events = fight.resolve(act)
        return self._fight_resolution(fight, public, events, action, state)

    def _ask_stays_open(self, action, revision, state, pending, doubt=False):
        """A question while his hit waits on its damage, or a number not read as that damage:
        Kit's to answer. Nothing resolves, nobody acts, the hit still waits on its damage roll."""
        label = self._fight(action, revision, state).label(pending['target'])
        said = f' {doubt}' if isinstance(doubt, str) else ' That is not read as the damage roll.' if doubt else ''

        return Resolution('social', f'{table_talk_event(action)}{said} Your hit on the {label} still waits for '
                                    'its damage roll.', [
            {'type': 'beat', 'tags': ['table_talk', 'open_ask'],
             'evidence': f'Question while the damage ask is open: {action}. Kit answers it; the hit on the '
                         f'{label} still waits for its damage roll; nothing resolved.'}])

    def _zero_damage(self, action, revision, state, pending):
        """His damage roll came to 0 (or less): that is the answer. The hit does no damage, his turn
        ends and the round runs on."""
        fight = self._fight(action, revision, state)
        fight.fight['pending'] = None
        fight.lines.append(f"Your damage roll came to 0, so your hit on the {fight.label(pending['target'])} "
                           'does no damage.')
        fight.trace.append('open ask answered: the damage roll came to 0')
        fight.advance_past_pc()
        public, events = fight.resolve(None)
        return self._fight_resolution(fight, public, events, action, state)

    def _yield_damage(self, action, revision, state, pending, cancel):
        """No damage in the message (or an explicit cancel): the ask yields. The hit stands with no
        damage and was his action, so his turn ends and the round runs on. A new combat act in the
        message waits for his next turn (and he is told); anything else resolves after the round."""
        fight = self._fight(action, revision, state)
        fight.fight['pending'] = None
        fight.lines.append(f"No damage was rolled, so your hit on the {fight.label(pending['target'])} does none.")
        fight.trace.append('open damage ask yielded: ' + ('the player cancelled it' if cancel else 'no damage in the message'))
        try:
            act = kit_combat.parse(action, self.source, state)
        except (PendingRuling, InvalidChange):
            act = None
        held = bool(act) and act.get('kind') not in ('ruling', 'late_reaction')
        if held:
            fight.fight['declared_next'] = action
            fight.lines.append('You have already acted this turn; that waits for your next turn.')
            fight.trace.append(f'new act with the yielded damage ask, held for his turn: {action[:120]}')
        fight.advance_past_pc()
        public, events = fight.resolve(None)
        resolution = self._fight_resolution(fight, public, events, action, state)
        after = copy.deepcopy(state)
        for event in resolution.events:
            if event.get('type') == 'combat_state':
                after['combat'] = copy.deepcopy(event['state'])
        # Held, or the round stopped at a checkpoint (its answer is the next message): this turn is
        # the yield alone. Otherwise the message's own words resolve after the round.
        final = resolution if held or (after.get('combat') or {}).get('awaiting') else None
        return after, {'resolution': resolution, 'final': final}

    def _offer_fight_over(self, result, state):
        """A fight open before this turn reaches Kit as something she can close (kit_acts
        fight_over): when it has ended in her story, the tools follow her words."""
        fight = (state or {}).get('combat') or {}
        if fight.get('status') not in ('awaiting_initiative', 'running'):
            return result
        names = kit_combat.labels(self.source)
        party = set((state or {}).get('party') or {}) | {'pc'}
        foes = [names.get(key, key) for key, hp in (fight.get('hp') or {}).items()
                if key not in party and (hp if isinstance(hp, (int, float)) else 1) > 0]
        return dataclasses.replace(result, offers={**(result.offers or {}),
                                                   'fight_over': {'status': fight['status'], 'foes': foes}})

    def declared_fight_over(self, decl, action, revision, state):
        """Kit says the fight has ended in her story: the tools close it, as she says."""
        fight = (state or {}).get('combat') or {}
        why = str(decl.get('why') or '').strip()
        event = {'type': 'combat_state', 'state': {**copy.deepcopy(fight), 'status': 'over'},
                 'evidence': f'Player declared: {action[:200]}. Kit declared the fight over: {why[:300]}'}
        return Resolution('kit_ruling', '', [event])

    def _offer_downed(self, result):
        """The fight now waits on Kit's call (foes acting while the PC is down): offer it."""
        fight = next((e['state'] for e in reversed(result.events) if e.get('type') == 'combat_state'), None)
        awaiting = (fight or {}).get('awaiting') or {}
        if awaiting.get('kind') != 'kit_call':
            return result
        names = kit_combat.labels(self.source)
        offer = {'foes': list(awaiting.get('foes') or ()),
                 'names': [names.get(k, k) for k in awaiting.get('foes') or ()]}
        if awaiting.get('companions'):
            offer['companions'] = list(awaiting['companions'])
        return dataclasses.replace(result, offers={**(result.offers or {}), 'downed': offer})

    _ENTRY_THEN = re.compile(r"\b(?:and|then)\b|[,;]")

    def _named_exit(self, action, state):
        """The one exit these words name while also moving, or None. Never asks which way."""
        source, area = self.source or {}, state.get('area')
        exits = source.get('exits') or {}
        here = [key for key in state.get('known_exits') or ()
                if area in (exits.get(key) or {}).get('areas', ())]
        # Quoted speech is not the move ("walk through a room?" asked at the door). A negated
        # going ("I don't go in") is not one either.
        text = NOT_ENTERING.sub(' ', QUOTED_SPEECH.sub(' ', action).casefold())
        if not re.search(r'\b(?:creep|creeps|creeping|sneak|sneaks|sneaking|walk|walks|walking|'
                         r'go|goes|going|head|heads|heading|move|moves|moving|run|runs|running)\b', text):
            return None
        words = {}
        for word, key in room_words(source, state).exits:
            words.setdefault(key, set()).add(word)
        said = lambda phrase: bool(phrase) and re.search(r'\b' + re.escape(phrase) + r's?\b', text) is not None
        score = {}
        for key in here:
            hit = {word for word in words.get(key, ()) if said(word)}
            if hit:
                score[key] = (said(_bare_name(exits[key])), len(hit))
        if not score:
            return None
        best = max(score.values())
        tied = [key for key in here if score.get(key) == best]
        return tied[0] if len(tied) == 1 else None

    def _also_named_move(self, result, action, state):
        """Move and check, or move and talk, in the same words: both happen."""
        if any(event.get('type') == 'move' for event in result.events or ()):
            return result
        # Stealth already decides whether the move lands. A caught sneak must not still leave.
        if result.kind not in ('check_request', 'social', 'observe', 'kit_ruling'):
            return result
        key = self._named_exit(action, state)
        if not key:
            return result
        move = {'type': 'move', 'exit': key,
                'evidence': f'The same words leave by the known exit {key} and keep the rest of the act.'}
        return dataclasses.replace(
            result, events=[move] + list(result.events),
            public_event=f'{self._exit_text(key, state, "go")} {result.public_event}'.strip())

    def _also_after_entry(self, result, action, revision, state):
        """A directed entry ("I go in and grab the orb"): the rest of the message resolves in the new
        area, so the act is honored (and anything it disturbs fires), not left for Kit to narrate.
        Only a rest that changes the world joins the turn; otherwise the entry stands alone."""
        move = next((e for e in result.events if e.get('type') == 'move'), None)
        parts = self._ENTRY_THEN.split(action, maxsplit=1)
        if not move or len(parts) < 2 or len(parts[1].split()) < 2:
            return result
        rest = parts[1].strip(' .')
        after = copy.deepcopy(state)
        after.pop('pending_check', None)  # the rest of the message is no answer to a called check
        edge = (self.source.get('exits') or {}).get(move.get('exit')) or {}
        after['area'] = next((a for a in edge.get('areas') or () if a != state.get('area')), after.get('area'))
        try:
            more = self.resolve(rest, revision, after)
        except PendingRuling:
            return result
        finally:
            self.choice = None
        if any(e.get('type') == 'move' and e.get('exit') == move.get('exit') for e in more.events):
            # A second mention of the same door ('shoves the door open ... steps through the door')
            # is the one entry, not a walk back out: only a different exit is a second move.
            return result
        if more.kind == 'check_request':
            # A search on entry ('step through and search the chest'): the move stands and the
            # search is a bid for a check in the new room (#150 retest-2: a trap rides the check).
            return dataclasses.replace(more, public_event=f'{result.public_event} {more.public_event}'.strip(),
                                       events=list(result.events) + list(more.events))
        changed = [e for e in more.events if e.get('type') not in ('beat',)]
        declared = [e for e in more.events if e.get('type') == 'beat' and
                    {'simple_act', 'observe'} & set(e.get('tags') or ())]
        if not changed and declared:
            # A declared act on entry ('steps in and brushes the cobwebs off it'): it happens in
            # the new room, so Kit hears it instead of only the move (PR 145 playtest bug 7).
            return dataclasses.replace(result, events=list(result.events) + declared,
                                       public_event=f'{result.public_event} {more.public_event}'.strip())
        if not changed and (more.offers or {}).get('handles'):
            # Hands on a watched feature in the new area ('...and grab the orb'): Kit's declared
            # handles resolve it at commit (runtime/kit_acts.py), so the entry carries the offer.
            return dataclasses.replace(result, events=list(result.events) + list(more.events),
                                       offers={**(result.offers or {}), **more.offers})
        if not changed:
            return result
        return dataclasses.replace(more, public_event=f'{result.public_event} {more.public_event}'.strip(),
                                   events=list(result.events) + list(more.events))

    def _offer_handles(self, result, action, state):
        """Attach the handles offer on a physical turn near a known watched feature. A feature
        resolution the engine read from the words alone (move, look into, get into) on such a
        feature commits nothing itself: it becomes Kit's call (feature_act), offer or not (a
        question about it changes nothing)."""
        if is_ooc(action):
            return result
        area = kit_triggers.arrived(self.source, state, result) or state.get('area')
        offer = self._handles_offer(action, state, area, result.kind)
        if result.kind in kit_triggers.FEATURE_KINDS and \
                (room_words(self.source, state).feature_in(QUOTED_SPEECH.sub(' ', action).casefold()) or
                 (None, None))[1] in kit_triggers.disturb_targets(self.source, state, area):
            return self._feature_act(action, offer)
        if not offer:
            return result
        return dataclasses.replace(result, offers={**(result.offers or {}), 'handles': offer})

    def _handles_offer(self, action, state, area, kind=None):
        """None on a look, a listen or a threshold look the engine resolved (#97 review P1-E)."""
        if is_ooc(action) or not (self.source or {}).get('triggers'):
            return None
        return kit_triggers.handles_offer(self.source, state, action, area, kind)

    def _kit_ruling(self, action, state=None):
        """A real, unresolved player attempt; give Kit a playable clarification, not a slogan.

        The statement does not award success or narrate an unsupported consequence.
        The host may answer using the established scene, or call a check when justified.
        """
        event = {'type': 'beat', 'tags': ['attempt', 'kit_ruling'],
                 'evidence': f'Player attempts: {action[:300]}. Nothing rolled yet; Kit rules the outcome '
                             'as an ordinary turn and may call a check (roll_call). Nothing hidden is learned '
                             'unless a called check succeeds.'}
        words = str(action or '')
        if re.search(r'\b(?:burn|ignite|set fire|light on fire)\b', words, re.I):
            spoken = 'How are you going to set it alight, and what are you using?'
        elif kit_moves.object_act(words):
            # The player already said what and where ("toss a stone into the left thicket"):
            # never ask how. Out of combat it just happens; in combat (the engine's one
            # state) one object interaction is free this turn and another costs the action.
            spoken = SIMPLE_ACT_LINE
            event['evidence'] += (' The player named the object and where it goes; do not ask how. '
                                  'Narrate what follows here.')
            if state is not None and state_context.in_combat(state):
                if kit_moves.object_acts(words) > 1:
                    spoken = 'That takes your action: one object interaction is free, the second costs it.'
                    event['tags'].append('action_spent')
                else:
                    event['tags'].append('free_object_interaction')
                event['evidence'] += ' In combat: ' + state_context.combat_view(state)['object_interaction'] + '.'
        else:
            spoken = 'How are you doing that, and what are you using?'
        return Resolution('kit_ruling', spoken, [event])

    def _feature_act(self, action, offer):
        """A turn about a watched feature: nothing is resolved from the words; Kit's decision
        says whether the PC's hands go on it (handles) and the engine resolves that."""
        event = {'type': 'beat', 'tags': ['feature_act'],
                 'evidence': f'Player declared: {action}. Resolution: Kit rules whether this handles a '
                             'watched feature (handles); nothing changed from the words alone.'}
        return Resolution('feature_act', act_event(action), [event], offers={'handles': offer} if offer else None)

    def declared_acts(self, acts, action, revision, state):
        """Every act Kit declared (validated, runtime/kit_acts.py), in field order, each on the
        state after the one before: one Resolution."""
        result = None
        for field in kit_acts.FIELDS:
            if not acts.get(field):
                continue
            step = {'handles': self.declared_handling, 'downed': self.declared_downed,
                    'fight_over': self.declared_fight_over}[field](
                acts[field], action, revision, state)
            if result is None:
                result = step
            else:
                result = dataclasses.replace(result, kind=step.kind,
                                             public_event=f'{result.public_event} {step.public_event}'.strip(),
                                             events=list(result.events) + list(step.events),
                                             handoff=step.handoff or result.handoff)
            state = copy.deepcopy(state)
            for event in step.events:
                if event.get('type') == 'combat_state':
                    state['combat'] = copy.deepcopy(event['state'])
        return result

    def declared_downed(self, decl, action, revision, state):
        """Kit's call on the foes acting while the PC is down: they attack him or turn away;
        the engine runs their turns on it, up to his next turn (a death save, most often)."""
        fight = kit_combat.Fight(self.source, state, revision, action, check=None, roll=self.roll)
        public, events = fight.resume_downed(decl['act'])
        return Resolution('combat_round', public, events)

    def declared_handling(self, decl, action, revision, state):
        """Kit declared handles (runtime/kit_acts.py, validated): the feature's own line, what it
        holds comes into view, and its disturb trigger fires. ``state`` is the state after this
        turn's adjudicated events."""
        feature = decl['feature']
        handling = (self.source['facts'][feature].get('handling') or {})
        text = kit_acts.handle_line(handling, decl) or ''
        noun = decl.get('part') or feature
        events = [{'type': 'beat', 'tags': ['handle_feature'],
                   'evidence': f'Player declared: {action}. Kit declared handles {decl["act"]} on {noun} '
                               f'({feature}). Resolution: {text or "no line in the room file"}'}]
        held = handling.get('holds')
        if held and held not in state.get('known_facts', []):
            events.append({'type': 'reveal_fact', 'fact': held,
                           'evidence': f'The PC handled the {noun} ({feature}), which shows what it holds.'})
        result = Resolution('handle_feature', text, events)
        trigger = kit_triggers.disturb_trigger(self.source, state, feature)
        if trigger:
            result = self._spring(result, trigger, state.get('area'), action, revision, state)
        if (state.get('combat') or {}).get('status') == 'running':
            result = self._handling_costs(result, decl, action, revision, state)
        return result

    def _handling_costs(self, result, decl, action, revision, state):
        """Mid-fight, handling a feature is the PC's turn's business (SRD): a light touch (take,
        open, pull, hook, touch) is his one free object interaction, a second one or anything
        heavier (heave, pry, climb, search...) takes his action, and the round goes on."""
        after = copy.deepcopy(state)
        for event in result.events:
            if event.get('type') == 'combat_state':
                after['combat'] = copy.deepcopy(event['state'])
        fight = kit_combat.Fight(self.source, after, revision, action, check=None, roll=self.roll)
        if fight.fight.get('status') != 'running':
            return result
        if not fight.pc_turn_now():
            fight.run_npcs()
        if fight.fight['status'] != 'running' or not fight.pc_turn_now():
            fight.finish()
        elif decl['act'] in kit_acts.OBJECT_ACTS and not fight.fight.get('interaction_used'):
            fight.fight['interaction_used'] = True
            fight.trace.append(f'{decl["act"]} {decl.get("part") or decl["feature"]}: his free object interaction')
            fight.finish()
        else:
            fight.lines.append('That takes your action.')
            fight.trace.append(f'{decl["act"]} {decl.get("part") or decl["feature"]}: his action')
            fight.advance_past_pc()
            fight.run_npcs()
            fight.finish()
        events = [e for e in result.events if e.get('type') not in ('combat_state', 'scene_state')] + fight.events()
        return dataclasses.replace(result, kind='combat_round', events=events,
                                   public_event=f'{result.public_event} {fight.public()}'.strip())

    def _call_book_check(self, result, trigger, action, revision):
        """The book asks a check before this trigger's moment: call it, bound to the trigger."""
        skill, dc = trigger['check']['skill'], trigger['check']['dc']
        check = {'skill': skill, 'ability': pc_sheet.SKILLS[skill], 'target': 'none',
                 'called_turn': f'revision {revision}', 'check_trigger': trigger['id'], 'dc': dc}
        events = list(result.events) + [
            {'type': 'beat', 'tags': ['check_called'],
             'evidence': f'Player declared: {(action or "")[:300]}. The book asks for a {skill} check '
                         f'before {trigger["id"]}.'},
            {'type': 'pending_check', 'check': check,
             'evidence': f'{skill.replace("_", " ").title()}, as the book asks, before {trigger["id"]}.'}]
        public = (result.public_event + ' Roll %s.' % skill.replace('_', ' ').title()).strip()
        return Resolution('check_called', public, events)

    def _book_check_outcome(self, result, trigger, area, total, action, revision, state, clear=None):
        """Resolve the book's check against its DC, then the trigger fires either way: the moment
        arrives; the roll decides how the PC meets it."""
        skill, dc = trigger['check']['skill'], trigger['check']['dc']
        passed = kit_rolls.meets_or_beats(total, dc)
        label = skill.replace('_', ' ').title()
        beat = {'type': 'beat', 'tags': ['check_resolved', 'success' if passed else 'failure'],
                'evidence': f'Player declared: {(action or "")[:300]}. The book asks for {label} DC {dc} before '
                            f'{trigger["id"]}: {total}, {"success" if passed else "failure"}.'}
        events = list(result.events) + [beat] + ([clear] if clear else [])
        public = (result.public_event + f' {label} {total}: {"success" if passed else "failure"}.').strip()
        calm = {k: v for k, v in state.items() if k != 'pending_check'}
        return self._spring(Resolution('observe', public, events), trigger, area, action, revision, calm)

    def _spring(self, result, trigger, area, action, revision, state, surprise_override=None):
        """A room trigger fires on this resolution (runtime/kit_triggers.py): its hidden actors
        show themselves and, with ``starts_combat``, the fight starts without the PC attacking.
        A trigger whose actors are all dead, gone or already fighting is spent quietly."""
        after = copy.deepcopy(state)
        after['area'] = area
        for event in result.events:
            if event.get('type') == 'combat_state':
                after['combat'] = copy.deepcopy(event['state'])
        kind, target = next(iter(trigger['on'].items()))
        event = {'type': 'trigger_fired', 'trigger': trigger['id'],
                 'evidence': f'Player declared: {action[:300]}. Room trigger {trigger["id"]}: the PC '
                             f'{"disturbed " + target if kind == "disturb" else "entered " + target}.'}
        waking = kit_triggers.wakes(trigger, after)
        if not waking:
            event['evidence'] += ' Nobody left to wake: spent, no fight restarted.'
            return dataclasses.replace(result, events=list(result.events) + [event])
        kit_triggers.apply_event(after, self.source, event)
        # A look that the book asks someone to notice does not skip straight to initiative.
        notice = trigger.get('notice')
        rolled = bool(re.search(r'\b\d{1,2}\b', action or ''))
        asked = (state.get('pending_check') or {}).get('notice_trigger')
        if notice and result.kind == 'observe' and not rolled and asked != trigger['id']:
            check = {'skill': 'perception', 'ability': 'wis', 'target': 'none',
                     'called_turn': f'revision {revision}', 'action': (action or '')[:300],
                     'notice_trigger': trigger['id']}
            events = list(result.events) + [
                {'type': 'beat', 'tags': ['check_called', 'notice'],
                 'evidence': f'Player declared: {action[:300]}. The opening asks for a notice '
                             f'before {trigger["id"]} shows itself.'},
                {'type': 'pending_check', 'check': check,
                 'evidence': 'Perception, before the arrival shows itself.'},
            ]
            public = (result.public_event + ' You might not be alone. Roll Perception.').strip()
            return dataclasses.replace(result, kind='check_called', public_event=public, events=events)
        try:
            _, passive = self._pc_numbers('perception', after, '')
        except PendingRuling:
            passive = None
        if surprise_override is None:
            surprised, trace = kit_triggers.pc_surprised(self.source, state, revision,
                                                         trigger, 10 if passive is None else passive, self.npc_roll)
        else:
            # The player already supplied an active notice roll. Reuse its
            # outcome instead of rolling fresh NPC checks or using passive.
            surprised = bool(surprise_override)
            trace = 'surprise determined by the already resolved active notice check'
        event['evidence'] += f' {trace}.'
        events, public, kind_now = list(result.events) + [event], result.public_event, result.kind
        if trigger.get('starts_combat', True) and kit_combat.config(self.source):
            fight = kit_combat.Fight(self.source, after, revision, action, check=None, roll=self.roll)
            fight.start_by_trigger(trigger, surprised, trace, waking)
            events = [e for e in events if e.get('type') not in ('combat_state', 'scene_state')] + fight.events()
            public = f'{public} {fight.public()}'.strip()
            kind_now = 'combat_round'
        elif trigger.get('reveal'):
            public = f"{public} {trigger['reveal']}".strip()
        return dataclasses.replace(result, kind=kind_now, public_event=public, events=events,
                                   handoff=kit_triggers.handoff_trace(trigger, surprised))

    def _pc_score(self, skill, action, state):
        """The PC's number against an NPC's hidden check: their stated roll in that skill, else
        their passive; None (no check) when no sheet or roll gives one."""
        try:
            modifier, passive = self._pc_numbers(skill, state, action)
        except PendingRuling:
            return None
        supplied = kit_rolls.supplied_roll(action, modifier, skill) \
            if kit_rolls.stated_skill(action) == skill else None
        if not supplied:
            return passive
        return supplied[0] + (supplied[1] if supplied[1] is not None else modifier)

    def _resolve(self, action, revision, state, addressed=False):
        require(isinstance(action, str) and action.strip(), 'Player action required')
        narration = NEGATED.sub(' ', QUOTED_SPEECH.sub(' ', action.translate(_TYPOGRAPHIC)))
        # Speech and table talk to Kit are never resolved as checks.
        spoken = bool(QUOTED_SPEECH.search(action.translate(_TYPOGRAPHIC))) or is_ooc(action)
        # A physical act changes the world (attacks, grabs, a flipped table, coins taken, paint
        # wiped off): it is resolved before any talk, toll, or card reading of the same words.
        # While a fight waits on initiative or runs, a reported initiative total routes here too.
        # Hit points regained (a potion, an ally's healing, an effect) and time passing (a
        # downed or paralyzed PC waiting it out) are how being down or incapacitated ends; they
        # come before a death-save roll call, which healing answers too.
        recovery = None if is_ooc(action) else self._resolve_recovery(action, narration, revision, state)
        if recovery:
            return recovery
        # A fight stopped at a checkpoint (PR-H) takes this message as its answer first (a save
        # the player owes waits on his own Avrae roll: kit_combat.Fight.resume_save).
        if not is_ooc(action) and kit_combat.config(self.source):
            resumed = self._resume_checkpoint(action, revision, state)
            if resumed:
                return resumed
        awaiting = (state.get('combat') or {}).get('awaiting') or {}
        down = kit_combat.pc_incapacitated(state)
        if down and not is_ooc(action) and not awaiting:
            # 0 HP, paralyzed, stunned...: no move, no act, no speech until it ends by rule.
            if down == 'dead':
                raise PendingRuling('Your character is dead. No turn was committed.')
            why = 'down at 0 hit points' if down == 'down' else down
            raise PendingRuling(f'You are {why}: you cannot move, act or speak. Healing from someone '
                                'or something else, or time passing ("I wait"), is what ends it. '
                                'No turn was committed.')
        if not is_ooc(action) and kit_combat.config(self.source) and asked_away(narration).strip():
            physical = self._resolve_physical(action if asked_away(narration) == narration and
                                              not NEGATED.search(action) else
                                              asked_away(narration), revision, state)
            if physical:
                # One message, several intents: an act that starts no fight still carries the
                # card call made with it ("I wipe his cheek. Hit me.").
                return physical
        if not is_ooc(action) and CHECK_REQUEST.search(narration):
            return self._check_request(action, narration, state)
        called = self._resolve_called(action, revision, state)
        if called:
            return called
        target = kit_claims.roll_target(action, self.source)
        if target and not spoken:
            return self._resolve_knowledge(action, revision, state, *target)
        # An Insight read on whether someone is lying is the lie rule, whatever it is about.
        if not spoken and kit_claims.is_lie_read(narration):
            return self._resolve_lie_read(action, narration, revision, state)
        kind = room_intent(action, addressed, room_words(self.source, state))
        # A roll the player makes in conversation counts (6c baseline item 3): Deception,
        # Persuasion, Intimidation, Performance, or Athletics against the NPC's flat number;
        # Insight reads whoever spoke (the lie rule) or the group's hidden claim.
        stated = kit_rolls.stated_skill(action)
        if stated in SOCIAL_CHECK_SKILLS and kind not in ('combat', 'stealth', 'exit', 'spell'):
            return self._resolve_social_check(stated, action, narration, revision, state)
        if stated == 'insight' and spoken and kind not in ('combat', 'stealth', 'exit', 'spell'):
            who = self._lie_read_target(narration, state)
            if who and any(r.get('by') == who for r in (state.get('claims') or {}).get('said') or []):
                return self._resolve_lie_read(action, narration, revision, state)
            claim = self._group_claim(state)
            if claim:
                return self._resolve_check(action, revision, state, *claim)
            if who:
                return self._resolve_lie_read(action, narration, revision, state)
        # "I study them; something's off": a read of the group goes to the hidden Insight
        # claim about who they are (call 3: the clue invites a check that works).
        if not spoken and kind not in ('combat', 'stealth', 'exit', 'spell') and GROUP_READ.search(narration):
            claim = self._group_claim(state)
            if claim:
                return self._resolve_check(action, revision, state, *claim)
        # An active look or read at something hidden: the claim it names, and only that claim.
        # Speech in the same message does not cancel a stated roll at something hidden.
        reading = not is_ooc(action) and kit_rolls.stated_skill(action) is not None
        check = None if (spoken and not reading) or kind in ('combat', 'stealth', 'exit', 'spell') else \
            kit_claims.check_target(narration, self.source, state)
        if check:
            return self._resolve_check(action, revision, state, *check)
        if not spoken and '?' not in narration and re.search(r'\binsight\b', narration, re.I) and \
                kind not in ('combat', 'stealth', 'exit'):
            # The situation settles a bare Insight: read whoever spoke to the PC last (or the
            # only person here) for a lie. Ask only when nobody is there to read.
            if self._lie_read_target(narration, state):
                return self._resolve_lie_read(action, narration, revision, state)
            claim = self._group_claim(state)
            if claim:
                return self._resolve_check(action, revision, state, *claim)
            raise PendingRuling('What are you reading with Insight: whether someone is telling the truth, '
                                'or something about how they look or act? No turn was committed.')
        if kind == 'combat' and kit_rolls.initiative(action) is not None:
            # The one combat state decides, never the line: a fight that is on (an engine fight or
            # an encounter the host recorded) has initiative pending.
            if state_context.in_combat(state):
                raise PendingRuling(INITIATIVE_PENDING_LINE)
            raise PendingRuling('Nobody here is fighting you, so there is no initiative to roll yet. '
                                'No turn was committed.')
        if kind == 'combat':
            raise PendingRuling('Who are you attacking, and with what? Name the target and the weapon or '
                                'spell (with your roll if you have it). No turn was committed.')
        if kind == 'spell':
            return self._cast_out_of_combat(action, state)
        if kind == 'threshold_look':
            return self._threshold_look(action, state)
        if kind == 'stealth':
            return self._resolve_stealth(action, narration, revision, state)
        if kind == 'search':
            return self._check_request(action, narration, state, search=True)
        if kind == 'simple_act':
            # A harmless declared act (a light held up, a crouch, a tap, cobwebs brushed aside):
            # it happens as declared, with no roll and nothing hidden learned (PR 145 playtests:
            # these were refused as "needs the DM's call").
            event = {'type': 'beat', 'tags': ['observe', 'simple_act'],
                     'evidence': f'Player declared: {action}. Resolution: done as declared; no roll; '
                                 'nothing hidden is learned; nothing changes in the world.'}
            # A short neutral line, not the player's whole message read back (pr150d feel).
            return Resolution('observe', SIMPLE_ACT_LINE, [event])
        if kind == 'unsupported_action':
            lowered = asked_away(QUOTED_SPEECH.sub(' ', action.translate(_TYPOGRAPHIC)).lower())
            if BURN_ACT.search(lowered):
                return self._kit_ruling(action, state)
            exc = PendingRuling(f'{UNSUPPORTED_RULING} No turn was committed.', attempt=True)
            exc.player_line = unsupported_line(action, state)
            exc.unsettled = True  # the engine has no ruling: Kit's to rule (_hers_to_rule)
            raise exc
        if kind == 'observe' and THRESHOLD_LOOK.search(QUOTED_SPEECH.sub(' ', action).lower()):
            key = self._area_exit(action, state)
            if key:
                # A look into the next area by its name ('I look into the vestibule'): a look
                # through that way from here, voiced from the room's own exit (#97 review P2).
                return self._threshold_look(action, state, key)
        if kind == 'observe':
            around = not re.search(r"\b(?:at|over|closer|closely|interesting|notable)\b", action.lower())
            event = {'type': 'beat', 'tags': ['observe'],
                     'evidence': f'Player declared: {action}. Resolution: they look '
                                 f'{"around the room" if around else "at what is plainly visible"}; free description, '
                                 'no roll; nothing hidden is learned; nothing changes.'}
            if re.search(r'\b(?:listen\w*|sniff\w*|smell\w*)\b', action.lower()) and \
                    not re.search(r'\b(?:look\w*|peer\w*|peek\w*|glanc\w*|gaz\w*|watch\w*|scan\w*)\b', action.lower()):
                return Resolution(kind, 'You listen.' if 'listen' in action.lower() else 'You breathe in the air.', [event])
            called = ''
            try:
                called = ((self.source.get('areas') or {}).get(state.get('area')) or {}).get('called') or ''
            except Exception:
                called = ''
            interior = re.search(
                r'\b(?:room|cellar|hall|chamber|crypt|cave|kitchen|bedroom)\b', called, re.I)
            short = len(called.split()) <= 3
            if called and called.casefold() not in ('here', 'the here', 'the room') and (not interior or short):
                public = f'You look around {called}.'
            elif around and (not called or interior or 'room' in called.casefold()):
                public = 'You look around the room.'
            else:
                public = 'You look around.'
            return Resolution(kind, public, [event])
        if kind == 'exit':
            key = self._exit_taken(action, state)
            blocked = self._exit_blocked(key, state, revision)
            if blocked:
                return blocked
            event = {'type': 'move', 'exit': key, 'evidence': f'The player explicitly left by the known exit {key}.'}
            return self._still_sensing(Resolution(kind, self._exit_text(key, state, 'go'), [event]), key, state)
        if kind in ('move_feature', 'inspect_feature', 'enter_feature'):
            noun, key = room_words(self.source, state).feature_in(narration.lower()) or \
                room_words(self.source, state).feature_in(action.lower())
            handling = self.source['facts'][key]['handling']
            text = handling.get({'move_feature': 'move', 'inspect_feature': 'look',
                                 'enter_feature': 'enter'}[kind])
            if not text and ordinary_attempt(action, self.source, state):
                return self._kit_ruling(action, state)  # an act the file has no line for: Kit rules it
            if not text:
                exc = PendingRuling(f'The room file gives no ruling for that with the {noun}. No turn was committed.',
                                    attempt=True)
                exc.unsettled = True  # the engine has no ruling: Kit's to rule (_hers_to_rule)
                raise exc
            if kind == 'move_feature' or not handling.get('holds'):
                public = text
            else:
                event = {'type': 'reveal_fact', 'fact': handling['holds'],
                         'evidence': f'The player explicitly {"looked inside" if kind == "inspect_feature" else "got into"} '
                                     f'the {noun} ({key}), which shows what it holds.'}
                return Resolution(kind, text, [event])
        else:
            # Social bid: restate the player's actual words. No outcome, NPC
            # commitment, or hidden fact is added; the full text stays in evidence.
            event = {'type': 'beat', 'tags': [kind],
                     'evidence': f'Player declared: {action}. Resolution: social bid, '
                                 'restated as the accepted event; no world state changed.'}
            return Resolution(kind, social_event(action), [event])
        event = {'type': 'beat', 'tags': [kind],
                 'evidence': f'Player declared: {action}. Resolution: {public}'}
        return Resolution(kind, public, [event])

    def _threshold_exit(self, action, state):
        """The exit the PC is looking or listening through: the one named, else the one way
        in from here, else None."""
        try:
            return self._exit_taken(action, state)
        except PendingRuling:
            inward = room_words(self.source, state).inward
            return inward[0] if len(inward) == 1 else None

    def _area_exit(self, action, state):
        """The exit from here to an area the words name (its name or what it is called), else None."""
        text = QUOTED_SPEECH.sub(' ', action).casefold()
        here = state.get('area')
        areas = (self.source or {}).get('areas') or {}
        for key, edge in ((self.source or {}).get('exits') or {}).items():
            ends = edge.get('areas') or ()
            if here not in ends or edge.get('secret'):
                continue
            for other in ends:
                if other == here:
                    continue
                spec = areas.get(other) or {}
                names = {str(spec.get('name') or '').casefold(), re.sub(r'^the\s+', '', str(spec.get('called') or '').casefold())}
                if any(n and re.search(r'\b' + re.escape(n) + r'\b', text) for n in names):
                    return key
        return None

    def _threshold_look(self, action, state, key=None):
        key = key or self._threshold_exit(action, state)
        name = ((self.source or {}).get('exits') or {}).get(key, {}).get('name') or 'the way on'
        listening = re.search(r'\b(?:listen\w*|eavesdrop\w*|ears?)\b', action.casefold()) and \
            not re.search(r'\b(?:peek\w*|peer\w*|look\w*|eyes?|watch\w*|see)\b', action.casefold())
        public = f'You {"listen" if listening else "look"} at {name} without going through.'
        event = {'type': 'beat', 'tags': ['threshold'] + ([key] if key else []),
                 'evidence': f'Player declared: {action[:300]}. Resolution: perception at a threshold '
                             f'({key or "no exit named"}), not movement; the PC stays where they are.'}
        return Resolution('threshold_look', public, [event])

    def _check_request(self, action, narration, state, search=False):
        """The player asks for a check. Nothing is rolled: Kit calls one (roll_call) or declines.
        Every other intent in the message stays in the public event (the questions, the watching)."""
        tags = ['check_request'] + (['search'] if search else [])
        threshold = THRESHOLD_LOOK.search(narration.lower()) and THRESHOLD_GAP.search(narration.lower()) and \
            not MOVE_THROUGH.search(narration.lower())
        key = self._threshold_exit(action, state) if threshold else None
        if key:
            tags += ['threshold', key]
        named = kit_rolls.stated_skill(action)
        event = {'type': 'beat', 'tags': tags,
                 'evidence': f'Player {"searches" if search else "asked for a check"}: {action[:300]}. Nothing rolled; '
                             f'{"they named " + named + " (a request)" if named else "no skill named"}. '
                             'Kit calls a check or declines.'}
        return Resolution('check_request', 'You search.' if search else 'You ask for a check.', [event])

    # -- social checks rolled in conversation -----------------------------------------
    def _resolve_social_check(self, skill, action, narration, revision, state, private=False, who=None):
        """The player's stated roll in a social skill against the NPC they address (or, for a
        check Kit called, ``who``, the call's target): that NPC's flat 10 + Insight (10 +
        Athletics for a contest of strength). NPCs never roll. A bare number is the Avrae
        total (runtime/kit_rolls.py). Numbers stay in evidence."""
        present = self._present_actors(state)
        who = who if who in present else self._lie_read_target(narration, state)
        if who is None:
            leader = kit_combat.config(self.source).get('leader')
            who = leader if leader in present else next(iter(present), None)
        if who is None:
            raise PendingRuling('Who are you trying that on? Nobody here is listening. No turn was committed.')
        actor = state['actors'][who]
        against = 'athletics' if skill == 'athletics' else 'insight'
        flat = kit_claims.npc_passive(actor, against)
        modifier, _ = self._pc_numbers(skill, state, action)
        die = self._die(state, revision, f'social:{skill}:{who}', action, modifier, skill)
        total = die + modifier
        success = kit_rolls.meets_or_beats(total, flat)
        label = (actor_speakers(self.source).get(who) or actor.get('name') or who).lower()
        public = SOCIAL_OUTCOMES[skill][0 if success else 1].format(who=f'the {label}')
        public = public[0].upper() + public[1:]
        name = skill.replace('_', ' ').title()
        evidence = (f'Player declared: {action[:300]}. {name} d20 {die} + {modifier} = {total} vs {who} '
                    f'flat 10 + {against.title()} = {flat}: {"success" if success else "failure"}. '
                    'The NPC acts on this outcome.')
        tags = ['social_check', skill] + (['private_accusation'] if private else [])
        if private:
            evidence += ' A quiet word to them, not a public accusation: the table is not called out.'
        # The social-roll hook: the outcome moves the NPC's attitude (runtime/kit_attitude.py).
        moved = kit_attitude.social_roll(self.source, state, who, skill, success, evidence)
        return Resolution('social_check', public, [{'type': 'beat', 'tags': tags, 'evidence': evidence}] + moved)

    # -- physical acts and fights (runtime/kit_combat.py) -----------------------------
    # -- one message, several intents ----------------------------------------------
    def _fight(self, action, revision, state):
        return kit_combat.Fight(self.source, state, revision, action,
                                check=lambda skill, dc, label: self._check(skill, dc, state, revision,
                                                                           f'physical:{label}', action),
                                roll=self.roll)

    def _resume_checkpoint(self, action, revision, state):
        """The player's answer to a fight stopped at a checkpoint (kit_combat.Fight.resume),
        or None. A flourish passed over for a new act (a stated attack) resolves as that act."""
        waiting = (state.get('combat') or {}).get('awaiting')
        if not waiting:
            return None
        choice = getattr(self, 'choice', None) or {}
        if waiting['kind'] == 'flourish_window' and choice.get('flourish') == 'new_action':
            return None  # Kit read a new act, not a description: it resolves as that act
        fight = self._fight(action, revision, state)
        fight.choice = getattr(self, 'choice', None)
        try:
            public, events = fight.resume()
        except kit_combat.NeedsChoice as exc:
            raise WindowAnswer(revision, exc.waiting) from exc  # Kit reads the reply first
        except kit_combat.Unclear as exc:
            ruling = PendingRuling(str(exc))  # clarify: nothing is committed
            ruling.code, ruling.ask = exc.code, exc.ask
            raise ruling from exc
        return self._fight_resolution(fight, public, events, action, state)

    def _fight_resolution(self, fight, public, events, action, state):
        events = list(events) + [{'type': 'reveal_fact', 'fact': fact,
                                  'evidence': f'Player declared: {action[:300]}. The act shows it.'}
                                 for fact in fight.reveals if fact not in state.get('known_facts', [])]
        if fight.flourish_of:
            # The player's description is Kit's to yes-and (presentation only): a Kit turn, even
            # when the round it released stops at the next checkpoint.
            return Resolution(FLOURISH_KIND, public, events)
        if (fight.fight or {}).get('awaiting'):
            return Resolution(INTERSTITIAL_KIND, public, events)
        return Resolution('combat_round' if fight.fight else 'physical_act', public, events)
    def _resolve_recovery(self, action, narration, revision, state):
        """Healing he reports (Avrae's amount: the engine never rolls for him), or time passing
        for a PC who is down and stable or under a timed condition. None otherwise."""
        current = state.get('combat') or {}
        hurt = bool(current.get('pc_damage') or current.get('pc_down')) and not current.get('pc_dead')
        healed = hurt and HEALING.search(asked_away(narration))
        if healed and kit_combat.config(self.source):
            amount = HEAL_AMOUNT.search(narration)
            if not amount:
                raise PendingRuling('Roll the healing and say how much (e.g. "potion of healing: '
                                    '7"). No turn was committed.')
            own = bool(re.match(r"\s*(?:i|nik)\b", narration, re.I)) and not re.search(
                r"\b(?:heals?|casts?|pours?|gives?|feeds?)\s+(?:me|him|nik)\b", narration, re.I)
            if current.get('pc_down') and own:
                raise PendingRuling('You are unconscious at 0 hit points and cannot do that yourself; '
                                    'healing has to come from someone or something else. No turn was committed.')
            if own and current.get('status') == 'running' and kit_combat.pc_incapacitated(state):
                return None
            fight = kit_combat.Fight(self.source, state, revision, action, check=None, roll=self.roll)
            if own and fight.fight and fight.fight['status'] == 'running' and not fight.pc_turn_now():
                raise PendingRuling('It is not your turn yet. No turn was committed.')
            fight.heal(int(amount.group(amount.lastindex)), f'reported: {narration.strip()[:120]}', own_action=own)
            return Resolution('combat_round' if fight.fight else 'physical_act', fight.public(), fight.events())
        if not RESTING.search(narration):
            return None
        down = kit_combat.pc_incapacitated(state)
        timed = kit_combat.soonest_expiry(state)
        if not down and not timed:
            return None
        if down == 'dead':
            raise PendingRuling('Your character is dead. No turn was committed.')
        if current.get('status') in ('awaiting_initiative', 'running') and kit_combat.Fight(
                self.source, state, revision, action, None).hostiles():
            return None  # in a fight, turns pass one at a time
        if current.get('pc_down') and not current.get('pc_stable'):
            raise PendingRuling('You are dying: roll your death saving throw (!g ds). No turn was committed.')
        seconds = _rest_seconds(narration)
        stable = bool(current.get('pc_down') and current.get('pc_stable'))
        d4 = re.search(r'\b1?d4\b[^0-9\n]{0,12}?(?:=\s*)?(\d)\b', narration, re.I)
        if stable and not d4 and (seconds or 0) < 4 * 3600:
            raise PendingRuling('Stable at 0 hit points, you come to with 1 hit point after 1d4 hours. Roll '
                                '1d4 and say it (e.g. "I wait, 1d4: 3"). No turn was committed.')
        if stable:
            seconds = max(seconds or 0, int(d4.group(1)) * 3600 if d4 else 0)
        seconds = seconds or timed or 60
        names, terms, ended = kit_combat.expire_after(state, seconds)
        events = [{'type': 'advance_time', 'seconds': int(seconds),
                   'evidence': f'Player declared: {action[:300]}. Time passes: {seconds} seconds.'}]
        lines = [f'Time passes ({_duration(seconds)}).']
        if ended:
            events.append({'type': 'pc_conditions', 'conditions': names, 'terms': terms,
                           'evidence': f'{", ".join(ended)} ended: the duration ran out.'})
            lines.append(f'You are no longer {" or ".join(ended)}.')
        if stable:
            fight = copy.deepcopy(current)
            fight.update(pc_down=False, pc_stable=False, death_saves={'successes': 0, 'failures': 0},
                         pc_damage=max(0, int((state.get('player_sheet') or {}).get('hp') or 1) - 1),
                         awaiting=None)
            events.append({'type': 'combat_state', 'state': fight,
                           'evidence': 'Stable at 0 hit points: 1 hit point back after the hours rolled.'})
            if 'unconscious' in names:
                names = [n for n in names if n != 'unconscious']
                terms = {k: v for k, v in terms.items() if k != 'unconscious'}
                events = [e for e in events if e['type'] != 'pc_conditions'] + [
                    {'type': 'pc_conditions', 'conditions': names, 'terms': terms,
                     'evidence': 'They come to with 1 hit point.'}]
            lines.append('You come to with 1 hit point.')
        return Resolution('physical_act', ' '.join(lines), events)

    def _resolve_physical(self, action, revision, state):
        declared = (getattr(self, 'choice', None) or {}).get('combat_acts')
        if declared is not None:
            # Kit declared the turn's combat acts (runtime/kit_combat_acts.py): validated against
            # the offer, then the engine rules on each. The English is not read again.
            entries = kit_combat_acts.check(declared, kit_combat_acts.offer(self.source, state))
            act = kit_combat_acts.to_act(entries, self.source, state)
        else:
            act = kit_combat.parse(action, self.source, state)
        declared = act and act['kind'] == 'ruling' and len(act['steps']) == 1 and any(
            re.search(rf"\b{re.escape(str(t).replace('_', ' '))}\b", act['steps'][0].get('text', ''), re.I)
            for key, info in kit_triggers.disturb_targets(self.source, state).items()
            for t in [key, *info.get('words', ())])
        if act and act['kind'] == 'ruling' and act.get('declared'):
            raise clause_ruling(act['steps'])  # Kit declared it needs a ruling: hers to make
        if act and act['kind'] == 'ruling' and not (declared and len(act['steps']) == 1):
            # A lone act on a room-authored trigger target is a declared, legal action.
            raise clause_ruling(act['steps'])
        if act and act['kind'] == 'ruling':
            act = None  # the room's own trigger handles it, as before
        if act and act['kind'] == 'ask_target':
            raise PendingRuling(act['message'], attempt=True)  # which foe: asked, never guessed
        current = state.get('combat') or {}
        fighting = current.get('status') in ('awaiting_initiative', 'running')
        owed = (current.get('awaiting') or {}).get('kind') in ('roll_call', 'kit_call')
        init_owed = current.get('status') == 'awaiting_initiative'
        answered = kit_rolls.initiative(action) is not None or             (init_owed and kit_rolls.initiative_answer(action) is not None)
        if not act and not (fighting and (answered or owed)):
            return None
        fight = self._fight(action, revision, state)
        before = copy.deepcopy(state.get('combat'))
        public, events = fight.resolve(act)
        if fight.needs_roll and not fight.reveals:
            # Nothing happened yet: the blow waits on its Avrae roll. The fight's start
            # (initiative) waits with it, so no turn is committed. The call joins the public history
            # (attempt): the roll that answers it is read by Kit, who sees what was called for and
            # declares the blow (combat_acts) with the weapon and target the player meant.
            fight.fight = before
            exc = PendingRuling(f'{public.replace(" Roll initiative.", "")} No turn was committed.', attempt=True)
            exc.rules_roll = True  # the rules ask the player for this roll: not a question for Kit
            raise exc
        if not public:
            return None
        return self._fight_resolution(fight, public, events, action, state)

    # -- general checks: any room, any PC -------------------------------------------
    def _die(self, state, revision, label, action, modifier=None, skill=None):
        """The player's own stated d20 (an Avrae total is worked back with ``modifier``, so
        the bonus is never added twice), else the host's pinned die (tests, replays). With
        neither, nothing is rolled: players roll in Avrae, so the check is called (RollNeeded)."""
        supplied = kit_rolls.supplied_roll(action, modifier, skill)
        if supplied:
            return supplied[0]
        if self.roll:
            return self.roll()
        if skill not in pc_sheet.SKILLS:
            raise PendingRuling('Roll it and tell me the total. No turn was committed.')
        raise RollNeeded(skill)

    def _call_roll(self, needed, action, revision, state):
        """A check the act needs and the player has not rolled: call it and roll nothing. The act
        waits in the pending check (``action``) and resolves when the player's roll comes in."""
        name = needed.skill.replace('_', ' ').title()
        public = (needed.reason + ' ' if needed.reason else '') + f'Roll {name} for it.'
        check = {'skill': needed.skill, 'ability': pc_sheet.SKILLS[needed.skill], 'target': needed.target,
                 'called_turn': f'revision {revision}', 'action': action[:2000],
                 # The open ask carries its own reason: the roll that comes back resolves THIS act.
                 'open_ask': kit_moves.open_ask('roll', action, action, skill=needed.skill,
                                                why=needed.reason or 'the act needs a roll')}
        held = (state.get('pending_check') or {}).get('held')
        if held:
            check['held'] = copy.deepcopy(held)  # a held description stays owed
        evidence = (f'Player declared: {action[:300]}. It needs the PC\'s {name} roll and none was stated, '
                    'so no die was rolled for the PC; the check is called and the act waits for the roll.' +
                    (f' A fresh roll because: {needed.reason}' if needed.reason else ''))
        events = [{'type': 'beat', 'tags': ['check_called'], 'evidence': evidence},
                  {'type': 'pending_check', 'check': check, 'evidence': evidence}]
        if state.get('standing_check'):
            events.append({'type': 'standing_check', 'check': None,
                           'evidence': f'The standing {state["standing_check"]["skill"]} result ends: '
                                       f'{needed.reason or "a new roll is called"}'})
        return Resolution('check_called', public, events)

    def _pc_numbers(self, skill, state, action):
        """(modifier, passive) for the PC: a stated "d20 + modifier = total" wins, then a
        host override, then the loaded sheet. Passive is 10 + modifier unless the sheet
        knows better (advantage in force)."""
        override = getattr(self, skill, None)
        sheet = pc_sheet.sheet_now(state)  # unset lists: the situation's default, never a block
        if override is not None:
            modifier, passive = override, 10 + override
        elif sheet:
            modifier, passive = pc_sheet.skill_bonus(sheet, skill), pc_sheet.passive(sheet, skill)
        else:
            modifier = passive = None
        supplied = kit_rolls.supplied_roll(action, modifier, skill)
        if supplied and supplied[1] is not None:
            modifier = supplied[1]
            passive = passive if passive is not None else 10 + modifier
        if modifier is None:
            name = skill.replace('_', ' ').title()
            exc = PendingRuling(f'Load a character sheet or state the {name} roll '
                                f'(e.g. "{name} 16") before this check. No turn was committed.')
            exc.host_input = True  # the host's setup, not the player's words
            raise exc
        return modifier, passive

    def _check(self, skill, dc, state, revision, label, action):
        modifier, passive = self._pc_numbers(skill, state, action)
        return kit_claims.pc_check(dc, modifier, passive,
                                   lambda: self._die(state, revision, label, action, modifier, skill))

    def _present_actors(self, state):
        return {key: actor for key, actor in (state.get('actors') or {}).items()
                if actor.get('location') == state['area'] and actor.get('status') not in ('fled', 'dead', 'hidden')
                and not state_context.unperceived({**((self.source.get('actors') or {}).get(key) or {}), **actor})}

    BLOCKERS_UNABLE = ('asleep', 'unconscious', 'restrained', 'bound', 'paralyzed', 'stunned')

    def _exit_blockers(self, key, state):
        """Who stands between the PC and exit ``key``: an awake actor here (within reach of the
        PC and the exit) who is hostile, or who guards that exit (room data ``guards``) and is
        not friendly. Everyone else lets the PC go."""
        found = []
        for who, actor in self._present_actors(state).items():
            if actor.get('status') in self.BLOCKERS_UNABLE or actor.get('status') in kit_attitude.GONE:
                continue
            attitude = kit_attitude.level(self.source, state, who)
            if attitude == 'hostile' or key in (actor.get('guards') or ()) and attitude not in ('friendly', 'helpful'):
                found.append(who)
        return found

    def _exit_blocked(self, key, state, revision):
        """Leaving past someone who can stop it is not automatic (watchroom playtest: the PC
        took the back stair with the armed warden beside it). The move is held as a pending
        check: the player's Athletics or Acrobatics against the blocker; only a success moves
        the PC. An unblocked exit stays instant."""
        blockers = self._exit_blockers(key, state)
        if not blockers:
            return None
        who = blockers[0]
        label = actor_speakers(self.source).get(who) or state['actors'][who].get('name') or who
        exit_name = _bare_name((self.source.get('exits') or {}).get(key)) or key
        check = {'skill': 'athletics', 'ability': 'str', 'target': who, 'called_turn': f'revision {revision}',
                 'exit': key}
        public = (f'The {label.lower()} is between you and the {exit_name}. Getting past is a contest: '
                  'roll Athletics or Acrobatics.')
        evidence = (f'The player tried to leave by {key}; {", ".join(blockers)} can stop it. '
                    'The move is held for a contest (Athletics or Acrobatics vs the blocker); nothing moved.')
        return Resolution('exit_contested', public,
                          [{'type': 'beat', 'tags': ['exit_contested'], 'evidence': evidence},
                           {'type': 'pending_check', 'check': check, 'evidence': evidence}])

    def _resolve_held_exit(self, pending, total_text, revision, state):
        """The contest for a held exit: the PC's Athletics or Acrobatics against the blocker's
        flat 10 + Athletics. Success moves the PC through; failure keeps them here."""
        key, who = pending['exit'], pending['target']
        stated = kit_rolls.stated_skill(total_text)
        skill = stated if stated in ('athletics', 'acrobatics') else 'athletics'
        actor = state['actors'].get(who) or {}
        flat = kit_claims.npc_passive(actor, 'athletics')
        modifier, _ = self._pc_numbers(skill, state, total_text)
        die = self._die(state, revision, f'exit:{key}:{who}', total_text, modifier, skill)
        total = die + modifier
        clear = {'type': 'pending_check', 'check': None, 'evidence': f'The contest for {key} is rolled.'}
        evidence = (f'Contest to leave by {key} past {who}: {skill} d20 {die} + {modifier} = {total} vs flat 10 + '
                    f'Athletics = {flat}: {"success" if kit_rolls.meets_or_beats(total, flat) else "failure"}.')
        label = (actor_speakers(self.source).get(who) or actor.get('name') or who).lower()
        if kit_rolls.meets_or_beats(total, flat):
            return Resolution('exit', f'You get past the {label}. ' + self._exit_text(key, state, 'go'),
                              [{'type': 'beat', 'tags': ['exit_contested'], 'evidence': evidence},
                               {'type': 'move', 'exit': key, 'evidence': evidence}, clear])
        return Resolution('exit_contested', f'The {label} keeps you from the {_bare_name(self.source["exits"][key]) or key}.',
                          [{'type': 'beat', 'tags': ['exit_contested'], 'evidence': evidence}, clear])

    def _cast_out_of_combat(self, action, state):
        """A spell cast with nobody to fight (Detect Magic, Light, a ritual): the casting is
        recorded and Kit narrates what the player can perceive from public room facts. The engine
        reveals nothing hidden by it. A ritual takes 10 minutes more, so game time advances
        (PR 145 playtest: Detect Magic as a ritual was refused)."""
        words = QUOTED_SPEECH.sub(' ', action.translate(_TYPOGRAPHIC)).lower()
        named = re.search(r"\bcast(?:s|ing)?\s+(?:a\s+|an\s+|the\s+)?([a-z' -]+?)(?=\s+(?:as|on|at|into|over|while|and|then|to|with|for)\b|[.,;!?]|$)", words)
        spell = (named.group(1).strip() if named else 'a spell') or 'a spell'
        if not named and re.search(r'\bdetect(?:s|ing)?\s+magic\b', words):
            spell = 'detect magic'  # named without 'cast' (pr150d T7)
        ritual = bool(re.search(r'\britual\b', words)) and not NOT_RITUAL.search(words)
        events = [{'type': 'beat', 'tags': ['spell'] + (['ritual'] if ritual else []),
                   'evidence': f'Player declared: {action}. Resolution: {spell} is cast outside combat'
                               f'{" as a ritual (10 minutes, no slot spent)" if ritual else ""}; the engine resolves '
                               'no hidden fact from it, so describe only what the room plainly shows.'}]
        sensed = None
        if re.search(r'\bdetect(?:s|ing)?\s+magic\b', words):
            sensed = self._detect_magic(state)
            events[0]['tags'].append('detect_magic')
            events[0]['evidence'] += ' ' + sensed[1]
        if ritual:
            events.append({'type': 'advance_time', 'seconds': RITUAL_EXTRA_SECONDS,
                           'evidence': f'Casting {spell} as a ritual takes 10 minutes.'})
        if sensed:
            until = int(state.get('elapsed_seconds') or 0) + (RITUAL_EXTRA_SECONDS if ritual else 0) + DETECT_MAGIC_SECONDS
            events.append({'type': 'spell_running', 'spell': 'detect magic', 'until': until,
                           'evidence': 'Detect Magic lasts up to 10 minutes (concentration).'})
        public = f'You cast {spell}' + (' as a ritual, taking ten minutes.' if ritual else '.')
        return Resolution('spell_cast', f'{public} {sensed[0]}' if sensed else public, events)

    def _still_sensing(self, result, key, state):
        """Detect Magic still running when the PC enters a new area senses there, with no
        recast (#150 retest 5): the public line and Kit's private auras are for the new area."""
        if int((state.get('spells_running') or {}).get('detect magic', -1)) < int(state.get('elapsed_seconds') or 0):
            return result
        edge = ((self.source or {}).get('exits') or {}).get(key) or {}
        there = next((a for a in edge.get('areas') or () if a != state.get('area')), None)
        if not there:
            return result
        public, private = self._detect_magic({**state, 'area': there})
        beat = {'type': 'beat', 'tags': ['detect_magic', 'still_running'], 'area': there,
                'evidence': f'Detect Magic is still running as the PC enters {there}. {private}'}
        return dataclasses.replace(result, public_event=f'{result.public_event} Your Detect Magic is still up. {public}',
                                   events=list(result.events) + [beat])

    def _detect_magic(self, state):
        """(public line, private evidence) for Detect Magic here (#150 playtest): every fact in
        this area the room marks magical ("magic": true or a school name) is sensed (school
        only, never the fact's text, in public); with none, the PC senses no magic. A fact
        that names its objects ("magic_objects": {"count", "what", "where"}) is counted by
        object and placed where the room says (#150 retest: 8 enchanted mirrors read as 2)."""
        auras = detect_magic_auras(self.source, state.get('area'))
        if not auras:
            return ('Nothing within 30 feet carries a magical aura.',
                    'Detect Magic: the room marks no magic here; tell the player plainly they sense none.')
        public = detect_magic_line(auras)
        def where(aura):  # no backslash inside an f-string expression: Python 3.8-3.11 can't parse it
            place = re.sub(r'^at\s+', '', aura['where']) if aura['where'] else ''
            return ' at ' + place if aura['where'] else ''
        private = 'Detect Magic senses (DM only, place each aura but do not read out the fact): ' + '; '.join(
            f"{a['fact']}{' [' + a['school'] + ']' if a['school'] else ''} x{a['count']}"
            f"{where(a)}: {a['text']}" for a in auras)
        return public, private


    def _opening_hidden(self, state):
        """Source-attested opening people still hidden where the PC is."""
        area = state.get('area')
        return {key: actor for key, actor in (state.get('actors') or {}).items()
                if key in ((self.source or {}).get('_opening_people') or ())
                and actor.get('status') == 'hidden' and actor.get('location') == area}

    def _opening_notice(self, total, action, revision, state, clear, how='roll'):
        """Perception against the opening's hidden people, each against its own Stealth.

        ``total`` is the player's called roll, as rolled: a passive never raises it and never
        answers a look (Brendon, 2026-12-13: passives are armor class). None when nobody is
        hidden here."""
        from . import kit_triggers, kit_moves
        area = state.get('area')
        hidden = self._opening_hidden(state)
        if not hidden:
            return None
        try:
            _modifier, passive = self._pc_numbers('perception', state, '')
        except PendingRuling:
            passive = None
        rolled = total
        # Perception has to beat a creature's Stealth for THAT creature.
        # Noticing one ambusher prevents surprise even if others remain
        # concealed; it does not magically reveal the entire group.
        stealth = {key: kit_claims.npc_passive(actor, 'stealth')
                   for key, actor in hidden.items()}
        # Passive first only against a Stealth the stat block actually gives. A creature with no
        # known Stealth keeps the engine's default number for a roll, but a passive never beats a
        # number nobody stated.
        attested = set()
        for key, actor in hidden.items():
            block = actor.get('stat_block') or (((self.source or {}).get('actors') or {}).get(key) or {}).get('stat_block')
            bonus = kit_moves.known_stealth(block)
            if bonus is not None:
                stealth[key] = 10 + bonus
                attested.add(key)
            elif (actor.get('stats') or {}).get('skills') or (actor.get('stats') or {}).get('abilities'):
                attested.add(key)
        noticed = [key for key, dc in stealth.items() if total >= dc]
        missed = [key for key in hidden if key not in noticed]
        evidence = ('Player made the called Perception check for source-attested hidden actors: '
                    'roll %s, checked each actor against its own Stealth; noticed %s; missed %s.'
                    % (rolled, noticed, missed))
        events = [{'type': 'beat', 'tags': ['notice', 'success' if noticed else 'fail'],
                   'evidence': evidence}]
        clear = [clear] if clear else []
        if noticed:
            events += [{'type': 'actor_status', 'actor': key, 'status': 'alive',
                        'reveal': True,
                        'evidence': evidence + ' This actor was perceived.'}
                       for key in noticed]
            labels = [hidden[key].get('name') or key for key in noticed]
            public = 'You spot %s before they act. What do you do?' % ', '.join(labels)
            return Resolution('called_check', public, events + clear)

        # An unseen actor does not automatically attack. Only a verified
        # conditional authored for FAILED notice can activate a fight.
        # The source contract holds its full quote; do not infer an
        # ambush from the hidden status or a failed numeric check.
        pressures = [p for p in (self.source.get('_opening_pressures') or ())
                     if p.get('kind') == 'ambush' and p.get('activation') == 'failed_notice'
                     and p.get('status') in ('established', 'conditional')
                     and p.get('actors') and set(p['actors']).issubset(hidden)]
        for pressure in pressures:
            matches = [t for t in kit_triggers.pending(self.source, state)
                       if t.get('_deferred') and set(pressure['actors']).issubset(t.get('actors') or ())]
            if not matches:
                continue
            trigger = dict(matches[0], starts_combat=True, notice=False)
            labels = ', '.join(hidden[key].get('name') or key for key in pressure['actors'])
            arrival = '%s break from hiding.' % labels
            base = Resolution('called_check', arrival, events + clear)
            resolved = self._spring(base, trigger, area, action, revision, state,
                                    surprise_override=True)
            # No host-supplied combat or surprise event: the normal
            # Fight/trigger engine produced it and owns the result.
            return resolved
        return Resolution('called_check', self._miss_texture(action, state) + ' What do you do?',
                          events + clear)

    # Lines the player has perceived (read-aloud heard so far, facts the table recorded). The
    # bridge sets it before each turn; a miss is textured from these only, never DM notes.
    perceivable = ()

    def _miss_texture(self, action, state):
        """A missed scan still shows the scene: one line the player has already perceived,
        the one nearest what they watched, never a bare "nobody" and never a DM-only note."""
        area = state.get('area')
        seen = [line for line in (list(self.perceivable or ()) + list(state.get('table_facts') or ()))
                if _clean_sentence(line)]
        if not seen:
            place = ((self.source.get('areas') or {}).get(area) or {}).get('called') or 'the place'
            return 'Nothing moves that you can see; %s keeps its quiet.' % place
        asked = set(re.findall(r"[a-z]{4,}", str(action or '').casefold()))
        best = max(seen, key=lambda text: len(asked & set(re.findall(r"[a-z]{4,}", text.casefold()))))
        return 'Nothing moves that you can see. %s' % ' '.join(best.split())

    def _resolve_called(self, action, revision, state):
        """A bare roll ("Perception 22", "22", "I rolled a 22") answering the check Kit called
        last turn (watchroom playtest: the roll stalled). It resolves against the one hidden
        claim here that the called skill finds and that matches the call's target; with none,
        the roll is recorded and reveals nothing. Either way the call is cleared."""
        pending = state.get('pending_check')
        if not pending or is_ooc(action):
            return None
        skill, text = pending['skill'], action.translate(_TYPOGRAPHIC).strip()
        if pending.get('exit'):
            skill = kit_rolls.stated_skill(text) if kit_rolls.stated_skill(text) in ('athletics', 'acrobatics') else skill
        bare = re.fullmatch(r'(?:i\s+)?(?:rolled|roll|got)?\s*(?:an?\s+)?(\d{1,2})\s*[.!]?', text, re.I)
        stated = [roll for roll in kit_rolls.rolls(text) if roll.label not in ('attack', 'initiative')]
        rest = re.sub(r"\b(?:i|rolled|roll|got|a|an|check|for|my|it's|that's|that|is|" +
                      skill.replace('_', r'\s+') + r")\b|[\W\d_]+", ' ', kit_rolls.without_rolls(text).casefold())
        # One roll answers the call even with words around it (latency PR, PR 145 playtests):
        # Avrae's header ("Nik makes an Investigation check! 1d20 (1) + 7 = 8") or the player's
        # own words first ("Deal, 2d20kh1 (4, 5) + 4 = 9", "I search the throne. Investigation
        # 1d20 ..."). A roll labelled with the called skill always answers it; an unlabelled one
        # does when only a few words, and no question, come with it.
        chatter = rest.split()
        answers = len(stated) == 1 and (
            stated[0].label == skill or
            stated[0].label is None and (not chatter or len(chatter) <= CALLED_ROLL_CHATTER_WORDS and '?' not in text))
        if not (bare or answers):
            return None
        total = int(bare.group(1)) if bare else stated[0].total
        roll_text = (f'{skill.replace("_", " ")} {text[stated[0].start:].strip()}'
                     if not bare and stated[0].label == skill else f'{skill.replace("_", " ")} {total}')
        clear = {'type': 'pending_check', 'check': None, 'rolled': {'skill': skill, 'total': total},
                 'evidence': f'The {skill} check called on turn {pending["called_turn"]} is rolled.'}
        target, area = pending['target'], state.get('area')
        if pending.get('check_trigger'):
            trigger = next((t for t in (self.source or {}).get('triggers') or ()
                            if t.get('id') == pending['check_trigger']), None)
            if trigger is not None:
                return self._book_check_outcome(Resolution('observe', '', []), trigger, area, total,
                                                action, revision, state, clear)
        if pending.get('exit'):
            return self._resolve_held_exit(pending, roll_text, revision, state)
        if pending.get('action') and (self.source or {}).get('_opening_verified') and \
                skill == 'perception':
            noticed = self._opening_notice(total, action, revision, state, clear, how='roll')
            if noticed is not None:
                return noticed
        if pending.get('action'):
            # The engine called this roll for an act: the roll resolves that act now.
            calm = {k: v for k, v in state.items() if k not in ('pending_check', 'standing_check')}
            attempt = f'{pending["action"]}\n{roll_text}'
            if pending.get('notice_trigger'):
                # A source-authored encounter trigger lives in the adjudicator's
                # _resolve_open path, not in its primitive _resolve routine.
                # Re-evaluate the attempted look there, with the supplied roll.
                result = self._resolve_open(attempt, revision, calm, False, None)
            else:
                result = self._resolve(attempt, revision, calm)
            extra = [] if any(e.get('type') == 'pending_check' for e in result.events) else [clear]
            return Resolution(result.kind, result.public_event, list(result.events) + extra)
        if skill in SOCIAL_CHECK_SKILLS:
            # A called social check is resolved like a stated one, against the call's target,
            # and its outcome moves that NPC's attitude in state (watchroom playtest: a failed
            # Persuasion was narrated and nothing recorded).
            result = self._resolve_social_check(skill, roll_text, roll_text, revision, state,
                                                who=target if target != 'none' else None)
            return Resolution(result.kind, result.public_event, list(result.events) + [clear])
        learned = set((state.get('claims') or {}).get('learned') or ())
        found = []
        for key, claim in kit_claims.compile_claims(self.source or {}).items():
            fact_id = claim.get('fact') or ''
            fact = ((self.source or {}).get('facts') or {}).get(fact_id, {})
            if claim.get('exposure') == 'hidden' and key not in learned and fact.get('area') == area and \
                    skill in kit_claims.claim_skills(claim) and \
                    target in ('none', claim.get('concealer'), fact_id, key):
                found.append((key, claim))
        if len(found) == 1:
            result = self._resolve_check(roll_text, revision, state, *found[0])
            return Resolution(result.kind, result.public_event, list(result.events) + [clear])
        # The called skill cannot reach the target's hidden claim (pr150d T3: Investigation on
        # a Perception-only trap): Kit hears it privately, so she can say so or call again.
        missed = [(key, claim) for key, claim in kit_claims.compile_claims(self.source or {}).items()
                  if claim.get('exposure') == 'hidden' and key not in learned and
                  (((self.source or {}).get('facts') or {}).get(claim.get('fact') or '') or {}).get('area') == area and
                  target in (claim.get('concealer'), claim.get('fact'), key) and
                  skill not in kit_claims.claim_skills(claim)] if not found else []
        held = self._held_by(target, state) if skill in ('perception', 'investigation') else None
        modifier, _ = self._pc_numbers(skill, state, roll_text)
        die = self._die(state, revision, f'called:{pending["called_turn"]}:{skill}', roll_text, modifier, skill)
        evidence = (f'Player rolled the {skill} check Kit called on turn {pending["called_turn"]} '
                    f'(target {target}): d20 {die} + {modifier} = {die + modifier}'
                    # every die the player rolled (advantage keeps both), not only the kept one
                    + (f' (rolled {text[stated[0].start:].strip()[:120]})' if not bare and stated else '') + '.')
        tags = ['check']
        if type(pending.get('dc')) is int:
            # Kit's own DC: she hears pass or fail privately (PR 145 playtest bug 11). The
            # public event never carries the DC.
            outcome = kit_rolls.roll_outcome(total, pending['dc'], save=skill.endswith('_save'))
            tags.append(outcome)
            evidence += (f' Against Kit\'s DC {pending["dc"]}: {outcome.upper()} '
                         '(ties go to the actor; a save that ties fails). Narrate the result, never the DC.')
        else:
            evidence += ' No DC was set and no room claim is here: Kit rules the result.'
        for key, claim in missed:
            evidence += (f' DM only: {skill} cannot find the hidden {key} on {target}; it is found by '
                         f'{", ".join(sorted(kit_claims.claim_skills(claim)))}. This roll reveals nothing of it.')
        events = [{'type': 'beat', 'tags': tags, 'evidence': evidence}, clear]
        if skill == 'stealth':
            # A Stealth roll Kit called stands while the PC keeps sneaking (Let It Ride).
            watchers = self._stealth_watchers(state)
            if watchers and kit_rolls.meets_or_beats(die + modifier, max(watchers.values())):
                events.append(self._standing_event(state, revision, die, modifier, watchers, evidence))
        offers = None
        if held:
            feature, fact_key = held
            if 'pass' in tags:
                # The searched feature holds an unfound thing (pr150d T15: the bed's potion): a
                # success shows it, so the state knows it was found.
                events.insert(1, {'type': 'reveal_fact', 'fact': fact_key,
                                  'evidence': f'The {skill} check on the {feature} finds what it holds.'})
            elif 'fail' not in tags:
                # No DC: Kit rules it, and handles on the feature brings out what it holds.
                events[0]['evidence'] += (f' DM only: the {feature} holds {fact_key}; if the roll finds it, '
                                          f'declare handles on {feature} so the engine reveals it.')
                parts = list(((self.source['facts'][feature].get('handling') or {}).get('parts')) or ())
                offers = {'handles': {'targets': {feature: parts}}}
        return Resolution('called_check', f'You roll {skill.replace("_", " ").title()}: {total}.', events,
                          offers=offers)

    def _held_by(self, target, state):
        """(feature, held fact) when the called check's target is a feature here that holds a
        fact not yet found, else None."""
        facts = (self.source or {}).get('facts') or {}
        feature = target if target in facts else None
        if feature is None and target and target != 'none':
            hit = room_words(self.source, state).feature_in(str(target).replace('_', ' ').casefold())
            feature = hit[1] if hit else None
        fact = facts.get(feature) or {}
        held = (fact.get('handling') or {}).get('holds')
        if not held or fact.get('area') != state.get('area') or held in (state.get('known_facts') or ()) or \
                (facts.get(held) or {}).get('visible'):
            return None
        return feature, held

    def _resolve_check(self, action, revision, state, claim_id, claim):
        """An active look or read at one hidden claim, against that claim's single DC.
        Success shows that claim and nothing else; failure shows only the roll. The skill
        the player chose gates what it can show (Brendon's skill rule): Insight the motive,
        Perception and Investigation the physical tells; a skill that finds nothing about
        it rolls and shows nothing."""
        chosen = kit_claims.chosen_skill(action, implied=False)
        gated = kit_claims.gated_claim(self.source, state, claim_id, claim, chosen)
        if gated is None:
            modifier, passive = self._pc_numbers(chosen, state, action)
            die = self._die(state, revision, f'check:{claim_id}:{chosen}', action, modifier, chosen)
            evidence = (f'Player checked {claim_id} with {chosen}: d20 {die} + {modifier} = {die + modifier}; '
                        f'{chosen} does not reveal it (it takes {"/".join(kit_claims.claim_skills(claim))}).')
            return Resolution('check', 'You find nothing you can be sure of.',
                              [{'type': 'beat', 'tags': ['check'], 'evidence': evidence}])
        claim_id, claim = gated
        # The named skill when it finds this claim; for a claim several skills find, the one
        # the player's verb implies ("I examine the fangs" is Investigation); else its own.
        implied = kit_claims.chosen_skill(action) if claim.get('pc_checks') else None
        skill = next((s for s in (chosen, implied) if s in kit_claims.claim_skills(claim)), claim['pc_check'])
        dc = kit_claims.claim_dc(claim, state.get('actors', {}),
                                 kit_claims.current_floor_level(self.source, state.get('area')))
        result = self._check(skill, dc, state, revision, f'check:{claim_id}', action)
        stated = kit_rolls.rolls(action)
        evidence = f'Player actively checked {claim_id}: {kit_claims.check_evidence(skill, result)}' + (
            f' (rolled {action[stated[0].start:].strip()[:120]})' if len(stated) == 1 and 'd20' in action[stated[0].start:] else '') + '.'
        details = None
        if skill == 'perception' and claim.get('perception_details'):
            # Details scale with the player's roll.
            details = kit_claims.perception_details(claim, result['total'] - dc)
        if details is not None and result['success']:
            # A snapshot: what is seen, never what it means (the claim stays unlearned).
            known = set(state.get('known_facts', []))
            facts = self.source['facts']
            events = [{'type': 'reveal_fact', 'fact': fact, 'evidence': evidence} for fact in details
                      if fact not in known]
            events.append({'type': 'beat', 'tags': ['check', 'noticed'],
                           'evidence': f'{evidence} Perception details only ({len(details)} of '
                                       f'{len(claim["perception_details"])}); no conclusion.'})
            return Resolution('check', ' '.join(facts[fact]['text'] for fact in details), events)
        if result['success']:
            text = claim.get('learned_text') or claim['truth']
            events = kit_claims.learned_events(self.source, state, claim_id, evidence)  # E2: + its way
            if claim.get('fact') and claim['fact'] not in state.get('known_facts', []):
                events.append({'type': 'reveal_fact', 'fact': claim['fact'], 'evidence': evidence})
            events.append({'type': 'beat', 'tags': ['check'], 'evidence': evidence})
            return Resolution('check', text, events)
        return Resolution('check', 'You find nothing you can be sure of.',
                          [{'type': 'beat', 'tags': ['check'], 'evidence': evidence}])

    def _lie_read_target(self, narration, state):
        """Whose words the player is reading: the actor they name, else whoever spoke to
        them last, else the only person present."""
        present = self._present_actors(state)
        text = narration.casefold()
        speakers = actor_speakers(self.source)
        for key, actor in present.items():
            names = {key.replace('_', ' '), actor.get('name', ''), speakers.get(key, '')}
            names |= set((((self.source or {}).get('texture_palette') or {}).get('areas', {})
                          .get(state['area'], {}).get('subjects', {}).get(f'actor:{key}')) or ())
            if any(n and re.search(rf"\b{re.escape(n.casefold())}\b", text) for n in names):
                return key
        for record in reversed((state.get('claims') or {}).get('said') or []):
            if record.get('by') in present:
                return record['by']
        return next(iter(present)) if len(present) == 1 else None

    def _resolve_lie_read(self, action, narration, revision, state):
        """Brendon's lie rule, used whatever the lie is about: the NPC's flat 10 + Deception
        against the PC's passive Insight (automatic when it meets), else the PC's active
        Insight roll against that same number. The result is only whether they are being
        straight; it never prints a secret."""
        who = self._lie_read_target(narration, state)
        if who is None:
            raise PendingRuling('Whose words are you weighing? Name who you are reading. No turn was committed.')
        actor = state['actors'][who]
        dc = kit_claims.lie_dc(kit_claims.npc_profile(actor))
        result = self._check('insight', dc, state, revision, f'lie:{who}', action)
        label = actor_speakers(self.source).get(who) or actor.get('name') or who
        said = [r for r in (state.get('claims') or {}).get('said') or [] if r.get('by') == who]
        stance = said[-1]['stance'] if said else None
        evidence = (f'Player read {who} for a lie: {kit_claims.check_evidence("insight", result)} '
                    f'(10 + Deception); last recorded stance {stance or "none"}.')
        if not result['success']:
            public = f'The {label.lower()} gives you nothing to read.'
        elif stance == 'lie':
            public = f'The {label.lower()} is lying to you about that.'
        elif stance in ('boast', 'bargain'):
            public = f'The {label.lower()} is selling it harder than it deserves.'
        elif stance == 'hedge':
            public = f'The {label.lower()} is choosing every word carefully.'
        else:
            public = f'As far as you can tell, the {label.lower()} means it.'
        return Resolution('lie_read', public, [{'type': 'beat', 'tags': ['lie_read'], 'evidence': evidence}])

    def _resolve_stealth(self, action, narration, revision, state):
        """Stealth is the PC's roll against the best passive Perception among the people
        present ("passive Perception is an AC against being snuck up on"). Nobody present
        to notice: no roll."""
        watchers = self._stealth_watchers(state)
        words = room_words(self.source, state)
        leaving = bool(re.search(r'\b(door|out|leave|past)\b', narration, re.I) or any(
            re.search(r'\b' + re.escape(word) + r'\b', narration, re.I) for word, _ in words.exits))
        # In an open starting scene, the fiction may offer a way past an ambush
        # without a keyed room exit. Stealth is still a real attempt against the
        # ambushers; only an actual known exit authorizes a move event.
        known_here = [k for k in (state.get('known_exits') or ())
                      if state.get('area') in ((self.source.get('exits') or {}).get(k) or {}).get('areas', ())]
        crossing_open = leaving and not known_here
        if crossing_open:
            leaving = False
        key = self._exit_taken(action, state) if leaving and not watchers else None
        exit_event = {'type': 'move', 'exit': key, 'evidence': f'The player left by the known exit {key}, unnoticed.'}
        if not watchers:
            public = self._exit_text(key, state, 'slip') if leaving else 'You move without a sound.'
            return Resolution('stealth', public, [exit_event] if leaving else
                              [{'type': 'beat', 'tags': ['stealth'], 'evidence': f'Player declared: {action}. Nobody present.'}])
        dc = max(watchers.values())
        best = max(watchers, key=watchers.get)
        modifier, _ = self._pc_numbers('stealth', state, action)
        standing = state.get('standing_check') or {}
        against = f'vs best passive Perception {dc} ({", ".join(f"{k} {v}" for k, v in watchers.items())})'
        if standing.get('skill') == 'stealth' and not kit_rolls.supplied_roll(action, modifier, 'stealth'):
            change = self._stealth_change(standing, watchers, dc, narration, state)
            if change:
                raise RollNeeded('stealth', best, change)
            die, total = standing['die'], standing['total']
            evidence = (f'Player keeps at the same Stealth attempt: the established {total} stands '
                        f'(let it ride; no new roll) {against}.')
            record = []
        else:
            die = self._die(state, revision, 'stealth', action, modifier, 'stealth')
            total = die + modifier
            evidence = f'Player tried Stealth: d20 {die} + {modifier} = {total} {against}.'
            record = [self._standing_event(state, revision, die, modifier, watchers, evidence)] \
                if kit_rolls.meets_or_beats(total, dc) else \
                [{'type': 'standing_check', 'check': None, 'evidence': evidence}] if state.get('standing_check') else []
        if kit_rolls.meets_or_beats(total, dc):  # the PC's Stealth vs their passive: his tie
            if leaving:
                key = self._exit_taken(action, state)
                exit_event = dict(exit_event, exit=key)
            public = self._exit_text(key, state, 'unseen') if leaving else 'You move without drawing an eye.'
            beat = {'type': 'beat', 'tags': ['stealth'], 'evidence': evidence}
            return Resolution('stealth', public, ([dict(exit_event, evidence=evidence)] if leaving else
                                                  self._hidden_events(state, True, evidence)) + [beat] +
                              ([] if leaving else record))
        return Resolution('stealth', 'Eyes at the table turn your way before you get far.',
                          self._hidden_events(state, False, evidence) +
                          [{'type': 'beat', 'tags': ['stealth', 'noticed'], 'evidence': evidence}] + record)

    def _stealth_watchers(self, state):
        """Everyone here who can notice the PC, including unseen ambushers.

        Hidden from the player is not blind. This private check must not reveal
        names of hidden actors in public text, but their perception still counts.
        """
        return {key: kit_claims.npc_passive(actor, 'perception')
                for key, actor in (state.get('actors') or {}).items()
                if actor.get('location') == state.get('area')
                and actor.get('status') not in ('fled', 'dead') + self.BLOCKERS_UNABLE}

    def _standing_event(self, state, revision, die, modifier, watchers, evidence):
        """An established Stealth result: its total, its scope (this area) and what it beat."""
        check = {'skill': 'stealth', 'total': die + modifier, 'die': die, 'modifier': modifier,
                 'area': state['area'], 'route': state['area'], 'approach': 'stealth',
                 'against': {'watchers': sorted(watchers), 'dc': max(watchers.values())},
                 'since': f'revision {revision}'}
        return {'type': 'standing_check', 'check': check,
                'evidence': f'The Stealth result stands while the PC keeps at it. {evidence}'}

    def _stealth_change(self, standing, watchers, dc, narration, state):
        """The material change that ends a standing Stealth result, as a public line, or ''."""
        if standing.get('area') != state.get('area'):
            return 'This is a new area.'
        new = [key for key in watchers if key not in standing['against']['watchers']]
        if new:
            labels = [actor_speakers(self.source).get(k) or state['actors'][k].get('name') or k for k in new]
            return f'{" and ".join(labels)} {"is" if len(labels) == 1 else "are"} watching now.'
        if DIFFERENT_APPROACH.search(narration):
            return 'That is a different approach.'
        if state_context.in_combat(state) or \
                dc > standing['against'].get('dc', dc):
            return 'Things just got complicated.'
        return ''

    def _exit_taken(self, action, state):
        """The known exit from here that the player means (runtime/kit_rooms.py,
        "Which exit"). The most specific match wins: the whole name, then words no other exit
        here shares. A tie on shared words ("the door") narrows to the exit in view (named in
        Kit's last line) or, when the player says they go back, the one they came in by, but
        only when that leaves exactly one. Otherwise Kit asks which in one short line, and
        nothing is committed."""
        source, area = self.source or {}, state.get('area')
        exits = source.get('exits') or {}
        here = [key for key in state.get('known_exits') or ()
                if area in (exits.get(key) or {}).get('areas', ())]
        if not here:
            raise PendingRuling('There is no way out from here that you know of yet. No turn was committed.')
        text = action.casefold()
        words = {}
        for word, key in room_words(source, state).exits:
            words.setdefault(key, set()).add(word)
        shared = {}
        for key_words in words.values():
            for word in key_words:
                shared[word] = shared.get(word, 0) + 1
        said = lambda phrase, where=text: bool(phrase) and re.search(
            r'\b' + re.escape(phrase) + r's?\b', where) is not None
        score = {}
        for key in here:
            hit = {word for word in words.get(key, ()) if said(word)}
            if hit:
                score[key] = (said(_bare_name(exits[key])), sum(shared[w] == 1 for w in hit), len(hit))
        best = max(score.values(), default=None)
        tied = [key for key in here if score.get(key) == best] if score else here
        if not score and GOING_IN.search(QUOTED_SPEECH.sub(' ', text.translate(_TYPOGRAPHIC))):
            inside = set(kit_rooms.room_areas(source))
            inward = [key for key in tied if area not in inside and inside & set(exits[key].get('areas', ()))]
            tied = inward or tied
        if len(tied) > 1:
            heard = self.last_said.casefold()
            preferred = {key for key in tied if said(_bare_name(exits[key]), heard)}
            came_by = (state.get('room') or {}).get('came_by')
            if came_by in tied and GOING_BACK.search(text):
                preferred.add(came_by)
            if len(preferred) == 1:
                tied = list(preferred)
        if len(tied) == 1:
            self._check_onward(tied[0], state)
            return tied[0]
        names = ['the ' + _bare_name(exits[key]) if _bare_name(exits[key]) else key for key in tied]
        ask = (' or '.join(names) if len(names) == 2 else ', '.join(names[:-1]) + ', or ' + names[-1]) + '?'
        raise PendingRuling(ask[0].upper() + ask[1:] + ' No turn was committed.')

    def _check_onward(self, key, state):
        """An exit into an area linked to another room file: that room must mount before
        the move is accepted. If it cannot, Kit says the plain table line and nothing is
        committed; the host gets the error naming what is missing (kit_rooms.RoomMountError)."""
        source = self.source or {}
        edge = (source.get('exits') or {}).get(key) or {}
        there = next((a for a in edge.get('areas', ()) if a != state.get('area')), None)
        link = ((source.get('areas') or {}).get(there) or {}).get('room_link')
        if link:
            # The commit mounts again inside its transaction; this read is what turns a room
            # that can't mount into Kit's plain line before the move is accepted (a failure at
            # commit is only a host rejection). Same function, so the two can't disagree.
            moved = copy.deepcopy(state)
            moved['area'] = there
            try:
                kit_rooms.arrive(source, moved, link, db=getattr(self, 'db', None))
            except kit_rooms.RoomMountError as exc:
                pending = PendingRuling(f'{exc.table_line} No turn was committed.')
                pending.host_error = exc.host_view()
                pending.way_unready = (edge.get('name') or key)  # hers to tell him, never the tools' line
                raise pending from None

    def _exit_text(self, key, state, how):
        """The line for going through an exit, from the room file (exit ``go_text`` per area,
        else its name and where it leads)."""
        source, area = self.source or {}, state.get('area')
        edge = (source.get('exits') or {}).get(key) or {}
        told = (edge.get('go_text') or {}).get(area)
        if told and how == 'go':
            return told
        there = next((a for a in edge.get('areas', ()) if a != area), None)
        areas = source.get('areas') or {}
        generic = not edge.get('name') or str(edge['name']).casefold().startswith('the way to')
        if generic and (areas.get(area) or {}).get('outside') and (areas.get(there) or {}).get('name') and \
                not (areas.get(there) or {}).get('outside'):
            # From the way in, the exit leads inside (Book A rerun, 2026-12-15: "You slip out
            # through the way to Grinding Floor" as he stepped down into the smugglers' cave).
            return 'You go into %s%s.' % (areas[there]['name'], ' unnoticed' if how == 'unseen' else '')
        name = edge.get('name') or 'the way out'
        place = (areas.get(there) or {}).get('called')
        if how in ('slip', 'unseen'):
            return f'You slip out through {name}' + (' unnoticed.' if how == 'unseen' else '.')
        into = place and _bare_name({'name': place}) != _bare_name(edge)  # not "the gate into the gate"
        return f'You go through {name}' + (f' into {place}.' if into else '.')

    def _hidden_events(self, state, hidden, evidence):
        """A PC hidden from everyone present surprises them if a fight starts (kit_combat)."""
        if not kit_combat.config(self.source):
            return []
        scene = kit_combat.scene(state)
        if bool(scene.get('pc_hidden')) == hidden:
            return []
        scene['pc_hidden'] = hidden
        return [{'type': 'scene_state', 'state': scene, 'evidence': evidence}]

    def _resolve_knowledge(self, action, revision, state, claim_id, claim):
        """A player-initiated knowledge roll (History, Arcana...) against a claim's DC.
        Only the player starts one; the runtime never rolls knowledge unprompted."""
        skill = claim['pc_check']
        sheet = state.get('player_sheet')
        modifier = pc_sheet.skill_bonus(sheet, skill) if sheet else None
        supplied = kit_rolls.supplied_roll(action, modifier, skill)
        require(sheet is not None or supplied, f'Load a character sheet or state the {skill} roll '
                '(e.g. "History 19"). No turn was committed.')
        if supplied:
            die = supplied[0]
            modifier = supplied[1] if supplied[1] is not None else (modifier or 0)
        elif self.roll:
            die = self.roll()  # the host's pinned die (tests, replays)
        else:
            raise RollNeeded(skill, claim_id)  # the player rolls it in Avrae
        dc = kit_claims.claim_dc(claim, state.get('actors', {}),
                                  kit_claims.current_floor_level(self.source, state.get('area')))
        total = die + modifier
        name = skill.replace('_', ' ').title()
        evidence = f'Player rolled {name} for {claim_id}: d20 {die} + {modifier} = {total} vs DC {dc}.'
        if total >= dc:
            text = claim.get('learned_text') or claim['truth']
            return Resolution('knowledge', text,
                              kit_claims.learned_events(self.source, state, claim_id, evidence) +  # E2
                              [{'type': 'beat', 'tags': ['knowledge'], 'evidence': evidence}])
        return Resolution('knowledge', 'Nothing you know places it.',
                          [{'type': 'beat', 'tags': ['knowledge'], 'evidence': evidence}])

    def _group_claim(self, state):
        """The unlearned hidden Insight claim about the people here, when exactly one exists."""
        learned = set((state.get('claims') or {}).get('learned') or ())
        present = self._present_actors(state)
        found = []
        for key, claim in kit_claims.compile_claims(self.source or {}).items():
            fact = (self.source.get('facts') or {}).get(claim.get('fact') or '', {})
            if claim.get('exposure') == 'hidden' and claim['pc_check'] == 'insight' and key not in learned and \
                    fact.get('area') == state['area'] and (claim.get('concealer') in present or not present):
                found.append((key, claim))
        return found[0] if len(found) == 1 else None

    # -- the toll: a real exchange (call 6) ------------------------------------------
# Appraisal labels: Kit's own feeling, or one she reads in an NPC (target npc). Common
# emotions in any room, not one room's moods (watchroom playtest: "anger" was refused);
# a near synonym is normalized to its label rather than rejected.
APPRAISAL_LABELS = ('none', 'amusement', 'interest', 'surprise', 'concern', 'pride', 'frustration',
                    'anger', 'fear', 'suspicion', 'contempt', 'disgust', 'sadness', 'joy', 'relief', 'unease')
APPRAISAL_SYNONYMS = {
    'angry': 'anger', 'rage': 'anger', 'fury': 'anger', 'furious': 'anger', 'irritation': 'frustration',
    'irritated': 'frustration', 'annoyance': 'frustration', 'annoyed': 'frustration', 'frustrated': 'frustration',
    'afraid': 'fear', 'scared': 'fear', 'terror': 'fear', 'dread': 'fear', 'alarm': 'fear',
    'suspicious': 'suspicion', 'distrust': 'suspicion', 'mistrust': 'suspicion', 'wariness': 'suspicion',
    'wary': 'suspicion', 'contemptuous': 'contempt', 'scorn': 'contempt', 'disdain': 'contempt',
    'disgusted': 'disgust', 'revulsion': 'disgust', 'sad': 'sadness', 'grief': 'sadness', 'sorrow': 'sadness',
    'happy': 'joy', 'happiness': 'joy', 'delight': 'joy', 'glee': 'joy', 'relieved': 'relief',
    'uneasy': 'unease', 'anxiety': 'unease', 'anxious': 'unease', 'nervous': 'unease', 'nervousness': 'unease',
    'worry': 'concern', 'worried': 'concern', 'curious': 'interest', 'curiosity': 'interest',
    'amused': 'amusement', 'surprised': 'surprise', 'shock': 'surprise', 'astonishment': 'surprise',
    'proud': 'pride', 'neutral': 'none', 'calm': 'none'}


def appraisal_label(label):
    """The appraisal label for a stated emotion: itself, its normalized synonym, or None."""
    word = str(label or '').strip().casefold()
    return word if word in APPRAISAL_LABELS else APPRAISAL_SYNONYMS.get(word)


PLAN_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'goal': {'type': 'string', 'enum': [
            'story_enjoyment', 'roleplay', 'npc_embodiment', 'competent_opposition',
            'fair_challenge', 'reward_creativity', 'campaign_through_line',
            'satisfying_rewards', 'shared_humor', 'player_surprise', 'momentum',
            'craft_pride']},
        'appraisal': {'type': 'object', 'additionalProperties': False,
                      'properties': {'label': {'type': 'string', 'enum': list(APPRAISAL_LABELS)},
                          'intensity': {'type': 'integer', 'enum': [0, 1, 2, 3]},
                          'cause': {'type': 'string'},
                          'goal_effect': {'type': 'string', 'enum': ['advances', 'threatens', 'neutral']},
                          'target': {'type': 'string', 'enum': ['player', 'npc', 'scene', 'kit']}},
                      'required': ['label', 'intensity', 'cause', 'goal_effect', 'target']},
        'memory_refs': {'type': 'array', 'items': {'type': 'string'}},
        'improv_read': IMPROV_READ_SCHEMA,
        # Detail generation (runtime/kit_detail.py), decided before any prose: what the
        # player asked for, 3-5 one-line candidates, and every fact this turn adds that
        # the source does not supply.
        'detail': kit_detail.DETAIL_SCHEMA,
        'move': {'type': 'string', 'enum': [
            'npc_reply', 'kit_comment_then_npc', 'world_description', 'ruling', 'ask_clarification']},
        'public_brief': {'type': 'object', 'additionalProperties': False,
                         'properties': {
                             **{key: {'type': 'string'} for key in
                                ('tactic', 'reply_to', 'kit_focus', 'callback', 'mirror', 'npc_notice')},
                             'scope': {'type': 'string', 'enum': ['call', 'exchange', 'feature']}},
                         'required': ['tactic', 'reply_to', 'scope', 'kit_focus', 'callback', 'mirror',
                                      'npc_notice']},
        # Any actor id present in the scene (agenda_here / claims_here list them), or none.
        'focus_actor': {'type': 'string'},
        'table_presence': {'type': 'string', 'enum': list(kit_voice.TABLE_PRESENCE)},
        'tone': {'type': 'string', 'enum': ['wry', 'warm', 'threatening', 'curious', 'plain', 'quiet']},
        # Private: at most one new evidence-cited observation about this player.
        'player_note': {'type': 'object', 'additionalProperties': False,
                        'properties': {'note': {'type': 'string'},
                                       'evidence_turns': {'type': 'array', 'items': {'type': 'string'}},
                                       'replaces': {'type': 'string'}},
                        'required': ['note', 'evidence_turns', 'replaces']},
        # Brendon's voice spec (runtime/kit_voice.py): player_mood is private; turn_mode
        # and the brief's mirror and npc_notice are its public carriers.
        'player_mood': kit_voice.PLAYER_MOOD_SCHEMA,
        'turn_mode': {'type': 'string', 'enum': list(kit_voice.TURN_MODES)},
        # Claims and knowers (runtime/kit_claims.py): who says which claim, how, and why.
        # Optional on the bridge; empty when nobody states a claim.
        'claims': kit_claims.CLAIMS_SCHEMA,
        # Agendas (runtime/kit_agenda.py): who advanced what they want, or why nothing did.
        # Required when prepare supplied agenda_here.
        'agenda': kit_agenda.AGENDA_SCHEMA,
        # When anything "catches the eye": the concrete observable reason and its roots.
        'salience': kit_agenda.SALIENCE_SCHEMA,
        # A roll called with advantage/disadvantage cites a condition true right now.
        'roll_call': kit_agenda.ROLL_CALL_SCHEMA,
        # Someone present joins the PC and travels on, or leaves (runtime/kit_with_party.py).
        'with_party': kit_with_party.SCHEMA,
        # What the PC holds, wears, and has running now, when the situation or the
        # player's words change it. The player's declared state wins.
        'pc_state': kit_agenda.PC_STATE_SCHEMA,
        # The PC's state or habit is odd for the situation: who present notices, and how
        # they react from their wants. It stands; the reaction is the scene event.
        'pc_oddity': kit_agenda.PC_ODDITY_SCHEMA,
        # Rare: neither the situation nor the player settles something that changes an outcome.
        # Kit asks; the turn commits nothing mechanical. Never about what the situation sets.
        'ask_player': kit_agenda.ASK_PLAYER_SCHEMA,
        'reveal_entry': {'type': 'object', 'additionalProperties': False, 'required': ['mode'],
                         'properties': {'mode': {'type': 'string', 'enum': ['handoff', 'directed']},
                                        'relevant': {'type': 'array', 'items': {'type': 'string'}}}},
        # Before a risky act: the perceptible fact, and the act it makes risky (kit_interstitial).
        'risk_confirm': kit_interstitial.RISK_CONFIRM_SCHEMA,
        # Kit's private running plan (runtime/kit_plan.py): the whole current plan when it
        # changes; omitted, the stored plan carries unchanged. Never reaches the performer.
        'plan': kit_plan.PLAN_SCHEMA,
        # Hints and hooks Kit plants, pays off, or drops this turn (runtime/kit_threads.py).
        'open_threads': kit_threads.OPEN_THREADS_SCHEMA,
        # The player's move as Kit read it (runtime/kit_moves.py), when it differs from the
        # engine's turn_spine read or adds the target. Optional.
        'world_response': kit_world_response.SCHEMA,
        # A Module Map ending that is Kit's call (judged), met by what has happened in play:
        # only an id the packet's module.judged_endings offers (runtime/kit_module_map.py).
        'module_ending': {'type': 'object', 'additionalProperties': False, 'required': ['id', 'why'],
                          'properties': {'id': {'type': 'string'}, 'why': {'type': 'string'}}},
        # Secrets the PC earns this turn by a way the packet's secrets shows open (runtime/kit_secrets.py):
        # found (a notice route), told (by someone present who knows it) or judged (Kit's ruling, with why).
        'reveals': {'type': 'array', 'maxItems': 4, 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['secret', 'how'],
            'properties': {'secret': {'type': 'string'},
                           'how': {'type': 'string', 'enum': ['found', 'told', 'judged']},
                           'by': {'type': 'string'}, 'why': {'type': 'string'}}}},
        'player_move': {
            'type': 'object', 'additionalProperties': False, 'required': ['kind'],
            'properties': {
                'kind': {'type': 'string', 'enum': ['look', 'talk', 'recall', 'move', 'use', 'fight', 'rest',
                                                    'ask_dm']},
                'target': {'type': 'string'},
                'stance': {'type': 'string', 'enum': ['none', 'hold', 'advance', 'withdraw']}}},
        # Her answers to this turn's flags (runtime/kit_flags.py): {"<flag number>": "<letter>"}.
        'flags': kit_flags.SCHEMA,
        # Her ruling on the tools' reading of a number he typed (roll_reading on her screen):
        # roll, mine (his roll; the outcome is hers) or not_a_roll.
        'roll_answer': {'type': 'string'},
        # Structured player acts (runtime/kit_acts.py): only when the packet's acts offers one.
        **kit_acts.SCHEMAS,
    },
    'required': ['goal', 'appraisal', 'memory_refs', 'improv_read', 'move', 'public_brief',
                 'focus_actor', 'table_presence', 'tone', 'player_note', 'player_mood', 'turn_mode'],
}

# The strict API schema needs every property required.
API_PLAN_SCHEMA = json.loads(json.dumps(PLAN_SCHEMA))
OPTIONAL_PLAN_KEYS = ('claims', 'agenda', 'salience', 'roll_call', 'pc_state', 'pc_oddity', 'ask_player', 'risk_confirm', 'plan',
                      'open_threads', 'observed_event', 'detail', 'reveal_entry', 'player_move', 'world_response',
                      'module_ending', 'with_party', 'reveals', 'flags', 'roll_answer') + tuple(kit_acts.SCHEMAS)  # the engine fills these when left out (PR3 a, c)
# Strict mode cannot leave an object out, so the chat-only paths (a PC state change, an
# oddity reaction, a question to the player) are not offered to the API model at all.
CHAT_ONLY_PLAN_KEYS = ('pc_state', 'pc_oddity', 'ask_player', 'risk_confirm', 'plan', 'open_threads', 'reveal_entry',
                       'player_move', 'world_response', 'module_ending', 'reveals', 'flags', 'roll_answer')
for _key in CHAT_ONLY_PLAN_KEYS:
    API_PLAN_SCHEMA['properties'].pop(_key)
# Strict mode: handles always carries reason ("none" on a declaration; kit_acts.NONE_REASONS on none).
API_PLAN_SCHEMA['properties']['handles']['required'] = ['target', 'act', 'reason']
# Strict mode: combat_acts is null when not declared, and each entry carries every key (null when unused).
API_PLAN_SCHEMA['properties']['combat_acts']['type'] = ['array', 'null']
API_PLAN_SCHEMA['properties']['combat_acts']['items']['required'] = \
    list(API_PLAN_SCHEMA['properties']['combat_acts']['items']['properties'])
API_PLAN_SCHEMA['required'] = API_PLAN_SCHEMA['required'] + [
    key for key in OPTIONAL_PLAN_KEYS if key not in CHAT_ONLY_PLAN_KEYS]

SPEECH_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'segments': {'type': 'array', 'items': {'type': 'object',
                     'additionalProperties': False,
                     # Narrator, Kit, or an actor's speaker label (public_view.speakers).
                     'properties': {'speaker': {'type': 'string'},
                         'text': {'type': 'string'},
                         # Required on every Kit segment: a verbatim quote of the public
                         # line from this turn her remark answers (kit_voice.check_kit_asides).
                         'reacts_to': {'type': 'string'}},
                     'required': ['speaker', 'text']}},
    },
    'required': ['segments'],
}
# The strict API schema needs every property required; non-Kit segments send "none".
API_SPEECH_SCHEMA = json.loads(json.dumps(SPEECH_SCHEMA))
API_SPEECH_SCHEMA['properties']['segments']['items']['required'] = ['speaker', 'text', 'reacts_to']

ONE_PASS_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {'decision': PLAN_SCHEMA, 'performance': SPEECH_SCHEMA},
    'required': ['decision', 'performance'],
}

BRIEF_TEXT_FIELDS = ('tactic',)
BRIEF_FIELDS = BRIEF_TEXT_FIELDS + ('reply_to', 'scope', 'kit_focus', 'callback', 'mirror', 'npc_notice')
# Accepted from older hosts and checked like the rest when sent; no longer asked for (PR3 b).
LEGACY_BRIEF_FIELDS = ('objective', 'visible_cue', 'player_opening')
# Brief fields that quote public words verbatim (the player's, or an earlier
# public turn's). They are checked as quotes, not as Kit's own direction.
BRIEF_QUOTE_FIELDS = ('reply_to', 'callback')
KIT_FOCUS_MAX_CHARS = 200
CALLBACK_MAX_CHARS = 160
THIS_TURN = 'this_turn'  # player_note evidence for the turn being decided

# Memory selection: the decision sees the most recent episodes plus earlier ones
# that share the actor, story thread, or meaningful words with this action.
MEMORY_LIMIT = 8
MEMORY_RECENT = 2
# Speakers that are never an NPC. Every other speaker label is an actor from the room source.
NON_NPC_SPEAKERS = kit_guards.NON_NPC_SPEAKERS
is_npc_speaker = kit_guards.is_npc


def actor_speakers(source):
    """Room adapter, built from the room source: actor id -> public speaker label.

    An actor's own ``speaker`` field wins; else the actor's public ``name``. Each NPC has
    their own label and card (approach-range playtest: one shared label made them
    interchangeable)."""
    source = source or {}
    out = {}
    for key, actor in (source.get('actors') or {}).items():
        out[key] = actor.get('speaker') or actor.get('name') or key
    return out


def actor_aliases(source):
    """Public words that name each actor: their speaker label and the palette's subject words."""
    out = {}
    subjects = {}
    for area in (((source or {}).get('texture_palette') or {}).get('areas') or {}).values():
        for subject, words in (area.get('subjects') or {}).items():
            if subject.startswith('actor:'):
                subjects.setdefault(subject[6:], set()).update(w.casefold() for w in words)
    for key, label in actor_speakers(source).items():
        out[key] = {label.casefold(), key.replace('_', ' '), *subjects.get(key, ())}
    return out


def speech_speakers(source):
    """Every speaker label a performance may use in this room."""
    return NON_NPC_SPEAKERS + tuple(actor_speakers(source).values())


def canonical_speaker(name, guards):
    """Map a host speaker to the room's canonical label (aliases and short names allowed)."""
    if not name or not isinstance(name, str):
        return name
    labels = [item for item in (guards.get('labels') or ()) if item]
    speakers = guards.get('speakers') or {}
    if name in labels or name in NON_NPC_SPEAKERS:
        return name
    folded = name.strip().casefold()
    if folded.startswith('the '):
        folded = folded[4:].strip()
    for label in list(labels) + list(speakers.values()):
        if not label:
            continue
        lf = label.casefold()
        bare = lf[4:].strip() if lf.startswith('the ') else lf
        if folded == lf or folded == bare:
            return label
        parts = [part for part in bare.replace('-', ' ').split() if len(part) > 2]
        if folded in parts:
            return label
    return name


def focus_actor_id(plan):
    """The plan's focus actor id, or None. focus_actor is any present actor id; the older
    value 'other' still means the improv_read's actor_ref."""
    focus = plan.get('focus_actor')
    if focus in (None, 'none'):
        return None
    if focus == 'other':
        actor = (plan.get('improv_read') or {}).get('actor_ref')
        return None if actor in (None, 'none') else actor
    return focus


def focus_speakers(plan, speakers=None):
    """Speaker labels that count as the focus actor speaking."""
    actor = focus_speaker(plan, speakers)
    return (actor,) if actor else ()


def focus_speaker(plan, speakers=None):
    """The public speaker label of the plan's focus actor (from actor_speakers), or None."""
    actor = focus_actor_id(plan)
    if actor is None:
        return None
    return (speakers or {}).get(actor, actor)
_STOPWORDS = frozenset('''
    about above after again also another been before being below between both could does doing
    down during each even ever every from further have having here hers herself himself into itself
    just like make many more most much must myself only other ours over same shall should some such
    than that their theirs them then there these they this those through under until upon very
    want what when where which while whom whose will with would your yours yourself none
    says said tell asks asked going really thing things well okay sure maybe
'''.split())
# Moves that may stay a short `call`: a direct ruling or clarification. A turn
# with no focus actor (e.g. a narrow observation) may also be a call.
CALL_MOVES = ('ruling', 'ask_clarification')

# Flat-reply guard, checked per selected scope in check_speech. These numbers are
# a floor against the Nik failure (a 13-word beat plus a 23-word price quote on
# an important social turn), NOT a quality target: passing them does not make a
# turn good, and they must never be used to reward length. Tune them with blind
# review evidence. Words are counted in non-Kit segments, so Kit's table remarks
# cannot stand in for the actor's side of an exchange.
CALL_MAX_WORDS = 60          # a roll prompt, ruling, or narrow answer stays short
CALL_MAX_SEGMENTS = 2
EXCHANGE_MIN_WORDS = 40      # narration + actor speech on a social exchange
EXCHANGE_MIN_ACTOR_WORDS = 30  # the selected actor's own speech (voiced actors only)
# The actor floor applies only to a focus actor whose actor card says "speech_floor": true
# (6c's dealer, against the Nik failure). Every other actor may be brief: forcing 30 words
# from a terse voice made every card player a speechmaker and a clipped guard a lecturer
# (watchroom playtest). A brief focus must still speak, and the exchange total floor
# (narration included) still applies.
EXCHANGE_MIN_SEGMENTS = 2    # an embodied beat or second reactor, not one speech alone
FEATURE_MIN_WORDS = 80       # scene entry or scene-turning moment
FEATURE_MIN_SEGMENTS = 2
# A count this close to a word floor is a flat-reply near miss, not a retry. The floor
# stays the floor: further under it is still rejected. Segment counts are not softened.
# A measured room entry was a complete 66-word feature and was rejected at 80. The floor
# stays 80 (it is still noted). At or above 66 is not a flat reply; below 66 still rejects.
# Exchange (40) and actor (30) floors stay exact.
WORD_FLOOR_MARGIN = 14
# Speech ceilings (plan update #3, PR3 d). "Roomy" means the ceiling, not unlimited. Advisory:
# over one is noted on the record (over_ceiling), never rejected. They count only what can be
# cut: narration, any second NPC, and Kit's remarks after her first. Never counted, so never shortened: the
# focus actor's move, a due hook's raiser, the chosen detail's fact, and Kit's single reaction.
EXCHANGE_MAX_WORDS = 90
FEATURE_MAX_WORDS = 150


def performance_limits(scope=None):
    """The flat-reply guard, stated up front so a chat host can meet it on the first try.

    Generated from the constants above so the bridge never drifts from check_scope.
    These are floors against flat replies, not length targets.
    """
    limits = {
        'call': f'At most {CALL_MAX_WORDS} words in at most {CALL_MAX_SEGMENTS} segments. Answer and stop.',
        'exchange': (f'The focus actor speaks (at least {EXCHANGE_MIN_ACTOR_WORDS} words only when their '
                     'card sets speech_floor true; otherwise speech_floor false may be brief but must speak); at least '
                     f'{EXCHANGE_MIN_WORDS} words across non-Kit segments; at least '
                     f'{EXCHANGE_MIN_SEGMENTS} segments (e.g. a visible beat plus the actor).'),
        'feature': (f'At least {FEATURE_MIN_WORDS} words across non-Kit segments in at least '
                    f'{FEATURE_MIN_SEGMENTS} segments.'),
        'ceiling': (f'Narration, any second NPC and any Kit remark after the first aim for {EXCHANGE_MAX_WORDS} '
                    f'words at most in an exchange and {FEATURE_MAX_WORDS} in a feature. That is advisory: going '
                    'over is noted, not rejected. A call stays within '
                    f'{CALL_MAX_WORDS} words in all, and that is hard. '
                    'The focus actor\'s move, a due hook, the chosen detail and Kit\'s one reaction are never '
                    'counted, so never cut them. One NPC speaks unless a second changes the outcome; '
                    'one Kit remark unless the player is playful.'),
        'mirror': (f'When the brief mirror says tight: at most {kit_voice.TIGHT_MAX_WORDS["exchange"]} '
                   f'words in an exchange, {kit_voice.TIGHT_MAX_WORDS["feature"]} in a feature (a call '
                   'keeps its own cap). Combat narration: short sentences (average at most '
                   f'{kit_voice.COMBAT_MAX_AVG_SENTENCE_WORDS} words, none over '
                   f'{kit_voice.COMBAT_MAX_SENTENCE_WORDS}). Showtime: 1 to '
                   f'{kit_voice.SHOWTIME_MAX_KIT_SEGMENTS} Kit segments, and they count toward the floors.'),
        'note': ('Floors guard against flat replies; they are not targets. On a feature, a miss of '
                 f'at most {WORD_FLOOR_MARGIN} words is noted, not rejected. An exchange and an '
                 'actor floor stay exact. Kit segments do not count toward the actor side. Never pad.'),
        'padding': (f'Rejected as padding: any {kit_guards.PADDING_REPEAT_RUN_WORDS}-word run said twice, '
                    f'{kit_guards.RESTATE_MAX_RUN_WORDS}+ consecutive words echoed from the player, '
                    f'an {kit_guards.RECYCLED_RUN_WORDS}-word run reused from recent turns, narration '
                    'retelling what the player said, and stock filler.'),
        'npc_voices': ('Each NPC speaks from their own card voice_contract (rhythm, register, tics, '
                       'never_says, never_words, max_words_per_sentence). No NPC uses table talk, '
                       'one-word verdicts, or Kit\'s phrasing, and two NPCs never sound alike.'),
        'player_agency': ('Never state what the player does, decides, agrees to, or feels (no '
                          '"you agree", "you feel", "your heart races"). Questions and conditions are fine.'),
    }
    if scope is None:
        return limits
    return {'selected_scope': scope, 'rule': limits[scope],
            **{key: limits[key] for key in ('note', 'padding', 'npc_voices', 'player_agency')}}


# Retry cap. A live table cannot wait on an endless rejection loop. After this many
# rejected attempts on one turn, the host may resubmit with degraded=True (CLI
# --degraded): soft style checks (floors, padding, NPC voice heuristics, callback use)
# become warnings saved with the turn; hard checks (secrets, player agency, NPC table
# talk, presence, the chosen move) still apply. After ABANDON_SUGGEST_AFTER rejections
# the host is told to abandon the pending turn and prepare it again, because a fixed
# decision may itself be the problem. The API path makes API_PERFORMANCE_ATTEMPTS
# performer calls and treats the last one as degraded.
DEGRADED_AFTER_REJECTIONS = 2
ABANDON_SUGGEST_AFTER = 4
API_PERFORMANCE_ATTEMPTS = 2
# Brendon's plan (2026-10-14, step 2b; Nagatha's #127 review): after ONE failed narration the
# engine's own public_event sentence commits as the turn (engine_line_record) instead of a retry,
# degraded mode or abandon, and the table moves on. Every rejected output a turn has had counts,
# on either path (bridge finish/complete, or the API turn).
ENGINE_LINE_AFTER_REJECTIONS = 1
# Nagatha's e3fc5a7 playtest (5 of 17 turns went to engine text over small style misses): a
# narration that fails only on style or fidelity keeps STYLE_RETRIES more tries before the engine
# line; a secrecy failure (hidden information spoken) or an agency failure (the narration acting
# for the player) commits the engine line at once. Each validator has a kind (VALIDATOR_KINDS);
# an unlisted one, and every structural require in check_speech, is style.
STYLE_RETRIES = 1
VALIDATOR_KINDS = {
    # secrecy: hidden information stays hidden
    'check_public_content': 'secrecy', 'check_paraphrased_leaks': 'secrecy',
    'check_public_numbers': 'secrecy', 'check_hidden_actors': 'secrecy', 'check_hidden_facts': 'secrecy',
    'check_threshold_contents': 'secrecy',
    # check_sealed sets its kind per rule: contents named is secrecy, a sealed feature shown
    # moving is mechanics (retried once). W1 audit: a whole-module "secrecy" cost turns at once.
    'check_sealed': 'mechanics',
    # mechanics truth: no outcome, number or procedure the engine did not resolve (retried once)
    'check_claimed_numbers': 'mechanics', 'check_detail_performance': 'mechanics',
    'check_table_talk_unheard': 'mechanics', 'check_secrecy_and_agency_first': 'secrecy',
    # pacing, not secrecy: the held layer is visible and not in the host's packet (now advice)
    'kit_reveal.check_spoken': 'style',
    # agency: the player decides what their character does, says, thinks and feels
    'check_player_agency': 'agency', 'check_player_identity': 'agency',
    # notes, never refusals (Brendon, 2026-12-31): his inner life told, his own bonuses restated
    'check_inner_life': 'style', 'check_feature_reminders': 'style',
    # style and fidelity: retried once
    'check_npc_meta': 'style', 'check_toll_exchange': 'style',
    'check_no_refreshment': 'style', 'check_clarification_shape': 'style',
    'check_combined_call': 'style', 'check_invented_lead': 'style', 'check_clean_deal': 'style',
    'check_stake_offers': 'style', 'check_table_narration': 'style', 'check_kit_asides': 'style',
    'kit_interstitial.check_spoken': 'style',
    'check_not_canned': 'style', 'check_voice_presence': 'style', 'check_scope': 'style',
    'check_padding': 'style', 'check_npc_voices': 'style', 'check_npc_repetition': 'style',
    'check_kit_tics': 'style', 'check_callback_used': 'style', 'check_voice_style': 'style',
    'check_detail_answer': 'style', 'check_carriers_spoken': 'style', 'check_held_delivered': 'style',
    'check_raised': 'style', 'check_ask_spoken': 'style', 'check_about_brendon': 'mechanics',
    # An engine label is plumbing, never words for the player: like a secret it never stands.
    'check_no_internal_labels': 'secrecy', 'check_not_only_roll': 'style',
    # the turn spine's speaking contract (runtime/kit_moves.py)
    'kit_moves.check_turn_shape': 'style', 'kit_moves.check_stance': 'agency',
}


def validator_kind(check):
    """The kind of one validator (VALIDATOR_KINDS), by module-qualified name, then bare name."""
    name = getattr(check, '__name__', '')
    module = (getattr(check, '__module__', '') or '').rsplit('.', 1)[-1]
    return VALIDATOR_KINDS.get(f'{module}.{name}') or VALIDATOR_KINDS.get(name) or 'style'


def failure_kinds(exc):
    """What a rejected narration failed on: a set of style / secrecy / agency."""
    return set(getattr(exc, 'kinds', None) or ()) or {'style'}


# A "her lines stand" pass (her_lines_stand): misses that are not slips are kept here, not raised.
_LET_STAND = contextvars.ContextVar('kit_let_stand', default=None)


def _stands(exc):
    """In a her-lines-stand pass, a miss that is not a slip (a secret, the player's agency) is
    logged, never raised: her words stand and the Python does not speak for her."""
    kept = _LET_STAND.get()
    if kept is None or failure_kinds(exc) & SLIP_KINDS:
        return False
    kept.append(str(exc))
    return True


def kinded(check, *args, **kwargs):
    """Run one validator; a failure carries the validator's kind."""
    try:
        return check(*args, **kwargs)
    except InvalidChange as exc:
        if not getattr(exc, 'kinds', None):
            exc.kinds = {validator_kind(check)}
        if _stands(exc):
            return None
        raise


def engine_line_due(rejections, exc):
    """Whether this rejection (the turn's rejections-th) commits the engine line."""
    # Every kind keeps one retry (Brendon, 2026-12-12). A rejected narration never reached the
    # player, so a DM who almost let something slip catches themselves and says it again; the
    # rejection names the words. Book A: the miller was asked, the engine line "They speak to the
    # room." committed at once, and Aldous never answered.
    return rejections >= ENGINE_LINE_AFTER_REJECTIONS + STYLE_RETRIES


def _full_stop(text):
    text = str(text).rstrip()
    return text if not text or text[-1] in '.!?' else text + '.'


ENGINE_LINE_NOTE = ('This comes back to you once more. After that, your lines stand as you wrote them, '
                    'less any sentence that gives a secret away or acts for the player; anything else '
                    'is noted, not changed.')
# What a decision establishes only by being voiced: dropped when the engine line commits instead.
ENGINE_LINE_DROPS = ('claims', 'roll_call', 'agenda', 'open_threads', 'risk_confirm',
                     'pc_state', 'detail', 'plan')

HOST_RETRY_NOTE = (
    'If finish or complete is rejected, nothing was committed. Read message and '
    'retry_instruction (a decision rejection lists every problem at once), then submit a new '
    'performance for the same turn_id; for complete, resubmit the decision with the new performance, '
    'correcting the fields the message names (its acts, rolls, and claims stay as first sent). The '
    'same decision with only a new performance is accepted and commits (a key left out, or sent as '
    'the engine filled it, counts as the same). If '
    'decide is rejected, fix the plan and call decide again. A rejected performance gets one retry (the '
    'message names your words that failed: say it again without them); a second rejection is not '
    'retried: your line commits without the sentences that slipped (said_less), or, when none of it '
    'is left, the engine\'s own line (engine_line); either way show its spoken text. A lost response is safe to retry: '
    'resubmitting an already committed turn returns the committed result.')

DEGRADED_INSTRUCTION = (
    'If this turn keeps coming back to you, there is a simpler way to send it. Send the same decision '
    'again with "degraded": true (the command line takes --degraded) and a short, plain performance: '
    'one Narrator sentence saying what the player can see happen, then the person the player is '
    'talking to answering them in two or three sentences in their own voice, ending on a real choice '
    'for the player; and if someone has something to raise this turn, they raise it. The style '
    'checks then become notes saved with the turn instead of refusals. Secrets, the player\'s own '
    'choices, who is present, and the move you chose are still checked.')
ABANDON_INSTRUCTION = (
    'This turn keeps failing. Run abandon for this turn_id (nothing is committed), then prepare '
    'the same player action again with a new turn_id and a simpler decision.')

# The decision fields a corrected resubmission may change on a pending one-pass turn: how Kit
# reads and presents the turn. Everything else (acts, rolls, claims, agenda, PC state, the
# turn mode) is what the engine acts on and stays as first saved.
REPLACEABLE_PLAN_KEYS = ('note', 'goal', 'appraisal', 'memory_refs', 'improv_read', 'move', 'public_brief',
                         'focus_actor', 'table_presence', 'tone', 'player_note', 'player_mood', 'turn_mode')


# The values a decision key may be left out as: sent empty, it is the same decision.
LEFT_OUT_VALUES = (None, False, '', 'none', [], {})


def _same_value(saved, plan, key):
    """A key matches when both sides hold the same value, or one side leaves it out and the
    other holds a left-out value (the engine fills these when left out)."""
    if key in saved and key in plan:
        return plan[key] == saved[key]
    value = plan[key] if key in plan else saved.get(key)
    return any(value == empty and type(value) is type(empty) for empty in LEFT_OUT_VALUES)


def same_decision(saved, plan):
    """``plan`` resends the decision already fixed for the turn: every key on either side matches,
    a left-out key only where the other side holds a left-out value. A key she drops is dropped
    (Kit-first loop: a reveal she took back was carried over from her first send)."""
    if not isinstance(saved, dict) or not isinstance(plan, dict):
        return False
    return all(_same_value(saved, plan, key) for key in set(saved) | set(plan))


SAME_DECISION_ACCEPTED = ('The same decision with only a new performance is accepted and commits.')


def corrected_decision(saved, plan, notes=False):
    """Her retry's decision. Kit-first loop (docs/rebuild/KIT_FIRST_LOOP.md): her latest word
    stands whole and faces every check again; nothing from a refused send is kept against her
    (Book A bench, 2026-12-19: a reveal she withdrew was carried over from her first send and
    refused five times). With ``notes``, returns (plan, [])."""
    return (plan, []) if notes else plan


OPENING_REPREPARE = (
    'This is the room entry: prepare it again with prepare --opening --one-pass --db <db> (no '
    'action), then complete the new turn_id. Do not start the room over.')

PRIVATE_INSTRUCTIONS = (
    'You are Kit’s private decision stage, using the supplied canonical personality. '
    'Read DM-only information to keep the scene grounded. The event has already been adjudicated; '
    'do not change its result or request world writes (the engine records accepted_public_event as '
    'the observed event; do not copy it). On a social turn that event restates the player’s declared words; appraise '
    'what they actually said or did, not the scene in general. Appraise its relation to one of Kit’s actual '
    'goals, or choose none. Reference only supplied episode IDs. Choose a high-level move and '
    'regulate her table presence. focus_actor is the id of any actor present in the scene who '
    'carries the turn (the ids claims_here and agenda_here use), or none; an NPC move needs one '
    'and improv_read.actor_ref names the same actor. First make an improv_read: choose a story anchor and its established basis '
    'only if the move touches an active scene, level, or campaign pressure; choose a live actor and one established '
    'goal basis, or none. In kit_choice, one line of about 160 characters: the player’s declared bid '
    '(never their thoughts), the pressure or actor aim it meets, and why Kit foregrounds this '
    'reaction or lets it stay quiet. If no larger thread is relevant, do not insert one. '
    'Then in public_brief choose a tactic: what the actor tries now, grounded in the room, '
    'leaving the player a real opening. Use the actor’s private motives to decide what they try, but phrase the '
    'brief as safe direction for a performer who sees only the public scene. If action_kind '
    'is opening, choose world_description and frame the people and pressure before the '
    'player acts; set focus_actor to the person who speaks first, and the performance needs '
    'that actor’s first line. Show Kit’s '
    'taste through the choice of beat. Do not include hidden identities, clues, or motives. '
    'Keep the trace brief and specific. Do not write dialogue. '
    'An NPC’s motives are distinct from Kit’s reaction. The player may surprise you; do not force a route. '
    'The brief must be consistent with the goal you chose: for npc_embodiment or roleplay, the '
    'tactic is something the actor tries in answer to the player, not only a price or a fact. '
    'In reply_to, copy verbatim the exact part of player_action that most deserves an answer '
    '(use none only for the room opening). Choose scope: call for a narrow roll prompt, ruling, '
    'fact, or clarification (only with a ruling or ask_clarification move, or with no focus actor); '
    'exchange for most social moves; feature for the room opening, a newly important NPC, or a '
    'move that turns the scene. In kit_focus '
    'write one short public-safe direction, derived from your goal and kit_choice, naming the '
    'visible consequence of Kit’s taste in this turn: what she foregrounds, which actor tactic '
    'she lets play out, how she frames a ruling, or a deliberate restraint. kit_focus is not '
    'dialogue, not a copy of kit_choice or the appraisal, and never a hidden fact, an outcome, '
    'an NPC commitment, or a player action. The actor’s objective and tactic come from the '
    'actor’s own motives, not from Kit’s taste. '
    'Table read: in player_mood.read, read the player’s mood from their words, their pacing '
    '(table_read counts their recent message lengths), and out-of-character feedback: playful, '
    'curious, tense, frustrated, bored, cautious, gleeful, or neutral. Its cue is a verbatim quote '
    'of player_action, feedback <note id> (or note <note id>), or pacing: <what changed>; neutral '
    'may use none. player_mood is private. In the brief’s mirror, tell the performer how Kit '
    f'matches or answers that mood, as "{kit_voice.MIRROR_FORMAT}". Frustrated or bored: tight, '
    'and give momentum (a consequence, a decision, a scene turn). Tense, '
    'frustrated, or cautious: no playful humor. Playful or gleeful: play back. Choose turn_mode: '
    'meta for table talk to Kit (required for an out-of-character message), banter for social '
    'back-and-forth, description for exploration, mood, and room results (required for the '
    'opening and room actions), combat for a fight. table_presence showtime lets Kit take the '
    'stage with theatrical description or banter (or for a playful player); never with call '
    'scope, in combat, or for a frustrated player. In npc_notice write none, or "<mood|past_act|'
    'gear|stunt>: <what the focus actor notices about the player’s character and why it matters '
    'to them>", from the actor’s own motives, never Kit’s: mood only from the player’s words '
    'this turn (never feedback or pacing), past_act only from an episode in memory_refs, never '
    'in meta mode, and no dialogue. '
    'Memory: kit_state.episodes are the most recent turns plus earlier ones relevant to this '
    'action (same actor, story thread, or words); each shows what the player did, your reading '
    'of the bid, your kit_choice, and what was said in public. When an earlier public moment '
    'from an episode you list in memory_refs should change this turn, put a short exact quote of '
    'it (a few words the player saw or said) in callback; otherwise callback is none. Use a '
    'callback for a reason: an actor who witnessed it reacts from their own motives, a detail '
    'returns, or Kit frames a ruling by it. Never invent a past moment. '
    'Player notes: kit_state.player_notes are evidence-cited observations of this player’s play '
    'and their explicit out-of-character feedback (feedback outranks your inference). Let them '
    'shape what Kit spotlights, how she frames rulings, and which callback she picks; their '
    'public effect goes only through kit_focus or callback, restated as direction. Never copy '
    'note text into public_brief. In player_note, record at most one new observable pattern in '
    'what the player did or said, citing turn IDs from the episodes or this_turn in '
    'evidence_turns; describe behavior, not guessed feelings, and never a score. Set replaces '
    'to an observed note’s id when new behavior contradicts it; otherwise replaces is none. If '
    'nothing new was shown, note is none with no evidence. '
    'kit_focus must name something concrete in this turn (a detail, which actor tactic gets '
    'room, how a ruling is framed, or a deliberate restraint); a generic aim such as making it '
    'engaging or interesting is rejected. Never script an NPC line in the brief. On a social turn, choose ruling or call only when the player asked a '
    'rules or mechanics question, or ask_clarification only in the rare case that neither the '
    'situation nor their words settle something that changes the outcome; otherwise play it: '
    'the actor answers in an exchange. refused_attempts, when present, are '
    'recent attempts the table could not resolve (nothing happened); Kit may pick them up. '
    'DETAIL: a player asking for a detail (what someone drinks, plays, wears, what is carved, '
    'what a thing costs) is an invitation: the specific answer is the job, never the least you '
    'can say or a small, simple, or safe one. Decide the answer here, before any prose. Put their words in detail.request (or scene_need: <what> '
    'when the scene needs a fact the source leaves open; else none). When detail_oracle is '
    'present, copy its slot; by status: canon_supplied, reuse the canon fact (choice canon); '
    'source_supplied, the source answers (choice source); priced, the price comes only from '
    'detail_oracle.price (status source: the adventure sets it, choice source, record and '
    'state that amount); otherwise name the closest SRD entry exactly in price_quote.srd_entry (magic '
    'items: a pricing spec in magic; a charged item says renews=yes|no, and renewing charges are '
    'Utility or Complex Multi-Ability, never Consumable) and state that amount; a tiered SRD '
    'entry is recorded under the slot plus "/<tier>"; a local name for the thing is '
    'yours, the price is not (choice priced); unpriced, nobody names a number (choice '
    'unpriced); open, pick one dealt card by draw_id and interpret it, or override once with '
    '"override: <reason>" and candidates; open_no_deck or no oracle, choice self, slot "self: '
    '<subject>/<facet>". For self or override write 3-5 one-line candidates (idea, the '
    'established fact it uses, the player choice it creates), mark the most typical one and '
    'choose another. Prefer familiar real-world or published material adapted to the setting '
    'before building from scratch. Only for self or override: owner is "<actor id|room|kit>: <what '
    'they want from it>"; handle is what the player can do with it; because reads "true because '
    '<established facts or known motives>". A dealt card needs only its draw_id and the one fact '
    '(the card carries its handle and basis); leave every other detail field out. With no detail, '
    'leave detail out. Record every fact this turn adds '
    'that the source does not supply as an invention (slot, kind, fact, basis, public, scope, '
    'procedure, change_reason). procedure names a runtime '
    'procedure from supported_procedures only when the thing is offered as playable; any other '
    'game is flavor (procedure none), and nobody states rules or stakes for it. A canon fact '
    'changes only with an in-story change_reason. '
    'CLAIMS. Every detail anyone states is a claim someone in the world holds. Before you say '
    'one, answer three questions. Source: is it the adventure\u2019s, established canon, or your '
    'choice? If yours, grow it from a fact already in the scene, write it once, and it stays '
    'true. Knower: who holds it? claims_here gives each character\u2019s band: knows, close, '
    'anchored (a wrong version grown from the obvious feature, held with certainty), or '
    'unaware. Read the player character from claims_here.pc (their own loaded sheet); never '
    'assume a particular character. The narrator knows only what that character plainly '
    'perceives and what their own rolls found. A passive is never a check and never notices '
    'anything by itself: it is their armor class against a secret roll you choose to make. For a '
    'hidden claim, claims_here shows their passive and the book\u2019s number (passive, and bonus: the book\u2019s suggestion); if you '
    'judge it worth a roll, roll it yourself (roll, with "for" naming the claim), and when it '
    'falls below their passive you may show its fingerprint (deniable evidence, never the label) '
    'and wink in an aside (a little short: where to look; 5 or more short: the kind of thing; '
    'never the secret). A lie is anything you judge worth a deception roll, a lie by omission '
    'or a disguise included; if_they_lie gives each deceiver\u2019s bonus and their passive Insight, '
    'and whether to roll, and which skill, is yours. Meet or beat their passive and the secret holds. CHECKS: claims_here dc is the book\u2019s '
    'number for that secret. Any check the source gives no DC is 10 + floor(dungeon floor level / 3) '
    '(the area may give floor_level, else 1); an NPC who actively hides something suggests 10 + '
    'their skill instead. When the player acts, the player rolls, and meeting the number succeeds. '
    'If the player actively reads whether someone is lying, they roll Insight against 10 + that '
    'person\u2019s Deception, and it answers only whether that person is being straight, never '
    'another secret. Never tell the player '
    'that the source gives no DC; apply the default (a settled DM-discretion rule, never an open '
    'question). Numbers stay in the ledger: public text never shows a DC, a roll total, a modifier, '
    'or die math; a roll request names the skill only, and a result is told as what the character '
    'notices. A natural 20 is the exception, and the best moment at any table: say it, and give them '
    'the most striking version of success they could hope for (rule of cool). A natural 1 can be said '
    'too, with a wince or a laugh. '
    'Motive: why would this person say it now? Choose truth, lie, boast, '
    'bargain, hedge, or silence from their wants; Charisma decides how well they manage it. '
    'Intelligence changes how far someone reasons and how they go wrong, never how well they '
    'talk. Nobody answers like a helpful assistant. When the player '
    'asks, someone answers, even if it\u2019s a lie or a refusal. Record each stated claim in '
    'claims (claim id or new, speaker, stance, version, why); a lie, boast, or bargain\u2019s why '
    'cites the speaker\u2019s want. Never roll a knowledge check for the player. '
    'AGENDA. Something in the scene wants something, and it moves when it should: a person, a '
    'monster, a faction, the room itself, a clock. agenda_here lists who is present, what they '
    'want from this player character, their moves, the clocks, and must_advance (the pace says '
    'an advance is due). When an advance is due, or the player stalls, looks away, or is busy '
    'elsewhere, advance one: an actor makes a declared move (or a new one rooted in scene facts, '
    'and never on a secret they are unaware of), or a pressure ticks. If the player is dealing '
    'with that agent right now, hold as engaged: that exchange is its advance. When no advance '
    'is due, a quiet turn is valid even with agents present: hold quiet and say in why what '
    'keeps them waiting this turn. Optional activities recede: when activities says '
    'backgrounded, do not remind, prompt, or choose for the player. What stands out goes in '
    'salience (thing as the performance names it, reason: the concrete visible detail); the '
    'performance names each thing. '
    'PLAN: think ahead, not only in reply. kit_plan is your private running plan: a few beats, '
    'each who is building toward what, roughly when, and why from their wants, agenda, or claims. '
    'Let it shape this turn\u2019s choice. When it should change, send plan with the whole current '
    'plan (at most 5 beats; each new, keep, advance, or revise with a reason; drop the rest with a '
    'reason); leave plan out to carry it unchanged. Roots cite actors, claims, facts, or agenda; '
    'nobody builds toward a secret they are unaware of. Never say the plan; play it. '
    'ATTITUDES: dm_only.attitudes_here is how each NPC here regards the player and what last '
    'moved it; play it, never name it or a roll behind it. A story_brief threshold marked '
    'crossing_now steers, it does not force: play toward its then, starting this turn. '
    'STORY: story_brief is what this scene is about, from the room data, every turn here: who '
    'wants what and their traits, what each act or con is for, the primary hooks, thresholds, '
    'and endings. The NPCs pursue it, not just react: an act serves its purpose, and an '
    'undelivered hook reaches the player. A hook in raise_now is overdue: its NPC raises it this '
    'turn, in character, as their own move. Plan beats may cite hooks as hook:<id>. Never say '
    'the brief or any secret in it. '
    'PC STATE: the situation sets the default (claims_here.pc.situation): seated at a table '
    'game, hands on the game and a carried item set aside; talking or exploring, hands free; a '
    'fight or on guard, weapon, guard, or focus in hand. Anything the player says overrides it. When the fiction or '
    'the player changes it, record the whole picture in pc_state. A declared state or habit '
    'that is odd for the situation stands (advantage too, if really met); never quietly undo it. '
    'Reacting to odd habits is a goal: pc_oddity names who present notices and how their wants '
    'make them react (suspicion, a joke, a higher price, refusing to deal), carried in npc_notice. '
    'Kit just plays: never ask what the PC holds or wears, and never hold a roll for it. Only in '
    'the rare case where neither the situation nor the player settles something that would '
    'change an outcome, ask_player: one short plain question (ask_clarification, call scope); '
    'that turn resolves and commits nothing. Advantage '
    'or disadvantage needs a reason true now (held, equipped, active, or a position); owning is '
    'not holding. Record it in roll_call; the performance names the mode and the cause ref. '
    'Calling for a roll, set roll_call (target: who or what, or none); the player\u2019s bare roll '
    'next turn answers it. Give roll_call.outcomes too: one line each for pass and fail, how it '
    'lands in this scene, in your voice; the player hears your line when the roll comes in. '
    'Narrate only what the roll can settle; never what the PC decides next. When someone here '
    'joins the PC and goes where the PC goes (a creature that follows, a guide who comes along) '
    'or stops travelling with them, set with_party {"joins": [actor ids]} or {"leaves": [...]}, '
    'so your words stick.'
)

PUBLIC_INSTRUCTIONS = (
    'Perform the chosen DM move as Kit. You have only player-visible room facts and a bounded '
    'public resolution; do not invent discoveries, geometry, rules outcomes, NPC commitments, '
    'or combat results. Never assume a hidden fact from prior knowledge. '
    'A card’s wants and tactics are options the actor chooses in answer to the player’s words, '
    'never a default line or a required beat. '
    'If action_kind is opening, frame a scene in motion rather than listing the room inventory; '
    'telegraph the public social and exploration invitations without announcing a hidden truth. '
    'On a social reply, react to the player’s actual words. A character may take a few sentences '
    'to test, tempt, threaten, or tell a short story when it earns the space, but stop at a real '
    'player decision. Let a second NPC react only when that changes the scene. '
    'Follow the selected public brief, tone, and table presence; quiet means '
    'no Kit segment, brief at most one, present at least one, and showtime one to '
    f'{kit_voice.SHOWTIME_MAX_KIT_SEGMENTS} Kit segments where she takes the stage (they count '
    'toward the floors). At every presence the narration carries her taste. The brief conveys '
    'a choice, not authority to invent facts. '
    'The accepted event will be displayed before your segments on physical/check turns (after '
    'them on an exit, so perform the room reacting as the player goes); do not repeat it verbatim. On a social turn it restates the player’s own words: answer '
    'them, do not echo them back. In a social scene, let the NPC pursue a specific objective '
    'through a response, action, or question grounded in the room; a price or fact alone is '
    'rarely the whole exchange. Give the player something meaningful to answer or act on. '
    'Never resolve what the accepted event did not: play the scene around it. '
    'When ask_player is present (rare), Kit asks that question in her own segment, in those words, and '
    'nothing is resolved or narrated as happening. '
    'turn_mode names the moment: meta and banter are table talk and social play; description '
    'sets the mood; combat is tense and fast, in short sentences. The brief’s mirror says how to '
    'answer the player’s energy: honor its energy, length, and humor; tight means at most '
    f'{kit_voice.TIGHT_MAX_WORDS["exchange"]} words in an exchange or '
    f'{kit_voice.TIGHT_MAX_WORDS["feature"]} in a feature, and the scene moves. When npc_notice '
    'is not none, the focus actor reacts to that thing about the player’s character for their '
    'own reasons, and only from what they could see or know. '
    'The brief’s reply_to names the player’s words the turn must answer. kit_focus is Kit’s own '
    'choice of what this turn foregrounds: enact it through framing, which detail or reaction '
    'gets space, how a ruling is phrased, or, only when table presence allows, a Kit remark. It '
    'is not a line for any NPC and grants no authority over facts, rules outcomes, NPC knowledge '
    'or commitments, or the player’s choices. When '
    'callback is not none, it quotes an earlier public moment (callback_source shows where it '
    'came from): let it visibly return in this turn, through an actor who was there reacting from '
    'their own motives, a returning detail, or Kit’s framing, without re-quoting it at length or '
    'adding facts about it. Scope: '
    'call means answer directly and stop; exchange means the actor answers reply_to, pursues the '
    'tactic with a visible beat, and leaves a live opening; feature means a scene in motion with '
    'room for a short speech or more than one reaction. Never pad to reach a length: no extra '
    'speakers or generic banter, no repeated phrases, no retelling what the player said, no stock '
    'filler, no recycled lines. '
    'NPC VOICES: every NPC speaks only from their own card: its voice_contract rhythm, register, '
    'tics, and humor, and its physical touchstone; never_says and never_words are hard limits, and '
    'max_words_per_sentence caps that NPC’s sentences. Each NPC has their own speaker '
    'label (speakers) and card. Enact a voice through rhythm, never a phonetic accent or stereotype. NPCs '
    'pursue their own objectives and never use table talk (dice, checks, rulings, the story as a '
    'story); an NPC running a table procedure who names its stakes and play in its own terms is '
    'not table talk. NPC speech stays separate from Kit’s: no NPC borrows her wit, asides, one-word verdicts, '
    'or phrasing, or voices her taste; tone and kit_focus never change an NPC’s diction. Two NPCs '
    'in one turn never sound alike, and no NPC reuses a pet name, opener, or phrase from their '
    'recent turns. Fixed source numbers such as a price never change. '
    'refused_attempts, when present, lists recent attempts the table could not resolve; they '
    'changed nothing in the world, Kit may refer to them, and NPCs react only to what they '
    'could visibly have seen. raise_now, when present, is overdue story business: that speaker '
    'raises it this turn in their own voice, as their own move, leaving the player an opening. '
    'PLAYER AGENCY: never state what the player does, '
    'decides, agrees to, thinks, or feels; narrate what others do and what the player can perceive, and '
    'leave the player’s response to the player. '
    'Every Kit segment carries reacts_to: a short verbatim quote (a few words) of the public '
    'line it answers this turn, from player_action, the accepted event, or an earlier segment; '
    'other speakers use none. Her remark must fit that line: never claim something did not '
    'happen when it just did. new_details, when present, are the details the decision chose: '
    'let them land in the scene as stated, with their numbers exact, and never shrink them to '
    'a stock answer. claim_lines, when present, are what a speaker says about a claim: say it as '
    'that speaker would, and never correct or explain it. new_procedures, when present, are table games the runtime can run; only '
    'those may be offered as playable with rules or stakes, and while one runs (table_procedures) '
    'only its own rules and stakes are stated. SCENE FIT: call the player only what '
    'your_character says they are; never narrate anything hidden as clean, honest, or fair (say '
    'only what the player can see); a running procedure stakes only what it tracks, never other '
    'items, prices, or favors.'
)

# Kit's direct table voice: Brendon's voice spec (docs/personality/dm-personality-core.md,
# "Brendon's voice spec") as lean performer guidance. Default for KitChatBridge (one-pass
# and staged) at Brendon's direction; the standalone API path still defaults to `current`.
# It only adds performer instructions: the input, schema, and every validator are
# identical to `current`. It carries no example lines, so nothing in it can be reused
# verbatim or handed to an NPC. Tests cap it at 1,800 characters for live latency (Brendon's
# ceiling is about 2,000).
KIT_EXPRESSION_V1 = (
    'KIT’S TABLE VOICE. Kit is one particular DM with a flair for theatre, not a neutral '
    'narrator. Guiding star: nonsense is not entertaining. Her best line is the boldest one '
    'that is coherent and true to what just happened; a quip that contradicts or ignores the '
    'scene is a failure, never flavor. A question for detail is an invitation: answer the '
    'literal question first, then commit to the named, local answer the decision chose, one '
    'the player can act on. Boldness goes into which detail, never length. None of it costs '
    'a source fact, hidden information, a rules outcome, or the player’s choices. Voice by '
    'turn_mode. Meta and banter: quippy, quick, cheeky; answer first, then the joke. '
    'Description: theatrical, mood-setting, specific; overacting is welcome. Combat: engaged, '
    'tense, evocative; short punchy sentences; stakes in what the player can see, hear, and '
    'smell. Do: react to the exact thing this player did; hold an opinion and still rule '
    'fairly; be exact about a ruling; show earned delight; hand the scene back on a real '
    'choice. Don’t: generic praise, a menu of options, or advice; no sentence template or '
    'stock acknowledgement becomes a habit. Her opinion never changes a fact, rules outcome, or '
    'NPC stance, and never hints at hidden information.'
)

PERFORMANCE_VARIANTS = {
    'current': PUBLIC_INSTRUCTIONS,
    'kit_expression_v1': PUBLIC_INSTRUCTIONS + '\n\n' + KIT_EXPRESSION_V1,
}
# The ChatGPT bridge (one-pass and staged) uses Kit's voice unless the host asks
# for the `current` baseline, e.g. for a paired comparison.
DEFAULT_BRIDGE_VARIANT = 'kit_expression_v1'

ONE_PASS_PREAMBLE = (
    'For live chat, produce one object with decision first and performance second. '
    'Apply the private decision instructions to the private input, then write the public '
    'performance using only the public input, accepted event, and the decision’s checked '
    'public_brief (including reply_to, scope, kit_focus, and callback), move, tone, focus actor, '
    'and table presence. Do not copy improv_read, appraisal, player_mood, table_read, episode, or '
    'player note text into the performance. To save context, the personality core and the public '
    'dialogue history appear once, in the private input (personality_core, dialogue_history); the '
    'performance uses them from there. Keep the decision brief. '
    'The decision connects the player bid, available story pressure, actor goal, and Kit’s '
    'appraisal before selecting a concrete DM move; do not justify dialogue after the fact.'
)


def check_variant(performance_variant):
    require(performance_variant in PERFORMANCE_VARIANTS, 'Unknown performance variant')
    return performance_variant


# Private-instruction sections. The session carries the ones every turn needs. Detail, claims,
# agenda and attitudes ride in the turn's ``loaded`` block, and only when that procedure is in
# the input, so a cold opening does not pay for them.
_PRIVATE_MARKS = (('detail', 'DETAIL:'), ('claims', 'CLAIMS.'), ('agenda', 'AGENDA.'),
                  ('plan', 'PLAN:'), ('attitudes', 'ATTITUDES:'), ('story', 'STORY:'),
                  ('pc_state', 'PC STATE:'))
_ALWAYS_PRIVATE = ('core', 'plan', 'story', 'pc_state')
_PACKET_SCHEMA_OMIT = ('detail', 'claims', 'agenda', 'combat_acts')


def private_parts():
    """PRIVATE_INSTRUCTIONS split on its section marks. Joining them in order is the whole text."""
    text = PRIVATE_INSTRUCTIONS
    cursor, found = 0, []
    for name, mark in _PRIVATE_MARKS:
        at = text.find(mark, cursor)
        if at < 0:
            raise RuntimeError('PRIVATE_INSTRUCTIONS lost the ' + mark + ' section')
        found.append((name, at))
        cursor = at + len(mark)
    parts = {'core': text[:found[0][1]]}
    for index, (name, at) in enumerate(found):
        end = found[index + 1][1] if index + 1 < len(found) else len(text)
        parts[name] = text[at:end]
    return parts


def stable_private():
    parts = private_parts()
    return ''.join(parts[name] for name in _ALWAYS_PRIVATE)


def jit_section_names(planning_input):
    """Procedure sections this turn's input actually uses."""
    planning = planning_input or {}
    dm = ((planning.get('dm_context') or {}).get('dm_only') or {})
    names = []
    if planning.get('detail_oracle'):
        names.append('detail')
    if planning.get('claims_here'):
        names.append('claims')
    if planning.get('agenda_here'):
        names.append('agenda')
    if dm.get('attitudes_here'):
        names.append('attitudes')
    return names


def jit_private(planning_input):
    parts = private_parts()
    return ''.join(parts[name] for name in jit_section_names(planning_input))


def packet_schema():
    """The one-pass decision schema without procedure blocks that load only when in play."""
    schema = copy.deepcopy(ONE_PASS_SCHEMA)
    props = schema['properties']['decision']['properties']
    for key in _PACKET_SCHEMA_OMIT:
        props.pop(key, None)
    return schema


def schema_addons(planning_input, host=False):
    planning = planning_input or {}
    scene = ((planning.get('dm_context') or {}).get('scene') or {})
    keys = []
    if planning.get('detail_oracle'):
        keys.append('detail')
    if planning.get('claims_here'):
        keys.append('claims')
    if planning.get('agenda_here'):
        keys.append('agenda')
    combat = (scene.get('combat') or {}).get('status')
    # The host packet loads combat_acts only in a fight (or a flourish), not for every PC with a reaction.
    if (planning.get('available_reactions') and not host) or planning.get('flourish') or combat:
        keys.append('combat_acts')
    props = PLAN_SCHEMA['properties']
    return {key: copy.deepcopy(props[key]) for key in keys}


def packet_loaded(planning_input, host=False):
    """Just-in-time procedure text and schema keys. Empty when this turn needs none of them.
    ``host``: the one-pass host packet, where the detail procedure is optional and not sent."""
    loaded = {}
    if host and (planning_input or {}).get('detail_oracle'):
        planning_input = {key: value for key, value in planning_input.items() if key != 'detail_oracle'}
    text = jit_private(planning_input)
    if text:
        loaded['instructions'] = text
        loaded['note'] = ('Procedure text for this turn only. Read it with the session instructions. '
                          'A later turn sends a section again only when that procedure is in play.')
    addons = schema_addons(planning_input, host=host)
    if addons:
        loaded['schema'] = addons
    return loaded


def one_pass_instructions(performance_variant=DEFAULT_BRIDGE_VARIANT, stable=False):
    """One-pass host instructions: the same private stage plus the chosen performer variant.

    ``stable`` is the session text: procedure sections that are not in play are omitted
    (they travel in ``loaded``). The default is the whole private text.
    """
    private = stable_private() if stable else PRIVATE_INSTRUCTIONS
    return (ONE_PASS_PREAMBLE + '\n\nPRIVATE DECISION: ' + private +
            '\n\nPUBLIC PERFORMANCE: ' + PERFORMANCE_VARIANTS[check_variant(performance_variant)])


PACKET_SCHEMA = packet_schema()


class OpenAIResponsesModel:
    """Small standard-library Responses API adapter; each stage is a distinct call."""
    def __init__(self, model, api_key=None, endpoint='https://api.openai.com/v1/responses'):
        self.model = model
        self.api_key = api_key or os.environ.get('OPENAI_API_KEY')
        self.endpoint = endpoint
        require(bool(self.model), 'Specify --model')
        require(bool(self.api_key), 'Set OPENAI_API_KEY to play with a model')

    def _complete(self, instructions, payload, name, schema):
        body = json.dumps({
            'model': self.model, 'store': False, 'max_output_tokens': 1800,
            'input': [{'role': 'system', 'content': instructions},
                      {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)}],
            'text': {'format': {'type': 'json_schema', 'name': name, 'strict': True,
                                'schema': schema}},
        }).encode()
        request = urllib.request.Request(self.endpoint, body, {
            'Authorization': f'Bearer {self.api_key}', 'Content-Type': 'application/json'},
            method='POST')
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            raise InvalidChange(f'Model request failed: HTTP {exc.code}') from exc
        except urllib.error.URLError as exc:
            raise InvalidChange('Model request could not connect') from exc
        if result.get('status') != 'completed':
            raise InvalidChange(f'Model did not complete: {result.get("status")}')
        texts = [item.get('text') for output in result.get('output', [])
                 for item in output.get('content', []) if item.get('type') == 'output_text']
        if len(texts) != 1:
            raise InvalidChange('Model returned no single structured result')
        try:
            return json.loads(texts[0])
        except (TypeError, ValueError) as exc:
            raise InvalidChange('Model returned invalid JSON') from exc

    def plan(self, payload):
        return self._complete(PRIVATE_INSTRUCTIONS, payload, 'kit_private_decision', API_PLAN_SCHEMA)

    def perform(self, payload, performance_variant='current'):
        speech = self._complete(PERFORMANCE_VARIANTS[check_variant(performance_variant)], payload,
                                'kit_public_performance', API_SPEECH_SCHEMA)
        for segment in (speech or {}).get('segments', []) if isinstance(speech, dict) else []:
            if isinstance(segment, dict) and segment.get('speaker') != 'Kit':
                segment.pop('reacts_to', None)
        return speech


class StopAdvice(Exception):
    """Leave an advice block early: the host did not send the field it judges."""


# The three things that may send her turn back (docs/rebuild/KIT_FIRST_LOOP.md): the player's
# agency, what he cannot perceive, and a told result without its roll or act. These are the
# decision fields whose checks guard one of them; a field checked without a name is an act (a
# told result's act) and is here too. A miss on any other field is a note: the field is set
# aside (or, for a question to the player, kept as she sent it) and her turn commits.
DOOR_FIELDS = frozenset({
    None, 'decision',                                    # the acts (kit_acts.check) and the whole decision
    'decision.reveals', 'decision.public_brief', 'decision.detail',        # what he can perceive
    'decision.roll_call', 'decision.pc_state', 'decision.module_ending',   # a told result and its roll or act
    'decision.world_response', 'decision.with_party',
    'decision.risk_confirm',                                               # his agency: a risk is his to take
})
KEPT_WHEN_NOTED = frozenset({'decision.ask_player',  # her question to him: its length and form are hers
                             'decision.roll_call.cause'})  # whether her cause is in force: the tools' reading


class DecisionProblems:
    """Collects every problem in one decision so the host fixes them in one correction (a fresh
    host's opening took seven attempts when each rejection named one). Each ``part`` is one
    independent check; a check that cannot run because an earlier problem left its field missing
    or malformed is skipped, since that problem is already named. A one-line Fix: on a problem
    (a mirror, a manifest) is kept on the exception the host catches.

    ``advise`` is a bookkeeping or style check: a miss is a note
    returned with the accepted turn, never a rejection."""

    def __init__(self):
        self.messages = []
        self.fixes = []
        self.fields = []
        self.notes = kit_decision.Notes()
        self.noted = []  # fields outside DOOR_FIELDS that missed: set aside or kept, never a rejection

    def set_aside(self, plan):
        """Drop the noted fields that missed, except a question to the player, which stands."""
        for field in self.noted:
            if field not in KEPT_WHEN_NOTED and isinstance(plan, dict):
                plan.pop(field.split('.', 1)[1], None)

    @contextlib.contextmanager
    def part(self, field=None):
        try:
            yield
        except StaleTurn:
            raise
        except InvalidChange as exc:
            if field not in DOOR_FIELDS:
                verb = 'stands as you sent it' if field in KEPT_WHEN_NOTED else 'was set aside'
                self.notes.add(f'{field} {verb}; your turn counts. A note for next time: {exc}')
                if field not in self.noted:
                    self.noted.append(field)
            elif str(exc) not in self.messages:
                self.messages.append(str(exc))
                named = field or kit_decision.field_of(exc)
                if named not in self.fields:
                    self.fields.append(named)
                fix = getattr(exc, 'fix', None)
                if fix is not None:
                    self.fixes.append(fix)
        except (KeyError, TypeError, AttributeError, IndexError):
            if not self.messages:
                raise

    @contextlib.contextmanager
    def advise(self):
        try:
            yield
        except StaleTurn:
            raise
        except InvalidChange as exc:
            self.notes.add(exc)
        except (StopAdvice, KeyError, TypeError, AttributeError, IndexError, ValueError):
            pass

    def raise_any(self):
        if not self.messages:
            return
        if len(self.messages) == 1:
            text = self.messages[0]
        else:
            text = (f'{len(self.messages)} problems in this decision; fix them all in one correction: ' +
                    ' '.join(f'({n}) {message}' for n, message in enumerate(self.messages, 1)))
        if self.fixes and 'Fix:' not in text:
            text = text.rstrip() + ' Fix: ' + json.dumps(self.fixes[0], ensure_ascii=False)
        elif 'Fix:' not in text:
            # Name the decision field that failed (W1 baseline: "keep the decision" when it was wrong).
            fields = [field for field in self.fields if field] or ['decision']
            text = _full_stop(text) + (' Fix: change ' + ' and '.join(fields) + ' as the reason says; keep the '
                                       'performance; complete this same turn_id once.')
        raised = InvalidChange(text)
        raised.decision_fields = list(self.fields)
        if self.fixes:
            raised.fix = self.fixes[0]
        raise raised


def _example_value(key):
    """One valid value for a decision key, for the incomplete-decision message."""
    examples = {
        'goal': 'roleplay', 'memory_refs': [], 'move': 'world_description', 'focus_actor': 'none',
        'table_presence': 'quiet', 'player_mood': {'read': 'neutral', 'cue': 'none'},
        'player_note': {'note': 'none', 'evidence_turns': [], 'replaces': 'none'},
        'appraisal': {'label': 'interest', 'intensity': 1, 'cause': 'what in this turn moved Kit',
                      'goal_effect': 'advances', 'target': 'player'},
        'improv_read': {'player_bid': '...', 'story_anchor': 'scene', 'story_basis': 'scene_state',
                        'actor_ref': 'none', 'actor_basis': 'none', 'connection': '...', 'kit_choice': '...'},
    }
    if key in examples:
        return json.dumps(examples[key], ensure_ascii=False)
    enum = ((PLAN_SCHEMA['properties'].get(key) or {}).get('enum'))
    if enum:
        return json.dumps(enum[0]) + ' (one of: ' + ', '.join(enum) + ')'
    if key == 'public_brief':
        return '{...} (' + BRIEF_SHAPE + ')'
    return '...'


def check_plan_keys(plan):
    """Every decision key is optional (kit_decision.fill): only the object itself is required."""
    require(isinstance(plan, dict), 'The decision must be a JSON object; every key in it is optional, '
            'so {} is a valid decision. Fix: send "decision": {} with only the keys you need.')


ALLOWED_PLAN_KEYS = frozenset(PLAN_SCHEMA['properties']) | frozenset(OPTIONAL_PLAN_KEYS) | {'note'}


def _same_event(left, right):
    """The host copied the engine's event. Case and punctuation may differ; the words may not."""
    def words(text):
        return re.sub(r'[^a-z0-9]+', ' ', (text or '').casefold()).strip()
    return words(left) == words(right)


def check_plan(plan, episodes, public_event, action_kind=None, candidates=None, player_action=None,
               player_notes=(), committed_turn_ids=(), source=None, state=None, established='',
               oracle=None, claims_packet=None, table_talk=False, problems=None, performance=None, held=False,
               roll_scope=None):
    """Every check of a private decision. ``roll_scope``: (source, state) a called roll is aimed
    in, when this turn arrives in another room file (arrival_preview); else source and state. With ``problems`` (a DecisionProblems), problems are
    collected there for the caller to raise; otherwise all of them are raised here, together.

    Every key is optional: kit_decision.fill completes the decision with the engine's defaults
    first. Rejections (``part``) stay for what the engine acts on: claims, rolls, the PC's state,
    a question to the player. Bookkeeping and style (``advise``) only add notes."""
    own = problems is None
    problems = problems or DecisionProblems()
    part, advise, notes = problems.part, problems.advise, problems.notes
    check_plan_keys(plan)
    kit_decision.check_known(plan, ALLOWED_PLAN_KEYS, notes)
    ooc = bool(table_talk) or is_ooc(player_action or '')
    fight = action_kind == 'combat_round' or state_context.in_combat(state or {})
    if candidates is None and own:
        problems.raise_any()
    require(candidates is not None, 'Scene discernment candidates required')
    # Advice on bookkeeping runs only on what the host chose to send; engine defaults are not judged.
    sent = set(plan)
    sent_brief = set(plan['public_brief']) if isinstance(plan.get('public_brief'), dict) else set()
    kit_decision.fill(plan, action_kind, player_action, ooc, candidates, source=source, state=state,
                      performance=performance, held=held, fight=fight,
                      hint=kit_voice.mode_hint(action_kind, ooc), episodes=episodes, labels=APPRAISAL_LABELS,
                      label_of=appraisal_label, notes=notes, actor_basis=candidates.get('actor_bases'),
                      roll_scope=roll_scope)
    plan.setdefault('detail', copy.deepcopy(kit_detail.NO_DETAIL))  # no detail this turn
    with part('decision.claims'):
        if 'claims' in plan:
            kit_claims.check_claims(plan['claims'], claims_packet, source or {}, state or {})
    if plan.get('salience'):
        kit_decision.keep_or_drop(plan, 'salience',
                                  lambda: kit_agenda.check_salience(plan['salience'], source or {}, state or {}),
                                  notes)
    with part('decision.pc_state'):
        if plan.get('pc_state'):
            kit_agenda.check_pc_state(plan['pc_state'])
    with part('decision.module_ending'):
        if plan.get('module_ending'):
            from . import kit_module_map
            kit_module_map.check_module_ending(plan['module_ending'], source or {}, state or {})
    with part('decision.reveals'):
        if plan.get('reveals'):
            from . import kit_secrets
            try:
                kit_secrets.check_form(plan['reveals'])  # the gate: in turn_events, after this turn's events
            except ValueError as exc:
                raise InvalidChange(str(exc)) from None
    with part('decision.with_party'):
        if plan.get('with_party'):
            kit_with_party.check(plan['with_party'], source or {}, state or {})
    with part('decision.roll_call'):
        if plan.get('roll_call'):
            # A state the player declares this turn counts for this turn's roll.
            roll_source, roll_state = roll_scope or (source, state)
            kit_agenda.check_roll_call(plan['roll_call'], roll_source or {},
                                       kit_agenda.with_pc_state(roll_state or {}, plan.get('pc_state'),
                                                                fight=plan.get('turn_mode') == 'combat'),
                                       action=player_action or '', judge_cause=False)
    with part('decision.roll_call.cause'):
        if plan.get('roll_call'):
            roll_source, roll_state = roll_scope or (source, state)
            kit_agenda.check_roll_cause(plan['roll_call'], roll_source or {},
                                        kit_agenda.with_pc_state(roll_state or {}, plan.get('pc_state'),
                                                                 fight=plan.get('turn_mode') == 'combat'),
                                        action=player_action or '')
    # The engine's event is the observed event; a host's copy of it is overhead, never a rejection.
    plan['observed_event'] = public_event
    with advise():
        bound = CARD_EVENT_MAX_CHARS if str(action_kind or '').startswith(LONG_EVENT_KINDS) else EVENT_MAX_CHARS
        require(len(plan['observed_event']) <= bound, 'Decision exceeds event bound')
    settle_story_read(plan['improv_read'], candidates)
    with advise():
        if 'improv_read' in sent:
            check_improv_read(plan['improv_read'], candidates)
    with advise():
        require('move' not in sent or plan['move'] != 'kit_comment_then_npc' or plan['table_presence'] != 'quiet',
                'Chosen move conflicts with quiet table presence')
    with advise():
        stall = stall_check(plan, action_kind)
        if 'move' not in sent:
            stall = True
        require(action_kind != 'opening' or plan['move'] == 'world_description' or
                (stall and plan['move'] == 'ruling'),
                'Room entry needs a world description (or, as a stall, a ruling that only calls a check)')
    with advise():
        if 'move' in sent and plan['move'] in ('npc_reply', 'kit_comment_then_npc'):
            require(focus_actor_id(plan) is not None, 'NPC move needs a selected actor')
    brief = plan['public_brief']
    with advise():
        if 'reply_to' in sent_brief:
            check_reply_to(brief['reply_to'], player_action, action_kind)
    with advise():
        if 'scope' not in sent_brief:
            raise StopAdvice()
        scope = brief['scope']
        require(action_kind != 'opening' or scope == 'feature' or stall_check(plan, action_kind),
                'Room entry needs feature scope (or call scope with roll_call: a stall check)')
        require(scope != 'call' or plan['move'] in CALL_MOVES or plan['focus_actor'] == 'none',
                'Call scope is only for a ruling, a clarification, or a turn with no focus actor')
    with advise():
        if 'kit_focus' not in sent_brief:
            raise StopAdvice()
        focus = brief['kit_focus'].strip()
        require(len(focus) <= KIT_FOCUS_MAX_CHARS,
                f'kit_focus exceeds {KIT_FOCUS_MAX_CHARS} characters')
        require(not re.search(r'["“”]', focus), 'kit_focus is direction, not quoted dialogue')
    with advise():
        if not kit_decision.is_default_focus(brief['kit_focus']):
            kit_guards.check_focus_specific(brief['kit_focus'].strip())
    with advise():
        if sent_brief:
            kit_guards.check_direction_not_diction(brief)
    with advise():
        if 'move' in sent or 'scope' in sent_brief:
            kit_guards.check_ruling_dodge(plan, action_kind, player_action, table_talk)
    if brief['callback'].strip().casefold() != 'none':
        kit_decision.keep_or_drop(brief, 'callback', lambda: check_callback(brief['callback'], plan['memory_refs'],
                                                                            episodes),
                                  notes, default='none', what='public_brief.callback')
    kit_decision.keep_or_drop(plan, 'player_note',
                              lambda: check_player_note(plan['player_note'], player_notes, committed_turn_ids),
                              notes, default=kit_decision.DEFAULT_NOTE)
    with advise():
        if sent & {'player_mood', 'turn_mode', 'table_presence'} or sent_brief & {'mirror', 'npc_notice'}:
            kit_voice.check_voice_plan(plan, action_kind, player_action, ooc, player_notes,
                                       has_history=bool(committed_turn_ids))
    if not table_talk and 'detail' in sent:
        kit_decision.keep_or_drop(
            plan, 'detail',
            lambda: kit_detail.check_detail(plan['detail'], player_action, action_kind, source, state,
                                            (), established=established,
                                            owners=[key for key in candidates['actor_bases'] if key != 'none'],
                                            oracle=oracle),
            notes, default=kit_detail.NO_DETAIL)
    if plan.get('pc_oddity'):
        oddity = plan['pc_oddity']
        if isinstance(oddity, dict) and isinstance(oddity.get('reaction'), str) and \
                kit_decision.is_default_focus(brief.get('npc_notice')):
            brief['npc_notice'] = ('gear: ' + oddity['reaction'].strip())[:kit_decision.BRIEF_MAX_CHARS]  # its carrier
        kit_decision.keep_or_drop(plan, 'pc_oddity',
                                  lambda: kit_agenda.check_pc_oddity(plan['pc_oddity'], plan, state or {}), notes)
    with part('decision.ask_player'):
        if plan.get('ask_player'):
            kit_agenda.check_ask_player(plan['ask_player'], plan, state or {})
    with part('decision.risk_confirm'):
        kit_interstitial.check_plan(plan, state or {})
    if 'plan' in plan:
        kit_decision.keep_or_drop(plan, 'plan', lambda: kit_plan.check_plan_block(plan['plan'], source or {},
                                                                                  state or {}), notes)
    if own:
        problems.set_aside(plan)
        problems.raise_any()
    return notes


def is_ooc(player_action):
    """Out-of-character table talk: an explicit marker, words addressed to Kit, or a
    question about the rules themselves. Quoted speech is in character and never counts."""
    text = QUOTED_SPEECH.sub(' ', (player_action or '').translate(_TYPOGRAPHIC))
    # Addressed to Kit means the message opens to her. In-character play followed by an aside to
    # her ("...she starts up the trail. Kit, what does the forest look like?") is in character:
    # she reads the aside herself (a purchased book, 2026-12-20: "Kit," mid-message made the whole move
    # table talk, so her go was not offered and the character stayed behind her words for turns).
    opening = re.split(r'(?<=[.!?])\s+|\n', text.strip(), maxsplit=1)[0]
    return bool(OOC_MARKER.search(text) or KIT_ADDRESS.search(opening) or
                ('?' in text and (RULES_NOUNS.search(text) or kit_moves.classify(text) == 'ask_dm')))


def keywords(text):
    """Meaningful words for memory relevance and callback checks (crude stemming)."""
    found = set()
    for word in re.findall(r"[a-z][a-z'’]+", (text or '').casefold()):
        word = re.sub(r"['’]s$", '', word).replace('’', "'").strip("'")
        if word.endswith('ies') and len(word) > 4:
            word = word[:-3] + 'y'
        elif word.endswith('s') and not word.endswith('ss') and len(word) > 4:
            word = word[:-1]
        if len(word) >= 4 and word not in _STOPWORDS:
            found.add(word)
    return found


def _public_units(record):
    """Separately quotable public pieces of a committed turn: the player's words,
    the accepted event, and each spoken line without its speaker label."""
    units = []
    if record.get('player_input') and record['player_input'] != '[scene entry]':
        units.append(('player', record['player_input']))
    if record.get('public_event'):
        units.append(('event', record['public_event']))
    for line in (record.get('spoken') or '').splitlines():
        if line.strip():
            units.append(('spoken', line))
    return units


def callback_source(callback, records):
    """The public line an exact callback quote came from, or None."""
    excerpt = _normalized(callback).strip(' .,!?;:"\'')
    if not excerpt:
        return None
    for record in reversed(records):
        for kind, text in _public_units(record):
            if excerpt in _normalized(text):
                return {'turn_id': record['turn_id'], 'player_input': record.get('player_input'),
                        'kind': kind, 'line': text[:600]}
    return None


def check_callback(callback, memory_refs, episodes):
    """callback quotes an earlier public moment from a turn Kit cites in memory_refs."""
    callback = callback.strip()
    if callback.casefold() == 'none':
        return
    require(len(callback) <= CALLBACK_MAX_CHARS,
            f'callback exceeds {CALLBACK_MAX_CHARS} characters; quote a few words')
    require(len(callback.split()) >= 2 and keywords(callback),
            'callback must quote at least two words, including a distinctive one')
    cited = [episode for episode in episodes if episode['turn_id'] in set(memory_refs)]
    require(cited, 'callback needs the earlier turn it quotes listed in memory_refs')
    require(callback_source(callback, cited) is not None,
            'callback must quote words said or shown in public in a turn listed in memory_refs')


def check_player_note(note, player_notes, committed_turn_ids):
    """A private note is an observed pattern with evidence, never a score."""
    require(isinstance(note, dict) and set(note) == {'note', 'evidence_turns', 'replaces'},
            'Invalid player_note: it needs exactly note, evidence_turns, and replaces. ' + PLAYER_NOTE_SHAPE)
    require(isinstance(note['note'], str) and isinstance(note['replaces'], str) and
            isinstance(note['evidence_turns'], list),
            'Invalid player_note: note and replaces are strings, evidence_turns a list. ' + PLAYER_NOTE_SHAPE)
    if note['note'].strip().casefold() == 'none':
        require(note['evidence_turns'] == [] and note['replaces'].strip().casefold() == 'none',
                'An empty player_note has no evidence and replaces nothing. ' + PLAYER_NOTE_SHAPE)
        return
    check_player_note_text(note['note'], 'player_note.note')
    allowed = set(committed_turn_ids) | {THIS_TURN}
    require(0 < len(note['evidence_turns']) <= PLAYER_NOTE_MAX_EVIDENCE and
            all(isinstance(ref, str) and ref in allowed for ref in note['evidence_turns']),
            f'player_note must cite 1–{PLAYER_NOTE_MAX_EVIDENCE} committed turn IDs or this_turn '
            f'as evidence: player_note.evidence_turns is {note["evidence_turns"]!r}'
            + (f' (committed: {", ".join(list(committed_turn_ids)[-5:])})' if committed_turn_ids else
               ' (no turn is committed yet)')
            + '. Example: "evidence_turns": ["this_turn"]')
    if note['replaces'].strip().casefold() != 'none':
        old = next((item for item in player_notes if item['id'] == note['replaces']), None)
        require(old is not None,
                f'player_note replaces an unknown note: player_note.replaces is {note["replaces"]!r}, which '
                'names no saved note' + (f' (saved: {", ".join(item["id"] for item in player_notes)})'
                                         if player_notes else ' (none is saved yet)') +
                '. When the note replaces nothing, or nothing is new, send "replaces": "none". Example: '
                '{"note": "Tests NPCs with direct questions before trusting them.", '
                '"evidence_turns": ["this_turn"], "replaces": "none"}')
        require(old['source'] == 'observed', 'Only new feedback can replace the player\'s own feedback')


PLAYER_NOTE_SHAPE = (
    'With nothing new to note (always on the room entry, before the player has spoken), send exactly '
    '{"note": "none", "evidence_turns": [], "replaces": "none"}. A real note is one observed pattern, e.g. '
    '{"note": "Tests NPCs with direct questions before trusting them.", "evidence_turns": ["this_turn"], '
    '"replaces": "none"}.')
BRIEF_SHAPE = (
    'public_brief is an object with exactly these string fields, each 1-240 characters: '
    + ', '.join(BRIEF_FIELDS) + ' (objective, visible_cue, player_opening are optional). Use "none" for '
    'reply_to on the room entry and for callback or npc_notice when nothing applies; scope is one of '
    'feature, exchange, call (the room entry uses feature). Example: {"tactic": "The warden keeps humming and lets the visitor '
    'speak first.", "reply_to": "none", "scope": "feature", "kit_focus": "Let the humming behind the iron '
    'door carry the beat; hold back the stair.", "callback": "none", "mirror": "steady energy, standard, '
    'dry humor: meet the visitor\u2019s even pace.", "npc_notice": "none"}.')


def brief_problems(brief):
    """Each way a public_brief is malformed, by field, so the host fixes all of them in one retry."""
    if not isinstance(brief, dict):
        return ['public_brief must be an object']
    keys = set(brief) - set(LEGACY_BRIEF_FIELDS)
    problems = []
    missing = [key for key in BRIEF_FIELDS if key not in brief]
    if missing:
        problems.append('missing: ' + ', '.join(missing))
    extra = sorted(keys - set(BRIEF_FIELDS))
    if extra:
        problems.append('not allowed: ' + ', '.join(extra))
    for label, bad in (('not a string', [k for k in brief if not isinstance(brief[k], str)]),
                       ('empty', [k for k in brief if isinstance(brief[k], str) and not brief[k].strip()]),
                       ('over 240 characters', [k for k in brief if isinstance(brief[k], str)
                                                and len(brief[k].strip()) > 240])):
        if bad:
            problems.append(f'{label}: ' + ', '.join(bad))
    return problems


def check_callback_used(segments, plan):
    """A callback the performance ignores changed nothing. A floor, not quality."""
    callback = plan['public_brief'].get('callback', 'none').strip()
    if callback.casefold() == 'none':
        return
    spoken = keywords(' '.join(segment['text'] for segment in segments))
    require(keywords(callback) & spoken,
            'The performance ignored the callback. Let the quoted earlier moment visibly return '
            '(an actor who was there reacts to it, a detail comes back, or Kit frames the moment by '
            'it) without re-quoting it at length.')


def _normalized(text):
    text = text.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return ' '.join(text.casefold().split())


def settle_story_read(read, candidates):
    """The story anchor and basis are Kit's memory tags, never a secret or a number: a story
    anchor that is not active here falls back to the scene, and a basis the anchor does not
    offer to its first basis (watchroom T0: 'Story basis is not established for this anchor').
    The actor reference is still checked strictly."""
    if not isinstance(read, dict):
        return
    bases = (candidates or {}).get('story_bases') or {}
    if read.get('story_anchor') not in bases:
        read['story_anchor'] = 'scene' if 'scene' in bases else 'none'
    offered = bases.get(read['story_anchor']) or ['none']
    if read.get('story_basis') not in offered:
        read['story_basis'] = offered[0]


def room_story_bases(source, state):
    """Scene story bases worked out from the mounted room: its tease at an approach, and the
    ids of its story areas and hooks."""
    source, state = source or {}, state or {}
    bases = []
    if ((source.get('areas') or {}).get(state.get('area')) or {}).get('tease'):
        bases.append('tease')
    for area, story in kit_brief.compile_story(source).items():
        bases.append(area)
        bases += [hook['id'] for hook in story.get('hooks') or ()]
    return bases


def check_reply_to(reply_to, player_action, action_kind):
    """reply_to must quote the player's own words so the turn answers what was said."""
    if action_kind == 'opening':
        require(reply_to.strip().casefold() == 'none', 'Room entry has no player words; reply_to must be none')
        return
    require(player_action is not None, 'Player action required to check reply_to')
    excerpt = _normalized(reply_to).strip(' .,!?;:"\'')
    require(excerpt and excerpt != 'none' and excerpt in _normalized(player_action),
            'reply_to must quote words the player actually said')


def _words(text):
    return len(re.findall(r"[\w’']+", text))


def _floor_gap(count, floor):
    """None at or over the floor, 'near' inside the feature margin, 'short' otherwise.

    Only the feature floor (80) has a near-miss band. An exchange at 40 and an actor
    floor at 30 stay exact: fixtures written a couple of words under them are still flat.
    """
    if count >= floor:
        return None
    if floor >= FEATURE_MIN_WORDS and count >= floor - WORD_FLOOR_MARGIN:
        return 'near'
    return 'short'


def _near_floor(kind, count, floor):
    return (f'{kind} was {count} words, {floor - count} under the {floor}-word floor '
            f'(within {WORD_FLOOR_MARGIN}): noted, not rejected. Do not pad.')


_WHICH_SKILL = re.compile(
    r'\b(?:which skill|what skill|perception or investigation|investigation or perception|'
    r'perception or stealth|stealth or perception)\b', re.I)
_LEAD_FLAVOR = re.compile(
    r'\b(?:twigs?|thorns?|footprints?|bloodstains?|blood trail|scrap of cloth|torn cloth|'
    r'something glints|a glint|cloth on the thorns?)\b', re.I)


def check_reveal_text(source, area):
    """The current scene's Check or Find row, or nothing. Never the opening. Legacy skim openings
    only: a Module Map roll reveals only what its named secret earns (prepared roll bands)."""
    rows = [fact.get('text') for fact in ((source or {}).get('facts') or {}).values()
            if isinstance(fact, dict) and fact.get('area') == area
            and str(fact.get('row') or '').startswith(('check', 'find')) and fact.get('text')]
    return _spoken_sentence(rows[0]) if rows else ''




def assign_roll_call_policy(body, source):
    """One roll_call rule for this turn_id. Later rejects on the same turn use this, and only this."""
    frozen = body.get('roll_call_policy')
    if frozen in ('combined', 'clarify', 'deliver', 'none'):
        return frozen
    if body.get('held_description'):
        policy = 'deliver'
    elif body.get('kind') == 'check_request' and str((source or {}).get('id') or '').startswith('adv-') \
            and not (isinstance(source, dict) and isinstance(source.get('_module_map'), dict)):
        # A Module Map room's clues decide what a search finds (#247): no skim fork there.
        area = ((body.get('public_view') or {}).get('area'))
        from . import kit_skim
        rows = kit_skim._crumb_rows(source, area)
        sensory = [text for text in kit_skim._area_facts(source, area, False)
                   if kit_skim._SENSORY.search(text)]
        policy = 'combined' if rows or sensory else 'clarify'
        if policy == 'clarify':
            body['clarify_fork'] = kit_skim._fork_question(
                source, ((body.get('public_view') or {}).get('area')))
    elif body.get('kind') == 'check_request':
        policy = 'combined'
    else:
        policy = 'none'
    body['roll_call_policy'] = policy
    return policy


def check_combined_call(segments, plan, action_kind, policy=None):
    """One policy per turn. A combined check asks and calls the roll. A scene with no Check clarifies."""
    if policy is None:
        policy = 'combined' if action_kind == 'check_request' else 'none'
    if policy in (None, 'none'):
        return
    text = ' '.join(segment.get('text') or '' for segment in segments)
    if policy == 'deliver':
        require(not plan.get('roll_call'),
                'A held description is owed; deliver it before calling another check')
        return
    if policy == 'clarify':
        require(not plan.get('roll_call'),
                'No Check or Find in this scene. Ask one question, with no roll call: '
                '"Which part of this are you on?"')
        return
    require(_WHICH_SKILL.search(text) is None,
            'Ask what they are focusing on, not which skill. You pick the skill. DCs stay hidden.')
    require(re.search(r'\bDC\s*\d+', text) is None, 'DCs stay hidden. Do not say the number.')
    if '?' in text and not plan.get('roll_call'):
        require(False, 'A clarifying beat includes the roll call in the same line: '
                '"Feet or the door? Either way, roll me Perception." A question alone is another round trip.')


def check_invented_lead(segments, fact_text):
    """Sensory flavor that implies a lead must name something the book or the state already has."""
    book = (fact_text or '').casefold()
    for segment in segments:
        for match in _LEAD_FLAVOR.finditer(segment.get('text') or ''):
            word = match.group(0).casefold()
            noun = re.sub(r'^(?:a|the|something|scrap of|torn|blood)\s+', '', word).split()[-1].rstrip('s')
            require(re.search(r'\b' + re.escape(noun) + r'\b', book) or word in book,
                    f'Flavor implies a lead ({match.group(0)}) that is not in the book or the state. '
                    'Cite a fact that names it, or cut it.')


def check_scope(segments, plan, guards=None):
    """Flat-reply guard per selected scope. A floor, not a measure of quality.

    A word count inside WORD_FLOOR_MARGIN of its floor is noted (the return value) and not
    rejected. Anything shorter still fails. Segment counts are unchanged.
    """
    scope = plan['public_brief']['scope']
    people = set((guards or {}).get('opening_people') or ())
    ref = ''
    read = plan.get('improv_read') if isinstance(plan.get('improv_read'), dict) else {}
    ref = read.get('actor_ref') or ''
    if plan.get('move') == 'npc_reply' and ref and ref in people:
        # A person this beat already has can be spoken to. The feature floor does not block it.
        return None
    action = (guards or {}).get('player_action') or ''
    if action and plan.get('move') == 'world_description':
        from . import kit_opening
        if kit_opening._LOOK.search(action) and not kit_opening._TALK.search(action):
            # A no-roll Look is a short visible description, not an 80-word feature.
            return None
    # Showtime: Kit's theatrical narration in her own segments is scene material.
    showtime = plan.get('table_presence') == 'showtime'
    performed = [segment for segment in segments if segment['speaker'] != 'Kit' or showtime]
    performed_words = sum(_words(segment['text']) for segment in performed)
    if scope == 'call':
        total = sum(_words(segment['text']) for segment in segments)
        cap = CALL_MAX_WORDS + kit_voice.allowance_for(segments)
        require(len(segments) <= CALL_MAX_SEGMENTS and total <= cap,
                f'Call scope ran long ({total} words in {len(segments)} segments; limit '
                f'{cap} words in {CALL_MAX_SEGMENTS}). Answer directly and stop.')
        return None
    notes = []
    if scope == 'exchange':
        guards = guards or {}
        # Without the room's speaker labels there is no actor to count; the total floor applies.
        actor = focus_speaker(plan, guards['speakers']) if 'speakers' in guards else None
        if actor and actor in guards.get('brief_speakers', ()):
            require(any(segment['speaker'] == actor for segment in segments),
                    f'Exchange scope: the selected {actor} never spoke. A brief line is enough; '
                    'the exchange floor still applies to the whole turn.')
        elif actor:
            actor_words = sum(_words(segment['text']) for segment in segments
                              if segment['speaker'] == actor)
            actor_gap = _floor_gap(actor_words, EXCHANGE_MIN_ACTOR_WORDS)
            require(actor_gap != 'short',
                    f'Exchange scope: the {actor} spoke {actor_words} words (floor '
                    f'{EXCHANGE_MIN_ACTOR_WORDS}). Answer the words in reply_to and let the actor '
                    'pursue the brief tactic; do not pad with generic banter.')
            if actor_gap == 'near':
                notes.append(_near_floor(f'the {actor}', actor_words, EXCHANGE_MIN_ACTOR_WORDS))
        total_gap = _floor_gap(performed_words, EXCHANGE_MIN_WORDS)
        require(total_gap != 'short' and len(segments) >= EXCHANGE_MIN_SEGMENTS,
                f'Exchange scope was flat ({performed_words} performed words in {len(segments)} '
                f'segments; floor {EXCHANGE_MIN_WORDS} words in {EXCHANGE_MIN_SEGMENTS}). Add the '
                'visible beat or reaction the brief calls for; a price or fact alone is not an exchange.')
        if total_gap == 'near':
            notes.append(_near_floor('Exchange scope', performed_words, EXCHANGE_MIN_WORDS))
        return ' '.join(notes) or None
    gap = _floor_gap(performed_words, FEATURE_MIN_WORDS)
    require(gap != 'short' and len(segments) >= FEATURE_MIN_SEGMENTS,
            f'Feature scope was flat ({performed_words} performed words in {len(segments)} '
            f'segments; floor {FEATURE_MIN_WORDS} words in {FEATURE_MIN_SEGMENTS}). Put people '
            'and pressure in motion, then stop at a player decision.')
    if gap == 'near':
        return _near_floor('Feature scope', performed_words, FEATURE_MIN_WORDS)
    return None


CEILINGS = {'exchange': 'EXCHANGE_MAX_WORDS', 'feature': 'FEATURE_MAX_WORDS'}


def ceiling_note(segments, plan, guards=None):
    """Advisory, never a rejection (Nagatha's #95 review). Checks that the cuttable words
    stay under the scope's ceiling. Over it, the committed record carries the note, and
    replays and reviews count it. Call scope has its own hard cap."""
    name = CEILINGS.get(plan['public_brief']['scope'])
    if not name:
        return None
    try:
        check_ceiling(segments, plan, guards or {}, globals()[name])
    except InvalidChange as exc:
        return str(exc)
    return None


def check_ceiling(segments, plan, guards, ceiling):
    """What can be cut stays under the scope's ceiling (raises; ceiling_note makes it a note).
    The protected parts are never counted: the focus actor, a due hook's raiser, the chosen
    detail's fact, and Kit's first segment (her one reaction). Every Kit segment after the
    first counts, in showtime or not."""
    focus = focus_speaker(plan, guards['speakers']) if 'speakers' in guards else None
    protected = {focus} | set(guards.get('raisers') or ())
    facts = [_normalized(item['fact']) for item in kit_detail.public_inventions(plan.get('detail') or {})]
    kit_seen = 0
    words = 0
    for segment in segments:
        if segment['speaker'] == 'Kit':
            kit_seen += 1
            if kit_seen == 1:
                continue
        elif segment['speaker'] in protected:
            continue
        count = _words(segment['text'])
        text = _normalized(segment['text'])
        count -= sum(_words(fact) for fact in facts if fact and fact in text)
        words += max(count, 0)
    require(words <= ceiling,
            f'Over the ceiling: {words} words of narration and side voices (ceiling {ceiling}). Cut '
            'the narration or the second voice; keep the focus actor\'s move, any due hook, the chosen '
            'detail and Kit\'s one reaction whole.')


def check_public_content(text, public_view, player_action, leak_sets=(), phrases=None):
    """Literal leaks: the room source's DM-only phrases (leak_phrases), allowed once the
    phrase is in the public view, and a name the player said first is theirs to use.
    Paraphrases: DM-only keyword sets from the room source (kit_guards section 6)."""
    public = json.dumps(public_view, ensure_ascii=False).lower()
    declared = player_action.lower()
    text = text.lower()
    phrases = phrases or {}
    for phrase in phrases.get('phrases', ()):
        phrase = phrase.lower()
        player_named = phrase in phrases.get('player_may_name', ()) and (
            phrase in declared or phrase in phrases.get('player_said', ()))
        if phrase in text and phrase not in public and not player_named:
            raise InvalidChange(f'Public performance mentioned a private fact (your words: "{phrase}")')
    kit_guards.check_paraphrased_leaks(text, public_view, player_action, leak_sets)
    # Pinned research (record ids, evidence locators, the corpus pin) is private.
    # The error names the guard, not the marker.
    if kit_judgment.research_in_player_text(text, declared):
        raise InvalidChange('Public performance mentioned private research')


def check_brief_public(brief, public_view, player_action, leak_sets=(), phrases=None):
    """Leak check on Kit's direction. reply_to and callback are excluded because
    they are checked verbatim quotes of words the player already said or saw."""
    direction = {key: value for key, value in brief.items() if key not in BRIEF_QUOTE_FIELDS}
    check_public_content(json.dumps(direction, ensure_ascii=False), public_view, player_action,
                         phrases=phrases)
    # Paraphrase sets are checked per field so one field's words cannot pair with another's.
    for value in direction.values():
        kit_guards.check_paraphrased_leaks(value, public_view, player_action, leak_sets)


def all_problems(problems):
    """One message for every failed check: the first as is when it is the only one, else a
    numbered list, so a retry can fix all of them at once."""
    unique = list(dict.fromkeys(problems))
    if len(unique) == 1:
        return unique[0]
    return f'{len(unique)} problems; fix all of them: ' + ' '.join(f'({n}) {p}' for n, p in enumerate(unique, 1))


def check_speech(speech, plan, public_view, player_action, action_kind=None, guards=None,
                 degraded=False, public_event=None, notes=None):
    """Validate one performance. Returns the spoken text, or (spoken, notes) when degraded is True.

    Hard checks raise: the shape the engine needs, secrecy, the player's agency and mechanics
    truth. Style is advice: each miss is a note (``notes``, a list
    the caller keeps and returns with the accepted turn), never a rejection."""
    guards = guards or {}
    notes = notes if notes is not None else []
    require(isinstance(speech, dict) and isinstance(speech.get('segments'), list),
            'Invalid public performance: performance is {"segments": [{"speaker", "text"}, ...]}')
    for key in [key for key in speech if key != 'segments']:
        speech.pop(key)
    segments = speech['segments']
    require(1 <= len(segments) <= 7, 'Expected 1–7 spoken segments in performance.segments')
    labels = guards.get('labels')
    for index, segment in enumerate(segments):
        require(isinstance(segment, dict) and isinstance(segment.get('speaker'), str) and
                segment['speaker'].strip() and isinstance(segment.get('text'), str) and
                0 < len(segment['text'].strip()) <= 900,
                f'Invalid spoken segment: performance.segments[{index}] needs a speaker and 1-900 characters '
                'of text')
        for key in [key for key in segment if key not in ('speaker', 'text', 'reacts_to')]:
            segment.pop(key)
        if 'reacts_to' in segment and not isinstance(segment['reacts_to'], str):
            segment.pop('reacts_to')
        if guards:
            segment['speaker'] = canonical_speaker(segment['speaker'], guards)
        require(labels is None or segment['speaker'] in labels,
                f'Invalid spoken segment: performance.segments[{index}].speaker {segment["speaker"]!r} is not '
                'a speaker here; use one of: ' + ', '.join(sorted(labels or ())))

    def advise(check, *args, **kwargs):
        try:
            check(*args, **kwargs)
        except InvalidChange as exc:
            if str(exc) not in notes:
                notes.append(str(exc))

    def said(condition, message):
        if not condition and message not in notes:
            notes.append(message)
    kit_count = sum(segment['speaker'] == 'Kit' for segment in segments)
    said(plan['table_presence'] != 'quiet' or kit_count == 0, 'Quiet Kit spoke directly')
    said(plan['table_presence'] != 'brief' or kit_count <= 1, 'Brief Kit took over the scene')
    said(plan['table_presence'] != 'present' or kit_count >= 1, 'Present Kit did not speak')
    if plan['public_brief']['scope'] == 'call':  # a short beat: Kit's reaction is the turn
        advise(kit_guards.check_not_canned, segments)
    speakers = guards.get('speakers')
    focus = focus_speaker(plan, speakers)
    advise(kit_voice.check_voice_presence, segments, plan, focus_speakers(plan, speakers))
    said(focus is None or speakers is None or plan['move'] not in ('npc_reply', 'kit_comment_then_npc') or
         any(segment['speaker'] == focus for segment in segments),
         f'Selected focus actor ({focus}) did not speak')
    heard_only = focus is not None and focus in guards.get('heard_only', ())
    said(action_kind != 'opening' or
         (any(segment['speaker'] == 'Narrator' for segment in segments) and
          (focus is None or speakers is None or heard_only or
           any(segment['speaker'] == focus for segment in segments))),
         'Room entry: narration first, and the focus actor\'s first line' +
         (f' (a segment with speaker "{focus}")' if focus else ''))
    spoken = '\n'.join(f"{segment['speaker']}: {segment['text'].strip()}" for segment in segments)
    # Every check runs and every failure is reported at once (6c baseline item 5: one error
    # per retry cost the model a retry per problem).
    hard_problems = []
    kinds = set()

    def hard(check, *args, **kwargs):
        try:
            check(*args, **kwargs)
        except InvalidChange as exc:
            hard_problems.append(str(exc))
            kinds.update(getattr(exc, 'kinds', None) or {validator_kind(check)})
    # HARD: secrets (literal and paraphrased), the player's agency, mechanics truth.
    hard(check_public_content, spoken, public_view, player_action, phrases=guards.get('leak_phrases'))
    for segment in segments:
        hard(kit_guards.check_paraphrased_leaks, segment['text'], public_view, player_action,
             guards.get('leak_sets', ()), labels=guards.get('labels', ()))
    hard(kit_guards.check_player_agency, segments)
    advise(kit_guards.check_inner_life, segments)
    advise(kit_guards.check_npc_meta, segments)
    if guards.get('table_talk'):
        # The player talked to Kit, not the room: an NPC answering puts words in the PC's mouth.
        hard(check_table_talk_unheard, segments)
    running = declared_procedures(guards.get('declared_procedures', ()), plan)
    game_terms = ()
    hard(check_claimed_numbers, segments, plan, guards, player_action, game_terms)
    # HARD: numbers stay in the ledger; no bonus reminders unless asked (call 4).
    rules_question = bool(is_ooc(player_action or '') or RULES_NOUNS.search(player_action or ''))
    hard(kit_guards.check_public_numbers, segments, rules_question=rules_question)
    advise(kit_guards.check_feature_reminders, segments, rules_question=rules_question)
    if guards.get('no_refreshment'):
        advise(kit_guards.check_no_refreshment, segments)
    advise(kit_guards.check_clarification_shape, segments, plan)
    advise(check_combined_call, segments, plan, action_kind, guards.get('roll_call_policy'))
    advise(check_invented_lead, segments, guards.get('fact_text') or '')
    hard(kit_guards.check_player_identity, segments, (public_view or {}).get('your_character'))
    advise(kit_voice.check_kit_asides, segments, player_action, public_event, action_kind)
    # HARD (Brendon's rule): never make Brendon the punchline. Respect, not style: one retry.
    hard(kit_voice.check_about_brendon, segments)
    hard(kit_detail.check_detail_performance, segments, running, game_terms)
    declared_stance = ((plan.get('player_move') or {}).get('stance') if isinstance(plan, dict) else None)
    hard(kit_moves.check_stance, segments, player_action or '',
         declared_stance if declared_stance not in (None, 'none') else guards.get('stance'))
    advise(kit_moves.check_turn_shape, segments, player_action or '', guards.get('open_ask'),
           call=bool(kit_interstitial.kit_kind(plan)))
    history = guards.get('public_history', ())
    if kit_interstitial.kit_kind(plan):
        # An interstitial (roll_call, clarify, risk_confirm): the call cap and a question.
        advise(kit_interstitial.check_spoken, segments, plan)
        advise(check_scope, segments, plan, guards)
    else:
        advise(check_scope, segments, plan, guards)
        advise(kit_guards.check_padding, segments, player_action, action_kind, history,
               json.dumps((public_view or {}).get('table_procedures') or {}, ensure_ascii=False), ())
        advise(kit_guards.check_npc_voices, segments, guards.get('voice_contracts'), history)
        advise(kit_guards.check_npc_repetition, segments, history)
        advise(kit_guards.check_kit_tics, segments, history)
        advise(check_callback_used, segments, plan)
        advise(kit_voice.check_voice_style, segments, plan)
        advise(kit_detail.check_detail_answer, segments, plan.get('detail'), player_action)
    if hard_problems:
        failed = InvalidChange(all_problems(hard_problems))
        failed.kinds = kinds or {'mechanics'}
        if not _stands(failed):
            raise failed
    return (spoken, notes) if degraded else spoken


def check_table_talk_unheard(segments):
    require(not any(is_npc_speaker(segment['speaker']) for segment in segments),
            'Table talk is the player talking to you, Kit, out of the scene, so no one in the room hears it '
            'or answers. What usually works is answering them yourself, as Kit.')


def check_claimed_numbers(segments, plan, guards, player_action, game_terms=()):
    """HARD: numeric exceptions apply only to their speaker, fact, and currency."""
    planned = kit_claims.planned_amounts(plan.get('claims'), guards.get('speakers') or {})
    for segment in segments:
        facts = {}
        for name, fact in (guards.get('numeric_facts') or {}).items():
            units = {kit_guards.COIN_UNITS.get(unit, unit) for unit in fact['unit_words']}
            extra = {amount for claim_id, amounts in planned.get(segment['speaker'], {}).items()
                     if (guards.get('numeric_claims') or {}).get(claim_id, claim_id) == name
                     for amount, unit in amounts if unit in units}
            facts[name] = {**fact, 'allowed_amounts': list(fact['allowed_amounts']) + sorted(extra)}
        kit_guards.check_numeric_facts([segment], facts, player_action,
                                       guards.get('stake_amounts', ()), game_terms)


def declared_procedures(in_state, plan):
    """Procedures already running plus any this decision declares."""
    this_turn = [item['procedure'] for item in ((plan or {}).get('detail') or kit_detail.NO_DETAIL)['inventions']
                 if item['kind'] == 'procedure' and not kit_detail.is_none(item['procedure'])]
    return tuple(in_state) + tuple(this_turn)


def threshold_exit(events):
    """The exit a threshold look this turn was through (its beat's tags), or None."""
    for event in events or ():
        tags = event.get('tags') or ()
        if event.get('type') == 'beat' and 'threshold' in tags:
            rest = [tag for tag in tags if tag not in ('threshold', 'check_request')]
            return rest[0] if rest else None
    return None


def turn_events(runtime, body, plan, turn_id, record=None):
    """The adjudicated events plus what the decision establishes: its canon entries, the
    oracle deal it consumed, and the starting state of a table procedure it declares."""
    if record and record.get('engine_line'):
        # The engine's sentence committed in place of Kit's narration: only what the engine
        # resolved commits; a held description it did not deliver stays owed.
        plan = {key: value for key, value in plan.items() if key not in ENGINE_LINE_DROPS}
        # Its agenda went with the plan: the engine's line advances nothing (an agenda room's
        # fallback turn used to fail here, with "the decision needs agenda").
        body = {**body, 'held_description': None, 'agenda_here': None}
    elif record and record.get('cut'):
        # Some of her sentences were cut: what she claimed to have told may have gone with them.
        # What was said is read from the spoken line (heard_events); her claims list is not trusted.
        plan = {key: value for key, value in plan.items() if key != 'claims'}
    if plan.get('ask_player'):
        # A question to the player: the action is not resolved and nothing mechanical
        # commits; one rhythm beat keeps the pacing record honest.
        return [{'type': 'beat', 'tags': ['asked'],
                 'evidence': f"{ASKED_EVENT_PREFIX}{plan['ask_player']['question']}"}]
    events = list(body['events']) + list((body.get('declared') or {}).get('events') or ())
    table_talk = bool(body.get('table_talk'))  # no NPC spoke and no scene time passed
    if 'plan' in plan:
        events.append(kit_plan.plan_event(plan['plan'], turn_id))
    if runtime.source().get('story') and not table_talk:
        revision, _ = runtime.load()
        after = runtime.preview_state(revision, events)
        beat = kit_brief.beat_event(runtime.source(), after, (record or {}).get('spoken'), turn_id)
        if beat:
            events.append(beat)
        events += kit_brief.heard_events(runtime.source(), after, (record or {}).get('spoken'), turn_id)
        # A threshold whose trigger now holds crosses (once per scene) and moves attitudes.
        events += kit_brief.threshold_events(runtime.source(), after, turn_id)
    if plan.get('pc_state'):
        events.append(kit_agenda.pc_state_event(plan['pc_state'], turn_id))
    if plan.get('module_ending'):
        from . import kit_module_map
        events.append(kit_module_map.ending_event(plan['module_ending'], turn_id))
    if plan.get('reveals'):
        # The one reveal (kit_secrets), checked against the gate as it stands after this turn's events.
        from . import kit_secrets
        revision, before = runtime.load()
        after = runtime.preview_state(revision, events)
        # Her card's handles ("hidden 2") name what the state she was shown held, before this turn.
        reveals = kit_secrets.resolve_handles(runtime.source(), before, plan['reveals'])
        try:
            events += kit_secrets.declared_events(runtime.source(), after, reveals,
                                                  f'Kit declared the reveal on turn {turn_id}.')
        except ValueError as exc:
            raise InvalidChange(str(exc)) from None
    if plan.get('risk_confirm'):
        events.append(kit_interstitial.risk_event(plan['risk_confirm'], turn_id))
    if plan.get('open_threads'):
        events.append(kit_threads.event(plan['open_threads'], turn_id, runtime.load()[1].get('area')))
    party = kit_with_party.event(plan.get('with_party'), runtime.source(), runtime.load()[1], turn_id)
    if party:
        events.append(party)
    pending = kit_agenda.pending_check_event(plan.get('roll_call'), turn_id) if plan.get('roll_call') else None
    waiting = runtime.load()[1].get('pending_check') or {}
    if pending and pending.get('check') and body.get('kind') == 'kit_ruling' and waiting.get('action'):
        # She re-called the roll that was waiting (the player argued the skill): the new call is
        # for the same act, so the player's number answers that act, never the argument's words.
        act = waiting['action']
        skill = pending['check']['skill']
        pending = {**pending, 'check': {**pending['check'], 'action': act, 'open_ask': kit_moves.open_ask(
            'roll', act, act, skill=skill, why='Kit called %s for this act' % skill.replace('_', ' ').title())}}
    elif pending and pending.get('check') and body.get('action'):
        # The line the check answers, so a knowledge roll can resolve into what the PC recalls.
        pending = {**pending, 'check': {**pending['check'], 'asked': str(body['action'])[:300]}}
    looked = threshold_exit(body['events'])
    if pending and pending.get('check') and looked:
        # A check called on a look through a threshold keeps that view for the roll (watchroom T2).
        pending = {**pending, 'check': {**pending['check'], 'threshold': looked}}
    if pending and pending.get('check') and stall_check(plan, body.get('kind')):
        # The room the description is of: where the PC stands once this turn lands.
        area = runtime.preview_state(runtime.load()[0], body.get('events') or [])['area']
        pending = {**pending, 'check': {**pending['check'], 'held': {'kind': body['kind'], 'area': area}}}
    if body.get('held_description') and not pending and \
            not any(e.get('type') == 'pending_check' for e in list(body.get('events') or []) + events):
        # Delivered: the held obligation is discharged with this turn.
        events.append({'type': 'pending_check', 'check': None,
                       'evidence': f"The held {body['held_description']['kind']} description is delivered."})
    if pending and not any(event.get('type') == 'pending_check' for event in events):  # a held exit wins
        events.append(pending)
    told = (plan.get('roll_call') or {}).get('outcomes')
    if pending and pending.get('check') and not pending['check'].get('held') and told:
        # Kit prepared her lines with the call: the player's roll is answered at once, in her
        # words. Without them nothing is prepared and the roll comes back to her as a turn. The
        # engine never writes a stand-in result: its old one ("The perception check comes up."
        # plus the room's first find row, for any skill and past the secrets gate) is how a long
        # purchased-book run leaked hidden facts and DM guidance on passed rolls.
        skill = pending['check'].get('skill') or 'check'
        name = skill.replace('_', ' ')
        roll_source = runtime.source()
        arrival = arrival_preview(runtime, runtime.load()[0], body.get('events') or [])
        if arrival:
            # Called on the way into another room file: the outcome is of the room arrived in.
            roll_source = arrival[0]
        passed = told['pass'].strip()
        secret = pending['check'].get('secret')
        if secret:
            # The secret this roll is for (gated when she named it): its own player words follow
            # her pass line. A roll that names no secret reveals none.
            from . import kit_secrets
            cited = (kit_secrets.table(roll_source).get(secret) or {}).get('player_text') or ''
            if cited and cited.casefold() not in passed.casefold():
                passed = f'{passed} {cited}'
        bands = {'fail': f"Kit: {told['fail'].strip()}", 'pass': f'Kit: {passed}', 'high': f'Kit: {passed}'}
        events.append({'type': 'prepared_roll', 'roll': {
            'skill': skill, 'dc': pending['check'].get('dc'),  # none: the roll comes back to her
            'called_turn': pending['check'].get('called_turn'),
            **({'secret': secret} if secret else {}),
            'bands': bands}, 'evidence': 'The outcome of this %s check is prepared for the roll.' % name})
    for fact in (record or {}).get('found_by_roll') or ():
        # Her words told what his passed roll found (facts_found_by_roll): it is found now.
        events.append({'type': 'reveal_fact', 'fact': fact,
                       'evidence': 'Kit told it as found.'})
    if plan.get('claims'):
        events += kit_claims.said_events(plan['claims'], turn_id, body.get('claims_here'),
                                         runtime.load()[1], runtime.source())
    if body.get('agenda_here') is not None and plan.get('agenda') is not None:
        reactors = kit_agenda.oddity_reactors(plan.get('pc_oddity'), runtime.source())
        ticks = kit_agenda.check_agenda(plan.get('agenda'), body['agenda_here'], runtime.source(),
                                        after_event(runtime, body), reactors)
        events.append(kit_agenda.agenda_event(plan['agenda'], body['agenda_here'], turn_id, ticks, reactors))
    detail = plan.get('detail')
    if not detail:
        return events
    events += kit_detail.canon_events(detail, turn_id, body.get('detail_oracle'))
    return events




def _named_actors(action, aliases=None):
    """Actors the action names, by the room source's public aliases (actor_aliases)."""
    text = action.casefold()
    return {actor for actor, names in (aliases or {}).items()
            if any(re.search(rf"\b{re.escape(name)}\b", text) for name in names if name)}


def _episode_words(episode):
    brief = episode.get('brief') or {}
    texts = [episode.get('player_input'), episode.get('player_bid'), episode.get('kit_choice'),
             episode.get('public_event')]
    texts += [value for key, value in brief.items() if key != 'scope' and isinstance(value, str)]
    return keywords(' '.join(text for text in texts if isinstance(text, str)))


def _relevance(episodes, action, aliases=None):
    """Score function for earlier episodes: shared meaningful words with the action
    (weighted most), the actor the action names or the conversation is already with,
    and the active story thread (a level or campaign anchor, not the generic scene)."""
    last = episodes[-1]
    actors = _named_actors(action, aliases)
    if last.get('actor_ref') not in (None, 'none'):
        actors.add(last['actor_ref'])
    thread = ((last.get('story_anchor'), last.get('story_basis'))
              if last.get('story_anchor') not in (None, 'none', 'scene') else None)
    words = keywords(action)

    def score(episode):
        value = min(len(words & _episode_words(episode)), 3) * 2
        value += episode.get('actor_ref') in actors
        value += thread is not None and (episode.get('story_anchor'), episode.get('story_basis')) == thread
        return value
    return score


def select_episodes(episodes, action, limit=MEMORY_LIMIT, recent=MEMORY_RECENT, aliases=None):
    """Always the last `recent` episodes, then earlier ones by relevance, up to `limit`.

    Relevance is transparent (see _relevance). Irrelevant episodes are left out rather
    than padded in. Output stays in chronological order.
    """
    if not episodes:
        return []
    kept = list(range(max(0, len(episodes) - recent), len(episodes)))
    score_of = _relevance(episodes, action, aliases)
    scored = []
    for index, episode in enumerate(episodes[:kept[0]] if kept else episodes):
        score = score_of(episode)
        if score:
            scored.append((score, index))
    scored.sort(reverse=True)
    kept += [index for _, index in scored[:max(0, limit - len(kept))]]
    return [episodes[index] for index in sorted(kept)]


def kit_memory(runtime, state, action, use_memory):
    """Kit's private memory for one decision: relevant episodes (with what was said in
    public on those turns, for callbacks) and her evidence-cited player notes."""
    if not use_memory:
        return {'episodes': [], 'player_notes': [], 'drop_order': []}
    stored = state['kit']['episodes']
    aliases = actor_aliases(runtime.source())
    chosen = select_episodes(stored, action, aliases=aliases)
    spoken = {record['turn_id']: record['spoken']
              for record in runtime.kit_turns_by_id([episode['turn_id'] for episode in chosen])}
    episodes = [{**episode, 'spoken': spoken.get(episode['turn_id'], '')[-1200:]}
                for episode in chosen]
    return {'episodes': episodes, 'player_notes': state['kit']['player_notes'],
            'drop_order': trim_order(chosen, stored, action, aliases=aliases)}


def trim_order(chosen, stored, action, recent=MEMORY_RECENT, aliases=None):
    """Episode IDs in the order the budget drops them: earlier episodes least relevant
    first (oldest first on ties), then the recent ones oldest first. The very last
    episode is never listed; fit_to_budget always keeps it."""
    if not chosen:
        return []
    recent_ids = [episode['turn_id'] for episode in stored[-recent:]]
    score_of = _relevance(stored, action, aliases)
    earlier = [(score_of(episode), index, episode['turn_id'])
               for index, episode in enumerate(chosen) if episode['turn_id'] not in recent_ids]
    return [turn_id for _, _, turn_id in sorted(earlier)] + recent_ids[:-1]


# Context budget. The private decision input (personality core, DM context, memory,
# notes, public dialogue) stays within CONTEXT_BUDGET_BYTES (94 KB + the 6 KB voice slot), the same budget
# context() always enforced, now including memory. A one-pass input also carries the
# public half (the static actor cards, ~7 KB, plus the post-event player view when the
# turn changes it, with the core and dialogue history deduplicated out), so the whole
# one-pass input stays within ONE_PASS_BUDGET_BYTES.
# When either would be exceeded, memory is trimmed in this order, least valuable first,
# and the packet says what was trimmed. Player notes are never trimmed (at most 8).
# 118 KB, up from 33 KB (PR #15 fix pass, QA item 9): in the measured worst case (a long
# card game plus 48 max-length canon entries, a card turn that changes the view) the
# public half is ~27.4 KB and the combined floor after every memory trim is ~106.1 KB.
# 118 KB was the private budget plus that public half, with ~2.6 KB to spare; 123 KB adds the story brief.
# +5 KB for the room's story brief in the private half (runtime/kit_brief.py).
# +2 KB for the personality core's growth on main 8f2ad2e (the same ~1.7 KB as the private budget);
# +1 KB for NPC attitudes (dm_only.attitudes_here and the ATTITUDES rule, runtime/kit_attitude.py).
ONE_PASS_BUDGET_BYTES = 126000 + VOICE_MAX_BYTES  # plus the docs/voice slot at its cap
CONTEXT_KEEP_HISTORY = 1          # public dialogue turns always kept
CONTEXT_KEEP_RHYTHM = 3           # recent_rhythm entries always kept
EPISODE_SPOKEN_TRIM_CHARS = 300   # public excerpt per episode after trimming


def _bytes(value):
    return len(encode(value).encode())


def check_room_context(planning_input, source, state):
    """The room's own share of this packet within its budget: its clues slimmed to fit, never a
    room refused (kit_rooms.fit_claims_here). Returns notes for the turn's receipt, or []."""
    notes = []
    if planning_input.get('claims_here'):
        slimmed = kit_rooms.fit_claims_here(planning_input['claims_here'])
        if slimmed:
            notes.append('clues slimmed to fit: %s' % ', '.join(slimmed))
    return notes + kit_rooms.context_over(source, state, dm_only=planning_input['dm_context']['dm_only'],
                                          claims=planning_input.get('claims_here'))


def fit_to_budget(planning_input, drop_order, reserve_bytes=0, budget=CONTEXT_BUDGET_BYTES,
                  combined_budget=ONE_PASS_BUDGET_BYTES):
    """Trim the private input in place until it fits `budget` and, with reserve_bytes
    (the one-pass public half), fits `combined_budget`. Returns the kept episode IDs."""
    kit_state = planning_input['kit_state']
    history = planning_input['dialogue_history']
    rhythm = planning_input['dm_context'].get('recent_rhythm', [])
    report = {'episodes_dropped': 0, 'history_dropped': 0, 'rhythm_dropped': 0,
              'excerpts_shortened': False}

    def over():
        size = _bytes(planning_input)
        return size > budget or (reserve_bytes and size + reserve_bytes > combined_budget)

    def note():
        kit_state['memory_trimmed'] = {**report, 'reason': 'context budget; oldest and least '
                                       'relevant memory dropped first'}
    order = [turn_id for turn_id in drop_order]
    while over() and order:
        turn_id = order.pop(0)
        before = len(kit_state['episodes'])
        kit_state['episodes'] = [e for e in kit_state['episodes'] if e['turn_id'] != turn_id]
        report['episodes_dropped'] += before - len(kit_state['episodes'])
        note()
    while over() and len(history) > CONTEXT_KEEP_HISTORY:
        history.pop(0)
        report['history_dropped'] += 1
        note()
    while over() and len(rhythm) > CONTEXT_KEEP_RHYTHM:
        rhythm.pop(0)
        report['rhythm_dropped'] += 1
        note()
    if over():
        for episode in kit_state['episodes']:
            episode['spoken'] = (episode.get('spoken') or '')[-EPISODE_SPOKEN_TRIM_CHARS:]
        report['excerpts_shortened'] = True
        note()
    if over():
        # Past the budget even after memory is trimmed: the turn still goes (flip, not patch;
        # Brendon, 2027-01-01). The book and the player keep everything; the screen notes it.
        size = _bytes(planning_input)
        shown, usual = (size, budget) if size > budget else (size + reserve_bytes, combined_budget)
        kit_state['context_over'] = (
            'These notes run to %d bytes, past the usual %d, even after older memory was trimmed. '
            'Nothing from the book or the player was cut.' % (shown, usual))
    return [episode['turn_id'] for episode in kit_state['episodes']]


def established_text(runtime, body):
    """What is already true, for the detail "uses" and "because" checks: the DM context
    (source facts, actors, room rules, accepted state and inventions), the room's public
    performance reference, this turn, and the recent public turns."""
    context = runtime.context()['dm_context']
    reference = runtime.source().get('public_performance', {})
    recent = ' '.join(turn.get('spoken', '') for turn in body.get('public_history', []))
    return ' '.join((encode(context), encode(reference), body['action'], body['public_event'], recent))


def after_event(runtime, body):
    """The people Kit may voice this turn, as an unsaved state: the state once the turn's
    events land, plus, on a move, the people the PC just left. On the turn the PC walks in, the
    room's people react and speak (watchroom playtest: the warden could not challenge Nik
    until a turn later); on the turn they leave, those left behind still react (g17). Only
    for checking the decision; nothing here is committed."""
    revision, before = runtime.load()
    after = runtime.preview_state(revision, body.get('events') or [])
    voiced = [key for key, actor in (before.get('actors') or {}).items()
              if actor.get('location') == before.get('area') and after.get('area') != before.get('area')]
    # Someone heard from the threshold (the tease's heard) can answer through the door.
    voiced += list(kit_brief.heard_here(runtime.source(), after)) + list(kit_brief.heard_here(runtime.source(), before))
    for key in voiced:
        if key in (after.get('actors') or {}):
            after['actors'][key] = {**after['actors'][key], 'location': after['area']}
    return after


def check_decision(runtime, plan, memory, body, performance=None):
    """Every private decision passes the same checks on every host path. When the
    budget trimmed memory at prepare, only the episodes the model saw can be cited.
    Returns the notes for the host (bookkeeping filled or set aside); raises only for what
    the engine acts on, naming the decision field."""
    slips = []
    if isinstance(plan, dict):
        slips = [item['slip'] for item in kit_flags.apply(plan, kit_flags.build(body.get('acts')))
                 if item.get('slip')]  # her flag answers become her acts; a slip is a note
    if body.get('memory_turn_ids') is not None:
        seen = set(body['memory_turn_ids'])
        memory = {**memory, 'episodes': [e for e in memory['episodes'] if e['turn_id'] in seen]}
    source = runtime.source()
    # Where he is this turn is where she says (her go), not where the tools read his words: her
    # roll is judged there (Book A bench, 2026-12-19: "I go back to the bin inside the mill" read
    # as a move; she sent go none, and her roll for the chute door was judged in another room and
    # its secret dropped, so a pass of 16 found nothing).
    placed = _roll_if_she_says(_where_she_says(body, plan), plan)
    # The people in the scene are the ones there once the event lands: walking in, the PC
    # meets them this turn (watchroom playtest).
    scene = after_event(runtime, placed)
    arrival = arrival_preview(runtime, runtime.load()[0], placed.get('events') or [])  # another room file ahead
    problems = DecisionProblems()
    part = problems.part
    with part('decision.world_response'):
        kit_world_response.check(plan.get('world_response') if isinstance(plan, dict) else None,
                                 body.get('world_response'), plan)
    held = bool(body.get('held_description')) and body.get('roll_call_policy', 'deliver') == 'deliver'
    check_plan(plan, memory['episodes'], body['public_event'], body['kind'],
               body['discernment_candidates'], body['action'],
               player_notes=memory['player_notes'],
               committed_turn_ids=runtime.committed_kit_turn_ids(),
               source=source, state=scene,
               established=established_text(runtime, body), oracle=body.get('detail_oracle'),
               claims_packet=body.get('claims_here'), table_talk=bool(body.get('table_talk')),
               problems=problems, performance=performance, held=held,
               roll_scope=arrival)
    sets, phrases = leak_guards(source, arrival_leak_guards(arrival))
    with part('decision.public_brief'):
        check_brief_public(plan['public_brief'], body['public_view'], body['action'], sets, phrases)
    with part('decision.roll_call'):
        check_short_beat(plan, body, runtime.load()[1])
    kit_decision.default_acts(plan, body.get('acts'))
    with part():
        kit_acts.check(plan, body)  # a declared act names only what this turn offered
    with part('decision.player_move'):
        found = kit_moves.check_declared(plan.get('player_move'), body.get('action') or '')
        require(not found, '; '.join(found))
    if plan.get('open_threads') is not None:
        kit_decision.keep_or_drop(plan, 'open_threads',
                                  lambda: kit_threads.check(plan['open_threads'], runtime.load()[1]), problems.notes)
    if not plan.get('ask_player') and body.get('agenda_here') is not None:  # a question moves no agenda
        reactors = kit_agenda.oddity_reactors(plan.get('pc_oddity'), source)
        if plan.get('agenda') is None:
            plan['agenda'] = kit_decision.default_agenda(body['agenda_here'], plan.get('focus_actor'))
            kit_decision.keep_or_drop(
                plan, 'agenda',
                lambda: kit_agenda.check_agenda(plan['agenda'], body['agenda_here'], source, scene, reactors),
                problems.notes, what='The engine\'s default agenda hold')
        else:
            with part('decision.agenda'):
                kit_agenda.check_agenda(plan.get('agenda'), body.get('agenda_here'), source, scene, reactors)
    with part('decision.detail'):
        # A public invention reaches the performer and the player: same leak checks as the brief.
        for item in kit_detail.public_inventions(plan['detail']):
            check_brief_public({'invention': item['fact']}, body['public_view'], body['action'], sets, phrases)
    for slip in slips:
        problems.notes.add(slip)
    problems.set_aside(plan)
    problems.raise_any()
    return problems.notes


def player_named(runtime, action):
    """The room's player_may_name names the player has said in this session (this turn or
    any committed turn). A name the player said stays theirs to hear back (6c baseline item 5:
    Harria, named by the player, was rejected a turn later)."""
    allowed = kit_guards.leak_phrases(runtime.source()).get('player_may_name', ())
    if not allowed:
        return []
    said = ' '.join([action] + runtime.player_inputs())
    said = said.casefold()
    return sorted(name for name in allowed if re.search(rf'\b{re.escape(name)}\b', said))


def scene_candidates(dm_context, source, state, post_event_state):
    """Discernment candidates for this turn. On a move, the people on both sides of the
    doorway: those the PC leaves still react, and those in the area they walk into react and
    speak this turn (watchroom playtest). Drawn from the room's live actors only."""
    candidates = discernment_candidates(dm_context)
    extra = [b for b in room_story_bases(source, post_event_state) if b not in candidates['story_bases']['scene']]
    if extra:
        candidates = {**candidates, 'story_bases': {**candidates['story_bases'],
                                                    'scene': candidates['story_bases']['scene'] + extra}}
    heard = {**kit_brief.heard_here(source, state), **kit_brief.heard_here(source, post_event_state)}
    for key in heard:  # heard through the door from the threshold: they may answer
        actor = (source.get('actors') or {}).get(key) or {}
        bases = [field for field in ('immediate_goal', 'motive') if actor.get(field)]
        if bases:
            candidates = {**candidates, 'actor_bases': {**candidates['actor_bases'], key: bases}}
    area = post_event_state.get('area')
    if area == state.get('area') or area not in (source.get('areas') or {}):
        return candidates
    arrived = discernment_candidates({**dm_context, 'scene': {**dm_context['scene'], 'current_area': area},
                                      'dm_only': {**dm_context['dm_only'],
                                                  'actors': Runtime.dm_only(source, post_event_state)['actors']}})
    return {**candidates, 'actor_bases': {**candidates['actor_bases'], **arrived['actor_bases']}}


def prepare_inputs(runtime, revision, state, action, resolution, use_memory, one_pass=False,
                   table_talk=False):
    post_event_state = runtime.preview_state(revision, resolution.events)
    public_view = runtime._player_view(runtime.source(), post_event_state)
    context = runtime.context()
    if context['revision'] != revision:
        raise StaleTurn(f'Expected revision {revision}; current is {context["revision"]}')
    if post_event_state.get('area') != state.get('area') and \
            post_event_state.get('area') in (runtime.source().get('areas') or {}):
        # A move this turn: Kit narrates the room the PC walks into, so her private half is
        # that room's (hidden facts included) this turn, not the next (PR 145 playtest bug 4).
        arrived = {**post_event_state, 'known_facts': state['known_facts']}
        context['dm_context'] = {**context['dm_context'],
                                 'dm_only': {**Runtime.dm_only(runtime.source(), arrived),
                                             # those left behind still react (scene_candidates)
                                             'actors': {**context['dm_context']['dm_only']['actors'],
                                                        **Runtime.dm_only(runtime.source(), arrived)['actors']}}}
    arrival = arrival_preview(runtime, revision, resolution.events)
    if arrival:
        # A way into another room file (a Module Map location): the commit mounts it, so Kit
        # narrates it from its own room, not the room left. The people left behind are in
        # another place now and do not react here.
        landed_source, landed = arrival
        public_view = runtime._player_view(landed_source, landed)
        context['dm_context'] = {**context['dm_context'],
                                 'scene': {**context['dm_context']['scene'], 'current_area': landed['area']},
                                 'source_id': landed_source['id'],
                                 'player_perceivable': public_view,
                                 'dm_only': Runtime.dm_only(landed_source, landed)}
    memory = kit_memory(runtime, state, action, use_memory)
    public_history = [{'player_input': turn['player_input'], 'spoken': turn['spoken'][-1200:]}
                      for turn in runtime.recent_kit_turns(limit=4)]
    body = {'action': action, 'events': resolution.events, 'kind': resolution.kind,
            'view_before_event': None,
            'public_event': resolution.public_event, 'public_view': public_view,
            'use_memory': use_memory,
            'public_history': public_history,
            'player_named': player_named(runtime, action),
            'discernment_candidates': (scene_candidates(context['dm_context'], arrival[0], arrival[1], arrival[1])
                                       if arrival else
                                       scene_candidates(context['dm_context'], runtime.source(), state,
                                                        post_event_state))}
    if table_talk:
        # Kit answers the player herself; no NPC is the focus, so no actor ids are offered.
        body['discernment_candidates'] = {**body['discernment_candidates'], 'actor_bases': {'none': ['none']}}
    # Only needed to dedupe the one-pass public view; not kept in the staged body.
    body['view_before_event'] = context['dm_context']['player_perceivable'] if one_pass else None
    planning_input = {
        'personality_core': context['personality_core'],
        'dm_context': context['dm_context'],
        'kit_state': {'episodes': memory['episodes'],
                      'player_notes': memory['player_notes'],
                      'current_appraisal': state['kit']['current_appraisal']
                      if use_memory else None},
        'player_action': action, 'accepted_public_event': resolution.public_event,
        'table_read': kit_voice.table_read(action, resolution.kind, table_talk or is_ooc(action), public_history,
                                           memory['player_notes']),
        'action_kind': resolution.kind,
        'dialogue_history': public_history,
        'discernment_candidates': body['discernment_candidates'],
    }
    outcome = next((e for e in resolution.events if e.get('type') == 'beat' and 'check' in (e.get('tags') or ())
                    and {'pass', 'fail'} & set(e.get('tags') or ())), None)
    if outcome:
        # Private: the called check's pass or fail against Kit's DC (never in the public half).
        planning_input['check_outcome'] = {'result': 'pass' if 'pass' in outcome['tags'] else 'fail',
                                           'evidence': outcome['evidence']}
    elif resolution.kind == 'called_check':
        # Private: a called roll with no DC, or one that cannot reach the claim, still tells
        # Kit what the engine knows (pr150d T3/T15): which skill finds the claim, what the
        # searched feature holds.
        beat = next((e for e in resolution.events if e.get('type') == 'beat' and 'check' in (e.get('tags') or ())), None)
        if beat and 'DM only' in beat.get('evidence', ''):
            planning_input['check_outcome'] = {'result': 'kit_rules', 'evidence': beat['evidence']}
    called = state.get('pending_check') or {}
    total = re.fullmatch(r'\s*(\d{1,2})\s*\.?\s*', action or '')
    if called.get('skill') and total and not planning_input.get('check_outcome'):
        # A bare total answering the roll she called (Book A table test: "18" reached her card as
        # plain chat). Say so; and when the book's own route already found something, say that.
        rolled = '%s %s' % (str(called['skill']).replace('_', ' ').title(), total.group(1))
        found = any(e.get('type') in ('reveal_fact', 'secret_revealed', 'claim_learned') for e in resolution.events)
        planning_input['check_outcome'] = {'result': 'found' if found else 'kit_rules', 'rolled': rolled}
    oracle = detail_oracle(runtime, state, action, resolution.kind)
    if oracle:
        # Private: the slot, canon, texture, and a seeded deal for the detail decision.
        body['detail_oracle'] = oracle
        planning_input['detail_oracle'] = kit_texture.model_view(oracle)
    source = runtime.source()
    crossing = arrival is not None
    if crossing:
        # Crossing into another room file: every room-scoped block below is of the room ahead
        # (Codex review of #272: the story brief and the rest still read the room left). What
        # commits events this turn (claims said, agenda moves, due hooks, the entry reveal) is
        # left out: those events land before the swap, in the room left, so they cannot name the
        # room ahead's people or hooks. Kit narrates the arrival; the room acts from next turn.
        source, post_event_state = arrival
    if source.get('claims') and not table_talk and not crossing:
        # Not for table talk: a direct question to Kit is not answered from who knows what.
        # Private: each claim's knowers, the PC's band from the loaded sheet, the wink tier.
        packet = kit_claims.claims_here(source, post_event_state, post_event_state.get('player_sheet'))
        body['claims_here'] = packet
        planning_input['claims_here'] = packet
    if table_talk:
        body['table_talk'] = True  # meta mode at every check; no agenda move or story hook
    agenda = None if table_talk or crossing else kit_agenda.agenda_here(source, post_event_state)
    if agenda is not None:
        # Private: who here wants what, their available moves, clocks, and pacing.
        body['agenda_here'] = agenda
        planning_input['agenda_here'] = agenda
    if kit_plan.current(post_event_state):
        # Private: Kit's running plan from earlier turns. Never sent to the performer.
        planning_input['kit_plan'] = {'beats': kit_plan.current(post_event_state)}
    # Private: what this scene is about, from the room data, every turn in the scene (the
    # opening included, so the first line is written with it). Never sent to the performer.
    # Table talk leaves it out: Kit answers the player, not the scene, and a direct question
    # ("Is the dealer cheating me?") must not be answered from the brief's secrets.
    if not table_talk:
        planning_input['story_brief'] = kit_brief.brief(source, post_event_state)
    if source.get('_module_map'):
        # Private: once the book's ending condition holds, this packet says so (E3).
        from . import kit_module_map
        # Before an ending: the ones that are Kit's call (judged), to declare in module_ending.
        module = (kit_module_map.packet_view(source, post_event_state) or
                  kit_module_map.judged_view(source, post_event_state))
        if module:
            planning_input['module'] = module
        ahead = read_ahead_view(source, post_event_state)
        if ahead:
            planning_input['read_ahead'] = ahead
        if not table_talk:
            # Private: the book's secrets as the engine holds them: sealed, earnable or earned,
            # with the routes open from here (kit_secrets). The same gate decides a reveal.
            from . import kit_secrets
            secrets = kit_secrets.packet_view(source, post_event_state)
            if secrets:
                planning_input['secrets'] = secrets
    standing = post_event_state.get('standing_check')
    if standing:
        # Private: an established result that holds while the PC keeps at it (Let It Ride).
        planning_input['standing_check'] = {
            'skill': standing['skill'], 'total': standing['total'], 'area': standing['area'],
            'against': standing['against']['watchers'], 'since': standing['since'], 'rule': STANDING_RULE}
    if resolution.kind == 'check_called':
        # Private: the engine called the PC's roll for this act; nothing is resolved yet.
        planning_input['check_called'] = {
            'rule': 'The tools think the act needs the player\'s roll (see the flag on your card). If you call '
                    'it, say the call in one short line and describe no outcome yet; the player rolls in Avrae.'}
    # Private, and only when live state establishes a pinned situation.
    # The player sentence is not consulted. Never copied into the performer packet.
    judgment = kit_judgment.select(source, post_event_state, resolution.kind)
    if judgment and not table_talk:
        planning_input['dm_judgment'] = judgment
    if post_event_state.get('player_sheet'):
        # Session manifest (cached): what the PC's reactions are and cost, with no counts, so a spend
        # never busts the cache. Always present once a sheet is loaded: appearing only in a combat
        # room resent the whole session (~50 KB) on the area change. What is left now (slots, uses)
        # is live state like HP: the per-turn delta carries it when a fight can happen.
        from . import kit_reactions
        resources = kit_reactions.current(post_event_state)
        planning_input['available_reactions'] = kit_reactions.definitions(resources)
        if kit_combat.config(source):
            planning_input['reactions_ready'] = kit_reactions.ready(resources)
    if resolution.kind == FLOURISH_KIND:
        dead = ((state.get('combat') or {}).get('awaiting') or {}).get('target')
        label = actor_speakers(source).get(dead, dead or 'the target')
        waiting = (state.get('combat') or {}).get('awaiting') or {}
        outcome = 'dead' if waiting.get('outcome', 'dead') == 'dead' else 'down, out cold (a knockout they chose)'
        planning_input['flourish'] = {'rule': FLOURISH_RULE.format(target=label, outcome=outcome),
                                      'player_description': action}
    if any('detect_magic' in (e.get('tags') or ()) for e in resolution.events):
        # Private: where each aura sits, so Kit can place them (#150 retest: only the counts
        # reached her; she had to guess placement from dm_only).
        planning_input['detect_magic'] = {
            'rule': ('Detect Magic: the player senses these auras and, with an action, sees each visible '
                     'one glow and learns its school. A "hidden": true aura is on nothing they can see: '
                     'they know magic is near, never what or where, until the fact is found. Never read '
                     'out the fact text.'),
            'auras': [{k: a[k] for k in ('fact', 'school', 'count', 'what', 'where', 'hidden')}
                      for a in detect_magic_auras(source, next(
                          (e['area'] for e in resolution.events if 'detect_magic' in (e.get('tags') or ()) and
                           e.get('area')), state.get('area')))]}
    if resolution.kind == 'check_request':
        # Private: the player asked for a check; the call is Kit's (watchroom T1, Brendon's rule).
        named = re.search(r'\b(' + _SKILL_NAMES + r')\b', action, re.I)
        planning_input['check_request'] = {'rule': CHECK_REQUEST_RULE,
                                           'player_named': named.group(1).casefold().replace(' ', '_') if named else 'none'}
    looked = threshold_exit(resolution.events)
    if looked is None and any(e.get('type') == 'pending_check' and e.get('check') is None for e in resolution.events):
        looked = (state.get('pending_check') or {}).get('threshold')
    if looked and not table_talk:
        # Private: the next area's approach view, tease-only, from the threshold (watchroom T2).
        view = kit_brief.threshold_view(source, post_event_state, looked)
        if view:
            planning_input['threshold_view'] = view
    pending_now = state.get('pending_check') or {}
    held = pending_now.get('held')
    if held and not table_talk and held.get('area', state.get('area')) == post_event_state.get('area'):
        # Private: the description Kit held for this roll, delivered now, scaled to the result.
        # No roll this turn: it is still owed, as the plain view (the obligation persists).
        rolled = any(e.get('type') == 'pending_check' and e.get('check') is None for e in resolution.events)
        body['held_description'] = planning_input['held_description'] = {
            'kind': held['kind'], 'roll': roll_total(action) if rolled else None,
            'rule': HELD_RULE if rolled else HELD_NO_ROLL_RULE,
            'cues': held_cues(source, post_event_state, held.get('area', state.get('area')),
                              pending_now.get('threshold'))}
    threads = kit_threads.view(post_event_state, kit_rooms.stage(source, post_event_state) == 'resolution')
    if threads and not table_talk:
        planning_input['open_threads'] = threads
    due = None if crossing else kit_brief.due_hooks(source, post_event_state)
    if due and not table_talk:
        body['story_due'] = due
        body['story_area'] = post_event_state['area']
    reveal = None if crossing else kit_reveal.view(source, post_event_state, resolution.kind, table_talk,
                                                   held=bool(body.get('held_description')) or bool(due),
                                                   action=action)
    if reveal:
        # Private: room entry gives the obvious layer first, then hands the floor back (PR-H).
        # A due hook takes the entry instead: its NPC holds the floor (the challenge is the decision).
        body['progressive_reveal'] = reveal
        planning_input['reveal'] = {key: reveal[key] for key in ('rule', 'obvious', 'hold', 'pointed')}
    sealed_view = feature_state_view(source, post_event_state)
    if sealed_view:
        planning_input['feature_state'] = sealed_view  # the backstop (#97 review)
    if resolution.offers:
        # Private: what Kit may declare this turn (handles...), validated against this offer. Table
        # talk too: the reading never takes her tools away (a purchased book, 2026-12-30).
        body['acts'] = resolution.offers
        planning_input['acts'] = kit_acts.model_view(resolution.offers)
        flags = kit_flags.build(resolution.offers)
        if flags:
            planning_input['flags'] = kit_flags.packet_view(flags)
    # Queued ones too (#150: held while another prepared turn stays current): the player saw
    # them, and a called roll's answer is read with the call in view.
    attempts = (state.get('refused_attempts', []) + runtime.queued_attempts())[-REFUSED_ATTEMPTS_SHOWN:]
    if attempts:
        # Public: the player saw these pending rulings. Both stages may refer to them.
        body['refused_attempts'] = attempts
        planning_input['refused_attempts'] = attempts
    room_fit = check_room_context(planning_input, source, post_event_state)
    if room_fit:
        body['room_fit'] = room_fit  # the receipt: what the room's budget changed, or what is over it
    reserve = _bytes(public_performance_base(runtime, body, one_pass=True)) if one_pass else 0
    kept = fit_to_budget(planning_input, memory['drop_order'], reserve)
    if 'memory_trimmed' in planning_input['kit_state']:
        body['memory_turn_ids'] = kept
    planning_input['kit_state']['episodes'] = episode_views(planning_input['kit_state']['episodes'],
                                                            planning_input['dialogue_history'])
    return revision, body, planning_input


MEMORY_TRIMMED_NOTE = ("Kit's memory was trimmed to fit the context budget this turn "
                       '(input kit_state.memory_trimmed says what went). The session goes on; a long '
                       'session or a heavy room is the cause.')


def episode_views(episodes, dialogue_history):
    """The decision's copy of its episodes without text it already reads elsewhere in
    the same packet: `event` (always the copied accepted event, so equal to
    public_event) and a `spoken` excerpt identical to one in dialogue_history, which
    becomes a pointer to it. Checks run on kit_memory, never on this view."""
    shared = {turn.get('spoken'): index for index, turn in enumerate(dialogue_history)
              if turn.get('spoken')}
    views = []
    for episode in episodes:
        view = dict(episode)
        if view.get('event') == view.get('public_event'):
            view.pop('event', None)
        if view.get('spoken') in shared:
            view['spoken'] = f"same as dialogue_history[{shared[view['spoken']]}].spoken"
        views.append(view)
    return views


def detail_oracle(runtime, state, action, action_kind):
    """The private detail oracle when the player asks for a detail, else None."""
    if action_kind == 'opening' or not kit_detail.asks_for_detail(action):
        return None
    source = runtime.source()
    source_prices = list(kit_guards.numeric_facts(source).items())
    return kit_texture.oracle_packet(action, source, state, action_kind,
                                     price_lookup=lambda text: kit_prices.lookup_hint(text, source_prices))


def prepare_turn(runtime, adjudicator, action, use_memory=True, one_pass=False, table_talk=False, choice=None,
                 resolution=None):
    # A long in-character paragraph is play, not an error (free play, 2026-12-18: nine turns died on
    # a 1000-character cap). 4000 still fits the packet budget.
    require(isinstance(action, str) and 0 < len(action.strip()) <= PLAYER_LINE_MAX,
            f'Player action must be 1–{PLAYER_LINE_MAX} characters')
    revision, state = runtime.load()
    if table_talk:
        # The host decided this is not a game turn: nothing is adjudicated. Her go is still on her
        # screen: a misread never takes it away, and table talk is a reading too (a purchased book,
        # 2026-12-30: "Yes, Captain, I'll go" in a message with questions in it was read as a
        # question to the DM, her go was never offered, and the move she narrated was refused).
        resolution = resolution or table_talk_resolution(action)
        if isinstance(adjudicator, RoomAdjudicator):
            adjudicator.mount(runtime.source())
            adjudicator.choice = None
            resolution = adjudicator._offer_go(resolution, action, state)
        return prepare_inputs(runtime, revision, state, action, resolution,
                              use_memory, one_pass, table_talk=True)
    if resolution is not None:
        # Already read (an attempt the tools could not settle, given to Kit to rule).
        return prepare_inputs(runtime, revision, state, action, resolution, use_memory, one_pass)
    if isinstance(adjudicator, RoomAdjudicator):
        # Every turn, not once: a commit may have mounted another room since the last one.
        adjudicator.mount(runtime.source())
        last = runtime.recent_kit_turns(limit=1)
        addressed = bool(last) and npc_addressed_player(last[-1].get('spoken'))
        said = ' '.join(str(last[-1].get(k) or '') for k in ('public_event', 'spoken')) if last else ''
        resolution = adjudicator.resolve(action, revision, state, addressed=addressed, last_said=said,
                                         choice=choice)
    else:
        resolution = adjudicator.resolve(action, revision, state)
    if resolution.kind == INTERSTITIAL_KIND:
        raise EngineInterstitial(revision, resolution)
    revision, body, planning_input = prepare_inputs(runtime, revision, state, action, resolution, use_memory,
                                                    one_pass)
    if (choice or {}).get('react') in REWIND_REACTIONS:
        # A reroll answered the window: Kit's rewind is told before what the new roll brings.
        body['rewind'] = True
    return revision, body, planning_input


def interstitial_of(events):
    """The checkpoint a resolution stopped at: {kind, awaits, deferred_action_id[, trigger]}."""
    for event in events or ():
        waiting = (event.get('state') or {}).get('awaiting') if event.get('type') == 'combat_state' else None
        if waiting:
            return {key: waiting[key] for key in ('kind', 'awaits', 'deferred_action_id', 'trigger')
                    if key in waiting}
    return None


def commit_interstitial(runtime, turn_id, action, revision, events, public_event, spoken, consume_pending=False,
                        move='engine_checkpoint'):
    """Commit an engine checkpoint in Kit's own voice (``spoken``, from the window_voice call): the
    engine holds the window and its obligations, Kit speaks it. Returns (revision, record)."""
    record = {'player_input': action, 'public_event': public_event, 'spoken': spoken,
              'turn_role': 'interstitial', 'engine_checkpoint': True, 'kit_voiced': True,
              'interstitial': interstitial_of(events) or {},
              'trace': {'turn_role': 'interstitial', 'move': move}}
    next_revision = runtime.commit_engine_interstitial(turn_id, revision, list(events), record,
                                                       consume_pending=consume_pending)
    return next_revision, record


# -- windows: the engine holds them, Kit voices them and reads the replies (PR-H, Nagatha's steer) ---
WINDOW_VOICE_RULE = (
    'You are Kit. The fight stopped at a checkpoint the engine holds (window). In a few short lines of your own: '
    'first narrate narrate_first (what just happened: the PC\'s hit or kill, the blow coming at them), then hand '
    'the floor to the player. A reaction window: name what they can do now from window.options (a spell is cast '
    'first: give its roll command, window.avrae) and ask. A roll call: ask for the save (window.avrae), never the '
    'DC. A flourish: the outcome stands; invite them to describe how it looks. End on your question. Your own '
    'words: no stock line. Output {"decision": {"window": "voiced"}, "performance": {"segments": [...]}}.')
WINDOW_ANSWER_RULE = (
    'You are Kit. A window is open (window) and the player replied (player_reply). Read the reply and declare '
    'one act field in decision (runtime/kit_acts.py): for a reaction window ' + kit_acts.REACT_RULE + ' For a '
    'flourish window, ' + kit_acts.FLOURISH_RULE + ' The engine checks it is legal and resolves it. '
    'performance.segments stays [] unless you must ask: unclear, a spell not yet cast (ask for its roll '
    'command), or an opportunity attack with no roll (ask for the attack and damage rolls); then one short '
    'question in your voice.')
WINDOW_VOICE_SCHEMA = {'decision': {'window': 'voiced'},
                       'performance': {'segments': [{'speaker': 'Kit|Narrator', 'text': 'string'}]}}
WINDOW_ANSWER_SCHEMA = {'decision': kit_acts.WINDOW_SCHEMAS,  # one of: react (reaction window), flourish
                        'performance': {'segments': '[] unless asking'}}
WINDOW_NEXT_STEP = ('Committed in Kit\'s voice: show the player "spoken". Their reply is the next prepare; '
                    'while a window is open it comes back as a window_answer packet.')
WINDOW_SEGMENT_MAX = 600
WINDOW_SPOKEN_MAX = 1200
ASK_CODES = ('unclear', 'needs_cast', 'needs_roll', 'ranged_weapon')
# A window Kit cannot read is asked about at most this many times; the next unclear (or still
# uncast) answer is taken as a no, so a confused exchange never stalls the fight (#101 review A7).
MAX_WINDOW_ASKS = 2
TAKEN_AS_NO = ('unclear', 'needs_cast')


def window_view(source, state, waiting):
    """The minimal window Kit sees: its kind and trigger, and the options with what each needs."""
    from . import kit_reactions
    resources = kit_reactions.current(state)
    out = {'kind': waiting['kind'], 'trigger': waiting.get('trigger'), 'awaits': waiting.get('awaits')}
    if waiting['kind'] == 'reaction_window':
        options = []
        for key in waiting.get('options') or ():
            found = kit_reactions.entry(resources, key) or {'id': key, 'name': key, 'kind': 'unknown', 'effect': None}
            option = {'id': key, 'name': found['name'], 'source': found.get('source'),
                      'effect': 'engine' if found.get('effect') in kit_reactions.EFFECTS else 'kit_adjudicates'}
            if found.get('kind') == 'spell':
                option['avrae'] = f"!cast {found['name'].casefold()}"
            if found.get('effect') == 'opportunity_attack':
                option['needs'] = 'a melee attack roll with damage (Avrae); no ranged weapon'
            if found.get('note'):
                option['note'] = found['note']
            options.append(option)
        out['options'] = options
        if waiting.get('stakes') == 'drop':
            out['stakes'] = 'this hit would drop the PC'
    elif waiting['kind'] == 'roll_call':
        ability = waiting.get('save')
        out.update(save=kit_combat.ABILITY_NAMES.get(ability, ability), avrae=f'!save {ability}')
    elif waiting['kind'] == 'flourish_window':
        target = waiting.get('target')
        out.update(target=actor_speakers(source).get(target, target), outcome=waiting.get('outcome', 'dead'))
    return out


def _segments(performance):
    require(isinstance(performance, dict) and isinstance(performance.get('segments'), list),
            'performance.segments must be a list')
    for segment in performance['segments']:
        require(isinstance(segment, dict) and segment.get('speaker') in ('Kit', 'Narrator') and
                isinstance(segment.get('text'), str) and 0 < len(segment['text'].strip()) <= WINDOW_SEGMENT_MAX,
                f'Each window segment is Kit or Narrator with 1–{WINDOW_SEGMENT_MAX} characters')
    return performance['segments']


def _spoken(segments):
    spoken = '\n'.join(f"{s['speaker']}: {' '.join(s['text'].split())}" for s in segments)
    require(len(spoken) <= WINDOW_SPOKEN_MAX, f'A window turn is at most {WINDOW_SPOKEN_MAX} characters')
    return spoken


def check_window_voice(window, segments):
    """Structural only: Kit narrates and then asks; a reaction window names an option; a roll call
    never gives the DC."""
    require(segments, 'Voice the window: narrate what happened first, then hand the floor to the player')
    require(sum(len(s['text'].split()) for s in segments) >= 8,
            'Narrate what just happened (narrate_first) before the handoff')
    last = segments[-1]
    require(last['speaker'] == 'Kit' and '?' in last['text'],
            'End the window on a question in Kit\'s voice, handing the floor to the player')
    text = ' '.join(s['text'] for s in segments).casefold()
    if window['kind'] == 'reaction_window':
        names = [o['name'].casefold().split(' (')[0] for o in window.get('options') or ()]
        require(any(name in text for name in names) or any((o.get('avrae') or '#') in text
                                                          for o in window.get('options') or ()),
                'Name the reaction(s) the player can take (window.options)')
    if window['kind'] == 'roll_call':
        require(not re.search(r'\bdc\b', text), 'Never give the DC of a roll call')


def window_offers(window):
    """The act offer an open window makes (runtime/kit_acts.py): react or flourish."""
    if window['kind'] == 'flourish_window':
        return {'flourish': {'target': window.get('target')}}
    return {'react': {'options': [o['id'] for o in window.get('options') or ()]}}


def check_window_answer(window, decision, segments):
    """Kit's read of the reply, validated as an act field against the open window (kit_acts)."""
    require(isinstance(decision, dict), 'decision must be an object')
    offers = window_offers(window)
    field = next(iter(offers))
    require(kit_acts.declared(decision, field) is not None,
            f'decision.{field} is required: ' + (kit_acts.FLOURISH_RULE if field == 'flourish' else kit_acts.REACT_RULE))
    require(not (set(decision) - {field}), f'A window answer declares {field} only')
    choice = kit_acts.check(decision, {'acts': offers})[field]
    if 'unclear' in (choice.get('react'), choice.get('flourish')):
        require(segments, 'Unclear: ask the player, one short question')
    return choice


def speculative_branches(runtime, adjudicator, waiting, state, revision):
    """While the fight waits on the player, each answer's outcome computed on a copy of the
    state the window commits. Telemetry only: never committed, never shown, never canon. Uses the
    session's seeded dice (a host roll override is not consumed), so it is an estimate."""
    if (waiting or {}).get('kind') != 'reaction_window':
        return None
    source = runtime.source()
    out = {}
    if waiting.get('trigger') in ('hit', 'npc_save', 'npc_spell'):
        for name in list(waiting['options']) + ['decline']:
            fight = kit_combat.Fight(source, copy.deepcopy(state), revision, f'speculative {name}', check=None,
                                     choice={'react': name, 'cast_in_avrae': True})
            try:
                fight.resume()
            except (kit_combat.Unclear, kit_combat.NeedsChoice):
                continue
            out[name] = {'pc_damage': fight.fight.get('pc_damage', 0), 'pc_down': bool(fight.fight.get('pc_down')),
                         'next_checkpoint': (fight.fight.get('awaiting') or {}).get('kind')}
    else:
        key = waiting['actor']
        ac = kit_combat.config(source)['actors'][key]['ac']
        hp = (state['combat'].get('hp') or {}).get(key)
        out = {'fail': {'attack_total_below': ac, 'then': 'they leave'},
               'success': {'attack_total_at_least': ac, 'then': 'damage lands, they leave if still up'},
               'high': {'attack_total_at_least': ac + 5, 'damage_at_least': hp, 'then': 'they drop before leaving'}}
    return out


def _spoken_sentence(text):
    """The first complete sentence. A check result stops on . ! or ?."""
    text = re.sub(r'\s+', ' ', (text or '').strip())
    if not text:
        return ''
    end = len(text)
    for mark in ('.', '!', '?'):
        at = text.find(mark)
        if at >= 0:
            end = min(end, at + 1)
    return text[:end].strip()


def _complete_spoken(text):
    """Sentences a player can hear. A trailing fragment after the last stop is left off."""
    text = re.sub(r'\s+', ' ', (text or '').strip())
    if not text:
        return ''
    end = max(text.rfind(mark) for mark in '.!?')
    if end >= 0:
        return text[:end + 1].strip()
    return text


def _opening_spoken(runtime, body):
    """Player-visible text for an opening the player just agreed to begin. Hidden facts stay out."""
    try:
        from . import kit_skim
        skimmed = kit_skim.opening_line(runtime.path)
    except Exception:
        skimmed = None
    if skimmed:
        return skimmed
    view = body.get('public_view') or {}
    facts = [text for text in (view.get('known_facts_here') or []) if isinstance(text, str) and text.strip()]
    if not facts:
        try:
            source = runtime.source()
            area = runtime.load()[1].get('area')
        except (AttributeError, KeyError, TypeError):
            source, area = {}, None
        facts = [fact['text'] for fact in (source.get('facts') or {}).values()
                 if isinstance(fact, dict) and fact.get('visible') and fact.get('area') == area
                 and isinstance(fact.get('text'), str)]
    from . import kit_scenes
    try:
        back = kit_scenes.revisit_view(runtime.load()[1], runtime.source().get('id'))
    except (AttributeError, KeyError, TypeError):
        back = None
    if back:
        spoken = back['narration']
        if '?' not in spoken:
            spoken += '\nKit: Where do you look, or what do you do?'
        return spoken
    try:
        if str(runtime.source().get('id') or '').startswith('adv-'):
            from . import kit_labels
            hears = kit_labels.player_hears(runtime.path, runtime.source(), runtime.load()[1].get('area'))
            if hears is not None:
                facts = list(hears)
    except (AttributeError, KeyError, TypeError):
        pass
    try:
        from .kit_skim import _unsafe
        facts = [text for text in facts if text and not _unsafe(text)]
    except Exception:
        pass
    facts = [_complete_spoken(text) for text in facts]
    facts = [text for text in facts if text]
    spoken = ' '.join(facts).strip()
    if spoken:
        if '?' not in spoken:
            spoken += '\nKit: Where do you look, or what do you do?'
        return spoken
    event = str(body.get('public_event') or '')
    # Never commit the empty arrival stub. Read-aloud, when the room has it, is the opening.
    if event.lower().startswith('the newcomer arrives'):
        area = ((body.get('public_view') or {}).get('area') or '').strip()
        return (area + '.') if area else 'The scene opens.'
    return event or 'The scene opens.'


def prepare_opening(runtime, one_pass=False):
    revision, state = runtime.load()
    # The entry is the first Kit turn. Host bookkeeping committed before it (the player
    # character, feedback) is its own revision and does not use it up.
    room = state.get('room') or {}
    require(state['area'] not in (room.get('opened') or ()) and (
        runtime.latest_kit_turn_id() is None or kit_rooms.stage(runtime.source(), state) in
        ('approach', 'first_look') and not room.get('turns_in', {}).get(state['area'])),
        'The room entry is available only before the first turn in a room')
    area = runtime.source()['areas'][state['area']]
    arrival = area.get('arrival') or f"The newcomer arrives: {area.get('name') or state['area']}."
    resolution = Resolution('opening', arrival, [
        {'type': 'beat', 'tags': ['scene_entry'],
         'evidence': f"Initial framing of {state['area']} before the player acts."}])
    return prepare_inputs(runtime, revision, state, '[scene entry]', resolution, use_memory=True,
                          one_pass=one_pass)


VIEW_UNCHANGED_NOTE = ('the view after this event is input.private.dm_context.player_perceivable '
                       'with these changes; a path names nested keys joined by "."')
VIEW_DIFF_DEPTH = 3  # view keys, then table_procedures, then one procedure's keys


def view_changes(after, before, depth=VIEW_DIFF_DEPTH, prefix=''):
    """The post-event player view as changes to the pre-event view, keyed by path.

    `set` gives the new whole value at a path; `appended` the items added to the end
    of a list that only grew (a new established detail); `removed` the paths that are
    gone. Dicts are compared `depth` levels deep, so a card turn sends the gambit and
    stacks but not the table's unchanged rules and powers.
    """
    changes = {'set': {}, 'appended': {}, 'removed': []}
    for key, value in after.items():
        path, old = prefix + key, before.get(key, _MISSING)
        if old == value:
            continue
        if depth > 1 and isinstance(value, dict) and isinstance(old, dict):
            inner = view_changes(value, old, depth - 1, path + '.')
            for kind in ('set', 'appended'):
                changes[kind].update(inner.get(kind, {}))
            changes['removed'] += inner.get('removed', [])
        elif (isinstance(value, list) and isinstance(old, list) and old and
              len(value) > len(old) and value[:len(old)] == old):
            changes['appended'][path] = value[len(old):]
        else:
            changes['set'][path] = value
    changes['removed'] += [prefix + key for key in before if key not in after]
    return {kind: found for kind, found in changes.items() if found}


_MISSING = object()


def raise_now_view(due):
    """The performer's view of overdue story hooks: who raises what, in character (hook
    text is public-safe by construction, runtime/kit_brief.py)."""
    return [{'speaker': item['by'], 'raises': item['text'],
             'how': 'their own move this turn, in their voice, with an opening for the player'}
            for item in due]


def public_performance_base(runtime, body, one_pass=False):
    """The performer's public input. In one-pass mode the same model already reads the
    personality core and dialogue history in the private half, so they are sent once."""
    reference = runtime.source().get('public_performance', {})
    kit_guards.check_voice_contracts(reference.get('actor_cards'))
    payload = {
        'player_view_after_event': body['public_view'],  # replaced below when unchanged
        'player_action': body['action'], 'accepted_public_event': body['public_event'],
        'action_kind': body['kind'],
        'performance_reference': reference,
        # The only speaker labels this turn allows: Narrator, Kit, and one per actor here.
        **turn_speakers(runtime, body),
    }
    if body.get('refused_attempts'):
        payload['refused_attempts'] = body['refused_attempts']
    if body.get('story_due'):
        # Public-safe: an overdue story hook its NPC raises this turn (runtime/kit_brief.py).
        payload['raise_now'] = raise_now_view(body['story_due'])
    if one_pass:
        payload['shared_with_private'] = ('personality_core and public dialogue history are in '
                                          'input.private (personality_core, dialogue_history)')
        before = body.get('view_before_event')
        if body['public_view'] == before:
            payload['player_view_after_event'] = ('unchanged by this event: see '
                                                  'input.private.dm_context.player_perceivable')
        elif isinstance(before, dict):
            # Same model, same packet: send only what this event changed, so a card
            # turn does not repeat the table's rules, powers, and canon ledger.
            payload['player_view_after_event'] = {
                'as_changes_to_private_view': VIEW_UNCHANGED_NOTE,
                **view_changes(body['public_view'], before)}
    else:
        payload['personality_core'] = personality_core_text(source=runtime.source())
        payload['public_history'] = body.get('public_history', [])
    return payload


HEARD_NOTE = ('Inside, not here: heard through the way in. They may call through it (a challenge, a '
              'question) but are not in the scene; describe nothing of them beyond the sound.')


def turn_speakers(runtime, body):
    """{'speakers': [...]} for this turn, plus {'heard': [...]} at an approach: an actor in
    another area of the room is never listed as a speaker here; one heard from this approach
    (the tease's heard) is listed as heard (watchroom T0: the warden, inside, was a landing
    speaker). On a move, the people on both sides of the doorway speak."""
    source = runtime.source()
    revision, before = runtime.load()
    after = runtime.preview_state(revision, body.get('events') or [])
    areas = {before.get('area'), after.get('area')}
    labels = actor_speakers(source)
    where = lambda key: ((after.get('actors') or {}).get(key) or (source.get('actors') or {}).get(key) or {}).get('location')
    heard = {key: sound for key, sound in {**kit_brief.heard_here(source, before),
                                           **kit_brief.heard_here(source, after)}.items()
             if where(key) not in areas}
    hidden = {key for key, actor in (after.get('actors') or {}).items()
              if state_context.unperceived({**((source.get('actors') or {}).get(key) or {}), **actor})}
    here = [label for key, label in labels.items()
            if key not in heard and key not in hidden and where(key) in areas | {None}]
    out = {'speakers': list(dict.fromkeys(NON_NPC_SPEAKERS + tuple(here)))}
    if heard:
        out['heard'] = [{'speaker': labels.get(key, key), 'heard': sound} for key, sound in heard.items()]
        out['heard_note'] = HEARD_NOTE
    return out


def performance_input(runtime, body, plan):
    payload = public_performance_base(runtime, body)
    payload['selected_move'] = {
            'move': plan['move'],
            'focus_actor': focus_speaker(plan, actor_speakers(runtime.source())) or 'none',
            'table_presence': plan['table_presence'], 'tone': plan['tone'],
            'turn_mode': plan.get('turn_mode'),
            'brief': plan['public_brief'],
    }
    if kit_agenda.carriers(plan):
        payload['carriers'] = kit_agenda.carriers(plan)
    if plan.get('ask_player'):
        payload['ask_player'] = {'question': plan['ask_player']['question'],
                                 'note': 'Kit asks this in her own segment and resolves nothing'}
    detail = plan.get('detail') or kit_detail.NO_DETAIL
    shown = kit_detail.public_inventions(detail)
    if shown:
        # Public details this decision establishes; they persist when the turn commits.
        payload['new_details'] = [{'slot': item['slot'], 'fact': item['fact']} for item in shown]
    cues = [{'speaker': 'Kit' if item['speaker'] == 'kit' else
             'Narrator' if item['speaker'] == 'narrator' else
             actor_speakers(runtime.source()).get(item['speaker'], item['speaker']),
             'says': item['version']}
            for item in plan.get('claims') or () if item['stance'] != 'silence']
    if cues:
        # Who says what; never the stance or the truth behind it.
        payload['claim_lines'] = cues
    source = runtime.source()
    callback = plan['public_brief'].get('callback', 'none')
    if callback.strip().casefold() != 'none':
        # Public only: the earlier line the player already saw, so the performer knows
        # who said it. Never the episode's private reading or Kit's reason.
        source = callback_source(callback, runtime.kit_turns_by_id(plan['memory_refs']))
        if source:
            payload['callback_source'] = {key: source[key] for key in ('player_input', 'line')}
    return payload


def rejection_fix_line(exc):
    """One line the host pastes. Exact field when the check named one; otherwise the same turn."""
    text = str(exc)
    if 'Fix:' in text:
        return text[text.index('Fix:'):].split('\n', 1)[0].strip()
    fix = getattr(exc, 'fix', None)
    if fix is not None:
        body = json.dumps(fix, ensure_ascii=False) if not isinstance(fix, str) else fix
        return 'Fix: ' + body
    field = re.search(r"\b(?:performance|decision|acts?|segments)(?:\.[\w\[\]]+|\[\d+\])+", text)
    if field:
        return (f'Fix: what usually works is changing only {field.group(0)} as the reason says, then sending '
                f'this same turn again.')
    # No field named by the check: name the spoken reply, which is what such checks read.
    return ('Fix: what usually works is saying it again in your own words (performance.segments) without '
            'the problem above, keeping your decision as it was, then sending this same turn again.')


def retry_instruction(exc):
    """Tell the performer exactly which check failed; the reason names no private fact."""
    return (f'Your last telling came back, and the player has not heard it: {exc} {rejection_fix_line(exc)} '
            'Your brief stays the same; what the player can see and what happened are as before.')


# Refused attempts shown to both stages (they are public: the player saw the ruling).
REFUSED_ATTEMPTS_SHOWN = 3

# Kinds whose accepted event is printed after the performance: on an exit the NPCs'
# reaction happens as the player leaves, so it must read before the departure line.
EVENT_AFTER_PERFORMANCE_KINDS = ('exit', FLOURISH_KIND)
REWIND_REACTIONS = ('chronal_shift', 'silvery_barbs')  # rerolls: time hiccups before the new outcome


# What the host does with the spine is in docs/PLAY_CARD.md (Moves and open asks); the per-turn
# packet carries only the read itself, so it stays small.


def turn_spine(action, state):
    """The turn spine for one player message: the move read, his stance, and the open ask."""
    if not action or not str(action).strip():
        return None
    move = {'kind': kit_moves.classify(action)}
    stance = kit_moves.stance_of(action)
    if stance != 'none':
        move['stance'] = stance
    spine = {'player_move': move}
    ask = kit_moves.open_ask_from_state(state)
    if ask:
        spine['open_ask'] = {key: value for key, value in ask.items() if key != 'from'}
    return spine


def guard_context(source, body):
    """What the style and leak guards need beyond the performance: DM-only paraphrase
    sets and public voice contracts from the room source, and recent public turns."""
    cards = (source or {}).get('public_performance', {}).get('actor_cards', {})
    view = body.get('public_view') or {}
    procedures = view.get('table_procedures') or {}
    configs = {key: config for key, config in ((source or {}).get('procedures') or {}).items()
               if not key.startswith('_') and isinstance(config, dict)}
    facts = kit_guards.numeric_facts(source)
    area = _area_id(source, view)
    tease = ((((source or {}).get('areas') or {}).get(area) or {}).get('tease') or {})
    labels = actor_speakers(source)
    heard_only = tuple(labels.get(item.get('actor'), item.get('actor')) for item in tease.get('heard') or ()
                       if item.get('actor') not in (None, '', 'none') and
                       (((source or {}).get('actors') or {}).get(item.get('actor')) or {}).get('location') != area)
    sets, phrases = leak_guards(source, body.get('arrival_guards'))
    return {'leak_sets': sets,
            'leak_phrases': {**phrases, 'player_said': list(body.get('player_named') or ())},
            'numeric_facts': facts,
            'procedure_configs': configs,
            'no_refreshment': bool(((source or {}).get('areas') or {}).get(_area_id(source, view) or '', {})
                                   .get('no_refreshment')),
            'numeric_claims': {key: claim.get('numeric_fact', key)
                               for key, claim in kit_claims.compile_claims(source).items()},
            'stake_amounts': sorted(stake_amounts(procedures)),
            'declared_procedures': tuple(procedures),
            'voice_contracts': {name: card.get('voice_contract') or {} for name, card in cards.items()},
            'roll_call_policy': body.get('roll_call_policy') or 'none',
            'speakers': labels, 'labels': speech_speakers(source), 'heard_only': heard_only,
            # The actor word floor is room data: only a card with speech_floor true asks for it
            # (6c's dealer). Every other voice may be terse (watchroom: a guard of short questions).
            'brief_speakers': tuple(name for name in dict.fromkeys(list(actor_speakers(source).values()) + list(cards))
                                    if (cards.get(name) or {}).get('speech_floor') is not True),
            'public_history': body.get('public_history', []),
            'raisers': tuple(item['by'] for item in body.get('story_due') or ()),
            'table_talk': bool(body.get('table_talk')),
            'fact_text': ' '.join(str((fact or {}).get('text') or '')
                                  for fact in ((source or {}).get('facts') or {}).values()),
            'opening_people': tuple((source or {}).get('_opening_people') or ()),
            'open_ask': (body.get('turn_spine') or {}).get('open_ask'),
            'stance': ((body.get('turn_spine') or {}).get('player_move') or {}).get('stance'),
            'player_action': body.get('action') or ''}


def _area_id(source, view):
    """The area id behind the public view's area name."""
    name = (view or {}).get('area')
    return next((key for key, area in ((source or {}).get('areas') or {}).items() if area.get('name') == name), None)


def stake_amounts(procedures):
    """Every coin amount a running table procedure makes public: stacks, the player's
    purse, the gambit's stakes and ante, and the last payout. Characters may name these
    in sentences about the game (kit_guards.check_numeric_facts), never as a price.
    Card strengths in public card names ("red 8") are strings, so they never count."""
    found = set()

    def walk(value):
        if type(value) is int and 0 < value < 10000:
            found.add(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    for body in procedures.values():
        walk({key: body.get(key) for key in ('stacks', 'player', 'gambit', 'round', 'carried', 'last_result',
                                             'default_stake', 'max_stake', 'toll_stake', 'pending_bet')})
    return found


ECHO_KINDS = ('exit', 'observe', 'threshold_look', 'check_request', 'called_check')
ECHO_EVENT_TYPES = ('move', 'beat')


def _in_a_fight(state, result=None):
    """A fight is on or starting (before this turn, or this turn's own events start one): leaving
    is a combat act then (move, dash, disengage), never go."""
    if ((state or {}).get('combat') or {}).get('status') not in (None, 'over'):
        return True
    return any(e.get('type') == 'combat_state' and (e.get('state') or {}).get('status') not in (None, 'over')
               for e in (result.events if result else ()))


def _engine_echo(body):
    """This turn's public event only restates what the player did: a plain move, a look, a
    declared simple act, a check asked for or a roll reported. Never a result the engine
    decided (a fight, a trap, a toll, a declared outcome, a rewind)."""
    if body.get('rewind') or body['kind'] not in ECHO_KINDS:
        return False
    if body['kind'] in ('check_request', 'called_check'):
        return True
    return all(e.get('type') in ECHO_EVENT_TYPES for e in body.get('events') or ())


def _entering(source, body):
    """The move this turn goes from outside the room into it: the performance happens in the
    new area, so the engine's line comes first (watchroom T6)."""
    move = next((e for e in body.get('events') or () if e.get('type') == 'move'), None)
    if not move or not source:
        return False
    edge = (source.get('exits') or {}).get(move.get('exit')) or {}
    inside = set(kit_rooms.room_areas(source))
    ends = edge.get('areas') or ()
    return any(a in inside for a in ends) and any(a not in inside for a in ends) and \
        _area_id(source, body.get('public_view')) in inside


# Decision keys that are Kit's own call on the player's act: a check, a question back, who
# travels, the PC's state, the world's answer.
KITS_CALLS = ('roll_call', 'ask_player', 'with_party', 'pc_state', 'world_response')


def arrival_preview(runtime, revision, events):
    """(the room, the PC's state on arrival) when this turn's events move the PC into an area
    linked to another room file (a Module Map way), mounted exactly as the commit will mount it;
    otherwise None. Kit narrates that room this turn and a check she calls is aimed at it, so
    her private context, the roll's target and the secrecy guards read it, not the room left
    (Book A rerun step 4: "go into the mill and study the flour" read the yard)."""
    source = runtime.source()
    _, before = runtime.load()
    after = runtime.preview_state(revision, events)
    if after.get('area') == before.get('area'):
        return None
    link = ((source.get('areas') or {}).get(after.get('area')) or {}).get('room_link')
    if not link:
        return None
    try:
        return kit_rooms.arrive(source, after, link, db=runtime.path,
                                inside=any(e.get('type') == 'move' and e.get('into') is True for e in events))
    except kit_rooms.RoomMountError:
        return None  # _check_onward refused the move at prepare; the commit refuses it again


READ_AHEAD_LINE = 'Hang on, let me read ahead to {name}.'
READ_AHEAD_STEPS = ('Say table_line to the player now, in your own voice. Run map_command, read the batch, '
                    'submit its fragment (map-submit), then complete this same turn_id again with the same '
                    'file. The move goes through into the place you just read. Do not prepare again.')


class ReadAhead(InvalidChange):
    """The PC is heading somewhere Kit has not read yet (Brendon, 2026-12-12). At the table a DM
    says "Hang on, let me read ahead to the loft", reads it, and the move goes through. Nothing
    commits; the turn waits, decision kept, until the place is mapped."""

    def __init__(self, place):
        self.place = place
        super().__init__(f"Read ahead first: {place['name']} ({place['location']}) is not in the Module Map yet.")

    def view(self, turn_id):
        return {'stage': 'read_ahead', 'committed': False, 'turn_id': turn_id,
                'table_line': READ_AHEAD_LINE.format(name=self.place['name']),
                'read_ahead': self.place, 'map_command': self.place['map_command'],
                'next_step': READ_AHEAD_STEPS}


def unread_place(source, area):
    """The book place an area of this room leads to when the Module Map does not cover it yet and
    a batch can read it (kit_map_prep.read_ahead), else None. A place no batch holds goes through
    as the index has it: never a hold the host cannot clear."""
    link = ((source.get('areas') or {}).get(area) or {}).get('room_link') or {}
    meta = link.get('adventure') if isinstance(link, dict) else None
    if not isinstance(meta, dict) or not meta.get('db') or not meta.get('location'):
        return None
    from . import kit_map_prep
    place = next(iter(kit_map_prep.read_ahead(meta['db'], [meta['location']])), None)
    return place if place and place.get('batch') else None


def read_ahead_view(source, state):
    """Private: the places next to the PC that Kit has not read yet, so the host reads ahead
    between turns (Brendon, 2026-12-12), or None."""
    linked = [key for key, area in (source.get('areas') or {}).items() if (area or {}).get('room_link')]
    if not linked or not source.get('_module_map'):
        return None
    metas = [((source['areas'][key].get('room_link') or {}).get('adventure') or {}) for key in linked]
    metas = [m for m in metas if isinstance(m, dict) and m.get('db') and m.get('location')]
    if not metas:
        return None
    from . import kit_map_prep
    places = [p for p in kit_map_prep.read_ahead(metas[0]['db'], [m['location'] for m in metas]) if p.get('batch')]
    if not places:
        return None
    return {'unread': [{k: p[k] for k in ('location', 'name', 'batch')} for p in places],
            'map_command': places[0]['map_command'],
            'rule': 'Places next to the PC you have not read yet. Read ahead between turns (map_command, '
                    'map-submit) so a move there goes straight through.'}


def read_ahead_needed(runtime, revision, events):
    """The unread place this turn's events move the PC into (another room file), else None."""
    source = runtime.source()
    _, before = runtime.load()
    after = runtime.preview_state(revision, events)
    if after.get('area') == before.get('area'):
        return None
    return unread_place(source, after.get('area'))


def leak_guards(source, arrival_guards=None):
    """(leak_sets, leak_phrases) for a turn: the room's own, plus the room ahead's on a turn that
    crosses into another room file (its private facts are in Kit's context that turn, so its
    literal and paraphrase guards apply too; Codex review of #272)."""
    sets, phrases = kit_guards.leak_sets(source), kit_guards.leak_phrases(source)
    if arrival_guards:
        sets = sets + list(arrival_guards.get('leak_sets') or ())
        ahead = arrival_guards.get('leak_phrases') or {}
        phrases = {key: sorted(set(phrases.get(key) or ()) | set(ahead.get(key) or ())) for key in phrases}
    return sets, phrases


def arrival_leak_guards(arrival):
    if not arrival:
        return None
    return {'leak_sets': kit_guards.leak_sets(arrival[0]), 'leak_phrases': kit_guards.leak_phrases(arrival[0])}


def _where_she_says(body, plan):
    """The turn's events placed where her go puts him, for judging where things happen this turn:
    go none keeps him here; go by an exit is that exit's move in place of the tools' read. Left
    out, the tools' read stands (she corrects it from her screen)."""
    go = (plan or {}).get('go') if isinstance(plan, dict) else None
    if not isinstance(go, dict):
        return body
    key = str(go.get('exit') or '').strip()
    if key.casefold() == kit_acts.NONE:
        return _stays_if_she_says(body, plan)
    if key not in (((body.get('acts') or {}).get('go') or {}).get('exits') or {}):
        return body  # not a way offered here: the go check says so
    events = [e for e in body.get('events') or () if e.get('type') != 'move']
    move = {'type': 'move', 'exit': key, **({'into': True} if go.get('into') is True else {}),
            'evidence': 'Where Kit says they go this turn.'}
    return {**body, 'events': events + [move]}


def _stays_if_she_says(body, plan):
    """She sent go as {"exit": "none"}: he stays, whatever the engine read in his words. The
    engine's move (and anything it set off on arrival) is replaced by a beat where he is."""
    go = (plan or {}).get('go')
    if not (isinstance(go, dict) and str(go.get('exit') or '').strip().casefold() == kit_acts.NONE):
        return body
    if not any(e.get('type') == 'move' for e in body.get('events') or ()):
        return body
    event = {'type': 'beat', 'tags': ['go_declare'],
             'evidence': 'Player declared: %s. Resolution: Kit declared go none; they stay where they are.'
                         % str(body.get('action') or '')[:300]}
    return {**body, 'events': [event], 'kind': 'feature_act', 'public_event': act_event(body.get('action') or ''),
            'stays': True}


def _said(performance):
    """Her lines as one text, for checking what she told (no length rule: that is the window's)."""
    return '\n'.join(str(segment.get('text') or '') for segment in (performance or {}).get('segments') or ())


def _no_roll_unless_she_keeps(body, plan, spoken=None):
    """The tools called a roll for the player's act (offers roll). Her letter on its flag decides:
    "Call it" keeps the roll; any other answer means no roll, and what happens is hers to say.
    Left unanswered, her own words decide (the text is the game): if she told the player to roll,
    the roll stands; if not, there is none. ``spoken`` None: her words are not in yet, so an
    unanswered flag waits for them."""
    if not ((body.get('acts') or {}).get('roll')) or (plan or {}).get('ask_player') or body.get('no_roll') or \
            body.get('go'):
        # (her go already replaced the turn with the move she named: no roll is part of it)
        return body
    chosen = kit_flags.apply(dict(plan or {}), kit_flags.build(body.get('acts')))
    if kit_flags.keeps_roll(chosen):
        return body
    unanswered = any(item.get('about') == 'roll' and item.get('pick') is None for item in chosen)
    # Her words call the roll when they tell the tools' sentence that calls it ("Roll Perception."),
    # whatever she made of the rest of their line ("They speak to the room.").
    calls = ' '.join(part for part in _SENTENCE_END.split(body.get('public_event') or '')
                     if re.search(r'\broll\b', part, re.I)) or body.get('public_event') or ''
    if unanswered and (spoken is None or not untold_sentences(spoken, calls)):
        return body
    event = {'type': 'beat', 'tags': ['no_roll'],
             'evidence': 'Player declared: %s. Resolution: the tools called a roll; Kit ruled without it.'
                         % str(body.get('action') or '')[:300]}
    return {**body, 'events': [event], 'kind': 'kit_ruling', 'public_event': act_event(body.get('action') or ''),
            'no_roll': True}


def _declare_existing(runtime, adjudicator, body, plan):
    """``body`` plus the engine's outcome of the acts Kit declared (runtime/kit_acts.py): the
    handled feature's line, what it holds, the trigger it sets off; the downed PC's foes'
    turns on her call. Resolved on the state after this turn's adjudicated events, with this
    adjudicator's dice. Every host path (bridge one-pass, staged, API) goes through here."""
    kit_flags.apply(plan, kit_flags.build(body.get('acts')))  # the same in place; a no-op the second time
    acts = kit_acts.check(plan, body)
    body = _stays_if_she_says(body, plan)
    body = _roll_if_she_says(body, plan)
    body = _no_roll_unless_she_keeps(body, plan)
    # E6: a truth an actor who knows it tells this turn is not "still hidden" in the performance.
    told = kit_claims.told_truths(plan.get('claims'), body.get('claims_here'), runtime.source())
    if told:
        claims = runtime.source().get('claims') or {}
        body = {**body, 'told_facts': [claims[key]['fact'] for key in told if claims[key].get('fact')]}
    revision, shown_to_her = runtime.load()
    after = runtime.preview_state(revision, body['events'])
    seen = []
    if plan.get('reveals'):
        # A hidden creature her reveal brings into view (by its card handle) is seen in her telling.
        from . import kit_secrets
        seen = kit_secrets.creatures_seen(runtime.source(), shown_to_her, after, plan['reveals'])
        if seen:
            after = runtime.preview_state(revision, list(body['events']) + seen)
    if plan.get('reveals') and runtime.source().get('_module_map'):
        # Her own reveal this turn: what it uncovers is hers to say in the same telling
        # (Book A table test: a passed roll's find was refused as hidden in its own turn).
        from . import kit_secrets
        revealed = kit_secrets.facts_revealed(runtime.source(), after, plan['reveals'])
        if revealed:
            body = {**body, 'told_facts': list(body.get('told_facts') or ()) + revealed}
    sealed = {} if (acts or {}).get('handles') else sealed_terms(runtime.source(), after)
    arrival = arrival_preview(runtime, revision, body['events'])
    if arrival:
        # Arriving in another room file: what is still hidden or sealed there is guarded too,
        # and its literal and paraphrase leak guards (guard_context).
        sealed = {**sealed, **({} if (acts or {}).get('handles') else sealed_terms(*arrival))}
        body = {**body, 'arrival_guards': arrival_leak_guards(arrival)}
    _, before = runtime.load()
    looked = threshold_look(runtime.source(), before, body.get('events'))
    if looked:
        body = {**body, 'threshold_hidden': threshold_hidden_words(runtime.source(), after, looked, body)}
    if not acts or not isinstance(adjudicator, RoomAdjudicator):
        return {**body, 'hidden_actors': hidden_actor_words(runtime.source(), after, body) +
                (hidden_actor_words(*arrival, body) if arrival else []),
                'hidden_facts': hidden_fact_words(runtime.source(), after, body) +
                (hidden_fact_words(*arrival, body) if arrival else []),
                **({'sealed': sealed} if sealed else {})}
    adjudicator.mount(runtime.source())
    ended = []
    if acts.get('go') and acts.get('fight_over'):
        # The fight ended in her story and he moves on in the same turn: the fight closes first,
        # then the move she named, on the state after it.
        revision, before = runtime.load()
        ended = list(adjudicator.declared_fight_over(acts['fight_over'], body['action'], revision, before).events)
        acts = {field: value for field, value in acts.items() if field != 'fight_over'}
    if acts.get('go'):
        # Kit named the exit (kit_acts go): unless the engine's own read already took it, the move
        # replaces that read, on the state before this turn (docs/rebuild/KIT_NAMES_THE_MOVE.md).
        went = next((e.get('exit') for e in body['events'] if e.get('type') == 'move'), None)
        if went == acts['go'].get('exit') and acts['go'].get('into') is True:
            # the engine read the same way; Kit's words say where he stops (inside, not the doorstep)
            body = {**body, 'events': [{**e, 'into': True} if e.get('type') == 'move' else e
                                       for e in body['events']]}
            revision, _ = runtime.load()
            arrival = arrival_preview(runtime, revision, body['events'])
            if arrival:
                sealed = {**sealed, **({} if acts.get('handles') else sealed_terms(*arrival))}
                body = {**body, 'arrival_guards': arrival_leak_guards(arrival)}
        if ended or acts['go'].get('to') or went != acts['go']['exit']:
            revision, before = runtime.load()
            if ended:
                before = runtime.preview_state(revision, ended)
            moved = adjudicator.resolve(body['action'], revision, before, choice={'go': acts['go']})
            # The move she named replaces what the turn held, a no-roll beat included ("no roll needed,
            # and they go on" is one ruling): the beat's marker goes with it. A purchased book,
            # 2026-12-30: both together were refused at commit as a changed event six times running.
            body = {**{key: value for key, value in body.items() if key not in ('no_roll', 'stays')},
                    'events': ended + list(moved.events), 'public_event': moved.public_event,
                    'kind': moved.kind}
            # Where he lands now decides what is still hidden or sealed (and in another room file,
            # that room's own guards), not the read it replaced.
            after = runtime.preview_state(revision, body['events'])
            sealed = {} if acts.get('handles') else sealed_terms(runtime.source(), after)
            arrival = arrival_preview(runtime, revision, body['events'])
            if arrival:
                sealed = {**sealed, **({} if acts.get('handles') else sealed_terms(*arrival))}
                body = {**body, 'arrival_guards': arrival_leak_guards(arrival)}
            else:
                body = {key: value for key, value in body.items() if key != 'arrival_guards'}
        walked = next((e.get('exit') for e in body['events'] if e.get('type') == 'move'), None)
        body = {**body, 'go': {**acts['go'], **({'exit': walked} if acts['go'].get('to') else {})}}
        acts = {field: value for field, value in acts.items() if field != 'go'}
        after = runtime.preview_state(revision, body['events'])
        if not acts:
            arrival = arrival_preview(runtime, revision, body['events'])
            return {**body, 'hidden_actors': hidden_actor_words(runtime.source(), after, body) +
                    (hidden_actor_words(*arrival, body) if arrival else []),
                    'hidden_facts': hidden_fact_words(runtime.source(), after, body) +
                    (hidden_fact_words(*arrival, body) if arrival else []),
                    **({'sealed': sealed} if sealed else {})}
    if acts.get('combat_acts'):
        # Kit declared the turn's combat acts: they replace the engine's read of the words, on
        # the state before this turn, entry by entry (runtime/kit_combat_acts.py).
        # A ruling she declared, or an Avrae ask, raises PendingRuling: nothing in the message
        # commits, not even a beat. The bridge drops the staged turn and holds the input as main's
        # prepare would (KitChatBridge._declared); the API path raises it as prepare_turn does.
        revision, before = runtime.load()
        fought = adjudicator.resolve(body['action'], revision, before, choice={'combat_acts': plan['combat_acts']})
        body = {**body, 'events': list(fought.events), 'public_event': fought.public_event,
                'kind': fought.kind, 'combat_acts': acts['combat_acts']}
        acts = {field: value for field, value in acts.items() if field != 'combat_acts'}
        after = runtime.preview_state(revision, body['events'])
        if not acts:
            return {**body, 'hidden_actors': hidden_actor_words(runtime.source(), after, body),
                    **({'sealed': sealed} if sealed else {})}
    result = adjudicator.declared_acts(acts, body['action'], revision, after)
    final = runtime.preview_state(revision, list(body['events']) + list(result.events) + seen)
    shown = {field: ({k: v for k, v in value.items() if v} if field == 'handles' else
                     {'why': value['why']} if field == 'fight_over' else {'act': value['act']})
             for field, value in acts.items()}
    return {**body, 'hidden_actors': hidden_actor_words(runtime.source(), final, body),
            'hidden_facts': hidden_fact_words(runtime.source(), final, body),
            'declared': {'acts': shown, 'events': list(result.events), 'public': result.public_event,
                         'kind': result.kind, 'handoff': result.handoff}}


def declare(runtime, adjudicator, body, plan):
    body = _declare_existing(runtime, adjudicator, body, plan)
    body = _hidden_fact_secrets(runtime, body)
    result = kit_world_response.apply(runtime, adjudicator, body, plan)
    if result is not body:
        revision, _ = runtime.load()
        after = runtime.preview_state(revision, list(result['events']) + result['declared']['events'])
        result = {**result, 'hidden_actors': hidden_actor_words(runtime.source(), after, result),
                  'hidden_facts': hidden_fact_words(runtime.source(), after, result)}
    return result


# B-triple-prime (#97 review at 304ef62): a positive, state-based guard. A watched feature whose
# trigger has not fired is sealed. On a turn where nothing fired, the performance may not show
# what is behind it (its interior or contents terms, from the room) or say it is open, off,
# back, removed, gone or on the floor; a small movement check covers clauses about the feature
# itself. Nothing else in the room is constrained (a pack opens, a flame shifts).
INTERIOR_DEFAULTS = ('inside', 'interior', 'within', 'inner', 'innards')
# State predicates on the feature, never bare words (#97 review at fc85f26): "the lid is now
# off", "has been pushed back", "lies aside"; not "sits back against the wall" or "stands apart".
_COPULA = r"(?:is|are|was|were|lies|lie|lay|rests|sits|stands|hangs|now|has been|have been|had been|comes|came|goes|went)"
_DISPLACED = r"(?:pushed|thrown|slid|pulled|swung|rolled|drawn|levered|pried|prised|shoved|heaved|lifted|knocked|tipped|eased|dragged|ripped|torn|wrenched|kicked)"
OPEN_STATE = _lazy.regex(r"\b" + _COPULA + r"\s+(?:\w+\s+){0,2}?(?:open|opened|off|aside|ajar|removed|gone|in two|broken open|"
                        r"split open|cracked open|unsealed)\b"
                        r"|\b" + _DISPLACED + r"\s+(?:\w+\s+){0,1}?(?:back|off|aside|open|away|up|clear|free|loose)\b"
                        r"|\b(?:open|off|aside|ajar|in two)\s+now\b|\bnow\s+(?:open|off|aside|ajar|gone)\b")
# A part lying on the floor is off the feature ("the lid lies on the floor"); the feature itself
# resting on the floor is just where it stands.
# Coming away from the feature ("the lid comes away in your hands", "comes free").
COMES_AWAY = _lazy.regex(r"\b(?:comes?|came|coming|pulls?|pulled|breaks?|broke)\s+(?:\w+\s+)?(?:away|free|loose|off)\b")
# Wear and damage (#97 review at eb0f643): "faces worn off", "chipped off at one corner", "the
# gilt has flaked off". Pure wear is always description; breakage ("broken off", "knocked
# off") is description only when what broke is not the feature or its part itself (a
# possessive, "its", or another subject), so "the lid is knocked off" still counts.
_WEAR = (r"worn|wearing|chipped|chipping|flaked|flaking|weathered|eroded|rubbed|peeled|peeling|crumbled|"
         r"crumbling|rotted|rotting|rusted|scoured|faded|scraped|scratched|pitted|corroded|stripped|gnawed")
_DAMAGE = r"broken|knocked|snapped|smashed|cracked|hacked|pried|prised|chiselled|chiseled|struck|sheared"
_WEAR_OFF = _lazy.regex(r"\b(" + _WEAR + r")\s+(?:\w+\s+)?(?:off|away|back)\b")
_DAMAGE_OFF = _lazy.regex(r"\b(" + _DAMAGE + r")\s+(?:\w+\s+)?(?:off|away)\b")
PART_DOWN = _lazy.regex(r"\b" + _COPULA + r"\s+(?:\w+\s+){0,3}?(?:on|at|across)\s+(?:the|your|his|her)\s+(?:floor|ground|flagstones|feet)\b")
FEATURE_MOVES = _lazy.regex(r"\b(?:shift|slid|slide|grind|budg|swing|swung|tilt|tip|lift|rais|rise|rose|crack|"
                           r"creak|groan|scrap|grat|rasp|yield|give|gave|loosen|lurch|swiv|gap)\w*\b")
NOT_MOVING = _lazy.regex(r"\b(?:not|never|no|nothing|none|won't|wont|cannot|can't|refuses?|fails?|"
                        r"holds? fast|stays? put|unmoved|stuck|still)\b|n't\b")
CLAUSE = _lazy.regex(r"[.!?;:,\n\u2014\u2013]+|\s+(?:but|and|yet|while|then|though|although|until|as)\s+|\s+-+\s+")
# Kit narrates in English: a segment of four or more words with none of these is not English.
ENGLISH = _lazy.regex(r"\b(?:the|a|an|and|of|to|is|are|you|your|it|its|in|on|at|with|from|he|she|they|"
                     r"his|her|their|this|that|not|but|for|as|by|into|there|here|no)\b")
_GENERIC_INSIDE = _lazy.regex(r"\b(?:interior|inner|innards)\b|\b(?:inside|within)\b(?!\s+(?:the|a|an|your|his|her|"
                             r"their|its|my|our|reach|earshot|sight|range|view|you|him|me|them|us|yourself|himself|"
                             r"herself|myself|themselves)\b)")
# The PC's (or someone's) own movement: "you duck inside", "he steps within".
_GOING_INSIDE = _lazy.regex(r"\b(?:you|i|he|she|they|we)\s+(?:\w+ly\s+)?(?:duck|ducks|step|steps|go|goes|slip|slips|move|"
                           r"moves|walk|walks|head|heads|crawl|crawls|climb|climbs|hurry|hurries|edge|edges|come|comes|"
                           r"stay|stays|wait|waits|run|runs|squeeze|squeezes|back|backs)\s+(?:back\s+)?(?:inside|within)\b")
# "it" names the feature only with a movement or state predicate right after it ("it slides",
# "it is now off"), never as a dummy subject ("it is dark back here", "it has been a long night").
_IT_MOVES = _lazy.regex(r"^it\s+(?:(?:slowly|suddenly|finally|then|now|just)\s+)?(?:shift|slid|slide|grind|budg|swing|swung|"
                       r"tilt|tip|lift|rise|rose|crack|creak|groan|scrap|grat|rasp|yield|give|gave|loosen|lurch|swiv|"
                       r"come|came|mov|open|fall|fell|drop)\w*\b")


def sealed_terms(source, state):
    """{feature: {'names', 'interior', 'contents'}} for each watched, found feature in the PC's
    area whose trigger has not fired. Interior and contents come from the room
    (handling.interior / handling.contents), defaulting to the generic inside words, what it
    holds, and the hidden actors its trigger wakes."""
    if not source:
        return {}
    facts = source.get('facts') or {}
    spec_actors = source.get('actors') or {}
    # A trigger may name actors the PC already sees (a cart that wakes the thugs standing by it,
    # #246): only the unperceived ones are behind the seal, and a word a seen actor's name uses
    # is never sealed, so the PC can still address and see them.
    merged = {key: {**(spec_actors.get(key) or {}), **actor}
              for key, actor in (state.get('actors') or {}).items() if isinstance(actor, dict)}
    seen_words = {w for actor in merged.values()
                  if actor.get('status') not in state_context.GONE_STATUSES and not state_context.unperceived(actor)
                  for w in _word_list(actor.get('name') or '')}
    out = {}
    for feature, info in kit_triggers.disturb_targets(source, state).items():
        handling = (facts.get(feature) or {}).get('handling') or {}
        contents = [str(w).casefold() for w in handling.get('contents') or ()]
        held = handling.get('holds')
        if held:
            contents += [str(n).casefold() for n in ((facts.get(held) or {}).get('handling') or {}).get('nouns') or ()]
        for trigger in kit_triggers.pending(source, state):
            if trigger['on'].get('disturb') == feature:
                for key in trigger['actors']:
                    actor = merged.get(key) or spec_actors.get(key) or {}
                    if not state_context.unperceived(actor):
                        continue
                    contents += [w for w in _word_list(actor.get('name') or '')
                                 if len(w) > 3 and w not in _HIDDEN_STOP and w not in seen_words]
        names = sorted({feature.casefold(), *[w for w in info.get('words') or () if w not in contents]})
        out[feature] = {'names': names, 'parts': list(info.get('parts') or ()),
                        'interior': list(INTERIOR_DEFAULTS) + [str(w).casefold() for w in handling.get('interior') or ()],
                        'contents': sorted(set(contents))}
    return out


def _has(words, text):
    return any(re.search(r'\b' + re.escape(w) + r'(?:s|es)?\b', text) for w in words)


_POSSESSED = _lazy.regex(r"^(?:the\s+|a\s+)?(?:(its|their)|([a-z][a-z-]*)'s)\s+([a-z][a-z-]*)(?:\s+([a-z][a-z-]*))?")


def _subject_is_feature(clause, terms):
    """The clause's subject is the sealed feature or a part of it: 'the lid', 'its lid', 'the
    sarcophagus's lid', 'the lid's handle'; not 'the knight's nose' or 'the lid's carvings'."""
    own = list(terms['names']) + list(terms.get('parts') or ())
    owned = _POSSESSED.match(clause)
    if owned:
        owner = owned.group(1) or owned.group(2)
        noun = owned.group(3) if _has(own, owned.group(3)) else (owned.group(4) or '')  # 'its stone lid'
        return _has(own, noun) and (owner in ('its', 'their') or _has(own, owner))
    return _has(own, ' '.join(_word_list(clause)[:3]))


_FRAGMENT_FILLER = frozenset('open opens opened aside ajar off gap gone then and a an now still wide half already '
                             'just stone slowly suddenly'.split())


def _own_subject(clause, terms):
    """A short clause whose first word is a noun of its own that is not the sealed feature or a
    part of it ('jaws open' on carved serpents): it describes something else, not the seal
    breaking (W1 audit, carcass turn 2)."""
    words = _word_list(clause)
    if not words or words[0] in _FRAGMENT_FILLER:
        return False
    own = list(terms.get('names') or ()) + list(terms.get('parts') or ())
    return not _has(own, words[0])


def check_sealed(spoken, sealed):
    """HARD: on a no-fire turn nothing shows a sealed feature open or moved, or what is behind it.
    Per clause; a negation excuses only its own clause."""
    if not sealed:
        return
    for segment in (spoken or '').splitlines():
        segment = re.sub(r"^[a-z][a-z '-]{0,40}:\s*", '', segment.casefold())
        if len(_word_list(segment)) >= 4 and not ENGLISH.search(segment):
            exc = InvalidChange('Kit narrates in English. Say it again in English.')
            exc.kinds = {'mechanics'}
            raise exc
        for clause in CLAUSE.split(segment):
            clause = clause.strip()
            if not clause:
                continue
            for feature, terms in sealed.items():
                own = [w for w in terms['interior'] if w not in INTERIOR_DEFAULTS]
                generic = _GENERIC_INSIDE.search(clause) and not _GOING_INSIDE.search(clause)
                if _has(terms['contents'], clause) or _has(own, clause) or generic:
                    exc = InvalidChange(f'The {feature} is still sealed: nothing behind it is seen until a declaration '
                                        f'fires it ("{clause[:60]}"). Narrate it closed (handles.reason).')
                    exc.kinds = {'secrecy'}
                    raise exc
                if NOT_MOVING.search(re.sub(r"\b(away|off)\s+to\s+nothing\b", r"\1 to dust", clause)):
                    continue  # 'rusted away to nothing' is removal, not a negation
                clause = re.sub(r"\b(away|off)\s+to\s+nothing\b", r"\1 to dust", clause)
                itself = _subject_is_feature(clause, terms)
                # Worn down to a remnant ('rusted away to stubs') is still there; worn off is not.
                worn_off = itself and any(m and not re.match(r"\s+to\b(?!\s+(?:nothing|dust|ash|ashes|powder)\b)", clause[m.end():])
                                          for m in (_WEAR_OFF.search(clause), _DAMAGE_OFF.search(clause)))
                if not itself:
                    # Wear and breakage are description only when what wore or broke is not the
                    # feature or its part ("the knight's nose is broken off", "the lid's carvings
                    # crumbled away"); "the lid is stripped off", "its lid is pried off" count.
                    clause = _DAMAGE_OFF.sub(r'\1', _WEAR_OFF.sub(r'\1', clause))
                # Subject only: the clause opens on the feature or a part of it (its first three
                # words), or on an "it" with a movement predicate. Bare mentions never count.
                head = ' '.join(_word_list(clause)[:3])
                named = _has(terms['names'], head)
                part = _has(terms.get('parts') or (), head)
                it = _IT_MOVES.match(clause) or re.match(r"^it\b(?!s)", clause) and OPEN_STATE.search(clause)
                # A subjectless fragment ("Then: aside.", "A gap now.", "Open stone.") carries the
                # last subject: an open-state word in it is the seal breaking.
                fragment = len(_word_list(clause)) <= 3 and not re.match(r"^(?:you|your|i|he|she|they|it|its|a rat|the)\b", clause) \
                    and re.search(r"\b(?:open|aside|ajar|off|gap|gone)\b", clause) \
                    and not _own_subject(clause, terms) or \
                    re.match(r"^(?:then\s+|and\s+)?(?:aside|open|ajar|a gap)\b", clause)
                moved = named and (OPEN_STATE.search(clause) or COMES_AWAY.search(clause) or
                                   re.search(r"\b(?:aside|ajar)\b", clause) or
                                   FEATURE_MOVES.search(clause) and
                                   not re.search(r"\b(?:worn|carved|cracked with age|chipped)\b", clause)) or \
                    part and PART_DOWN.search(clause)
                moved = moved or itself and (OPEN_STATE.search(clause) or COMES_AWAY.search(clause))
                if moved or it or fragment or worn_off:
                    exc = InvalidChange(f'Nothing here moved: the {feature} is still sealed, but the performance shows '
                                        f'it moving or opening ("{clause[:60]}"). If their hands move it, declare handles '
                                        '{target, act}; if not, narrate handles.reason (it will not budge).')
                    exc.kinds = {'mechanics'}
                    raise exc


def check_unmoved(spoken, words):
    """check_sealed for a bare word list ("it" is always covered)."""
    if words:
        check_sealed(spoken, {'feature': {'names': [w for w in words if w != 'it'], 'interior': [], 'contents': []}})


def feature_state_view(source, state):
    """Private backstop: each sealed feature said plainly in every packet, so a slip is
    corrected next turn instead of becoming canon."""
    return {feature: 'sealed: closed and unmoved; nothing inside has been seen'
            for feature in sealed_terms(source, state)}


_HIDDEN_STOP = frozenset('''a an the of and or to in on at by for from with into onto out over under up down off
its it his her their them they he she you your is are was were be been as that this these those then than
some something someone one two three there here very all any each both just still not no only own so
too inside outside through across around toward towards behind beside above below upon while'''.split())


def _word_list(text):
    return re.findall(r"[a-z][a-z'-]*", (text or '').casefold())


def hidden_actor_words(source, state, body=None):
    """What would name or describe a creature still hidden once this turn lands: each hidden
    actor's head noun (its name's last word, its SRD creature's, its id's), and the three-word
    runs of its trigger's reveal line with two or more content words. Words the player can
    already see (the public view) or said himself do not count. [] when nothing is hidden."""
    if not source:
        return []
    seen = ' '.join(_word_list(json.dumps((body or {}).get('public_view') or {})) +
                    _word_list((body or {}).get('action') or ''))
    nouns, runs = set(), set()
    for proposal in (source.get('_proposed_actors') or {}).values():
        name = ((proposal.get('reading') or {}).get('source_name') or
                (proposal.get('reading') or {}).get('name') or '')
        words = [w for w in _word_list(name) if w not in _HIDDEN_STOP and len(w) > 2]
        if words:
            nouns.add(words[-1])
    for key, actor in (state.get('actors') or {}).items():
        spec = ((source.get('actors') or {}).get(key) or {})
        if not state_context.unperceived({**spec, **actor}):
            continue
        names = [spec.get('name') or actor.get('name') or '', str((spec.get('stat_block') or {}).get('srd') or ''),
                 ' '.join(part for part in key.split('_') if len(part) > 2)]
        for name in names:
            words = [w for w in _word_list(name) if w not in _HIDDEN_STOP and len(w) > 2]
            if words:
                nouns.add(words[-1])
        for trigger in source.get('triggers') or ():
            if key in (trigger.get('actors') or ()) and trigger.get('reveal'):
                words = _word_list(trigger['reveal'])
                for i in range(len(words) - 2):
                    run = words[i:i + 3]
                    if sum(w not in _HIDDEN_STOP for w in run) >= 2:
                        runs.add(' '.join(run))
    nouns = {n for n in nouns if not re.search(r'\b' + re.escape(n) + r'(?:s|es)?\b', seen)}
    runs = {r for r in runs if r not in seen}
    return sorted(nouns) + sorted(runs)


def _proper_name_words(name, creature=''):
    """The words of a personal name ("Vex", "Orrin Tallow"), which no look through a way shows, as
    opposed to a descriptive label ("Watch warden": a capitalised first word, then lowercase words)
    or a bare creature name (its stat block's own creature: "Bandit" for an SRD bandit)."""
    words = re.findall(r"[A-Za-z][A-Za-z'-]+", str(name or ''))
    if len(words) > 1 and words[0][0].isupper() and all(w[0].islower() for w in words[1:]):
        return set()
    kind = set(_word_list(creature))
    return {w.casefold() for w in words
            if w[0].isupper() and w.casefold() not in _HIDDEN_STOP and len(w) > 2 and w.casefold() not in kind}


def _runs(text):
    """Pairs of content words and three-word runs with two or more: what describes a thing."""
    words = _word_list(text)
    out = set()
    for i in range(len(words)):
        pair, three = words[i:i + 2], words[i:i + 3]
        if len(pair) == 2 and all(w not in _HIDDEN_STOP and len(w) > 2 for w in pair):
            out.add(' '.join(pair))
        if len(three) == 3 and sum(w not in _HIDDEN_STOP and len(w) > 2 for w in three) >= 2:
            out.add(' '.join(three))
    return out


def threshold_look(source, before, events):
    """The exit a look or listen this turn went through (its beat, or the check called on it)."""
    looked = threshold_exit(events)
    if looked is None and any(e.get('type') == 'pending_check' and e.get('check') is None for e in events or ()):
        looked = ((before or {}).get('pending_check') or {}).get('threshold')
    return looked


def threshold_hidden_words(source, state, exit_key, body=None):
    """What would show the inside of the area through ``exit_key`` on a look or listen from here
    (tease-only, kit_brief.THRESHOLD_RULE; Nagatha's clean-host review 8c). For that area:
    always hidden: each live actor's secrets, motive, knowledge, dm_identity and personal name; the
    name, truth and subject words of each claim rooted there that is hidden and not yet learned; each
    fact there not visible and not found. Hidden on a plain look too, but shown when the held
    description is delivered on the check called on the look: who is there (name head noun, stat
    block creature, id) and the visible facts there. Words the tease, what is heard, the public view
    or the player's own words give do not count. [] when the turn is no threshold look."""
    source, state, body = source or {}, state or {}, body or {}
    edge = (source.get('exits') or {}).get(exit_key) or {}
    here = state.get('area')
    if not exit_key or here not in edge.get('areas', ()):
        return []
    other = next((a for a in edge['areas'] if a != here), None)
    if other is None:
        return []
    view = kit_brief.threshold_view(source, state, exit_key) or {}
    shown_text = ' '.join([view.get('tease') or '', view.get('label') or '',
                           ' '.join(h.get('heard') or '' for h in view.get('heard') or ()),
                           json.dumps(body.get('public_view') or {}), body.get('action') or ''])
    seen = ' '.join(_word_list(shown_text))
    held = bool(body.get('held_description'))
    words, runs = set(), set()
    live = state.get('actors') or {}
    inside = []
    for key, spec in (source.get('actors') or {}).items():
        actor = {**(spec or {}), **(live.get(key) or {})}
        if actor.get('location') != other or actor.get('status') in ('dead', 'fled', 'destroyed'):
            continue
        inside.append(key)
        creature = str((actor.get('stat_block') or {}).get('srd') or '')
        for text in list(actor.get('secrets') or ()) + list(actor.get('knowledge') or ()) + \
                [actor.get('motive') or '', actor.get('dm_identity') or '']:
            runs |= _runs(text)
        names = {(spec or {}).get('name') or '', (live.get(key) or {}).get('name') or ''} - {''}
        for name in names:  # the room's name and the live one (both, when a turn renamed)
            words |= _proper_name_words(name, creature)
        if not held:
            for name in (*names, creature, ' '.join(p for p in key.split('_') if len(p) > 2)):
                found = [w for w in _word_list(name) if w not in _HIDDEN_STOP and len(w) > 2]
                if found:
                    words.add(found[-1])
    learned = set(state.get('known_facts') or ()) | set((state.get('claims') or {}).get('learned') or ())
    established = kit_claims.established_claims(state)
    facts = source.get('facts') or {}
    for cid, claim in (source.get('claims') or {}).items():
        if not isinstance(claim, dict) or claim.get('exposure') != 'hidden' or cid in learned or \
                str(claim.get('about') or '').strip().casefold() in established:
            continue
        roots = list(claim.get('roots') or ()) + [f'actor:{h}' for h in claim.get('holders') or ()]
        there = any(r.startswith('actor:') and r[6:] in inside or
                    (facts.get(r[5:] if r.startswith('fact:') else r) or {}).get('area') == other for r in roots)
        if not there:
            continue
        runs |= _runs(claim.get('truth') or '')
        words |= {w for w in _word_list(' '.join(claim.get('subject_words') or ())) if w not in _HIDDEN_STOP}
        about = str(claim.get('about') or '')
        if about.startswith('actor:') and about.endswith('/name'):
            name = ((source.get('actors') or {}).get(about[6:-5]) or {}).get('name')
            words |= {w for w in _word_list(name) if w not in _HIDDEN_STOP and len(w) > 2}
    for key, fact in facts.items():
        if not isinstance(fact, dict) or fact.get('area') != other:
            continue
        if not fact.get('visible') and key not in learned:
            runs |= _runs(fact.get('text') or '')
            runs |= _runs((fact.get('magic_objects') or {}).get('what') or '')
        elif not held:
            runs |= _runs(fact.get('text') or '')
    words = {w for w in words if not re.search(r'\b' + re.escape(w) + r'(?:s|es)?\b', seen)}
    runs = {r for r in runs if r not in seen}
    return sorted(words) + sorted(runs)


def check_threshold_contents(spoken, words):
    """HARD (secrecy): a look or listen through a threshold shows only the tease, what is heard and
    what the PC already perceives, never who or what is inside or what they hide."""
    if not words:
        return
    text = ' '.join(_word_list(spoken))
    for word in words:
        if ' ' in word and word in text or ' ' not in word and re.search(
                r'\b' + re.escape(word) + r'(?:s|es)?\b', text):
            raise InvalidChange('Threshold look: the performance shows what lies inside the next area '
                                f'("{word}"). Through a threshold, describe only the tease, what is heard, '
                                'and what the PC already perceives.')


def _hidden_fact_secrets(runtime, body):
    """{run: secret id} for the hidden-fact runs that belong to a secret, so a refusal can name it."""
    source = runtime.source()
    runs = body.get('hidden_facts')
    if not runs or not source or not source.get('_module_map'):
        return body
    from . import kit_secrets
    owners = kit_secrets.fact_owners(source)
    if not owners:
        return body
    facts = source.get('facts') or {}
    out = {}
    for fact_id, secret in owners.items():
        fact = facts.get(fact_id) or {}
        words = _word_list(fact.get('text'))
        for i in range(len(words) - 2):
            run = ' '.join(words[i:i + 3])
            if run in runs:
                out.setdefault(run, secret)
    return {**body, 'hidden_fact_secrets': out} if out else body


def hidden_fact_words(source, state, body=None):
    """The three-content-word runs of every fact here still hidden once
    this turn lands: its text and its magic object's description. Runs the player can see
    (public view, a visible or found fact) or said himself do not count (pr150d T15: Kit
    narrated the bed's unfound potion into the PC's hands and nothing caught it)."""
    if not source:
        return []
    facts = source.get('facts') or {}
    known = set(state.get('known_facts') or ()) | set((body or {}).get('told_facts') or ())
    shown = [json.dumps((body or {}).get('public_view') or {}), (body or {}).get('action') or '']
    shown += [str(f.get('text') or '') for k, f in facts.items() if isinstance(f, dict) and (f.get('visible') or k in known)]
    seen = ' '.join(' '.join(_word_list(text)) for text in shown)
    own = ' | '.join(' '.join(_word_list(text)) for text in speakable_texts(source, state))
    runs = set()
    for key, fact in facts.items():
        if not isinstance(fact, dict) or fact.get('visible') or key in known or fact.get('area') != state.get('area'):
            continue
        for text in (fact.get('text'), (fact.get('magic_objects') or {}).get('what')):
            words = _word_list(text)
            for i in range(len(words) - 2):
                run = words[i:i + 3]
                if all(w not in _HIDDEN_STOP and len(w) > 2 for w in run):
                    runs.add(' '.join(run))
    return sorted(r for r in runs if r not in seen and r not in own)


def speakable_texts(source, state):
    """What a person standing here in plain view may say out loud: their own want and current
    goal, what they openly know, and the hook they raise (Module Map wants, goal_now, non-hidden
    clue truths, hooks). A hidden DM sentence that states the same thing is not a secret from
    them. Their secrets stay fenced (W1-BASELINE t03/t06: her own quest was refused as hidden)."""
    if not source:
        return []
    live = state.get('actors') or {}
    here = state.get('area')
    texts = []
    present = set()
    for key, spec in (source.get('actors') or {}).items():
        actor = dict(spec or {}, **(live.get(key) or {}))
        if actor.get('location') != here or actor.get('status') in ('dead', 'fled', 'destroyed', 'hidden') or \
                actor.get('visible') is False:
            continue
        present.add(key)
        texts += [actor.get('motive') or '', actor.get('immediate_goal') or '']
        texts += [str(item) for item in actor.get('knowledge') or ()]
    for scene in (source.get('story') or {}).values():
        for hook in (scene or {}).get('hooks') or () if isinstance(scene, dict) else ():
            if isinstance(hook, dict) and hook.get('by') in present:
                texts.append(str(hook.get('text') or ''))
    return [t for t in texts if t]


def check_hidden_facts(spoken, runs, owners=None):
    """HARD (secrecy, pr150d T15): no performance describes a fact still hidden after this
    turn. A found thing comes out through the engine (a passed check, declared handles, her
    reveal), which marks it revealed, so state and story agree. When the fact belongs to a
    secret, the refusal names it and how to reveal it (Book A table test)."""
    text = ' '.join(_word_list(spoken))
    for run in runs or ():
        if run in text:
            secret = (owners or {}).get(run)
            how = (f' This is the secret "{secret}". If the player earned it this turn (a passed roll, a careful '
                   f'search, something the fiction gives them), say so in your decision: reveals [{{"secret": '
                   f'"{secret}", "how": "judged", "why": "<what earned it>"}}]; or let a roll find it with '
                   f'roll_call.secret "{secret}".') if secret else ''
            raise InvalidChange(f'The performance describes something still hidden (not found yet; your words: "{run}"). Only what '
                                'the player can perceive: if the PC finds it, it comes out through a passed check, '
                                'declared handles or your reveal, and the engine marks it found.' + how)


def check_hidden_actors(spoken, words):
    """HARD (#97 review B): no performance names or describes a creature that is still hidden
    after this turn. Only a declared act that sets its trigger off brings it out."""
    if not words:
        return
    text = ' '.join(_word_list(spoken))
    for word in words:
        if ' ' in word and word in text or ' ' not in word and re.search(
                r'\b' + re.escape(word) + r'(?:s|es)?\b', text):
            raise InvalidChange(f'The performance shows a creature that is still hidden (your words: "{word}"). Only what the '
                                'player can perceive: if the PC sets something off, declare handles and the '
                                "engine's outcome brings it out.")


def check_secrecy_and_agency_first(body, speech, guards):
    """The secrecy and agency validators, run before any style or structural check (Nagatha's
    79196b5 review): a narration that leaks or acts for the player is rejected as such even when
    its shape or style also fails, and the retry names the right failure. Reads whatever segments are
    well formed; the full checks follow in check_speech and checked_record."""
    segments = [segment for segment in ((speech or {}).get('segments') or [] if isinstance(speech, dict) else [])
                if isinstance(segment, dict) and isinstance(segment.get('speaker'), str) and
                isinstance(segment.get('text'), str) and segment['text'].strip()]
    if not segments:
        return
    view, action = body.get('public_view') or {}, body.get('action')
    spoken = '\n'.join(f"{segment['speaker']}: {segment['text'].strip()}" for segment in segments)
    problems, kinds = [], set()

    def run(check, *args, **kwargs):
        try:
            check(*args, **kwargs)
        except InvalidChange as exc:
            problems.append(str(exc))
            kinds.update(getattr(exc, 'kinds', None) or {validator_kind(check)})
    run(check_public_content, spoken, view, action, phrases=guards.get('leak_phrases'))
    for segment in segments:
        run(kit_guards.check_paraphrased_leaks, segment['text'], view, action,
            guards.get('leak_sets', ()), labels=guards.get('labels', ()))
    run(kit_guards.check_player_agency, segments)
    run(kit_guards.check_player_identity, segments, view.get('your_character'))
    run(check_hidden_actors, spoken, body.get('hidden_actors'))
    run(check_sealed, spoken, body.get('sealed'))
    if problems:
        failed = InvalidChange(all_problems(problems))
        failed.kinds = kinds
        raise failed


_SENTENCE_END = re.compile(r'(?<=[.!?])\s+')


def _sentence_key(text):
    return ' '.join(re.findall(r"[a-z0-9']+", (text or '').casefold().replace('\u2019', "'")))


def without_engine_sentences(spoken, engine_line):
    """``spoken`` (speaker-labelled lines) without any sentence the engine's line says word for word
    (Nagatha's clean-host review: "Roll initiative." twice). The engine's line stays whole; a line
    left with no words is dropped. Sentences of two or more words only; paraphrase is kept."""
    said = {_sentence_key(part) for part in _SENTENCE_END.split(engine_line or '')}
    said = {key for key in said if len(key.split()) >= 2}
    if not said:
        return spoken
    kept = []
    for line in (spoken or '').split('\n'):
        label, sep, text = line.partition(': ')
        if not sep:
            kept.append(line)
            continue
        parts = [part for part in _SENTENCE_END.split(text) if _sentence_key(part) not in said]
        if any(_sentence_key(part) for part in parts):
            kept.append(f'{label}: {" ".join(parts).strip()}')
    return '\n'.join(kept)


_TOLD_STOP = frozenset('the and you your yours with from into onto that this there their them they then '
                       'but for are was were has have had its it\'s not nor out off over upon what when '
                       'who whom which while than too very just also can could would should will '
                       'his her him she he our ours we us one'.split())
_NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen '
    'sixteen seventeen eighteen nineteen twenty'.split())}


def _told_words(text):
    words = re.findall(r"[a-z0-9']+", (text or '').casefold().replace('\u2019', "'"))
    numbers = {_NUMBER_WORDS.get(w, w) for w in words if w.isdigit() or w in _NUMBER_WORDS}
    stems = {w[:5] for w in words if len(w) >= 3 and not w.isdigit() and w not in _TOLD_STOP}
    return stems, numbers


def untold_sentences(spoken, engine_line):
    """One voice at the table: the sentences of the engine's outcome Kit has not told in her own
    words. A sentence is told when her line carries every number in it and most of its content
    words, at least half (stems, so 'hits'/'hit' and 'initiative'/'initiative!' match). Only these are still
    said in the engine's voice, as the floor; a DM reads the result off the dice and says it once."""
    hers_stems, hers_numbers = _told_words(spoken)
    untold = []
    for sentence in _SENTENCE_END.split((engine_line or '').strip()):
        if not sentence.strip():
            continue
        stems, numbers = _told_words(sentence)
        covered = len(stems & hers_stems) >= max(1, -(-len(stems) // 2)) if stems else True
        if not (covered and numbers <= hers_numbers):
            untold.append(sentence.strip())
    return ' '.join(untold)


def floor_before_call(spoken, floor, engine_line):
    """The untold part of the engine's outcome, placed so the turn still ends on the call: when
    Kit already said the engine's closing call herself ("Roll initiative."), what she left untold
    goes just before her call, not after it. Otherwise it closes the turn."""
    sentences = [part for part in _SENTENCE_END.split((engine_line or '').strip()) if part.strip()]
    call = _sentence_key(sentences[-1]) if sentences else ''
    lines = (spoken or '').split('\n')
    if call and call not in _sentence_key(floor):
        for index in range(len(lines) - 1, -1, -1):
            label, sep, text = lines[index].partition(': ')
            parts = _SENTENCE_END.split(text) if sep else []
            at = next((i for i in range(len(parts) - 1, -1, -1) if _sentence_key(parts[i]) == call), None)
            if at is None:
                continue
            before, after = ' '.join(parts[:at]).strip(), ' '.join(parts[at:]).strip()
            placed = ([f'{label}: {before}'] if before else []) + [f'Narrator: {floor}', f'{label}: {after}']
            return '\n'.join(lines[:index] + placed + lines[index + 1:])
    return (f'{spoken}\n' if spoken else '') + f'Narrator: {floor}'


class UntoldResults(InvalidChange):
    """Her lines leave out a result the player needs (a number, an outcome the dice settled).
    Never said for her (docs/rebuild/KIT_RULES_THE_TURN.md): it comes back once, as a strong
    suggestion naming what is missing; after that her own lines stand and the gap is logged."""

    def __init__(self, untold, played_out=False):
        self.untold = list(untold)
        if played_out:
            text = ('Your moves played out. What happened: "%s" The player will most likely want to hear this in your own '
                    'words (any damage or totals included; dice notation such as 2d6 is best left out). Send the turn again with the same decision and your telling of '
                    'it; the dice stay as they fell.' % ' '.join(self.untold))
        else:
            text = ('The player has not heard this yet: "%s" You will most likely want to tell them in your '
                    'own words (any damage or totals included; dice notation such as 2d6 is best left out), and send the turn again.' % ' '.join(self.untold))
        super().__init__(text)


def facts_found_by_roll(body, spoken, source):
    """The hidden facts of this place her words tell on a turn his roll passed (or she ruled his
    roll herself): a passed d20 earns what she says it finds, and the tools record it as found
    (the text is the game). Hidden creatures, sealed things and other rooms stay guarded.
    {'facts': [fact ids], 'runs': {runs she told}, 'texts': [fact texts]}.

    With no roll, a hidden fact of this place that no secret owns is hers to tell too: a book an NPC
    pulls out in front of him, a creature in view described (kf5, 2026-12-31: eight send-backs in three
    games, each a thing on stage). She is the DM; what she says he sees, he found. A fact a secret owns
    keeps its way in (a roll, her reveal) and stays guarded."""
    out = {'facts': [], 'runs': set(), 'texts': []}
    events = body.get('events') or ()
    passed = body.get('roll_answer') == 'mine' or any(
        event.get('type') == 'pending_check' and event.get('check') is None and
        (event.get('rolled') or {}).get('result') == 'pass' for event in events)
    runs = set(body.get('hidden_facts') or ())
    out['rolled'] = passed
    if not passed:
        # Only a read book knows which facts its secrets own; a hand-built room keeps every fact guarded.
        # After a failed roll, what it did not find stays hidden, owned by a secret or not.
        failed = any(event.get('type') == 'pending_check' and (event.get('rolled') or {}).get('result') == 'fail'
                     for event in events)
        on_stage = bool(source and source.get('_module_map')) and not failed
        runs = runs - set(body.get('hidden_fact_secrets') or {}) if on_stage else set()
    if not runs or not source:
        return out
    text = ' '.join(_word_list(spoken))
    for key, fact in (source.get('facts') or {}).items():
        if not isinstance(fact, dict) or fact.get('visible'):
            continue
        words = _word_list(fact.get('text'))
        told = {' '.join(words[i:i + 3]) for i in range(len(words) - 2)} & runs
        told = {run for run in told if run in text}
        if told:
            out['facts'].append(key)
            out['runs'] |= told
            out['texts'].append(str(fact.get('text') or '')[:120])
    return out


def checked_record(body, plan, speech, performance_variant, source=None, degraded=False, untold_ok=False):
    """Validate a performance. Every variant faces the same checks; the record names
    which performer instructions ran so play reviews can tell the variants apart. A
    degraded record says so and keeps the soft warnings it was accepted with. Results she
    left untold come back to her (UntoldResults); ``untold_ok`` (after her retry) commits her
    lines as said and logs the gap."""
    check_variant(performance_variant)
    ask = plan.get('ask_player')
    # An ask_player turn resolves nothing: its public event is the question, not the result.
    public_event = f"{ASKED_EVENT_PREFIX}{ask['question']}" if ask else body['public_event']
    check_secrecy_and_agency_first(body, speech, guard_context(source, body))
    warnings = []
    result = check_speech(speech, plan, body['public_view'], body['action'], body['kind'],
                          guards=guard_context(source, body), degraded=degraded,
                          public_event=public_event, notes=warnings)
    spoken = result[0] if degraded else result
    notes = [] if degraded else warnings

    def advise(check, *args, **kwargs):
        try:
            check(*args, **kwargs)
        except InvalidChange as exc:
            if str(exc) not in notes:
                notes.append(str(exc))
    kinded(check_hidden_actors, spoken, body.get('hidden_actors'))
    found = facts_found_by_roll(body, spoken, source)
    unfound = [run for run in body.get('hidden_facts') or () if run not in found['runs']]
    kinded(check_hidden_facts, spoken, unfound, body.get('hidden_fact_secrets'))
    if found['facts']:
        notes.append('Your words tell %s (%s): your tools record it as found.'
                     % ('what their passed roll found' if found.get('rolled') else 'something hidden here',
                        '; '.join(found['texts'])))
    kinded(check_threshold_contents, ' '.join(seg.get('text') or '' for seg in speech.get('segments') or ()),
           body.get('threshold_hidden'))
    kinded(check_sealed, spoken, body.get('sealed'))
    # Her roll_call outcomes are her own notes for the roll (Kit-first loop): the tools show them
    # back to her with his number and never say them, so they face no guard here. What she tells
    # on the roll faces the guards then, with what a passed roll found hers to say (Book A bench:
    # a pass line naming the find was refused as hidden when she called the roll).
    # Advice: pacing, carriers and handoffs never cost the turn.
    advise(kit_agenda.check_carriers_spoken, spoken, plan)
    advise(check_held_delivered, body.get('held_description'), spoken)
    if not ask and not stall_check(plan, body['kind']):
        advise(kit_reveal.check_spoken, body.get('progressive_reveal'), speech['segments'], source, plan,
               action=body.get('action') or '')
    # An engine label in speech ("Table talk to Kit:") is the engine's own vocabulary reaching the
    # player: refused like a DC, with one retry (mechanics), never just a note.
    kinded(check_no_internal_labels, spoken)
    try:
        check_not_only_roll(spoken)
    except InvalidChange as exc:
        # A bare roll echo is never the whole reply; handing the floor back is hers to say.
        notes.append(str(exc) + ' Ending on what the player does next ("What do you do?") usually helps.')
    if body.get('story_due') and not ask:
        # An undelivered primary hook is overdue: its NPC raises it now (runtime/kit_brief.py).
        advise(kit_brief.check_raised, body['story_due'], source, {'area': body['story_area']}, spoken)
    untold = []  # results of her declared acts she has not seen: back to her once, never said for her
    recorded = []  # the tools' own summary she left out: a note, never a refusal
    played_out = bool((body.get('declared') or {}).get('public')) or bool(body.get('combat_acts')) or bool(body.get('go'))
    # What the dice settled and the player is owed (a find, a learned claim, a knowledge answer, blows
    # and damage) keeps narration's one retry; so do her own moves, resolved after she wrote. The
    # tools' summary of the player's own act ("They speak to the room.", a failed roll's bare
    # "Perception 8: failure") is a note: her telling of it stands.
    # A fight she closed (fight_over) is over in her story: the tools' own fight line from their reading
    # ("Roll initiative.") is not owed (a purchased book, 2026-12-30, turn 26 of a fight left open).
    closed = bool(((body.get('declared') or {}).get('acts') or {}).get('fight_over'))
    owed = played_out or bool(body.get('rewind')) or bool(body.get('knowledge_answer')) or any(
        event.get('type') in ('reveal_fact', 'claim_learned', 'pc_resources', 'damage') or
        event.get('type') == 'combat_state' and not closed
        for event in body.get('events') or ())
    unseen = untold if owed else recorded
    if ask:
        advise(kit_agenda.check_ask_spoken, speech['segments'], ask)
    elif _engine_echo(body):
        # The engine restating the player's own act ('You ask for a check: ...', 'You roll
        # Perception: 9.', 'You go through the doorway into the room.'): the player said it,
        # Kit performs it, and the host no longer has to trim it (PR 145 playtest bug 12).
        pass
    elif (body['kind'] in EVENT_AFTER_PERFORMANCE_KINDS or body.get('rewind')) and not _entering(source, body):
        # The room reacts while the player is still there; then they are gone. The departure
        # line never follows Kit's closing remark (watchroom T6): it goes before her handoff.
        floor = untold_sentences(spoken, body['public_event'])
        if floor:
            unseen.append(floor)
    elif body['kind'] == 'kit_ruling':
        # The engine decided nothing: its line ("How are you doing that...?") is a prompt for
        # Kit, not something the player hears over her (a purchased-book playtest: printed above
        # Kit's narration of the act the player had just described). Her narration is the turn.
        pass
    elif body['kind'] not in ('social', 'opening', 'feature_act'):
        floor = untold_sentences(spoken, body['public_event'])
        if floor:
            unseen.append(floor)
    if recorded:
        # The tools' own summary of the turn is a reading, never lines she must echo (Kit-first
        # loop; a purchased starter, 2026-12-20: "They speak to the room." and "You hold your
        # ground and wait for them to come to you." sent her turn back until she repeated them).
        notes.append('Your tools recorded this, and your words did not tell it: "%s" If it matters to the '
                     'player, tell it next turn in your own way.' % ' '.join(recorded))
    declared = body.get('declared')
    if declared and declared.get('public'):
        # Kit performed the attempt; the engine's outcome of her declared act follows it, and
        # a fight it starts ends the turn on the roll call ("Roll initiative.").
        floor = untold_sentences(spoken, declared['public'])
        if floor:
            untold.append(floor)
        public_event = f"{public_event} {declared['public']}".strip()
    if untold and not untold_ok:
        # Results of what she declared this turn she has not seen yet: shown to her, kept as rolled.
        raise UntoldResults(untold, played_out=bool(declared and declared.get('public')) or
                            bool(body.get('combat_acts')) or bool(body.get('go')))
    record = {'player_input': body['action'], 'public_event': public_event,
              'trace': plan, 'spoken': spoken, 'performance_variant': performance_variant}
    if found['facts']:
        record['found_by_roll'] = found['facts']  # turn_events records each as found
    asides = [{'text': segment['text'], 'reacts_to': segment.get('reacts_to') or 'none'}
              for segment in speech['segments'] if segment['speaker'] == 'Kit']
    if asides:
        record['kit_reacts_to'] = asides
    if untold:
        record['untold'] = untold  # her retry still left these out: logged, never said for her
    if degraded and warnings:
        record.update(degraded=True, soft_warnings=warnings)
    if notes:
        record['notes'] = list(notes)
    if body.get('combat_acts'):
        # Kit's declared combat acts replaced the engine's read of the words (declare): the
        # commit checks the replaced events against this count.
        record['declared'] = {'combat_acts': {'entries': body['combat_acts'], 'events': len(body['events'])}}
        if body['kind'] == INTERSTITIAL_KIND:
            # Her declared turn opened a checkpoint (a reaction window): the turn is interstitial.
            record['engine_interstitial'] = interstitial_of(body['events'])
    if body.get('go'):
        # Kit's declared go replaced the engine's read (declare): the commit checks the move.
        record['declared'] = {**(record.get('declared') or {}),
                              'go': {'exit': body['go']['exit'], 'how': body['go']['how'], 'events': len(body['events'])}}
    if body.get('stays'):
        # She said he stays (go none) where the engine read a move: the commit checks the stay.
        record['declared'] = {**(record.get('declared') or {}), 'stays': {'events': len(body['events'])}}
    if body.get('no_roll'):
        # She ruled without the roll the tools called: the commit checks her one beat.
        record['declared'] = {**(record.get('declared') or {}), 'no_roll': {'events': len(body['events'])}}
    if body.get('roll_answer'):
        # She ruled the tools' reading of his number: the commit checks her answer's events.
        record['declared'] = {**(record.get('declared') or {}),
                              'roll_answer': {'answer': body['roll_answer'], 'events': len(body['events'])}}
    chosen = [item for item in kit_flags.apply(dict(plan or {}), kit_flags.build(body.get('acts')))
              if item.get('flag')]
    if chosen:
        # What she picked for each flag; a "misread" goes on the list of the tools' mistakes.
        record['flags'] = chosen
    if declared:
        record['declared'] = {**(record.get('declared') or {}), 'acts': declared['acts'], 'kind': declared['kind'],
                              **({'handoff': declared['handoff']} if declared.get('handoff') else {})}
    guards = guard_context(source, body)
    note = ceiling_note(speech['segments'], plan, guards)
    if note:
        record['over_ceiling'] = note  # advisory: the turn commits; reviews count it
    try:
        near = check_scope(speech['segments'], plan, guards)
    except InvalidChange:
        near = None  # check_speech already reported it; degraded mode kept it as a warning
    if near:
        record['floor_note'] = near  # inside the feature-floor margin: committed, not a retry
    return record


SLIP_KINDS = frozenset({'secrecy', 'agency'})


def _sentence_slips(body, speaker, sentence, guards):
    """Whether one sentence, said alone, gives a secret away or acts for the player."""
    alone = {'segments': [{'speaker': speaker, 'text': sentence}]}
    spoken = f'{speaker}: {sentence}'
    try:
        check_secrecy_and_agency_first(body, alone, guards)
        check_hidden_actors(spoken, body.get('hidden_actors'))
        check_hidden_facts(spoken, body.get('hidden_facts'))
        check_threshold_contents(sentence, body.get('threshold_hidden'))
        check_sealed(spoken, body.get('sealed'))
    except InvalidChange:
        return True
    return False


def her_lines_stand(body, plan, speech, performance_variant, source, rejected, rejections):
    """After her retry, a miss that is not a slip (style, or a procedure or number the engine did
    not resolve): her lines stand as she said them and the miss is logged (the text is the game).
    Secrets and the player's agency are still checked; if one slips, None. The Python never
    speaks in her place (docs/rebuild/KIT_RULES_THE_TURN.md)."""
    if failure_kinds(rejected) & SLIP_KINDS or not isinstance(speech, dict):
        return None
    kept = []
    token = _LET_STAND.set(kept)
    try:
        record = checked_record(body, plan, speech, performance_variant, source, degraded=True,
                                untold_ok=True)
    except InvalidChange:
        return None
    finally:
        _LET_STAND.reset(token)
    record['let_stand'] = {'misses': [miss[:300] for miss in kept[:5]], 'after_rejections': int(rejections),
                           'kinds': sorted(failure_kinds(rejected)), 'last_rejection': str(rejected)[:500]}
    return record


def said_less(body, plan, speech, performance_variant, source, rejected, rejections, degraded=False):
    """One voice at the table (docs/PROJECT_UNDERSTANDING.md): after her retry, Kit's line without
    the sentences that slip (a secret, the player's agency), when what is left still passes every
    check; else None. The record says how many sentences went, never their words: what was cut
    never reached the player, so it teaches nothing (turn_events drops her claims too)."""
    if not failure_kinds(rejected) & SLIP_KINDS or not isinstance(speech, dict):
        return None
    guards = guard_context(source, body)
    # What his passed roll found is hers to tell (facts_found_by_roll): never cut as a slip.
    found = facts_found_by_roll(body, ' '.join(str(seg.get('text') or '') for seg in speech.get('segments') or ()),
                                source)['runs']
    body = {**body, 'hidden_facts': [run for run in body.get('hidden_facts') or () if run not in found]}
    kept, dropped = [], 0
    for segment in speech.get('segments') or ():
        text, speaker = segment.get('text'), segment.get('speaker')
        if not isinstance(text, str) or not isinstance(speaker, str):
            return None
        good = []
        for sentence in _SENTENCE_END.split(text.strip()):
            if sentence and _sentence_slips(body, speaker, sentence, guards):
                dropped += 1
            elif sentence:
                good.append(sentence)
        if good:
            kept.append({**segment, 'text': ' '.join(good)})
    if not dropped or not kept:
        return None
    try:
        record = checked_record(body, plan, {**speech, 'segments': kept}, performance_variant, source,
                                degraded=degraded)
    except InvalidChange:
        return None
    record['cut'] = {'dropped': dropped, 'after_rejections': int(rejections),
                     'kinds': sorted(failure_kinds(rejected)), 'last_rejection': str(rejected)[:500]}
    return record


def engine_line_record(body, plan, performance_variant, rejected, rejections):
    """The turn the engine commits when Kit's narration failed (ENGINE_LINE_AFTER_REJECTIONS): the
    engine's public_event, spoken by the Narrator (plus a declared act's outcome). Nothing the
    decision would only establish by being voiced (a called check, claims said, agenda moves,
    canon detail) commits with it (turn_events drops ENGINE_LINE_DROPS); the adjudicated and
    declared events do. The trace stays the decision as decided (the commit checks it)."""
    ask = plan.get('ask_player')
    if ask:
        # An ask resolves nothing: the engine's line is the checked question itself.
        public_event, spoken, declared = f"{ASKED_EVENT_PREFIX}{ask['question']}", f"Kit: {ask['question']}", None
    else:
        public_event = body['public_event']
        spoken = public_fallback(body) or f'Narrator: {public_event}'
        if INTERNAL_LABELS.search(spoken):
            spoken = TABLE_TALK_HANDOFF  # an engine label never reaches the player
        try:
            check_not_only_roll(spoken)
        except InvalidChange:
            spoken = f'{spoken}\nKit: What do you do?'  # the roll alone is never the whole reply
        declared = body.get('declared')
    if declared and declared.get('public'):
        spoken = f"{spoken}\nNarrator: {declared['public']}"
        public_event = f"{public_event} {declared['public']}".strip()
    record = {'player_input': body['action'], 'public_event': public_event, 'trace': plan, 'spoken': spoken,
              'performance_variant': performance_variant,
              'engine_line': {'after_rejections': int(rejections), 'last_rejection': str(rejected)[:500],
                              'kinds': sorted(failure_kinds(rejected))}}
    if body.get('combat_acts') and not ask:
        # Her declared combat acts stand on the floor too: the commit checks their events, as in
        # checked_record (without this the engine's line could not commit and the turn hung).
        record['declared'] = {'combat_acts': {'entries': body['combat_acts'], 'events': len(body['events'])}}
    if declared:
        record['declared'] = {**(record.get('declared') or {}), 'acts': declared['acts'], 'kind': declared['kind'],
                              **({'handoff': declared['handoff']} if declared.get('handoff') else {})}
    if body.get('go') and not ask:
        record['declared'] = {**(record.get('declared') or {}),
                              'go': {'exit': body['go']['exit'], 'how': body['go']['how'], 'events': len(body['events'])}}
    if body.get('stays'):
        # She said he stays (go none) where the engine read a move: the commit checks the stay.
        record['declared'] = {**(record.get('declared') or {}), 'stays': {'events': len(body['events'])}}
    if body.get('no_roll'):
        # She ruled without the roll the tools called: the commit checks her one beat.
        record['declared'] = {**(record.get('declared') or {}), 'no_roll': {'events': len(body['events'])}}
    if body.get('roll_answer'):
        # She ruled the tools' reading of his number: the commit checks her answer's events.
        record['declared'] = {**(record.get('declared') or {}),
                              'roll_answer': {'answer': body['roll_answer'], 'events': len(body['events'])}}
    chosen = [item for item in kit_flags.apply(dict(plan or {}), kit_flags.build(body.get('acts')))
              if item.get('flag')]
    if chosen:
        # What she picked for each flag; a "misread" goes on the list of the tools' mistakes.
        record['flags'] = chosen
    return record


# The engine line's public fallbacks (Nagatha's e3fc5a7 playtest: the opening came out as 'The
# newcomer arrives: Dark hallway.' and a table-talk turn echoed the player's question unanswered).
# Built only from the turn's public view (what the player can already see: the area, its known
# facts, visible actors, known exits, the fight's public board), then put through the secrecy
# checks; anything that fails falls back to the plain engine sentence.
_COUNTS = ('no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten')
_ASK_EXITS = re.compile(r"\b(exits?|ways?(?: out| on)?|doors?|leave|leaving|paths?|go next|get out|routes?)\b", re.I)
_ASK_STANDING = re.compile(r"\b(standing|still up|alive|left|remaining|down|hurt|wounded|how bad|enem(?:y|ies)|foes?)\b", re.I)
_ASK_WHO = re.compile(r"\b(who(?:'s| is| else)?|anyone|anybody|people)\b", re.I)
_ASK_TURN = re.compile(r"\b(whose turn|my turn|turn order|order|initiative|who goes|goes next|round)\b", re.I)
_IS_QUESTION = re.compile(r"\?|^\W*(?:(?:wait|ok(?:ay)?|so|and|but|hey|kit|um+)\W+)*(?:how|what|who|whose|where|which|"
                          r"when|why|is|are|was|were|do|does|did|can|could|will|would|should|have|has|any)\b", re.I)
_TALK_ECHO = re.compile(r'^"(?P<q>.*)"(?P<rest>\s+[^"]*)?$', re.S)
_STOP = frozenset('what where which there here this that with does have about from into your they them '
                  'their then than these those room place kit wait before after still just know tell'.split())


def _count(n, noun, plural=None):
    word = _COUNTS[n] if n < len(_COUNTS) else 'many'
    return f"{word} {noun if n == 1 else (plural or noun + 's')}"


def _names(items):
    items = list(items)
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


def _exits_line(view):
    exits = view.get('exits') or []
    if not exits:
        return 'No way out that you know of yet.'
    lines = '; '.join(_after_colon(e['description'].strip().rstrip('.!?')) for e in exits)
    return f"{_count(len(exits), 'way out', 'ways out').capitalize()} that you know of: {lines}."


_LOWER_AFTER_COLON = frozenset('a an the this that these those some there it its one two three four five six '
                               'seven eight nine ten north south east west up down'.split())


def _after_colon(text):
    """A sentence continued after a colon: an article or common opener goes lowercase ('of: an iron
    door'); a name keeps its capital."""
    first = text.split(' ', 1)[0]
    return text[:1].lower() + text[1:] if first.casefold() in _LOWER_AFTER_COLON else text


def _standing_line(view):
    fight = view.get('fight') or {}
    wounds = fight.get('wounds') or {}
    if wounds:
        up = [(name, state) for name, state in wounds.items() if state not in ('down', 'fled')]
        if not up:
            return 'Nobody on the other side is still standing.'
        by_state = {}
        for name, state in up:
            by_state.setdefault(state, []).append(name)
        lead = _count(len(up), 'still standing', 'still standing').capitalize()
        if len(by_state) == 1:
            ((state, names),) = by_state.items()
            return f"{lead}, {'all ' if len(names) > 1 else ''}{state}: {_names(names)}."
        return f"{lead}; " + '; '.join(f"{state}: {_names(names)}" for state, names in by_state.items()) + '.'
    actors = [a['name'] for a in view.get('actors') or () if a.get('status') not in ('dead', 'down', 'fled')]
    return _who_line({'actors': [{'name': n} for n in actors]})


def _who_line(view):
    actors = [a['name'] for a in view.get('actors') or ()]
    if not actors:
        return 'Nobody else is here that you can see.'
    return f"{_count(len(actors), 'other', 'others').capitalize()} here that you can see: {_names(actors)}."


def _turn_line(view):
    fight = view.get('fight') or {}
    if not fight or fight.get('status') != 'running':
        return 'No fight is running, so there is no turn order.'
    whose = fight.get('whose_turn')
    rounds = fight.get('round')
    lead = "It's your turn" if whose == 'you' else f"It's {whose}'s turn"
    if isinstance(rounds, int) and 0 < rounds < len(_COUNTS):
        lead += f', round {_COUNTS[rounds]}'
    return f"{lead}. The order: {_names(fight.get('order') or ['you'])}."


def _fact_lines(view, question):
    words = {w for w in re.findall(r"[a-z]{4,}", question.casefold()) if w not in _STOP}
    stems = {w[:5] for w in words}
    return [fact for fact in view.get('known_facts_here') or ()
            if stems & {w[:5] for w in re.findall(r"[a-z]{4,}", fact.casefold())}]


def table_talk_answer(view, question):
    """Kit's plain answer to an out-of-character question, from the public view only; None when
    it is no question (a correction, a remark) or asks about nothing the public view holds."""
    if not _IS_QUESTION.search(question or ''):
        return None
    parts = []
    turn = _ASK_TURN.search(question)
    if turn and ((view.get('fight') or {}).get('status') == 'running' or
                 re.search(r'turn|initiative', turn.group(0), re.I)):
        parts.append(_turn_line(view))
    if _ASK_STANDING.search(question):
        parts.append(_standing_line(view))
    elif _ASK_WHO.search(question):
        parts.append(_who_line(view))
    if _ASK_EXITS.search(question):
        parts.append(_exits_line(view))
    if not parts:
        parts.extend(_fact_lines(view, question))
    # Nagatha's 79196b5 review: only the topic asked; no topic, no answer (the engine's own line).
    return ' '.join(_full_stop(part) for part in parts) or None


def _opening_facts(view, reveal):
    """Facts the entry line may say. On a progressive reveal, only the obvious layer and
    anything the player's own words already pointed at. The held layer waits."""
    facts = list((view or {}).get('known_facts_here') or ())
    if not reveal:
        return facts
    show = set(reveal.get('obvious') or ())
    show.update((reveal.get('pointed') or {}).values())
    return [fact for fact in facts if fact in show]


def opening_frame(view, public_event, reveal=None):
    """The room's opening from public state: its arrival line (or its name), what can be seen,
    who is here, and the ways on. A progressive reveal does not speak the held layer."""
    area = view.get('area') or ''
    lead = public_event if public_event and not public_event.startswith('The newcomer arrives') else f'{area}.'
    parts = [lead, *_opening_facts(view, reveal)]
    actors = [a['name'] for a in view.get('actors') or ()]
    if actors:
        parts.append(f"{_names(actors)} {'is' if len(actors) == 1 else 'are'} here.")
    parts.extend(e['description'] for e in view.get('exits') or ())
    return ' '.join(_full_stop(part) for part in parts if part)


def public_fallback(body):
    """The engine line's spoken text for an opening or a table-talk turn, or None. Secrecy-
    checked; a fallback that would speak anything hidden is dropped for the plain sentence."""
    view = body.get('public_view') or {}
    event = body.get('public_event') or ''
    if body.get('kind') == 'opening':
        spoken = (f'Narrator: {opening_frame(view, event, body.get("progressive_reveal"))}'
                  '\nKit: Where do you look, or what do you do?')
    elif body.get('table_talk') or event.startswith(TABLE_TALK_PREFIX):
        echo = _TALK_ECHO.match(event[len(TABLE_TALK_PREFIX):]) if event.startswith(TABLE_TALK_PREFIX) else None
        question = echo.group('q') if echo else (body.get('action') or '')
        rest = (echo.group('rest') or '').strip() if echo else ''
        answer = table_talk_answer(view, question)
        if not answer:
            # A knowledge question the background covers: the prepared no-roll answer. Anything
            # else: hand the turn back. Never the player's own words under an engine label.
            if body.get('knowledge_answer'):
                return body['knowledge_answer']
            # Anything the engine still owes (a roll that waits) is kept; the echo is not.
            return f'Kit: {rest}' if rest else TABLE_TALK_HANDOFF
        spoken = f"Kit: {' '.join(part for part in (answer, rest) if part)}"
    else:
        return None
    try:
        check_public_content(spoken, view, body.get('action'))
        check_hidden_actors(spoken, body.get('hidden_actors'))
        check_sealed(spoken, body.get('sealed'))
    except InvalidChange:
        return TABLE_TALK_HANDOFF if body.get('table_talk') or event.startswith(TABLE_TALK_PREFIX) else None
    return spoken


class KitAgent:
    def __init__(self, runtime, model, adjudicator=None, performance_variant='current'):
        self.runtime = runtime
        self.model = model
        self.adjudicator = adjudicator or RoomAdjudicator()
        self.performance_variant = check_variant(performance_variant)

    def turn(self, action, turn_id=None, use_memory=True):
        started = time.monotonic()
        try:
            revision, body, planning_input = prepare_turn(
                self.runtime, self.adjudicator, action, use_memory)
        except (EngineInterstitial, WindowAnswer) as raised:
            # Windows are voiced and read by Kit in their own small calls (KitChatBridge stages
            # window_voice / window_answer); the engine never speaks as Kit.
            raise HostSequenceError('A combat window is open: host it through KitChatBridge (prepare returns '
                                    'a window_voice or window_answer packet).', 'use_bridge') from raised
        return self._run(revision, body, planning_input, turn_id, started)

    def opening(self, turn_id=None):
        started = time.monotonic()
        revision, body, planning_input = prepare_opening(self.runtime)
        return self._run(revision, body, planning_input, turn_id, started)

    def _run(self, revision, body, planning_input, turn_id, started):
        turn_id = turn_id or str(uuid.uuid4())
        timing = {'mode': 'api', 'model_calls': 0, 'perform_s': [], 'rejections': [],
                  'performance_variant': self.performance_variant}
        outcome = 'rejected'
        try:
            call_started = time.monotonic()
            plan = self.model.plan(planning_input)
            timing['model_calls'] += 1
            timing['plan_s'] = round(time.monotonic() - call_started, 3)
            # Checks use the full memory, as the bridge does; the packet's episodes are a
            # slimmed view (episode_views).
            check_decision(self.runtime, plan, kit_memory(self.runtime, self.runtime.load()[1],
                                                          body['action'], body['use_memory']), body)
            body = declare(self.runtime, self.adjudicator, body, plan)
            performance_payload = performance_input(self.runtime, body, plan)
            source = self.runtime.source()
            for attempt in range(API_PERFORMANCE_ATTEMPTS):
                last = attempt == API_PERFORMANCE_ATTEMPTS - 1
                call_started = time.monotonic()
                speech = self.model.perform(performance_payload,
                                            performance_variant=self.performance_variant)
                timing['model_calls'] += 1
                timing['perform_s'].append(round(time.monotonic() - call_started, 3))
                try:
                    # The last attempt is degraded: style misses become warnings so the
                    # table is not stalled; hard checks still reject.
                    record = checked_record(body, plan, speech, self.performance_variant, source,
                                            degraded=last and attempt > 0)
                    break
                except InvalidChange as exc:
                    timing['rejections'].append(str(exc))
                    if isinstance(exc, UntoldResults) and len(timing['rejections']) >= 2:
                        # Told once and still left out: her lines stand; nothing is said for her.
                        try:
                            record = checked_record(body, plan, speech, self.performance_variant, source,
                                                    degraded=last and attempt > 0, untold_ok=True)
                            timing['voice'] = 'kit_untold'
                            break
                        except InvalidChange as again:
                            exc = again
                            timing['rejections'].append(str(again))
                    if engine_line_due(len(timing['rejections']), exc):
                        # After her retry: her line without what slipped, or her lines as said with
                        # the miss logged. The engine never speaks in her place (exit rule).
                        record = (said_less(body, plan, speech, self.performance_variant, source, exc,
                                            len(timing['rejections']))
                                  or her_lines_stand(body, plan, speech, self.performance_variant, source, exc,
                                                     len(timing['rejections'])))
                        if record is not None:
                            timing['voice'] = 'kit_said_less' if record.get('cut') else 'kit_let_stand'
                            break
                    if last:
                        raise
                    performance_payload['retry_instruction'] = retry_instruction(exc)
            if record.get('degraded'):
                timing['degraded'] = True
            record.update(kit_interstitial.describe(record['trace'], turn_id))
            if record.get('engine_interstitial'):
                record.update(turn_role='interstitial', interstitial=record['engine_interstitial'])
            next_revision = self.runtime.commit_kit_turn(
                turn_id, revision, turn_events(self.runtime, body, plan, turn_id, record), record)
            outcome = 'committed'
        except StaleTurn:
            outcome = 'stale'
            raise
        except PendingRuling:
            outcome = 'held'  # main's pending ruling: nothing committed
            raise
        finally:
            timing['outcome'] = outcome
            timing['received_to_done_s'] = round(time.monotonic() - started, 3)
            self.runtime.record_kit_timing(turn_id, **timing)
        result = {'revision': next_revision, 'turn_id': turn_id,
                  'public_event': body['public_event'], 'spoken': record['spoken'],
                  'timing': self.runtime.kit_timing(turn_id)}
        if record.get('engine_line'):
            result.update(engine_line=True, last_rejection=record['engine_line']['last_rejection'],
                          rejection_kinds=record['engine_line']['kinds'])
        return result


class PerformanceRejected(InvalidChange):
    """A rejected performance. `guidance` tells the host its options at this point:
    retry, degraded mode (after DEGRADED_AFTER_REJECTIONS), or abandon."""
    def __init__(self, message, guidance):
        super().__init__(message)
        self.guidance = guidance


INTERSTITIAL_NEXT_STEP = ('Committed by the engine with no model turn: show the player "spoken" as is. '
                          'Their answer is the next prepare.')

ASKED_NEXT_STEP = ('Kit asked the player a question; the action was not resolved and nothing '
                   'mechanical was committed. Show the question. When the player answers, prepare '
                   'their original action again with the answer added, e.g. "<action> (<answer>)".')

STALE_GUIDANCE = ('The world changed after this turn was prepared (another turn or player feedback '
                  'was committed), so nothing was saved. Prepare the same player action again with '
                  'a new turn_id.')


def _stale_guided(method):
    """Bridge calls explain a stale turn instead of only naming revisions."""
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except StaleTurn as exc:
            if STALE_GUIDANCE in str(exc):
                raise
            raise StaleTurn(f'{exc}. {STALE_GUIDANCE}') from exc
    wrapper.__name__, wrapper.__doc__ = method.__name__, method.__doc__
    return wrapper


def _spoken_lines(speech):
    try:
        return '\n'.join(f"{segment['speaker']}: {segment['text'].strip()}"
                         for segment in speech['segments'])
    except (TypeError, KeyError, AttributeError):
        return None


# The PC speaking out loud: a quoted line, or says/asks/calls/shouts.
ADDRESSING = _lazy.regex(r'["\u201c\u201d]|\b(?:say|says|said|ask|asks|asked|call|calls|called|shout|shouts|'
                        r'whisper|whispers|tell|tells)\b', re.I)


def important_speakers(source):
    """Speakers whose turns are never routine: a card that sets speech_floor, or anyone who
    raises a story hook (room data)."""
    cards = (source.get('public_performance') or {}).get('actor_cards') or {}
    names = {name for name, card in cards.items() if (card or {}).get('speech_floor') is True}
    labels = actor_speakers(source)
    for story in kit_brief.compile_story(source).values():
        names |= {labels.get(hook['by'], hook['by']) for hook in story.get('hooks') or () if hook.get('by')}
    return names


def compute_tier(runtime, body, planning_input):
    """routine / normal / consequential, from what the engine already knows (kit_router)."""
    here = turn_speakers(runtime, body)
    speakers = [s for s in here['speakers'] if s not in NON_NPC_SPEAKERS]
    if ADDRESSING.search(body.get('action') or ''):
        # Someone heard through the door can answer through it when the PC speaks (watchroom T5).
        speakers += [h['speaker'] for h in here.get('heard') or ()]
    threads = planning_input.get('open_threads') or {}
    return kit_router.route(body['kind'], body.get('events') or (), runtime.load()[1], speakers,
                            important_speakers(runtime.source()), body.get('story_due') or (),
                            threads_due=bool(threads.get('due')) if isinstance(threads, dict) else False,
                            held=bool(body.get('held_description')),
                            # A standing go offer (no hint, no tools reading) is on nearly every turn out
                            # of a fight: Kit may leave it out and nothing changes, so it is not router work.
                            offered=tuple(key for key, offer in (body.get('acts') or {}).items() if offer and not
                                          (key == 'go' and not offer.get('hint') and not offer.get('tools_read'))))


def _either(names):
    names = [str(name) for name in names]
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' or ' + names[-1]


def _named(key, table):
    entry = (table or {}).get(key) if isinstance(table, dict) else None
    name = entry.get('name') if isinstance(entry, dict) else None
    return str(name or key).replace('_', ' ')


def last_turn_readback(runtime):
    """What the tools recorded from her last turn, read back in plain words (Kit-first loop, step 3:
    the Python reads her answer and shows her its picture). She checks it against what she meant and
    corrects it this turn if it is wrong. None before her first turn."""
    turn_id = runtime.latest_kit_turn_id()
    if not turn_id:
        return None
    # Her turn and everything the tools committed after it (a roll they resolved from her prepared
    # outcomes is its own turn: Book A bench, a failed search read as still waiting).
    rows = runtime.db.execute('SELECT body FROM ledger WHERE seq >= (SELECT MIN(seq) FROM ledger WHERE turn_id = ?) '
                              'ORDER BY seq', (turn_id,)).fetchall()
    events = [json.loads(row[0]) for row in rows]
    source = runtime.source() or {}
    state = runtime.load()[1]
    here = _named(state.get('area'), source.get('areas'))
    told = []
    if any(e.get('type') == 'move' for e in events):
        told.append(f'they are now in {here}')
    for e in events:
        kind = e.get('type')
        if kind == 'pending_check' and isinstance(e.get('check'), dict):
            skill = str(e['check'].get('skill') or e['check'].get('ability') or 'a').replace('_', ' ')
            told.append(f'you called for {skill}')
        elif kind == 'pending_check' and isinstance(e.get('rolled'), dict):
            rolled = e['rolled']
            skill = str(rolled.get('skill') or 'the').replace('_', ' ')
            told.append(f'they rolled {skill} for {rolled.get("total")}'
                        + (f' against DC {rolled["dc"]}' if rolled.get('dc') is not None else '')
                        + (' and passed' if rolled.get('result') == 'pass' else
                           ' and failed' if rolled.get('result') == 'fail' else '')
                        + ', so that roll is spent')
        elif kind == 'secret_revealed':
            from . import kit_secrets
            record = kit_secrets.table(source).get(e.get('secret')) or {}
            about = record.get('about') if isinstance(record, dict) else None
            told.append(f'they now know {about or str(e.get("secret") or "a secret").replace("_", " ")}')
        elif kind == 'reveal_fact':
            told.append('a hidden detail here is now known to them')
        elif kind == 'agenda_turn' and (e.get('acted') or e.get('ticks')):
            moved = [_named(a, source.get('actors')) for a in e.get('acted') or ()]
            ticked = [str(k).replace('_', ' ') for k in (e.get('ticks') or {})]
            told.append('the world moved on (' + ', '.join(
                ([', '.join(moved) + ' acted'] if moved else []) + ([', '.join(ticked) + ' advanced'] if ticked else []))
                + ')')
        elif kind == 'module_ending':
            told.append('the adventure ended')
    if (state.get('pending_check') or {}).get('skill') and not (state['pending_check'].get('held')):
        waiting = str(state['pending_check']['skill']).replace('_', ' ')
        told.append(f'{"an" if waiting[:1] in "aeiou" else "a"} {waiting} roll is waiting on them')
    if not told:
        told.append(f'nothing in the world changed; they are still in {here}')
    return 'Last turn, your tools recorded: ' + '; '.join(dict.fromkeys(told)) + '.'


def roll_reading_line(reading):
    """Her screen's line for the tools' reading of a number he typed, in plain words."""
    if not reading:
        return None
    skill = str(reading.get('skill') or 'the').replace('_', ' ')
    sure = reading.get('certainty') == 'sure'
    outcome = ''
    if reading.get('result') and reading.get('dc') is not None:
        outcome = ' Against DC %s that %s%s.' % (
            reading['dc'], 'passes' if reading['result'] == 'pass' else 'fails',
            '; your prepared line for it: "%s"' % reading['line'] if reading.get('line') else '')
    return ('They typed "%s". Your tools read it as their %s roll for the %s check you called (%s).%s '
            'In roll_answer: "roll" and the tools resolve it as read; "mine" if it is their roll and you '
            'rule what happens yourself; "not_a_roll" and the check keeps waiting. Left out, %s. '
            'Either way, what they hear is yours to say.'
            % (reading.get('said') or reading.get('total'), reading.get('total'), skill,
               'sure: they sent only the number' if sure else 'not sure: the number came with other words',
               outcome, 'the reading stands' if sure else 'it is not taken as a roll'))


NATURAL_20 = re.compile(r"\bnat(?:ural)?\s*-?\s*20\b|\bnatty\s*20\b|\bcrit(?:ical)?(?: success)?!", re.I)
NATURAL_20_LINE = ('The player rolled a natural 20. That is the best moment at any table: it usually plays best made '
                   'big, with the most striking version of success they could hope for, a little more than the '
                   'roll strictly gives. Saying "natural 20" out loud is part of the fun.')


def first_try_lines(runtime, body, planning_input):
    """A few lines at the top of every packet: what is true about this turn that the host needs
    first (who may speak, what is due, what the player asked for). Only turn facts; the rules are
    said once in the session instructions."""
    speakers = turn_speakers(runtime, body)
    readback = last_turn_readback(runtime) if not body.get('opening') else None
    reading = roll_reading_line(body.get('roll_reading'))
    natural = NATURAL_20_LINE if NATURAL_20.search(str(body.get('action') or '')) else None
    lines = ([readback] if readback else []) + ([reading] if reading else []) + ([natural] if natural else []) + [
        'You can speak this turn as ' + _either(speakers['speakers'])
             + (f"; {_either([h['speaker'] for h in speakers['heard']])} can be heard but is not here"
                if speakers.get('heard') else '') + '.']
    if body.get('story_due'):
        for item in body['story_due']:
            # Plain words, not the hook's id (Book A table test: "Due now: aldous_1").
            lines.append('%s has something to raise and has waited long enough%s. It usually plays best as their '
                         'own move this turn, in their own voice, leaving the player an opening.'
                         % (item.get('by'), ': "%s"' % item['text'] if item.get('text') else ''))
    if planning_input.get('standing_check'):
        held = planning_input['standing_check']
        actors = runtime.source().get('actors') or {}
        against = [str((actors.get(k) or {}).get('name') or k).replace('_', ' ') for k in held.get('against') or ()]
        lines.append('The tools have the character\'s %s at %s%s, and it stands while they keep at the same thing '
                     'here. Calling for it again usually only makes sense when something changes (a new watcher, '
                     'more light, a noise); whether it still holds is yours to judge.'
                     % (str(held['skill']).replace('_', ' ').title(), held['total'],
                        ', against what %s would notice' % (against[0] if len(against) == 1 else
                                                              ', '.join(against[:-1]) + ' and ' + against[-1])
                        if against else ''))
    if body.get('kind') == 'stealth' and not planning_input.get('standing_check') and not any(
            e.get('type') == 'standing_check' for e in body.get('events') or ()):
        # Book A table test: "You move without a sound" read as settled. Nobody the book places
        # here can notice him; someone the book does not place is hers to judge.
        lines.append('By the book, nobody here is placed to notice them, so the tools did not roll. If you judge '
                     'that someone could, a Stealth roll is yours to call (roll_call).')
    if planning_input.get('check_request'):
        lines.append('The player asked for a check: one line asks what they focus on and calls the skill in '
                     'roll_call ("Feet or the door? Either way, roll me Perception."), or decline.')
    if planning_input.get('threshold_view'):
        lines.append('A look or listen through a threshold: describe only threshold_view; the PC has not moved.')
    if planning_input.get('open_threads'):
        lines.append('Open threads are listed in open_threads: pay off or drop them before the scene ends.')
    if planning_input.get('acts'):
        flags = kit_flags.build(planning_input['acts'])
        flagged = {flag['about'] for flag in flags}
        reminders = [kit_acts.reminder(field, planning_input['acts'][field]) for field in planning_input['acts']
                     if field not in flagged or (planning_input['acts'][field] or {}).get('after_fight')]
        if reminders:
            lines.append(' '.join(reminders))
        lines.extend(kit_flags.card_lines(flags))
    for ending in ((planning_input.get('module') or {}).get('judged_endings') or ()):
        # Book A run 7 (2026-12-18): Wren was home, and the ending that was Kit's to declare sat in
        # the packet's module block with no word on her card, so the story never ended.
        lines.append('The book ends (%s) when: %s Only you can say it has happened: in the turn play meets it, '
                     'declare module_ending {"id": "%s", "why": "<what happened>"}.'
                     % (ending['kind'], str(ending['text']).strip(), ending['id']))
    held = planning_input.get('held_description')
    if held:
        lines.append(f"The roll is in ({held['roll']}): deliver the held {held['kind']} description now, "
                     'scaled to the result (held_description); not another call.')
    elif body['kind'] in STALL_KINDS and not body.get('story_due') and \
            not (runtime.load()[1].get('pending_check') or {}).get('held'):
        lines.append('An earned check (roll_call) may open this; the description waits for the roll.')
    # Her card (runtime/kit_card.py): where things stand, what he must hear, what he can't know
    # yet, and how a good DM plays this move, read before she rules.
    try:
        from . import kit_card
        revision, saved = runtime.load()
        after = runtime.preview_state(revision, list(body.get('events') or []))
        spine = turn_spine(body.get('action'), after) or {}
        lines += kit_card.lines(runtime.source(), after, body, planning_input,
                                (spine.get('player_move') or {}).get('kind'), notebook_state=saved)
        knowing = kit_card.knowledge_line(body.get('knowledge_read'))
        if knowing:
            lines.append(knowing)
        said = kit_card.player_words(body)
        if said:
            lines.insert(0, said)  # a DM starts from what the player said
    except (InvalidChange, KeyError, TypeError, ValueError):
        pass  # the card informs; a turn never fails for want of it
    return lines


HOST_STAMPS = ('received_at', 'model_sent_at', 'model_done_at', 'shown_at')


def check_stamps(stamps):
    """Host stamps are epoch seconds under their known names (HOST_TIMING.md)."""
    require(isinstance(stamps, dict) and set(stamps) <= set(HOST_STAMPS) and
            all(type(value) in (int, float) and value > 0 for value in stamps.values()),
            f'Host stamps are epoch seconds named {", ".join(HOST_STAMPS)}')
    return {key: float(value) for key, value in stamps.items()}


def turn_latency(timing):
    """End-to-end time for one turn, from the player's message to Kit's first playable line,
    split into host, runtime, model, validation and retry. Durations the host did not stamp are
    None and named in ``missing``; nothing is guessed."""
    timing = timing or {}
    stamps = timing.get('host_stamps') or {}
    attempts = timing.get('attempts') or []
    missing = [key for key in HOST_STAMPS if key not in stamps and not (
        key in ('model_sent_at', 'model_done_at') and attempts and all(key in a for a in attempts))]
    span = lambda a, b: round(b - a, 3) if a is not None and b is not None else None
    model = [span(a.get('model_sent_at'), a.get('model_done_at')) for a in attempts]
    model_s = round(sum(model), 3) if model and None not in model else None
    first_sent = next((a['model_sent_at'] for a in attempts if 'model_sent_at' in a), None)
    rejected = [a for a in attempts if a['outcome'] == 'rejected']
    last_done = attempts[-1].get('model_done_at') if attempts else None
    retry_s = span(rejected[0].get('model_done_at'), last_done) if rejected else 0.0
    received, shown = stamps.get('received_at'), stamps.get('shown_at')
    end = span(received, shown)
    runtime_s = (timing.get('runtime_prepare_ms') or 0) / 1000
    validation_ms = round(sum(a.get('validation_ms') or 0 for a in attempts), 2)
    host = None
    if end is not None and model_s is not None:
        host = round(end - model_s - runtime_s - validation_ms / 1000, 3)
    return {'end_to_end_s': end, 'host_s': host,
            'host_before_prepare_s': span(received, timing.get('prepare_started_at')),
            'host_prepare_to_model_s': span(timing.get('prepared_at'), first_sent),
            'runtime_prepare_ms': timing.get('runtime_prepare_ms'), 'model_s': model_s,
            'validation_ms': validation_ms, 'retry_s': retry_s, 'rejects': len(rejected),
            'shown_after_commit_s': span(timing.get('committed_at'), shown),
            'packet_bytes': timing.get('packet_bytes'),
            'output_bytes': [a['output_bytes'] for a in attempts], 'missing': missing}


# Engine wording that must never reach the player word for word (#97 review P2): the
# message is for the host; player_message is what Kit may say at the table.
_ENGINE_SENTENCES = _lazy.regex(r"[^.!?]*\b(?:No turn was committed|in this slice|test slice|room/rules ruling|"
                               r"noted in the public history|engine|host)\b[^.!?]*[.!?]\s*", re.I)
PLAYER_SAFE_UNSUPPORTED = ("That one needs the DM's call. Say a little more about how you go about it, "
                           "or try it another way.")


def player_message(message):
    """A player-safe line for a pending ruling: no engine or test-slice wording."""
    text = str(message or '')
    if text.startswith(UNSUPPORTED_RULING):
        return PLAYER_SAFE_UNSUPPORTED
    if re.search(r'\b(?:slice)\b', text, re.I):
        return "That isn't something you can make happen here yet. Try it another way."
    safe = _ENGINE_SENTENCES.sub('', text).strip()
    return safe or "Hold on: say a little more about what you do."


def unsupported_line(action, state):
    """Kit's own words for a deed she needs more on (Nagatha, after 01dc0a6): the player's words
    back, and what she needs. A bare reaction named outside its moment ('Shield.') is told it
    waits for one, with nothing spent."""
    words = re.sub(r'\s+', ' ', QUOTED_SPEECH.sub(' ', str(action or ''))).strip(' .,;!?')
    words = re.sub(r'^I\s+', '', words)
    bare = words.casefold()
    for entry in (kit_reactions.current(state).get('reactions') or ()):
        name = str(entry.get('name') or '')
        if name and bare in (name.casefold(), f'cast {name.casefold()}', f'i cast {name.casefold()}'):
            return (f"{name}'s a reaction, and nothing's swinging at you this second. Keep it in your back "
                    "pocket; I'll stop the moment something earns it. Nothing spent.")
    if not words:
        return PLAYER_SAFE_UNSUPPORTED
    return (f'"{words[0].upper() + words[1:]}": I love it, but show me. What does that look like, where are you '
            "and what are your hands doing? Give me that and I'll make the call. Nothing's moved yet.")


def clause_ruling(steps):
    """A message holding a deed the engine cannot read with confidence (#101 review at 5dd307f):
    one pending ruling for Kit's call, nothing in the message committed. Its clause record marks
    that clause 'ruling' and the ones after it (or around it) 'waits'."""
    ruled = next(step for step in steps if step['act'].get('kind') == 'ruling')
    words = re.sub(r'\s+', ' ', ruled['text']).strip(' .,;')
    words = re.sub(r'^(?:and|then|so)\s+', '', words, flags=re.I)
    words = re.sub(r'^I\s+', '', words)
    exc = PendingRuling(f'"{words}" needs the DM\'s call. Say how you go about it, or try it another way; nothing '
                        'else in that message has happened yet.', attempt=True)
    exc.clauses = [{'index': i, 'total': len(steps), 'text': step['text'][:120],
                    'outcome': 'ruling' if step['act'].get('kind') == 'ruling' else 'waits'}
                   for i, step in enumerate(steps, 1)]
    return exc


def pending_ruling_result(exc):
    """The host-facing result of a PendingRuling: shown to the player, nothing committed.
    ``message`` is the engine's; ``player_message`` is the one Kit may relay."""
    result = {'stage': 'pending_ruling', 'message': str(exc),
              'player_message': getattr(exc, 'player_line', None) or player_message(str(exc)),
              'committed': False}
    if getattr(exc, 'host_error', None):
        result['host_error'] = exc.host_error
    if getattr(exc, 'clauses', None):
        result['clauses'] = exc.clauses
    if getattr(exc, 'recorded_revision', None) is not None:
        result.update(attempt_recorded=True, revision=exc.recorded_revision)
    return result


def window_voice_core():
    """Brendon's Voice Spec from the personality core (~1 KB): enough to stay Kit in a window line."""
    text = personality_core_text()
    found = re.search(r"## Brendon's Voice Spec.*?(?=\n## |\Z)", text, re.S)
    return (found.group(0) if found else text[:1200]).strip()


PERSONA_REFRESH_NOTE = ("A new scene, or a long one. This is Kit's whole personality again, the same text as "
                        "at load. Read it before you narrate, her North Star first, and play this scene as her.")


PERSONA_REFRESH_EVERY = 10  # packets in one scene before her whole personality comes again


def persona_refresh_reason(recent, scene, fighting):
    """Why the whole personality core goes out with this packet, or None.

    Once per scene: the first packet of a session (or after a resume), the first in a room or
    area the last refresh was not in, and the first after a fight ends. A long scene in one
    place (a tavern conversation) gets it again every PERSONA_REFRESH_EVERY packets: the host
    drifts back to being an assistant over many turns, so the reminder comes on a clock, not on
    a guess at whether it slipped.
    """
    rows = [row['persona'] for row in recent or () if isinstance(row.get('persona'), dict)]
    if not rows:
        return 'session_start'
    last = rows[-1]
    if list(last.get('scene') or []) != list(scene):
        return 'new_room'
    if last.get('fighting') and not fighting:
        return 'fight_over'
    since = 0
    for row in reversed(rows):
        if row.get('refreshed'):
            break
        since += 1
    if since >= PERSONA_REFRESH_EVERY - 1:
        return 'long_scene'
    return None


def window_scene(runtime, state):
    """The scene a window line sits in: the area and what the player can see there (no hidden facts)."""
    view = runtime._player_view(runtime.source(), state) or {}
    return {'area': view.get('area'), 'known_facts_here': list(view.get('known_facts_here') or ())[:6],
            'actors': [a.get('name') if isinstance(a, dict) else a for a in view.get('actors') or ()][:6]}


class KitChatBridge:
    """Host this model loop in an assistant chat, with no API credential in Python."""
    def __init__(self, runtime, adjudicator=None, manifests=False, compact=None, world_response=False):
        """``manifests``: send one-pass packets in three layers (kit_manifest; the live CLI
        does). Off by default, so staged evals and the Python API see the full packet.
        ``compact``: layered packets in compact mode (kit_telemetry); None reads the mode
        recorded in the save (start --compact), which defaults to full."""
        self.runtime = runtime
        self.world_response = world_response
        self.adjudicator = adjudicator or RoomAdjudicator()
        self.manifests = manifests
        self.compact = (kit_telemetry.packet_mode(runtime.db) == 'compact') if compact is None else bool(compact)

    def try_prepare(self, *args, **kwargs):
        """prepare() for hosts: a pending ruling never crashes the turn. It comes back as a
        structured result (stage pending_ruling, nothing committed) that the host shows the
        player; the CLI uses this too, so every host handles a ruling the same way."""
        action = kwargs.get('action', args[0] if args else None)
        try:
            from . import kit_skim
            if not kwargs.get('opening'):
                hinted = kit_skim.named_start(self.runtime, action)
                if hinted:
                    return hinted
            return self._with_book_ruling(self.prepare(*args, **kwargs), action)
        except PendingRuling as exc:
            from . import kit_skim
            hinted = kit_skim.named_start(self.runtime, action)
            if hinted:
                return hinted
            return self._with_book_ruling(pending_ruling_result(exc), action)
        except InvalidChange as exc:
            if 'Initialize a session first' in str(exc):
                from . import kit_skim
                hinted = kit_skim.named_start(self.runtime, action)
                if hinted:
                    return hinted
            raise

    @_stale_guided
    def prepare(self, action=None, turn_id=None, use_memory=True, one_pass=False, opening=False,
                performance_variant=None, table_talk=False, host_stamps=None):
        """Stage a turn. One-pass turns fix their performer variant here (default
        DEFAULT_BRIDGE_VARIANT); staged turns choose it at decide. ``table_talk``: the host
        marks the line as the player talking to Kit mid-scene (meta mode, never adjudicated,
        recorded as table talk); the hidden-information guards still apply."""
        if isinstance(self.adjudicator, RoomAdjudicator):
            self.adjudicator.perceivable = perceivable_lines(self.runtime)
            self.adjudicator.db = self.runtime.path  # a way on is read against this save
        turn_id = turn_id or str(uuid.uuid4())
        started = time.time()
        clock = time.perf_counter()
        stamps = check_stamps(host_stamps or {})
        require(one_pass or performance_variant is None,
                'A staged turn chooses its performance variant at decide')
        if one_pass:
            performance_variant = check_variant(performance_variant or DEFAULT_BRIDGE_VARIANT)
        held = self._turn_waiting(turn_id, action)
        if held is not None:
            return held
        if self.world_response and not table_talk:
            from . import kit_situation
            situation = kit_situation.prepare(self.runtime, action, turn_id, one_pass=one_pass, entry=opening)
            if situation is not None:
                return self._answered(turn_id, 'world_response', situation)
        pushed = self._open_ask_pushback(action)
        rolled = pushed if isinstance(pushed, Resolution) else None
        if pushed is not None and rolled is None:
            return self._answered(turn_id, 'roll_pushback', pushed)
        reading = self._prepared_reading(action) if rolled is None else None
        if reading is not None:
            rolled = _reading_resolution(reading, action)
        if rolled is None and action and not opening and not table_talk:
            rolled = self._verified_roll_answer(action)
            if isinstance(rolled, dict):
                return self._answered(turn_id, 'knowledge_roll', rolled)  # her recall turn
            if isinstance(rolled, Resolution) and rolled.kind != 'initiative_rolled' and \
                    (self.runtime.load()[1].get('pending_check') or {}).get('skill'):
                # The number bound to the roll that was waiting is the tools' reading too: hers to
                # confirm (roll_answer), with the outcome the dice gave.
                waiting = self.runtime.load()[1]['pending_check']
                reading = {'kind': 'bound', 'total': roll_total(str(action)) or _answer_total(str(action), waiting['skill']),
                           'skill': waiting['skill'], 'dc': waiting.get('dc'), 'result': None, 'line': None,
                           'secret': waiting.get('secret'), 'said': str(action)[:200],
                           'certainty': _roll_certainty(str(action), waiting['skill']),
                           'as_roll': list(rolled.events), 'public': rolled.public_event}
                rolled = _reading_resolution(reading, action, kind=rolled.kind)
        from . import kit_perform, kit_skim
        # Words in quotation marks are the PC speaking in the scene ("What does the book say,
        # Captain?"): someone present hears them. Never table talk to Kit (a purchased-book
        # playtest: the captain's answer was refused because no NPC heard the question).
        in_character = bool(action and QUOTED_SPEECH.search(str(action).translate(_TYPOGRAPHIC)))
        knowledge_ask = bool(
            action and rolled is None and not in_character and (kit_skim._LOOKUP.search(str(action))
                                             or kit_perform.is_knowledge_question(action)))
        knowledge_read = None
        if knowledge_ask:
            # The player asked the DM what their character knows. Kit answers or calls the roll
            # herself (roll_call); the engine only reads whether it goes beyond their background
            # and never calls the roll in her place (Brendon, 2026-12-14: tools, not rules).
            knowledge_read = self._knowledge_read(action)
            table_talk = True
        elif action and rolled is None and not opening and not in_character and \
                kit_moves.classify(str(action)) == 'ask_dm':
            # A rules question ("Do I need to roll...", "Can I use my bonus action...") is the
            # player asking the DM, whatever the stance: Kit answers it; nothing in the room
            # hears it and any pending roll still waits.
            table_talk = True
        knowledge_answer = self._knowledge_answer(action) if knowledge_ask else None
        fault = None
        self.runtime.flush_queued_attempts()  # refused attempts held while a turn was waiting
        if opening:
            require(action is None and not table_talk, 'Room opening does not take a player action')
            revision, body, planning_input = prepare_opening(self.runtime, one_pass=one_pass)
        else:
            try:
                revision, body, planning_input = prepare_turn(
                    self.runtime, self.adjudicator, action, use_memory, one_pass=one_pass,
                    table_talk=table_talk, resolution=rolled)
            except EngineInterstitial as raised:
                return self._answered(turn_id, 'combat_window', self._window_voice(turn_id, action, raised.revision, raised.resolution, started, clock, stamps))
            except WindowAnswer as asked:
                return self._answered(turn_id, 'combat_window_answer', self._window_answer(turn_id, action, asked, started, clock, stamps))
            except PendingRuling as exc:
                ruled = self._hers_to_rule(action, exc)
                if ruled is None:
                    self._held(action, exc)
                fault = getattr(exc, 'host_error', None)
                revision, body, planning_input = prepare_turn(
                    self.runtime, self.adjudicator, action, use_memory, one_pass=one_pass, resolution=ruled)
        if reading is not None:
            body['roll_reading'] = reading  # on her screen; her roll_answer decides at commit
        if knowledge_answer:
            body['knowledge_answer'] = knowledge_answer  # what their background covers, for her
        if knowledge_read:
            body['knowledge_read'] = knowledge_read
        packet = self._answered(turn_id, 'kit', self._with_book_ruling(
            self._stage(turn_id, revision, body, planning_input, one_pass, performance_variant, started, clock,
                        stamps),
            action), kind=body.get('kind'))
        if fault and isinstance(packet, dict):
            packet['host_error'] = fault  # the host sees what broke; the player hears only Kit
        return packet

    def _open_ask_pushback(self, action):
        """The player argues the skill of the roll Kit is waiting on ("shouldn't scanning the brush
        be Perception?"), with or without the number. One exchange: Kit weighs it and makes the
        call (Brendon, 2026-10-04), and a number that came with it resolves the stored act at
        once. The open ask keeps its reason, so the act is never re-read from the new words and
        the PC never moves (fullrun-01 T5: "You go ahead.")."""
        if not action or not isinstance(action, str) or not action.strip():
            return None
        try:
            revision, state = self.runtime.load()
        except (KeyError, InvalidChange):
            return None
        pending = state.get('pending_check') or {}
        if not pending.get('skill') or pending.get('exit') or pending.get('held'):
            return None
        ask = kit_moves.open_ask_from_state(state)
        given = kit_moves.answer_of(action, ask)
        if not given['pushback']:
            return None
        called = pending['skill']
        stored = pending.get('action') or pending.get('asked') or ''
        skill, accepted, why = kit_moves.rule_pushback(called, given['pushback'], stored)
        stored = str(stored).strip().rstrip('.!?')  # quoted mid-sentence below
        # Kit rules the pushback (docs/rebuild/KIT_RULES_THE_TURN.md): the tools weigh which skill
        # fits and say why, on her card; her roll_call decides. The waiting roll stays open
        # until she calls another one or it is answered.
        asked = given['pushback'].replace('_', ' ').title()
        kept = called.replace('_', ' ').title()
        name = skill.replace('_', ' ').title()
        if accepted and given['total'] is not None:
            # The rules agree and the number came with it: read it as the roll the rules fit.
            trial = copy.deepcopy(state)
            trial['pending_check'] = {**pending, 'skill': skill, 'ability': pc_sheet.SKILLS[skill]}
            self.adjudicator.mount(self.runtime.source())
            resolution = self.adjudicator.resolve('%s %d' % (skill.replace('_', ' '), given['total']),
                                                  revision, trial)
            if resolution.kind in ('called_check', 'stealth', 'check'):
                change = {'type': 'pending_check', 'check': trial['pending_check'],
                          'evidence': 'The player argued for %s and the rules agree (%s).' % (name, why)}
                return Resolution(resolution.kind, resolution.public_event, [change] + list(resolution.events))
        if accepted:
            hint = ('The player asked to roll %s instead of %s for "%s". The rules agree: %s. It is your call: '
                    'if you agree, calling for the %s roll (roll_call) fits; if not, telling them why and calling '
                    'for %s again works.' % (asked, kept, stored, why, name, kept))
        else:
            hint = ('The player asked to roll %s instead of %s for "%s". The rules say it stays %s%s.%s It is '
                    'your call: if you agree, telling them why and asking for the %s roll again fits; if you '
                    'disagree, calling for %s (roll_call) works.'
                    % (asked, kept, stored, kept, (': ' + why) if why and why != 'no change' else '',
                       (' Their number (%d) was for %s, so it does not answer this roll.' % (given['total'], asked))
                       if given['total'] is not None else '', kept, asked))
        return Resolution('kit_ruling', hint, [{'type': 'beat', 'tags': ['table_talk', 'roll_pushback'],
                                                      'evidence': 'The player pushed back on the %s roll.' % kept}])

    def _verified_roll_answer(self, action):
        """Source-attested checks resolve through prepare, with one authoritative commit.

        This is the same bridge used by a real chat host. A pre-existing roll call
        is the authority for assigning the player's bare number to a skill.
        Without that call, a number is a question, not a phantom check.

        Legacy skim only (``_opening_verified`` is set by kit_skim alone). Returns the
        Resolution the number settles (Kit's turn to tell, through prepare_turn), a knowledge
        recall packet (already her turn), or None. Never speaks for her.
        """
        if action is None or not isinstance(action, str) or not action.strip():
            return None
        try:
            source = self.runtime.source()
            if source.get('_opening_verified') is not True:
                return None
            revision, state = self.runtime.load()
        except (KeyError, InvalidChange):
            return None
        pending = state.get('pending_check') or {}
        total = roll_total(action)
        if total is None and pending:
            total = _answer_total(action, str(pending.get('skill') or ''))
        if total is None:
            return None
        if is_knowledge_roll(pending):
            return self._resolve_knowledge_recall(action, total, pending, revision)
        if not pending and (state.get('combat') or {}).get('status') == 'awaiting_initiative':
            # The native Fight owns this roll. Do not consume it as an unassigned
            # number before the normal adjudicator can advance the encounter.
            return None
        if not pending and state_context.combat_view(state).get('initiative_pending') and \
                not (state.get('combat') or {}).get('status'):
            # The fight is on (a recorded encounter) and initiative is owed: the number is it.
            return Resolution('initiative_rolled', 'Initiative %d.' % total, [
                {'type': 'initiative_rolled', 'total': total,
                 'evidence': 'The player rolled initiative %d for the fight in progress.' % total}])
        if not pending:
            return Resolution('kit_ruling', 'What is the %d for? Tell me which roll you made.' % total, [
                {'type': 'beat', 'tags': ['clarify', 'unassigned_roll'],
                 'evidence': 'An unassigned roll was supplied. No fictional action or check was resolved.'}])
        self.adjudicator.mount(source)
        resolution = self.adjudicator.resolve(action, revision, state)
        answers = ('called_check', 'stealth', 'check', 'combat_interstitial', 'combat_round')
        if resolution.kind not in answers and pending.get('skill') and not pending.get('exit'):
            # The open ask carries its reason: a number that came wrapped in a question or table
            # talk ("shouldn't that be Perception? I rolled a 15") resolves the act Kit asked
            # about, never a fresh reading of the new words (fullrun-01 T5).
            roll_only = '%s %d' % (str(pending['skill']).replace('_', ' '), total)
            resolution = self.adjudicator.resolve(roll_only, revision, state)
        if resolution.kind not in answers:
            return None
        # The dice are bound to the roll that was waiting; the result is Kit's turn to tell
        # (docs/rebuild/KIT_RULES_THE_TURN.md): its events commit with her words, never before.
        return resolution

    def _prepared_reading(self, action):
        """The tools' reading of a number typed while a prepared check waits (Kit-first loop:
        the Python reads, Kit rules). Nothing is committed here: the reading goes on her screen
        with its certainty and her pass or fail line, and her roll_answer decides (see
        _roll_if_she_says). Words that are no answer make the prepared outcome stale and fall
        through to a normal turn. A held description still waits on Kit's narration."""
        if not action or not str(action).strip() or is_ooc(action):
            return None
        revision, state = self.runtime.load()
        pending = state.get('pending_check') or {}
        prepared = state.get('prepared_roll')
        if not prepared or pending.get('held'):
            return None
        text = str(action)
        skill = pending.get('skill') or prepared.get('skill') or ''
        total = _answer_total(text, skill)
        if total is None:
            # A number inside other words may still be his roll: the tools read it, unsure, and
            # she rules (never the tools deciding it is no roll and dropping her prepared lines).
            numbers = re.findall(r'(?<![\w.])(\d{1,2})(?![\w.])', text)
            total = int(numbers[0]) if len(numbers) == 1 and 1 <= int(numbers[0]) <= 40 else None
        answers = total is not None  # a question with a number is read too, unsure (_roll_certainty)
        if not answers:
            # Anything but the answer and the roll: the prepared lines must not land on it.
            self.runtime.commit(
                f'stale-{revision}', revision,
                [{'type': 'prepared_roll', 'clear': True,
                  'evidence': 'The player did something else. The prepared check outcome is stale.'}])
            return None
        if not prepared.get('dc'):
            # She called it with no target number: what the roll finds is hers to rule, not a
            # default DC's (Book A rerun, 2026-12-15: Persuasion 10 settled as a fail on its own).
            return None
        dc = prepared['dc']
        result = kit_rolls.roll_outcome(total, dc)
        band = 'high' if total >= dc + 5 else result
        spoken = (prepared.get('bands') or {}).get(band) or (prepared.get('bands') or {}).get(result)
        if not spoken:
            return None
        if '?' not in spoken:
            spoken += '\nKit: What do you do?'
        events = []
        if result == 'pass' and prepared.get('secret'):
            # The one reveal (kit_secrets): the secret this roll was called for is earned.
            from . import kit_secrets
            try:
                events += kit_secrets.reveal_events(
                    self.runtime.source(), state, prepared['secret'], 'check',
                    f'{skill} {total} against DC {dc} passed the check Kit called for '
                    f'{prepared["secret"]}.', skill=skill)
            except ValueError as exc:
                events.append({'type': 'beat', 'tags': ['secret_refused'],
                               'evidence': f'The pass reveals nothing: {exc}'[:400]})
        events += [
            {'type': 'beat', 'tags': ['prepared_roll', 'check', result],
             'evidence': f'Prepared {band} for {skill} {total}. {text[:200]}'},
            {'type': 'pending_check', 'check': None,
             'rolled': {'skill': skill, 'total': total, 'dc': dc, 'result': result},
             'evidence': f'The {skill} check called on turn {pending.get("called_turn")} is rolled.'},
            {'type': 'prepared_roll', 'clear': True, 'evidence': 'The prepared outcome was used.'},
        ]
        public = f'You roll {skill.replace("_", " ").title()}: {total}.'
        return {'kind': 'prepared', 'total': total, 'skill': skill, 'dc': dc, 'result': result,
                'line': re.sub(r'^(?:Kit:\s*)+', '', spoken.replace('\nKit: What do you do?', '')).strip(),
                'secret': prepared.get('secret'),
                'certainty': _roll_certainty(text, skill), 'said': text[:200],
                'as_roll': events, 'public': public}

    def _turn_waiting(self, turn_id, action):
        """Lifecycle guard (postmortem, opening + "Yes."): while a turn is prepared and waiting at
        the current revision, prepare stages nothing and records nothing. It returns turn_pending
        with the exact complete command. Re-preparing the waiting turn's own id is allowed."""
        waiting = kit_lifecycle.state_of(self.runtime.db)
        pending = waiting.get('pending_turn_id')
        if pending is None or pending == turn_id:
            return None
        opening = waiting['state'] == 'ready'
        if opening and kit_lifecycle.is_ready_yes(action):
            # A bare "Yes." / "begin" is the player starting, not a new turn and not a
            # turn_pending the host has to notice. Commit the opening from its own read-aloud.
            return self._commit_pending_opening(pending, action)
        if not opening and not kit_lifecycle.is_confirmation(action):
            return None  # a new player action supersedes a waiting turn (#150 queue rules)
        return kit_lifecycle.turn_pending(self.runtime.path, pending, opening, action)

    def _commit_pending_opening(self, turn_id, action):
        pending = self.runtime.pending_kit_turn(turn_id)
        body = pending['body']
        spoken = _opening_spoken(self.runtime, body)
        public = str(body.get('public_event') or spoken)
        record = {'player_input': str(action).strip(), 'public_event': public, 'spoken': spoken,
                  'trace': {'appraisal': {}, 'observed_event': public, 'move': 'world_description'}}
        events = list(body.get('events') or [])
        if not events:
            events = [{'type': 'beat', 'tags': ['scene_entry'], 'evidence': public}]
        revision = self.runtime.commit_kit_turn(
            turn_id, pending['revision'], events, record, consume_pending=False)
        with self.runtime.db:
            self.runtime.db.execute('DELETE FROM kit_pending WHERE turn_id=?', (turn_id,))
        try:
            from . import kit_prefetch, kit_skim
            data = kit_skim._read(self.runtime.path)
            kit_prefetch.stash(self.runtime.path, data.get('scene_key'),
                               data.get('beat') if isinstance(data.get('beat'), dict) else None)
        except Exception:
            pass
        return {'stage': 'opening_committed', 'committed': True, 'turn_id': turn_id,
                'pending_kind': 'opening', 'confirmation': True, 'spoken': spoken,
                'public_event': public, 'revision': revision, 'input_recorded': False}

    def _hers_to_rule(self, action, exc):
        """An in-fiction attempt the engine has no ruling for (exc.unsettled: an unsupported act,
        a feature the room file has no line for), out of a fight: the DM rules it
        (docs/rebuild/KIT_RULES_THE_TURN.md). Her turn, with the tools' line as a suggestion on her
        card; never a canned refusal. None leaves it a pending ruling: a roll the rules already ask
        for (an attack, initiative), a question about the player's input, or a fight, where
        combat_acts already brings the act to her."""
        way = getattr(exc, 'way_unready', None)
        if way:
            # The page for the next place won't load (a room file the tools can't mount). At the
            # table a DM whose notes are missing still keeps the player in the world: the way is
            # blocked, not reachable yet, or she asks what else he does. The host sees the fault;
            # the player hears only her (free play, 2026-12-19: "I can't run that room yet"
            # reached the player 15 times, from the tools, never her).
            event = {'type': 'beat', 'tags': ['attempt', 'kit_ruling', 'way_unready'],
                     'evidence': f'Player says: {str(action)[:300]}. They mean to go by {way}, and the tools cannot '
                                 'load the place it leads to, so they cannot arrive there this turn. They stay where '
                                 'they are. Tell them in your own words, in the world (the way is blocked, flooded, '
                                 'not open yet) or plainly as Kit if they ask, and let them choose what to do instead.'}
            return Resolution('kit_ruling', f'The tools cannot load the place {way} leads to, so they cannot '
                              'arrive there this turn and stay where they are. Tell them in the world (blocked, '
                              'flooded, not open yet) and let them choose what to do instead.', [event])
        if getattr(exc, 'host_input', False):
            return None  # a setup step for the host (no sheet loaded), not a moment of play
        state = self.runtime.load()[1]
        if getattr(exc, 'rules_roll', False) or getattr(exc, 'host_error', None) or \
                state_context.in_combat(state) or kit_combat.pc_incapacitated(state):
            # The rules want something first (an attack roll, initiative, a death save, whose turn
            # it is), or the tools hit a fault. The screen warns her; she tells him, calls the roll
            # herself, or rules otherwise. The Python never says it to the player (Kit-first loop,
            # Brendon 2026-12-19: it can warn her of rules; it never speaks for her).
            said = player_message(str(exc))
            event = {'type': 'beat', 'tags': ['attempt', 'kit_ruling', 'tools_rules'],
                     'evidence': f'Player says: {str(action)[:300]}. Your tools say the rules want this first: '
                                 f'{said} Tell them in your own words, call the roll yourself (roll_call), or rule '
                                 'it another way. Nothing hidden is learned unless a called check succeeds.'}
            return Resolution('kit_ruling', f'The rules want this first: {said}', [event])
        if not getattr(exc, 'unsettled', False):
            # The tools could not read him (which way, whose words, what with): out of a fight the
            # question is hers to ask in her own voice, or to rule past, never the tools' line to
            # the player (free play, 2026-12-18: "The way to the grinding floor or the way to the
            # wheel pit?" reached the player with Kit never seeing the turn).
            asked = player_message(str(exc))
            event = {'type': 'beat', 'tags': ['attempt', 'kit_ruling', 'tools_unsure'],
                     'evidence': f'Player says: {str(action)[:300]}. The tools could not tell what they mean '
                                 f'({asked}). Kit asks them in her own words (ask_player) or rules what they most '
                                 'likely meant. Nothing hidden is learned unless a called check succeeds.'}
            return Resolution('kit_ruling', asked, [event])
        event = {'type': 'beat', 'tags': ['attempt', 'kit_ruling'],
                 'evidence': f'Player attempts: {str(action)[:300]}. Nothing rolled yet; Kit rules the outcome '
                             'as an ordinary turn and may call a check (roll_call). Nothing hidden is learned '
                             'unless a called check succeeds.'}
        return Resolution('kit_ruling', player_message(str(exc)), [event])

    def _held(self, action, exc):
        """Main's pending ruling for a held input: logged, a refused attempt recorded in the public
        history, raised to the host. Nothing else commits."""
        kit_handoff.log_held(self.runtime, action, exc)  # telemetry: the input was held
        if not exc.attempt:
            raise exc
        # Record the refused attempt publicly so the next turn can refer to it.
        recorded = self.runtime.record_refused_attempt(action, str(exc))
        ruling = PendingRuling(f'{exc} ' + ('The attempt is noted in the public history.' if recorded is not None else
                                             'The attempt joins the public history once the turn in progress '
                                             'is committed; that turn is still current.'), attempt=True)
        ruling.recorded_revision = recorded
        raise ruling from exc

    def _with_book_ruling(self, packet, action):
        """Hand the host the book's own ruling when the action matches one."""
        packet = self._with_host_facts(packet, action)
        if not isinstance(packet, dict) or not action:
            return packet
        if packet.get('stage') in ('opening_committed', 'lookup', 'turn_pending'):
            return packet
        try:
            from . import kit_rulings, kit_skim
            data = kit_skim._read(self.runtime.path)
            hit = kit_rulings.for_action(
                self.runtime.path, action,
                data.get('scene_key') or data.get('design_start_name'))
        except Exception:
            hit = None
        if not hit:
            return packet
        packet = dict(packet)
        packet['book_ruling'] = hit
        packet['source_verified'] = True
        return packet

    def _knowledge_answer(self, action):
        """The no-roll answer line for a knowledge question the background covers, or None."""
        try:
            from . import kit_perform
            return knowledge_answer_line(kit_perform.host_facts_for(self.runtime, action, kind='lookup'))
        except Exception:
            return None

    def _knowledge_read(self, action):
        """The engine's read of a knowledge question, for Kit's card: {'beyond': bool, 'skill'}."""
        from . import kit_perform
        try:
            decision = (kit_perform.host_facts_for(self.runtime, action, kind='lookup') or {}).get('knowledge') or {}
        except Exception:  # noqa: BLE001 - the read informs her; a turn never fails for want of it
            return None
        if decision.get('mode') == 'check' and decision.get('skill'):
            return {'beyond': True, 'skill': decision['skill']}
        return {'beyond': False, 'skill': decision.get('skill')} if decision else None

    def _knowledge_lookup_ask(self, action):
        """Call one knowledge check when the question goes beyond the baseline (no longer used by
        prepare: Kit calls it herself; kept for direct callers)."""
        from . import kit_perform, pc_sheet
        try:
            facts = kit_perform.host_facts_for(self.runtime, action, kind='lookup')
        except Exception:
            facts = None
        decision = (facts or {}).get('knowledge') or {}
        if decision.get('mode') != 'check' or not decision.get('skill'):
            return None
        skill = decision['skill']
        ability = (pc_sheet.SKILLS or {}).get(skill) or 'int'
        revision, _state = self.runtime.load()
        public = 'Roll %s.' % skill.replace('_', ' ').title()
        events = [
            {'type': 'beat', 'tags': ['check_called', 'knowledge'],
             'evidence': 'The question goes beyond the character baseline. The DC stays back here.'},
            {'type': 'pending_check', 'check': {
                'skill': skill, 'ability': ability, 'target': 'none',
                'called_turn': 'knowledge', 'action': action,
                'reason': 'knowledge',
                'open_ask': kit_moves.open_ask('roll', action, action, skill=skill,
                                               why='what the character knows, beyond the baseline'),
            }, 'evidence': 'A knowledge check was called. The DC is not shown.'},
        ]
        turn_id = 'knowledge-%s' % revision
        committed = self.runtime.commit(turn_id, revision, events)
        return {
            'stage': 'called_roll', 'committed': True,
            'spoken': 'Kit: %s' % public,
            'turn_id': turn_id, 'public_event': public, 'revision': committed,
            'host_facts': facts,
        }

    def _resolve_knowledge_recall(self, action, total, pending, revision):
        """Record the check tier and hand the host the packet to write the answer."""
        from . import kit_perform, kit_skim
        import uuid as _uuid
        tier = kit_perform.knowledge_tier(total)
        original = pending.get('action') or pending.get('asked') or action
        events = [
            {'type': 'beat', 'tags': ['knowledge', tier],
             'evidence': 'A knowledge check was answered. The tier is recorded; no DC is spoken.'},
            {'type': 'pending_check', 'check': None,
             'evidence': 'The knowledge check is rolled.'},
        ]
        committed = self.runtime.commit('knowledge-roll-%s' % revision, revision, events)
        data = kit_skim._read(self.runtime.path) or {}
        data['knowledge_result'] = {
            'tier': tier, 'skill': pending.get('skill'), 'question': original,
        }
        kit_skim._write(self.runtime.path, data)
        turn_id = str(_uuid.uuid4())
        # The turn's player input is the line just said (the roll), never the earlier question:
        # the question rides along as what the roll answers (v0.11.2 recheck T8).
        said = str(action).strip()
        recall = Resolution('knowledge', 'You think back on what you know.', [
            {'type': 'beat', 'tags': ['table_talk', 'knowledge_recall'],
             'evidence': 'Knowledge roll %s (%s tier) answers the earlier question: %s'
                         % (said[:40], tier, str(original)[:300])}])
        revision2, body, planning_input = prepare_turn(
            self.runtime, self.adjudicator, said, True, one_pass=True, table_talk=True, resolution=recall)
        body['knowledge_question'] = str(original)[:300]
        try:
            facts = kit_perform.host_facts_for(self.runtime, original, kind='lookup')
        except Exception:
            facts = None
        body['knowledge_tier'] = tier
        body['knowledge_answer'] = knowledge_recall_line(facts, tier, original)
        packet = self._stage(turn_id, revision2, body, planning_input, True,
                             DEFAULT_BRIDGE_VARIANT, time.time(), time.perf_counter(), {})
        packet = self._with_host_facts(packet, original)
        if facts and not packet.get('host_facts'):
            packet['host_facts'] = facts
        packet['revision'] = committed
        packet['check_outcome'] = {'tier': tier, 'skill': pending.get('skill')}
        return packet

    def _with_host_facts(self, packet, action):
        """Hand the host source-quoted facts for a Look, NPC reply, or lookup."""
        if not isinstance(packet, dict) or not action:
            return packet
        if packet.get('stage') in ('opening_committed', 'turn_pending'):
            return packet
        # A committed hop lookup already has its attested line.
        if packet.get('stage') == 'lookup' and packet.get('committed'):
            return packet
        try:
            from . import kit_perform
            facts = kit_perform.host_facts_for(self.runtime, action)
        except Exception:
            facts = None
        if not facts:
            return packet
        packet = dict(packet)
        packet['host_facts'] = facts
        return packet

    def _stage(self, turn_id, revision, body, planning_input, one_pass, performance_variant, started, clock, stamps):
        """Stage a prepared turn and build its model packet."""
        _revision, situation_state = self.runtime.load()
        from . import kit_timed_procedures
        warnings=kit_timed_procedures.warnings_here(situation_state,self.runtime.source().get('id'))
        if warnings:
            planning_input['source_warnings']={'warnings':warnings,
                'authority':'A source-prescribed warning occurred. Determine recipient actions from their source and current state; do not invent them.'}
        if situation_state.get('source_situation'):
            planning_input['source_situation'] = {
                'identity': situation_state.get('situation_identity'),
                'compiler_limits': (situation_state.get('situation_identity') or {}).get('compiler_limits',[]),
                'reading': situation_state['source_situation'],
                'authority': 'Source quotations attested; inferred goals remain host interpretation, not published facts.'}
        # E5: a Module Map room has world response on by default (its people have checked
        # goals); elsewhere it stays opt-in (--world-response).
        if (self.world_response or self.runtime.source().get('_module_map')) and not body.get('window_stage'):
            revision, _ = self.runtime.load()
            after = self.runtime.preview_state(revision, body['events'])
            offered = kit_world_response.offer(self.runtime.source(), after, body)
            if offered:
                body['world_response'] = planning_input['world_response'] = offered
        assign_roll_call_policy(body, self.runtime.source())
        body['host_mode'] = 'one_pass' if one_pass else 'staged'
        if one_pass:
            body['performance_variant'] = performance_variant
            # The engine decides how much this turn asks Kit to write (kit_router; PR4).
            body['compute'] = compute_tier(self.runtime, body, planning_input)
            if body['compute']['tier'] == 'routine':  # only a routine turn changes what Kit writes
                planning_input['compute'] = body['compute']
        spine = turn_spine(body.get('action'), self.runtime.load()[1])
        if spine:
            body['turn_spine'] = spine
        self.runtime.stage_kit_turn(turn_id, revision, body)
        # Wall clock, not monotonic: stages may run in separate processes.
        # A fresh prepare starts the rejection count over (an abandoned turn prepared again).
        self.runtime.record_kit_timing(turn_id, mode=body['host_mode'], prepared_at=time.time(),
                                       prepare_started_at=started, rejected_attempts=0,
                                       **({'performance_variant': performance_variant}
                                          if one_pass else {}))
        if stamps:
            self.stamp(turn_id, **stamps)
        warning = load_voice()[1]
        notice = {'voice_warning': warning} if warning else {}
        if body.get('memory_turn_ids') is not None:
            # Loud, not silent: the host sees that Kit's memory was cut to fit the budget.
            notice['context_warning'] = MEMORY_TRIMMED_NOTE
        if body.get('table_talk'):
            notice['table_talk'] = TABLE_TALK_NOTE
            if state_context.in_combat(self.runtime.load()[1]):
                notice['encounter'] = 'A fight is on (see combat). Answer the rules question for that situation.'
        fight = state_context.combat_view(self.runtime.load()[1])
        if fight['on']:
            # Every turn reads the one combat state (prep notes and the turn reading).
            notice['combat'] = fight
        if body.get('knowledge_tier'):
            notice['knowledge'] = KNOWLEDGE_ROLL_NOTE % body['knowledge_tier']
            if body.get('knowledge_question'):
                notice['knowledge'] += (' The roll answers the earlier question: "%s". Quote the roll line '
                                        'the player just said in reply_to.' % body['knowledge_question'])
        elif body.get('knowledge_answer'):
            notice['knowledge'] = KNOWLEDGE_NOTE
        first_try = first_try_lines(self.runtime, body, planning_input)
        if one_pass:
            # The host contract (docs/PLAY_CARD.md, runtime/kit_decision.py): short instructions and schema, once per session.
            packet = {'first_try': first_try, 'turn_id': turn_id, 'stage': 'one_pass', **notice,
                      'performance_variant': performance_variant,
                      'instructions': kit_decision.HOST_INSTRUCTIONS,
                      'act_rules': kit_acts.RULES,
                      'schema': kit_decision.HOST_SCHEMA,
                      'host_retry': kit_decision.HOST_RETRY,
                      'input': {'private': planning_input,
                                'public': public_performance_base(self.runtime, body, one_pass=True)}}
            loaded = packet_loaded(planning_input, host=True)
            if loaded:
                packet['loaded'] = loaded
        else:
            packet = {'first_try': first_try, 'turn_id': turn_id, 'stage': 'private_decision', **notice,
                      'instructions': PRIVATE_INSTRUCTIONS, 'schema': PLAN_SCHEMA,
                      'act_rules': kit_acts.RULES,
                      'performance_limits': performance_limits(), 'host_retry': HOST_RETRY_NOTE,
                      'input': planning_input}
        if spine:
            # Compact for the host (docs/PLAY_CARD.md): "look", or "move hold" with the stance.
            move = spine['player_move']
            packet['player_move'] = ' '.join(filter(None, (move['kind'], move.get('stance'))))
            if spine.get('open_ask'):
                packet['open_ask'] = spine['open_ask']
        withheld = kit_reveal.held_texts(self.runtime.source(), body.get('progressive_reveal'))
        if withheld:
            packet['input'] = kit_reveal.withhold(packet['input'], withheld)
        if one_pass:
            if body.get('kind') == 'opening':
                packet['play_card'] = play_card_text()  # its Turns section is the per-turn loop
            kit_decision.slim_packet(packet)
            from . import kit_scenes
            back = kit_scenes.revisit_view(self.runtime.load()[1], self.runtime.source().get('id'))
            if back:
                packet['place_now'] = back
                packet['first_try'] = list(packet.get('first_try') or []) + [
                    "They are back somewhere they have been before. What has changed since is in place_now; the "
                    "player has already heard the full description, so the changes are usually enough."]
        manifest = {}
        if one_pass:
            self.runtime.save_kit_packet(turn_id, packet)  # in full, before layering, for rehydrate
        if one_pass and self.manifests:
            packet, manifest = self._layer(turn_id, packet)
        # Runtime time and packet size, from the bridge's own clock (docs/architecture/HOST_TIMING.md).
        self.runtime.record_kit_timing(turn_id, runtime_prepare_ms=round((time.perf_counter() - clock) * 1000, 2),
                                       packet_bytes=_bytes(packet), **manifest)
        return packet

    def _window_voice(self, turn_id, action, revision, resolution, started, clock, stamps, restage=False):
        """An engine checkpoint (reaction window, roll call, flourish): the engine holds it and stages
        the turn; Kit voices it in a tiny model call (stage window_voice), narrating the hit or kill
        first. Nothing is committed until her lines pass (complete)."""
        state_after = self.runtime.preview_state(revision, list(resolution.events))
        waiting = (state_after.get('combat') or {}).get('awaiting') or {}
        window = window_view(self.runtime.source(), state_after, waiting)
        if restage:
            self.runtime.discard_pending_kit_turn(turn_id)
        body = {'window_stage': 'voice', 'action': action, 'host_mode': 'one_pass', 'kind': INTERSTITIAL_KIND,
                'events': list(resolution.events), 'public_event': resolution.public_event, 'window': window}
        self.runtime.stage_kit_turn(turn_id, revision, body)
        packet = {'stage': 'window_voice', 'turn_id': turn_id, 'instructions': WINDOW_VOICE_RULE,
                  'schema': WINDOW_VOICE_SCHEMA,
                  'input': {'window': window, 'narrate_first': resolution.public_event,
                            'character': (state_after.get('player_character') or {}).get('name'),
                            # Who is voicing it and where (#101 review): the voice spec, not the
                            # whole core, and the scene as the player sees it, so the tiny call
                            # stays tiny and in character.
                            'personality_core': window_voice_core(),
                            'scene': window_scene(self.runtime, state_after)}}
        # Mid-fight the host can lose this packet like any other: rehydrate gives it back, so
        # the host never has to leave the table to find the window (a purchased-book long run, T022).
        self.runtime.save_kit_packet(turn_id, packet)
        speculative = speculative_branches(self.runtime, self.adjudicator, waiting, state_after, revision)
        timing = self.runtime.kit_timing(turn_id) or {}
        self.runtime.record_kit_timing(
            turn_id, mode='window_voice', prepared_at=time.time(),
            **({} if restage else {'prepare_started_at': started}),
            runtime_prepare_ms=round((time.perf_counter() - clock) * 1000, 2), packet_bytes=_bytes(packet),
            window_round_trips=timing.get('window_round_trips', 0) + 1,
            **({'speculative': speculative} if speculative else {}))
        if stamps:
            self.stamp(turn_id, **stamps)
        return packet

    def _window_answer(self, turn_id, action, asked, started, clock, stamps):
        """The player replied while a reaction or flourish window is open: Kit reads it (stage
        window_answer) and her decision carries the structured choice."""
        _, state = self.runtime.load()
        window = window_view(self.runtime.source(), state, asked.waiting)
        body = {'window_stage': 'answer', 'action': action, 'host_mode': 'one_pass', 'kind': 'window_answer',
                'window': window, 'deferred_action_id': asked.waiting.get('deferred_action_id')}
        self.runtime.stage_kit_turn(turn_id, asked.revision, body)
        packet = {'stage': 'window_answer', 'turn_id': turn_id, 'instructions': WINDOW_ANSWER_RULE,
                  'schema': WINDOW_ANSWER_SCHEMA, 'input': {'window': window, 'player_reply': action}}
        self.runtime.save_kit_packet(turn_id, packet)  # rehydrate returns it, as for the voice stage
        self.runtime.record_kit_timing(turn_id, mode='window_answer', prepare_started_at=started,
                                       prepared_at=time.time(), window_round_trips=1,
                                       runtime_prepare_ms=round((time.perf_counter() - clock) * 1000, 2),
                                       packet_bytes=_bytes(packet))
        if stamps:
            self.stamp(turn_id, **stamps)
        return packet

    def _complete_window(self, turn_id, pending, output):
        body = pending['body']
        revision, _ = self.runtime.load()
        if revision != pending['revision']:
            raise StaleTurn(f"Expected revision {pending['revision']}; current is {revision}")
        segments = _segments(output['performance'])
        if body['window_stage'] == 'voice':
            require(output['decision'] == {'window': 'voiced'}, 'decision must be {"window": "voiced"}')
            check_window_voice(body['window'], segments)
            next_revision, record = commit_interstitial(self.runtime, turn_id, body['action'], pending['revision'],
                                                        body['events'], body['public_event'], _spoken(segments),
                                                        consume_pending=True)
            self.runtime.record_kit_timing(turn_id, committed_at=time.time())
            kit_handoff.log_turn(self.runtime, turn_id, body['action'], INTERSTITIAL_KIND, record=record)
            return {'committed': True, 'turn_id': turn_id, 'revision': next_revision, 'turn_role': 'interstitial',
                    'interstitial': record['interstitial'], 'spoken': record['spoken'],
                    'public_event': record['public_event'], 'next_step': WINDOW_NEXT_STEP,
                    'timing': self.runtime.kit_timing(turn_id)}
        choice = check_window_answer(body['window'], output['decision'], segments)
        clock, started = time.perf_counter(), time.time()
        try:
            try:
                revision, prepared, planning_input = prepare_turn(self.runtime, self.adjudicator, body['action'],
                                                                  one_pass=True, choice=choice)
            except PendingRuling as exc:
                if getattr(exc, 'code', None) not in TAKEN_AS_NO or \
                        self._window_asks(body.get('deferred_action_id')) < MAX_WINDOW_ASKS:
                    raise
                choice = {'react': 'decline', 'taken_as_no': True}
                revision, prepared, planning_input = prepare_turn(self.runtime, self.adjudicator, body['action'],
                                                                  one_pass=True, choice=choice)
        except EngineInterstitial as raised:
            return self._window_voice(turn_id, body['action'], raised.revision, raised.resolution, started, clock,
                                      None, restage=True)
        except PendingRuling as exc:
            code = getattr(exc, 'code', None)
            if code not in ASK_CODES:
                raise InvalidChange(f'{exc} Read the reply again: decline, unclear, or an option that is open.')
            require(segments, f'{exc} Ask the player for it in one short question'
                              + (f' ({exc.ask}).' if getattr(exc, 'ask', None) else '.'))
            require('?' in segments[-1]['text'], 'End the ask on a question')
            # The window stays open; Kit's question is the turn (a clarify handoff).
            event = {'type': 'beat', 'tags': ['window_ask'],
                     'evidence': f"Kit asked about the open {body['window']['kind']} ({code})."}
            spoken = _spoken(segments)
            record = {'player_input': body['action'], 'public_event': f'{ASKED_EVENT_PREFIX}{segments[-1]["text"]}',
                      'spoken': spoken, 'turn_role': 'interstitial', 'engine_checkpoint': True, 'kit_voiced': True,
                      'interstitial': {'kind': 'clarify', 'awaits': 'player_answer',
                                       'deferred_action_id': body.get('deferred_action_id')},
                      'trace': {'turn_role': 'interstitial', 'move': 'window_ask', 'window_code': code}}
            next_revision = self.runtime.commit_engine_interstitial(turn_id, pending['revision'], [event], record,
                                                                    consume_pending=True)
            kit_handoff.log_turn(self.runtime, turn_id, body['action'], 'window_ask', record=record)
            return _with_patter_labels(self.runtime, {
                'committed': True, 'turn_id': turn_id, 'revision': next_revision, 'turn_role': 'interstitial',
                'interstitial': record['interstitial'], 'spoken': spoken, 'asked': True,
                'next_step': WINDOW_NEXT_STEP, 'timing': self.runtime.kit_timing(turn_id)})
        # Resolved: the rest of the round is a full Kit turn under the same turn id.
        self.runtime.discard_pending_kit_turn(turn_id)
        timing = self.runtime.kit_timing(turn_id) or {}
        self.runtime.record_kit_timing(turn_id, window_choice=choice)
        packet = self._stage(turn_id, revision, prepared, planning_input, True,
                             check_variant(DEFAULT_BRIDGE_VARIANT), started, clock, None)
        packet['window_answered'] = choice
        stored = self.runtime.kit_packet(turn_id)
        if stored is not None:  # rehydrate gives back the packet exactly as the answer returned it
            self.runtime.save_kit_packet(turn_id, {**stored, 'window_answered': choice})
        return packet

    def _window_asks(self, deferred_action_id):
        """How many times Kit has already asked about this open window."""
        if not deferred_action_id:
            return 0
        return sum(1 for turn in self.runtime.recent_kit_turns(limit=12)
                   if (turn.get('trace') or {}).get('move') == 'window_ask' and
                   (turn.get('interstitial') or {}).get('deferred_action_id') == deferred_action_id)

    def _unnamed_hidden(self, room):
        """Her room notes without the identity of what is hidden here (kit-sees-that-not-what): her
        card says hidden things are here, how each is found, and gives each a handle; what one is
        comes on a passed roll or her own look_up. The book's notes (who people really are, how
        things work) stay: a DM knows her book. A purchased starter, 2026-12-20: the card said "You
        are not told what they are yet" while the room body held every hidden fact's text."""
        dm_only = room.get('dm_only')
        source = self.runtime.source() or {}
        if not isinstance(dm_only, dict) or str(room.get('source_id') or '') not in ('', str(source.get('id') or '')):
            return room  # a room ahead (arrival preview): its own source decides, as before
        from . import kit_card
        _, state = self.runtime.load()
        hidden = kit_card.hidden_things(source, state)
        handles = {key: handle for handle, _, key, _ in hidden}
        if not handles:
            return room
        guarded = dict(dm_only)
        facts = guarded.get('unrevealed_facts')
        if isinstance(facts, dict):
            guarded['unrevealed_facts'] = {key: fact for key, fact in facts.items() if key not in handles}
        actors = guarded.get('actors')
        if isinstance(actors, dict):
            guarded['actors'] = {key: actor for key, actor in actors.items() if key not in handles}
        guarded['hidden_here'] = sorted(handles.values(), key=lambda h: int(h.split()[-1]))
        return {**room, 'dm_only': guarded}

    def _layer(self, turn_id, packet):
        """SessionManifest, RoomManifest, TurnDelta (kit_manifest). A body the host was sent
        recently is replaced by its hash."""
        parts = kit_manifest.split(packet)
        session, room, delta = parts
        room = self._unnamed_hidden(room)
        parts = (session, room, delta)
        full_room = room
        scene, fighting = self._scene_now(room, delta)
        if self.compact:
            area = (((delta.get('input') or {}).get('private') or {}).get('dm_context') or {}).get('scene', {}) \
                .get('current_area')
            session, room = kit_telemetry.compact_parts(session, room, area)
            delta = {**delta, 'retrieval': kit_telemetry.RETRIEVAL}
            parts = (session, room, delta)
        recent = [row for row in self.runtime.recent_kit_timings(limit=50) if row['turn_id'] != turn_id]
        cache = kit_manifest.manifest_cache(recent)
        session_hash = kit_manifest.digest(session)
        room_id = str(room.get('source_id') or '')
        area_id = (((delta.get('input') or {}).get('private') or {}).get('dm_context') or {}).get(
            'scene', {}).get('current_area')
        if room_id and room_id != str((self.runtime.source() or {}).get('id') or ''):
            # Crossing into another room file (arrival_preview): the packet is of the room ahead,
            # but the stored source is still the room left, so its hash would mislabel the room
            # ahead's cache entry. Sent whole; the next turn there caches it under its own source.
            room_id = ''
        known = (cache.get('rooms') or {}).get(room_id) if room_id else None
        # Current-area actors and unrevealed facts change during ordinary play.
        # They are deltas, not new authored source generations. Invalidate on
        # source/interpretation or packet-contract changes, retaining area reuse.
        source_hash = kit_manifest.digest({'source': self.runtime.source(),
            'contract': {k: v for k, v in room.items() if k not in ('dm_only', 'far_facts_withheld')},
            'compact': self.compact})
        room_hash = kit_manifest.digest(room)
        send_area = None
        if known and known.get('source_hash') == source_hash:
            room_hash = known['hash']
            cached_room = True
            if area_id and area_id not in (known.get('areas') or []):
                send_area = {'id': area_id, 'dm_only': room.get('dm_only') or {}}
        else:
            cached_room = False
        cached_session = session_hash in set(cache.get('session') or [])
        if cached_session:
            delta = kit_manifest.slim_repeat(delta)
            parts = (session, room, delta)
        hashes = {'session': session_hash, 'room': room_hash}
        layered, _, _ = kit_manifest.layered(packet, cached_session, cached_room, parts=parts, hashes=hashes)
        if send_area:
            layered['area'] = send_area
        if cache.get('rule'):
            layered.pop('manifest_rule', None)
        loaded = layered.get('loaded')
        loaded_id = kit_manifest.digest(loaded) if loaded else None
        if loaded_id and loaded_id in set(cache.get('loaded') or []):
            layered.pop('loaded', None)
            loaded_id = None
        notice = kit_manifest.rejection_notice(recent, hashes['session'])
        if notice:
            layered = {**{k: layered[k] for k in ('first_try', 'session_manifest', 'room_manifest', 'manifest_rule')
                          if k in layered},
                       'rejection_notice': notice,
                       **{k: v for k, v in layered.items()
                          if k not in ('first_try', 'session_manifest', 'room_manifest', 'manifest_rule')}}
        # Persona refresh: a cached session leaves the core with the host's earliest context, where
        # it drifts. The whole core comes again once per scene (a room left, a fight over), and a
        # short voice anchor rides every packet.
        sent_core = not cached_session and 'personality_core' in session
        why = persona_refresh_reason(recent, scene, fighting)
        if why == 'session_start' and self.compact:
            why = None  # a compact host reads the core at load (personality_ref); scene changes still refresh
        if why and not sent_core:
            layered['persona_refresh'] = {'why': why, 'note': PERSONA_REFRESH_NOTE,
                                          'personality_core': personality_core_text(source=self.runtime.source())}
        elif not sent_core:  # the whole core is not in this packet: her voice still is
            layered['voice_anchor'] = window_voice_core()
        new_cache = kit_manifest.remember_cache(
            cache, session=None if cached_session else session_hash,
            room_id=room_id or None, room_hash=room_hash, area=area_id,
            rule=True, loaded=loaded_id, source_hash=source_hash)
        return layered, {'manifest': {**hashes, 'sent': [layer for layer, cached in (
                             ('session', cached_session), ('room', cached_room)) if not cached]},
                         'manifest_cache': new_cache,
                         'persona': {'scene': scene, 'fighting': fighting,
                                     'refreshed': bool(why) or sent_core},
                         'room_manifest': full_room, 'full_packet_bytes': _bytes(packet),
                         'packet_mode': 'compact' if self.compact else 'full'}

    def _scene_now(self, room, delta):
        """The scene this packet narrates: the room file and area it is in, and whether a fight is on."""
        area = (((delta.get('input') or {}).get('private') or {}).get('dm_context') or {}).get(
            'scene', {}).get('current_area')
        room_id = str(room.get('source_id') or (self.runtime.source() or {}).get('id') or '')
        _, state = self.runtime.load()
        fighting = (state.get('combat') or {}).get('status') in ('awaiting_initiative', 'running')
        return [room_id, area], fighting

    def rehydrate(self, turn_id):
        """What the host lost, in full: both manifest bodies for a layered turn and, while the turn
        is pending, its whole one-pass packet as ``packet`` (also the one a window answer returns)."""
        timing = self.runtime.kit_timing(turn_id) or {}
        record = timing.get('manifest')
        packet = self.runtime.kit_packet(turn_id)
        if record is None:
            require(packet is not None, f'Turn {turn_id!r} has no pending one-pass packet and was not sent '
                    'in layers; nothing to rehydrate. Prepare the action again with a new turn_id.')
            return {'turn_id': turn_id, 'packet': packet}
        variant = timing.get('performance_variant') or DEFAULT_BRIDGE_VARIANT
        # The same session body the one-pass packet sends (_stage): the host contract.
        session = {'performance_variant': variant, 'instructions': kit_decision.HOST_INSTRUCTIONS,
                   'act_rules': kit_acts.RULES, 'schema': kit_decision.HOST_SCHEMA, 'host_retry': kit_decision.HOST_RETRY,
                   'personality_core': personality_core_text(source=self.runtime.source())}
        _, state = self.runtime.load()
        if state.get('player_sheet'):
            from . import kit_reactions  # the same session line prepare_inputs puts in the manifest
            session['available_reactions'] = kit_reactions.definitions(kit_reactions.current(state))
        session = kit_manifest.compact_session(session)
        room = timing.get('room_manifest') or {}
        hashes = {'session': kit_manifest.digest(session), 'room': kit_manifest.digest(room)}
        self.runtime.record_kit_timing(turn_id, manifest={**hashes, 'sent': ['session', 'room']})
        return {'turn_id': turn_id,
                'session_manifest': {'hash': hashes['session'], 'body': session},
                'room_manifest': {'hash': hashes['room'], 'body': room},
                'manifest_rule': kit_manifest.MANIFEST_RULE,
                **({'packet': packet} if packet is not None else {})}

    @_stale_guided
    def decide(self, turn_id, plan, performance_variant=DEFAULT_BRIDGE_VARIANT):
        pending = self.runtime.pending_kit_turn(turn_id)
        body = pending['body']
        if body['host_mode'] != 'staged':
            raise HostSequenceError('Use complete for a one-pass turn', 'complete')
        revision, state = self.runtime.load()
        if revision != pending['revision']:
            raise StaleTurn(f"Expected revision {pending['revision']}; current is {revision}")
        check_variant(performance_variant)
        notes = []
        if same_decision(pending['plan'], plan):
            plan = pending['plan']  # the decision already fixed, sent again: keep it as saved
        else:
            notes = check_decision(self.runtime, plan,
                                   kit_memory(self.runtime, state, body['action'], body['use_memory']), body)
            self.runtime.save_kit_plan(turn_id, revision, plan)
        payload = performance_input(self.runtime, body, plan)
        # finish records the variant of the latest packet issued for this turn.
        self.runtime.record_kit_timing(turn_id, decided_at=time.time(),
                                       performance_variant=performance_variant)
        return {'turn_id': turn_id, 'stage': 'public_performance',
                'performance_variant': performance_variant,
                'instructions': PERFORMANCE_VARIANTS[performance_variant], 'schema': SPEECH_SCHEMA,
                'performance_limits': performance_limits(plan['public_brief']['scope']),
                'host_retry': HOST_RETRY_NOTE, 'input': payload, **({'notes': list(notes)} if notes else {})}

    @_stale_guided
    def _question_allowance(self, turn_id):
        """Exempt the carried lobby question's words from the length caps for this turn."""
        db = getattr(self.runtime, 'path', None)
        if not db or not kit_campaign.carried_question(db, turn_id):
            return kit_voice.question_allowance(None)
        return kit_voice.question_allowance(
            lambda spoken: kit_campaign.question_word_allowance(db, turn_id, spoken))

    def finish(self, turn_id, speech, degraded=False):
        with self._question_allowance(turn_id):
            return self._finish(turn_id, speech, degraded)

    def _finish(self, turn_id, speech, degraded=False):
        pending = self._pending_or_replay(turn_id, speech=speech)
        if 'already_committed' in pending:
            return pending
        if pending['body']['host_mode'] != 'staged':
            raise HostSequenceError('Use complete for a one-pass turn', 'complete')
        if pending['plan'] is None:
            raise HostSequenceError('Complete private decision before performance: call decide '
                                    'with the private decision first, then finish.', 'decide')
        body = _no_roll_unless_she_keeps(self._declared(turn_id, pending['body'], pending['plan']), pending['plan'],
                                         _said(speech))
        self._check_degraded_allowed(turn_id, degraded)
        variant = (self.runtime.kit_timing(turn_id) or {}).get('performance_variant', 'current')
        record = self._checked_or_log(turn_id, body, pending['plan'], speech, variant, degraded)
        record.update(kit_interstitial.describe(record['trace'], turn_id))
        if record.get('engine_interstitial'):
            record.update(turn_role='interstitial', interstitial=record['engine_interstitial'])
        revision = self.runtime.commit_kit_turn(
            turn_id, pending['revision'], turn_events(self.runtime, body, pending['plan'], turn_id, record),
            record, consume_pending=True)
        return self._committed_result(turn_id, revision, body, record, variant)

    def _declared(self, turn_id, body, plan, draft=False):
        """declare(), and for a declared act that needs a ruling or an Avrae roll, main's hold:
        the staged turn dropped, the input held (_held), nothing committed."""
        key = encode({field: plan.get(field) for field in sorted(plan) if field in kit_acts.RULES})
        kept = body.get('declared_kept') or {}
        if kept.get('key') == key:
            return kept['body']  # the same declaration: the same dice she was shown
        try:
            declared = declare(self.runtime, self.adjudicator, body, plan)
            if declared is not body and (declared.get('declared') or declared.get('combat_acts') or
                                         declared.get('go')):
                self.runtime.keep_declared(turn_id, key, declared)
            return declared
        except PendingRuling as exc:
            if draft:
                raise  # a draft only reports it; the turn keeps waiting
            self.runtime.discard_pending_kit_turn(turn_id)
            shown = pending_ruling_result(exc)
            try:
                self._held(body['action'], exc)
            except PendingRuling as held:
                # Her ruling's own line and per-entry outcomes reach the player, not a generic one.
                held.player_line = shown['player_message']
                if getattr(exc, 'clauses', None):
                    held.clauses = exc.clauses
                raise

    def _committed_result(self, turn_id, revision, body, record, variant):
        handoff = (body.get('declared') or {}).get('handoff')
        if handoff:
            # The per-turn handoff log's seam (PR-H): what took the floor and why.
            self.runtime.record_kit_timing(turn_id, handoff=handoff)
        result = {'revision': revision, 'turn_id': turn_id,
                  'public_event': record['public_event'], 'spoken': record['spoken'],
                  'performance_variant': variant, 'timing': self._finish_timing(turn_id, record)}
        if record['trace'].get('ask_player'):
            result.update(asked=True, next_step=ASKED_NEXT_STEP)
        result.update({key: record[key] for key in ('turn_role', 'interstitial') if key in record})
        if record.get('degraded'):
            result.update(degraded=True, soft_warnings=record['soft_warnings'])
        if record.get('notes'):
            # Advice, not a rejection: the turn committed as written.
            result['notes'] = list(record['notes'])
        if record.get('engine_line'):
            result.update(engine_line=True, rejected_attempts=record['engine_line']['after_rejections'],
                          last_rejection=record['engine_line']['last_rejection'],
                          rejection_kinds=record['engine_line']['kinds'])
        elif record.get('cut'):
            result.update(said_less=True, cut_sentences=record['cut']['dropped'],
                          rejected_attempts=record['cut']['after_rejections'],
                          last_rejection=record['cut']['last_rejection'], rejection_kinds=record['cut']['kinds'])
        elif record.get('let_stand'):
            result.update(let_stand=True, rejected_attempts=record['let_stand']['after_rejections'],
                          last_rejection=record['let_stand']['last_rejection'],
                          rejection_kinds=record['let_stand']['kinds'])
        kind = (record.get('interstitial') or {}).get('kind')
        if record.get('turn_role') == 'interstitial' or kind in ('roll_call', 'clarify', 'risk_confirm'):
            # A short beat is a complete turn (plan update #3). Do not replace a more specific next_step.
            result['complete_turn'] = True
            if kind == 'roll_call':
                result.setdefault('next_step',
                                  'Show spoken and stop. Their next message is the answer and the roll '
                                  'together. prepare it as usual: the packet shows Kit the tools\' reading '
                                  'of the number with her prepared outcome, and her roll_answer rules it.')
            else:
                result.setdefault('next_step',
                                  'This short beat is a complete turn. Show spoken and stop. '
                                  'The player\'s answer is the next message.')
        kit_handoff.log_turn(self.runtime, turn_id, body['action'], body['kind'], body, record.get('trace'), record,
                             by_player=body['kind'] != 'opening' and not body.get('table_talk'))
        return result

    def _pending_or_replay(self, turn_id, speech=None, decision=None):
        """The pending turn, or, for an identical resubmission of a committed turn (a host
        retrying after a lost response), the committed result instead of an error."""
        try:
            return self.runtime.pending_kit_turn(turn_id)
        except HostSequenceError as exc:
            committed = self.runtime.committed_kit_turn(turn_id)
            spoken = _spoken_lines(speech)
            submitted = hashlib.sha256(encode({'decision': decision, 'performance': speech}).encode()).hexdigest()
            exact_response = committed and committed.get('submitted_output_sha256') == submitted
            if exact_response or (committed and spoken and committed['spoken'].endswith(spoken) and
                    (decision is None or same_decision(committed['trace'], decision))):
                return {'already_committed': True, 'revision': committed['revision'],
                        'turn_id': turn_id, 'public_event': committed['public_event'],
                        'spoken': committed['spoken'],
                        'performance_variant': committed.get('performance_variant', 'current')}
            if committed:
                raise HostSequenceError(
                    f'{exc} The submitted output differs from what was committed; show the '
                    'committed spoken text (see trace) and move on.', 'prepare_new_turn') from exc
            raise

    def _performance_rejections(self, turn_id):
        return (self.runtime.kit_timing(turn_id) or {}).get('performance_rejections', 0)

    def _rejections(self, turn_id):
        return (self.runtime.kit_timing(turn_id) or {}).get('rejected_attempts', 0)

    def _check_degraded_allowed(self, turn_id, degraded):
        if degraded and self._rejections(turn_id) < DEGRADED_AFTER_REJECTIONS:
            raise HostSequenceError(
                f'Degraded mode unlocks after {DEGRADED_AFTER_REJECTIONS} rejected attempts on this '
                f'turn ({self._rejections(turn_id)} so far). Fix the performance and resubmit normally.',
                'retry')

    def guidance(self, turn_id):
        """The host's options after a rejection, by how many this turn has had."""
        count = self._rejections(turn_id)
        guidance = {'rejected_attempts': count, 'degraded_available': count >= DEGRADED_AFTER_REJECTIONS,
                    'next_step': 'retry',
                    'engine_line_next': (self._performance_rejections(turn_id) + 1 >=
                                         ENGINE_LINE_AFTER_REJECTIONS + STYLE_RETRIES)}
        if count >= DEGRADED_AFTER_REJECTIONS:
            guidance.update(next_step='retry_degraded', degraded_instruction=DEGRADED_INSTRUCTION)
        if count >= ABANDON_SUGGEST_AFTER:
            guidance.update(next_step='abandon_and_prepare_again', abandon_instruction=ABANDON_INSTRUCTION)
        return guidance

    def _log_rejection(self, turn_id, exc, performance=False):
        prior = self.runtime.kit_timing(turn_id) or {}
        # Only a rejected narration spends the style retry (Nagatha's 79196b5 review); a rejected
        # decision still counts toward degraded mode and abandon.
        self.runtime.record_kit_timing(
            turn_id, rejected_attempts=prior.get('rejected_attempts', 0) + 1,
            performance_rejections=prior.get('performance_rejections', 0) + bool(performance),
            last_rejection=str(exc))
        guidance = self.guidance(turn_id)
        message = _full_stop(exc)
        fix = getattr(exc, 'fix', None)
        if fix is not None and 'Fix:' not in message:
            message += ' Fix: ' + (json.dumps(fix, ensure_ascii=False) if not isinstance(fix, str) else fix)
        if guidance.get('engine_line_next') and isinstance(exc, UntoldResults):
            message += (' This comes back to you once: if your next telling still leaves it out, your lines stand '
                        'as you wrote them and the gap is noted.')
        elif guidance.get('engine_line_next'):
            message += ' ' + ENGINE_LINE_NOTE
        if guidance.get('abandon_instruction'):
            if self._is_opening(turn_id):
                guidance['abandon_instruction'] = ABANDON_INSTRUCTION + ' ' + OPENING_REPREPARE
            message += ' ' + guidance['abandon_instruction']
        elif guidance['degraded_available']:
            message += ' ' + DEGRADED_INSTRUCTION
        rejected = PerformanceRejected(message, guidance)
        if fix is not None:
            rejected.fix = fix
        return rejected

    def _checked_or_log(self, turn_id, body, plan, speech, performance_variant, degraded=False):
        try:
            return checked_record(body, plan, speech, performance_variant, self.runtime.source(),
                                  degraded=degraded)
        except StaleTurn:
            raise
        except InvalidChange as exc:
            rejected = self._log_rejection(turn_id, exc, performance=True)
            if isinstance(exc, UntoldResults) and self._performance_rejections(turn_id) >= 2:
                # She was told once and still left it out: her lines stand; the gap is logged.
                try:
                    return checked_record(body, plan, speech, performance_variant, self.runtime.source(),
                                          degraded=degraded, untold_ok=True)
                except InvalidChange as again:
                    exc, rejected = again, self._log_rejection(turn_id, again, performance=True)
            if engine_line_due(self._performance_rejections(turn_id), exc):
                # One voice at the table: a DM who still can't say it clean says less. Her line
                # stands without the sentences that give a secret away or act for the player.
                cut = said_less(body, plan, speech, performance_variant, self.runtime.source(), exc,
                                self._rejections(turn_id), degraded)
                if cut is not None:
                    self.runtime.record_kit_timing(turn_id, cut_sentences=cut['cut']['dropped'])
                    return cut
                # A miss that is not a slip: her lines stand as she said them, the miss logged.
                stood = her_lines_stand(body, plan, speech, performance_variant, self.runtime.source(), exc,
                                        self._rejections(turn_id))
                if stood is not None:
                    self.runtime.record_kit_timing(turn_id, voice='kit_let_stand',
                                                   let_stand=stood['let_stand']['misses'])
                    return stood
                # Nothing of hers can go out (a secret or the player's agency in every line): no
                # words leave that are not hers. It comes back to her, and the guidance moves
                # toward abandon and prepare again, so the table is never stuck.
            if isinstance(exc, UntoldResults):
                rejected.untold = exc.untold  # what she has not told yet, for a host that reads it
            raise rejected from exc

    def _answered(self, turn_id, path, result, **extra):
        """Path counts (docs/PROJECT_UNDERSTANDING.md, 'Measure before fixing'): which path in
        prepare answered this player line. Telemetry only, never part of the turn; it never fails
        a turn. tools/kit_paths.py reads the counts from saved games."""
        if result is not None:
            try:
                self.runtime.record_kit_timing(turn_id, answered_by=path, **{
                    key: value for key, value in extra.items() if value is not None})
            except Exception:  # noqa: BLE001 - a count must never cost the player a turn
                pass
        return result

    def _finish_timing(self, turn_id, record=None):
        timing = self.runtime.kit_timing(turn_id) or {}
        now = time.time()
        fields = {'committed_at': now}
        if record is not None and record.get('degraded'):
            fields['degraded'] = True
        if record is not None:
            # One voice at the table: whose words reached the player on this turn.
            fields['voice'] = ('engine_line' if record.get('engine_line') else
                               'said_less' if record.get('cut') else
                               'kit_let_stand' if record.get('let_stand') else
                               'kit_untold' if record.get('untold') else 'kit')
        if 'prepared_at' in timing:
            # Includes host model time between stages; excludes anything before prepare.
            fields['prepare_to_commit_s'] = round(now - timing['prepared_at'], 3)
        if 'decided_at' in timing:
            fields['decide_to_commit_s'] = round(now - timing['decided_at'], 3)
        self.runtime.record_kit_timing(turn_id, outcome='committed', **fields)
        return self.runtime.kit_timing(turn_id)

    def abandon(self, turn_id):
        """Drop an uncommitted pending turn so the host can prepare the action again,
        e.g. when a fixed decision keeps producing rejected performances. The room entry is
        prepared again as the room entry; the room never has to restart."""
        opening = self._is_opening(turn_id)
        try:
            self.runtime.discard_pending_kit_turn(turn_id)
        except InvalidChange:
            if self.runtime.committed_kit_turn(turn_id):
                return {'stage': 'committed', 'turn_id': turn_id, 'committed': True,
                        'next_step': 'That turn is already committed. Show spoken. Do not draft it again.'}
            raise
        self.runtime.record_kit_timing(turn_id, outcome='abandoned', abandoned_at=time.time())
        return {'stage': 'abandoned', 'turn_id': turn_id, 'committed': False,
                'next_step': (OPENING_REPREPARE if opening else
                              'prepare the same player action again with a new turn_id')}

    def _is_opening(self, turn_id):
        try:
            return self.runtime.pending_kit_turn(turn_id)['body'].get('kind') == 'opening'
        except InvalidChange:
            return False

    def feedback(self, text, evidence_turns=None, replaces='none'):
        """Record the player's out-of-character comment for Kit's next private decision.

        Nothing here is shown to the player or sent to the performer. The note cites
        the committed turn it is about (default: the latest). Record feedback between
        turns: it commits a new revision, so a turn already prepared must be prepared again.
        """
        result = self.runtime.record_player_feedback(text, evidence_turns, replaces)
        return {'stage': 'feedback_recorded', 'committed': True, **result,
                'host_note': ('Private to Kit’s decision stage. Do not show or read this back '
                              'to the player; its effect may appear only through kit_focus or '
                              'callback on later turns. Prepare the next turn fresh.')}

    def stamp(self, turn_id, **stamps):
        """Record host-side times for a turn (epoch seconds): received_at (the player's message
        arrived), model_sent_at / model_done_at (the packet went to the model / its output came
        back), shown_at (Kit's first playable line was shown). See HOST_TIMING.md."""
        stamps = check_stamps(stamps)
        prior = self.runtime.kit_timing(turn_id) or {}
        self.runtime.record_kit_timing(turn_id, host_stamps={**(prior.get('host_stamps') or {}), **stamps})
        return {'turn_id': turn_id, 'host_stamps': {**(prior.get('host_stamps') or {}), **stamps}}

    def _attempt(self, turn_id, output, host_stamps, clock, outcome, reason=None):
        """One submitted output: its bytes, the model trip the host stamped, validation time."""
        prior = self.runtime.kit_timing(turn_id) or {}
        stamps = check_stamps(host_stamps or {})
        attempt = {'output_bytes': _bytes(output), 'validation_ms': round((time.perf_counter() - clock) * 1000, 2),
                   'outcome': outcome, **({'reason': kit_manifest.strip_boilerplate(reason)[:400]} if reason else {}),
                   **{key: stamps[key] for key in ('model_sent_at', 'model_done_at') if key in stamps}}
        self.runtime.record_kit_timing(turn_id, attempts=list(prior.get('attempts') or []) + [attempt])

    @_stale_guided
    def complete(self, turn_id, output, degraded=False, host_stamps=None):
        """Validate and commit one model output in one host round trip. ``host_stamps``: the
        host's model_sent_at and model_done_at for this output (HOST_TIMING.md)."""
        clock = time.perf_counter()
        manifest_note = None
        try:
            record = (self.runtime.kit_timing(turn_id) or {}).get('manifest')
            if isinstance(output, dict) and 'manifest' in output:
                # The hashes are optional: a stale or malformed echo is a note, not a rejection.
                try:
                    kit_manifest.check_echo(output, record)
                except kit_manifest.ManifestMismatch:
                    manifest_note = ('manifest is optional; the one sent did not match this turn and was ignored '
                                     '(run rehydrate if you lost a manifest body).')
                output = {key: value for key, value in output.items() if key != 'manifest'}
            looked = self._look_up(turn_id, output)
            rolled = self._roll(turn_id, output)
            if looked is not None or rolled is not None:
                return self._for_her_eyes(turn_id, looked, rolled)
            if isinstance(output, dict) and output.get('draft'):
                checked = self._draft(turn_id, {key: value for key, value in output.items() if key != 'draft'})
                self._attempt(turn_id, output, host_stamps, clock, 'draft_checked')
                return checked
            with self._question_allowance(turn_id):
                result = self._complete(turn_id, output, degraded)
        except ReadAhead as exc:
            # Not a mistake: the turn waits while she reads ahead, then completes as sent.
            self._attempt(turn_id, output, host_stamps, clock, 'read_ahead', str(exc))
            return exc.view(turn_id)
        except InvalidChange as exc:
            self._attempt(turn_id, output, host_stamps, clock, 'rejected', str(exc))
            raise
        if result.get('stage') in ('window_voice', 'one_pass'):
            # A window answer resolved: the next model packet for the same turn (no commit yet).
            self._attempt(turn_id, output, host_stamps, clock, 'window_answered')
            return result
        if not result.get('already_committed'):
            # A turn that closed only after her retry (her lines stood, or she said less) counts as a streak.
            self._attempt(turn_id, output, host_stamps, clock,
                          'engine_line' if result.get('engine_line') else
                          'stood_after_retry' if result.get('let_stand') or result.get('said_less') else 'committed')
            result['timing'] = self.runtime.kit_timing(turn_id)
        self._with_sheet(result)
        if manifest_note:
            result['notes'] = list(result.get('notes') or []) + [manifest_note]
        return result

    def _draft(self, turn_id, output):
        """Kit checks a draft before it counts (her toolset, T1; docs/rebuild/KIT_RULES_THE_TURN.md).
        Every check a real send faces runs; nothing commits, nothing is counted against her, and her
        turn keeps waiting. Declared acts resolve once and their dice are kept, so she sees what her
        moves played out into before she tells it."""
        require(isinstance(output, dict) and set(output) == {'decision', 'performance'},
                'A draft is checked like a turn: send {"draft": true, "decision": ..., "performance": ...}.')
        pending = self.runtime.pending_kit_turn(turn_id)
        body, plan = pending['body'], output['decision']
        require(not body.get('window_stage') and body.get('host_mode') == 'one_pass',
                'A draft can be checked on an ordinary turn of yours; this one is answering a reaction '
                'window, so send it as it is.')
        notes = []

        def note(exc):
            text = _full_stop(exc)
            if text not in notes:
                notes.append(text)

        revision, state = self.runtime.load()
        if revision != pending['revision']:
            raise StaleTurn(f"Expected revision {pending['revision']}; current is {revision}")
        performance = output['performance']
        try:
            performance = _validate_sourced_performance(self.runtime, body, plan, performance)
        except InvalidChange as exc:
            note(exc)
        fixed = pending['plan']
        if fixed is not None and same_decision(fixed, plan):
            plan = fixed
        elif fixed is not None:
            plan = corrected_decision(fixed, plan)
        advice = []  # what her screen says about this decision: notes, never refusals
        if fixed is None or encode(fixed) != encode(plan):
            try:
                advice = check_decision(self.runtime, plan, kit_memory(self.runtime, state, body['action'],
                                                                       body['use_memory']),
                                        body, performance=performance)
            except InvalidChange as exc:
                note(exc)
                return self._draft_result(turn_id, notes, None)
        try:
            body = self._declared(turn_id, body, plan, draft=True)
        except PendingRuling as exc:
            notes.append('Sent as it is, a move in this draft would not resolve yet: %s' % _full_stop(exc))
            return self._draft_result(turn_id, notes, None)
        except InvalidChange as exc:
            note(exc)
            return self._draft_result(turn_id, notes, None)
        unread = read_ahead_needed(self.runtime, revision, body.get('events') or [])
        if unread:
            notes.append('This turn moves the player somewhere you have not read yet (%s); sent for real, you '
                         'would be shown it first.' % ', '.join(unread))
        variant = body.get('performance_variant', 'current')
        record = None
        try:
            record = checked_record(body, plan, performance, variant, self.runtime.source())
        except UntoldResults as exc:
            notes.append(str(exc).replace('Send the turn again', 'Send the turn').replace(
                'and send the turn again', 'and send it'))
        except InvalidChange as exc:
            note(exc)
        if record is not None and advice:
            record['notes'] = list(advice) + [n for n in record.get('notes') or () if n not in advice]
        return self._draft_result(turn_id, notes, record)

    def _draft_result(self, turn_id, notes, record):
        self.runtime.record_kit_timing(turn_id, drafts=(self.runtime.kit_timing(turn_id) or {}).get('drafts', 0) + 1)
        told = {'clean': not notes, 'notes': list(notes)}
        if record is not None and not notes:
            told['the_player_would_hear'] = record.get('spoken') or ''
            told['notes'] = list(record.get('notes') or [])
        return {'stage': 'draft_checked', 'committed': False, 'turn_id': turn_id, 'for_kit_only': told,
                'next_step': ('Nothing is committed and nothing counted against you. '
                              + ('It would go through as it is; send it without draft when you are ready.'
                                 if not notes else
                                 'These would come back if you sent it now; change what you want and send '
                                 'again (with draft to check once more, or without it to play the turn).'))}
    def _with_sheet(self, result):
        """The player's sheet beside Kit's words (docs/rebuild/KIT_RULES_THE_TURN.md, her toolset
        row 6): HP, slots and conditions as they stand once the turn commits, for the host to show
        next to spoken. Never inside spoken; only when the player has a sheet."""
        from . import kit_card
        try:
            line = kit_card.sheet_line(self.runtime.load()[1])
        except Exception:  # noqa: BLE001 - the sheet line must never cost a committed turn
            line = None
        if line:
            result['sheet'] = line

    def _look_up(self, turn_id, output):
        """Kit looks something up mid-turn (decision.look_up; her toolset T2, runtime/kit_lookup.py): a
        hidden thing by its handle, the book, the sheet, a creature's numbers, her notebook, what she
        has already said. Nothing commits; she is told, privately, and sends her turn again."""
        decision = output.get('decision') if isinstance(output, dict) else None
        if not isinstance(decision, dict) or 'look_up' not in decision:
            return None
        from . import kit_lookup
        handles = decision['look_up']
        handles = [handles] if isinstance(handles, str) else handles
        require(isinstance(handles, list) and handles and all(isinstance(h, str) and h.strip() for h in handles)
                and len(handles) <= 12,   # kf4: nine or ten at once was refused in every game
                'look_up takes a list of up to twelve things to look up, like ["hidden 1", "the nave", "sheet"]. '
                + kit_lookup.WHAT_WORKS)
        require(self.runtime.pending_kit_turn(turn_id) is not None, 'No turn is waiting under that turn id')
        told = kit_lookup.look_up(self.runtime, self.runtime.source(), self.runtime.load()[1], handles)
        return {'stage': 'looked_up', 'committed': False, 'turn_id': turn_id, 'for_kit_only': told,
                'next_step': 'This is for you, not the player. Now send your turn again (complete, same turn id) '
                             'without look_up.'}

    def _roll(self, turn_id, output):
        """Kit rolls dice herself (decision.roll, her toolset row 3): a DM rolling behind the screen
        when a roll matters. The tools roll honestly and log it; nothing commits, the game does not
        change, and what the result means stays hers to decide."""
        decision = output.get('decision') if isinstance(output, dict) else None
        if not isinstance(decision, dict) or 'roll' not in decision:
            return None
        from . import kit_dice
        require(self.runtime.pending_kit_turn(turn_id) is not None, 'No turn is waiting under that turn id')
        told = kit_dice.roll(decision['roll'], getattr(self.adjudicator, 'kit_dice', None))
        # Her log, beside the turn's timing (kit_telemetry): never the ledger, never game state.
        prior = self.runtime.kit_timing(turn_id) or {}
        self.runtime.record_kit_timing(turn_id, her_rolls=list(prior.get('her_rolls') or []) + [
            {key: entry[key] for key in ('for', 'dice', 'rolled', 'kept', 'modifier', 'total') if key in entry}
            for entry in told])
        return told

    @staticmethod
    def _for_her_eyes(turn_id, looked, rolled):
        """What she asked for, privately; her turn still waits for her to send it again."""
        if rolled is None:
            return looked
        asked = 'look_up and roll' if looked is not None else 'roll'
        return {'stage': 'looked_up_and_rolled' if looked is not None else 'rolled', 'committed': False,
                'turn_id': turn_id,
                'for_kit_only': {**((looked or {}).get('for_kit_only') or {}), 'rolls': rolled},
                'next_step': 'These rolls are for you, not the player, and they are logged. What they mean is your '
                             'call. Now send your turn again (complete, same turn id) without %s; if a roll '
                             'matters to the player, say what happens in your own words.' % asked}

    def _same_fixed_plan(self, stored, plan, state, body):
        """The stored decision when ``plan`` is the same decision the host first sent. The
        stored copy carries what the engine filled in (observed_event, an empty detail, ...),
        so the host's identical resubmission after a performance rejection must not read as a
        changed decision (PR 145 playtests: "Private decision already fixed")."""
        if not isinstance(plan, dict) or encode(plan) == encode(stored):
            return plan
        if encode({**stored, **plan}) == encode(stored):
            return copy.deepcopy(stored)
        trial = copy.deepcopy(plan)
        try:
            check_decision(self.runtime, trial,
                           kit_memory(self.runtime, state, body['action'], body['use_memory']), body)
        except InvalidChange:
            return plan
        return copy.deepcopy(stored) if encode(trial) == encode(stored) else plan

    def _complete(self, turn_id, output, degraded=False):
        from . import kit_situation
        situation = kit_situation.complete(self.runtime, turn_id, output)
        if situation is not None:
            return situation
        require(isinstance(output, dict) and set(output) == {'decision', 'performance'},
                'Expected a decision and performance')
        response_submission = None
        if output['decision'].get('world_response') is not None:
            response_submission = hashlib.sha256(encode(output).encode()).hexdigest()
            output = copy.deepcopy(output)
        pending = self._pending_or_replay(turn_id, speech=output['performance'],
                                          decision=output['decision'])
        if 'already_committed' in pending:
            return pending
        if pending['body'].get('window_stage'):
            return self._complete_window(turn_id, pending, output)
        body, plan = pending['body'], output['decision']
        output = dict(output)
        output['performance'] = _validate_sourced_performance(
            self.runtime, body, plan, output.get('performance'))
        if body['host_mode'] != 'one_pass':
            raise HostSequenceError('Use decide and finish for a staged turn', 'decide')
        revision, state = self.runtime.load()
        if revision != pending['revision']:
            raise StaleTurn(f"Expected revision {pending['revision']}; current is {revision}")
        self._check_degraded_allowed(turn_id, degraded)
        # A failed attempt locks nothing: her corrected decision stands whole and faces every
        # check again (opening friction: complete refused the fix; Book A bench: a withdrawn reveal
        # was carried over and refused until the turn hung). See corrected_decision.
        # The decision already fixed, sent again with a new performance: it commits as saved
        # (rooms-pack build: a resend was refused as already fixed; only abandon recovered).
        decision_notes = []
        if same_decision(pending['plan'], plan):
            plan = pending['plan']
        elif pending['plan'] is not None:
            plan, kept = corrected_decision(pending['plan'], plan, notes=True)
            decision_notes += kept
        if pending['plan'] is None or encode(pending['plan']) != encode(plan):
            seen = body
            if body.get('claims_here') is not None:
                # Her own secret rolls this turn (decision.roll): one for a hidden claim that falls
                # below his passive lets her show its fingerprint (kit_claims.caught_by_her_roll).
                her_rolls = (self.runtime.kit_timing(turn_id) or {}).get('her_rolls') or []
                seen = {**body, 'claims_here': {**body['claims_here'], 'her_rolls': her_rolls}}
            try:
                decision_notes += check_decision(self.runtime, plan,
                                                 kit_memory(self.runtime, state, body['action'], body['use_memory']),
                                                 seen, performance=output['performance'])
            except StaleTurn:
                raise
            except InvalidChange as exc:
                raise self._log_rejection(turn_id, exc) from exc
        else:
            plan = self._same_fixed_plan(pending['plan'], plan, state, body)
        self.runtime.save_kit_plan(turn_id, revision, plan, replace=True)
        body = _no_roll_unless_she_keeps(self._declared(turn_id, body, plan), plan,
                                         _said(output['performance']))
        unread = read_ahead_needed(self.runtime, revision, body.get('events') or [])
        if unread:
            raise ReadAhead(unread)
        # Turns staged before variants reached one-pass ran the `current` instructions.
        variant = body.get('performance_variant', 'current')
        record = self._checked_or_log(turn_id, body, plan, output['performance'], variant, degraded)
        if decision_notes:
            record['notes'] = list(decision_notes) + [n for n in record.get('notes') or () if n not in decision_notes]
        from . import kit_opening
        response = (body.get('declared') or {})
        native = response.get('public') if 'world_response' in response.get('acts', {}) else None
        if native:
            # Kit tells what the world did in her own words (no splices); the engine's line is in
            # the public event, kept whole there. If her words carry it verbatim, it stays whole.
            suffix = 'Narrator: ' + native
            spoken = record.get('spoken') or ''
            record['spoken'] = (kit_opening.guard_runtime(self.runtime, spoken[:-len(suffix)].rstrip()) + '\n' + suffix
                                if spoken.endswith(suffix) else kit_opening.guard_runtime(self.runtime, spoken))
            public = record.get('public_event') or ''
            require(public.endswith(native), 'Native world response must close the public event')
            record['public_event'] = kit_opening.guard_runtime(self.runtime, public[:-len(native)].rstrip()) + ' ' + native
        else:
            record['spoken'] = kit_opening.guard_runtime(self.runtime, record.get('spoken') or '')
            record['public_event'] = kit_opening.guard_runtime(self.runtime, record.get('public_event') or '')
        record.update(kit_interstitial.describe(record['trace'], turn_id))
        if record.get('engine_interstitial'):
            record.update(turn_role='interstitial', interstitial=record['engine_interstitial'])
        if response_submission:
            record['submitted_output_sha256'] = response_submission
        next_revision = self.runtime.commit_kit_turn(
            turn_id, revision, turn_events(self.runtime, body, plan, turn_id, record), record,
            consume_pending=True)
        # This file is a derived memory projection. Never write it before the
        # authoritative turn commits, and never turn a committed game into a
        # failed result merely because its projection could not be written.
        try:
            _remember_npc_replies(self.runtime, record.get('spoken') or '')
        except OSError:
            self.runtime.record_kit_timing(turn_id, memory_projection_pending=True)
        return self._committed_result(turn_id, next_revision, body, record, variant)


EXAMPLE_SHEET = PROJECT_ROOT / 'tests/fixtures/characters/example_pc.json'


def sheet_for_start(db, sheet):
    """A PDF sheet given to start goes through the same reader as import-sheet (import_sheet,
    sheet_intake), and the JSON it writes is what start loads: the player never needs to know
    which step reads a sheet. Nothing is written to the save when the reader cannot read it."""
    if not sheet:
        return sheet
    path = Path(sheet)
    try:
        is_pdf = path.suffix.lower() == '.pdf' or path.read_bytes()[:5] == b'%PDF-'
    except OSError:
        return sheet
    if not is_pdf:
        return sheet
    try:
        result = import_sheet(db, str(path), None, None)
    except sheet_intake.IntakeError as exc:
        result = {'stage': 'rejected', 'message': str(exc)}
    if result.get('stage') != 'sheet_imported' or not result.get('sheet_file'):
        raise InvalidChange('Nothing was started: the sheet reader could not read this sheet (%s). Ask the '
                            'player for the D&D Beyond PDF export or a few lines about the character.'
                            % (result.get('message') or result.get('stage')))
    return result['sheet_file']


def read_character_sheet(path):
    """One character_sheet_v1 JSON file. Markdown is not a sheet, and a second file does not
    make a party: set_player_sheet says when it replaces the one PC."""
    path = Path(path)
    try:
        text = path.read_text(encoding='utf-8')
    except UnicodeDecodeError as exc:
        raise InvalidChange('The sheet at %s is not a character_sheet_v1 JSON file. For a PDF run '
                            'import-sheet --pdf %s first.' % (path, path)) from exc
    stripped = text.lstrip()
    if path.suffix.lower() in ('.md', '.markdown') or stripped.startswith('#'):
        raise InvalidChange(
            'Only one PC is supported. Markdown sheets are not loaded. '
            'Give one character_sheet_v1 JSON file. A second character replaces the first '
            'and is not added beside them.')
    try:
        sheet = json.loads(text)
    except ValueError as exc:
        raise InvalidChange(
            'Only one PC is supported. The sheet must be character_sheet_v1 JSON. '
            'Markdown sheets are not loaded.') from exc
    return sheet


def start_session(db, sheet_path=None, runtime=None, room=None, area=None, manifests=False, campaign=None,
                  intent=None, table=None, modules=None, restore=None, compact=False, world_response=False):
    """Bootstrap for a host.

    No room and no campaign: a greeting. Nothing is mounted. Mad Mage is not assumed.
    A named campaign reports that campaign only. A named room mounts that file.
    The example sheet fills in only when the caller passed a room and no sheet
    (engineering path). The CLI does not use that fill-in for player-facing starts.
    """
    if room is None:
        entry = kit_campaign.campaign_entry(db, sheet_path, rooms_dir=modules, campaign=campaign, intent=intent, table=table)
        if compact and kit_campaign.saved_game(db) is not None:
            kit_telemetry.set_packet_mode(db, 'compact')  # resuming a save: compact from here on
        return entry
    source = kit_rooms.load_room(room)
    from . import kit_adventure
    if kit_adventure.room_is_empty(source):
        return kit_campaign.place_picker(db)
    # A character on the sheet is not an opening. DM text never becomes the Narrator.
    if str(source.get('id') or '').startswith('adv-'):
        from . import kit_skim
        if not world_response and kit_skim.opening_screen(db, source):
            return kit_skim.refused_start(db)
    if area is not None and area not in source['areas']:
        raise kit_rooms.RoomMountError(room, [f'no area {area!r} in this room'])
    own = runtime is None
    runtime = runtime or Runtime(db)
    try:
        if runtime.db.execute('SELECT 1 FROM source').fetchone() is not None and \
                runtime.source().get('id') == source.get('id') and runtime.source() != source:
            # The same room, edited, on a game already running: it reloads in place, keeping
            # progress and Kit's memory (PR 145 bug 10). An unchanged room still refuses below.
            revision = runtime.reload_room(source, room_path=room)
            return {'stage': 'reloaded', 'db': str(db), 'room_id': source.get('id'), 'room': str(room),
                    'revision': revision,
                    'next_step': 'The edited room file was reloaded mid-game; carry on with prepare.'}
        # The sheet is read before anything is written: a bad sheet never half-mounts a game.
        path = Path(sheet_path) if sheet_path else EXAMPLE_SHEET
        sheet = read_character_sheet(path)
        if world_response:
            pc_sheet.check_sheet(sheet)  # no half-initialized opt-in source session
        try:
            runtime.initialize(source, area or source['starting_area'], room_path=room)
        except InvalidChange as exc:
            raise InvalidChange(f'{exc} Resume it with view and '
                                'prepare, or pass a new --db to start fresh.') from exc
        loaded = runtime.set_player_sheet(sheet)
        if restore:  # resume from the player's save (runtime/kit_resume.py)
            runtime.restore_campaign(restore['log'], restore['carried'], restore.get('pc_state'),
                                     restore.get('party'), restore.get('places'))
        if compact:
            kit_telemetry.set_packet_mode(runtime.path, 'compact')
        bridge = KitChatBridge(runtime, RoomAdjudicator(), manifests=manifests, world_response=world_response)
        if world_response and str(source.get('id', '')).startswith('adv-') and not source.get('_opening_verified') \
                and not source.get('_module_map'):  # a Map room needs no situation reading (I2)
            return bridge.prepare(one_pass=True, opening=True)
        prepared = bridge.prepare(opening=True, one_pass=True)
        turn = prepared['turn_id']
        opened = {
            'stage': 'started', 'db': str(db), 'character': loaded['character'],
            'sheet': str(path), 'example_sheet': not sheet_path,
            'room_id': source.get('id'), 'room': str(room),
            'opened_room': source.get('id'), 'character_loaded': True,
            # The packet before next_step: next_step names this turn's id, and volatile text
            # ahead of the stable session manifest would break a provider's prefix cache.
            'prepared': prepared,
            'next_step': (f'Write o.json per prepared.instructions; python3 -m runtime.kit_agent complete --db {db} '
                          f'--turn-id {turn} --input-file o.json; show only "spoken". Later turns: docs/PLAY_CARD.md '
                          '(prepared.play_card).'),
        }
        # An ingested book speaks its own opening. The host does not draft it.
        # A validated skim waits for Yes. A label pass is not required before that.
        if str(source.get('id') or '').startswith('adv-'):
            from . import kit_skim
            if kit_skim.awaits_yes(db, source.get('id')) and not kit_skim.take_speak_now(db):
                opened['table_line'] = kit_skim.READY_LINE
                opened['awaiting_yes'] = True
                opened['committed'] = False
                opened['next_step'] = (
                    'Show table_line. Do not speak the opening yet. A bare Yes. is prepare, '
                    'which returns spoken. Show spoken. Do not draft it. '
                    'Go on, after that, releases the next chunk of the same span.')
                opened['player_hears'] = []
            elif kit_skim.host_opens(db, source):
                # A Module Map place with no boxed read-aloud: the book gives no words to read
                # out, so Kit narrates the opening (Box 5) from the place's DM description and
                # the Map. Python never speaks that DM prose itself.
                opened.update(committed=False, opening_by='host', turn_id=turn, player_hears=[])
                opened['next_step'] = (
                    'The book has no read-aloud here, so you narrate the opening. Write it from '
                    'prepared.input.private: dm_context.player_perceivable (the place and what the '
                    'character perceives), story_brief and agenda_here (who is here and what they want). '
                    'Say only what the character can see, hear or smell on arrival; no DC, no secret, no '
                    'book cross-reference. Write {"decision", "performance", "manifest"} to o.json and run '
                    f'python3 -m runtime.kit_agent complete --db {db} --turn-id {turn} --input-file o.json. '
                    'Show the player only spoken. Later turns: prepare the player\'s words, then complete '
                    'unless prepare already returned spoken.')
            else:
                done = bridge._commit_pending_opening(turn, '[scene entry]')
                opened.update(spoken=done.get('spoken'), committed=True, turn_id=turn,
                              public_event=done.get('public_event'))
                opened['next_step'] = ('Show spoken. The opening is already committed. Do not draft it. '
                                       'Later turns: prepare the player\'s words, then complete unless prepare '
                                       'already returned spoken.')
                from . import kit_labels
                opened['player_hears'] = kit_labels.player_hears(db, source, source.get('starting_area')) or []
        return opened
    finally:
        if own:
            runtime.close()


# Two lines of host framing printed after the persona (persona-continuity R2). They state the
# authority split only; who Kit is lives in the personality core itself.
PERSONA_AUTHORITY_NOTE = (
    'Authority: outside a running scene, talk as Kit with no command; nothing said there is game state.\n'
    'In play, the bridge (start, prepare, complete) owns rules, hidden state, and what happened; prep talk is not canon.')


def persona_text(folder=None):
    """The exact persona text the bridge sends (personality_core_text), any voice-cap
    warning, and the authority note. No database, no scene, no state."""
    warning = load_voice(folder)[1]
    parts = [personality_core_text(folder).rstrip('\n')]
    if warning:
        parts.append(f'Voice warning: {warning}')
    parts.append(PERSONA_AUTHORITY_NOTE)
    return '\n\n'.join(parts) + '\n'


def import_sheet(db, pdf, out=None, master_sheet=None):
    """import-sheet: read a sheet PDF; with a game in db, load it now. The player manages their own
    sheet, so there is no timing gate: a sheet comes in whenever they give one (Brendon, 2026-10-26).
    What changed by hand is noted, never questioned; a proficiency with no source is asked once."""
    from datetime import datetime, timezone
    from .kit_campaign import saved_game
    target = out or (Path(db).resolve().parent / (Path(pdf).stem + '.sheet.json'))
    result = sheet_intake.import_pdf(pdf, out=target)
    if result['stage'] != 'sheet_imported' or saved_game(db) is None:
        return result
    sheet = read_character_sheet(result['sheet_file'])
    runtime = Runtime(db)
    try:
        _, state = runtime.load()
        current = state.get('player_sheet')
        record = state.get('sheet_import') or {}
        if not current:
            at = 'start'
        elif int(sheet.get('level') or 0) > int(current.get('level') or 0):
            at = 'level_up'
        elif int(state.get('long_rests') or 0) > int(record.get('long_rests') or 0):
            at = 'long_rest'
        else:
            at = 'mid_game'
        intake = {'kind': 'pdf', 'at': at, 'named_by_player': master_sheet or record.get('named_by_player'),
                  'imported_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
        loaded = runtime.set_player_sheet(sheet, intake=intake)
    finally:
        runtime.close()
    return {**result, 'stage': 'sheet_loaded', 'loaded': True, 'at': at, 'character': loaded['character'],
            **sheet_review(db, current, sheet, result['sheet_file'])}


def sheet_review(db, before, after, sheet_file):
    """What Kit says about a sheet the player brought in (import-sheet or character --sheet):
    hand edits to gold, HP, XP or ammo are noted and accepted; an unsourced proficiency is asked
    once through the lobby question (kit_chargen.proficiency_sources). Nothing is ruled."""
    changes = sheet_intake.hand_edits(before, after)
    out = {'sheet_changes': changes}
    check = kit_campaign.lobby_sheet(sheet_file, db).get('proficiency_check') or {}
    if check.get('unsourced'):
        out['proficiency_check'] = check
    steps = []
    if changes:
        steps.append('The player manages their sheet: note sheet_changes once, lightly, in your own voice '
                     '(for example "Noted: 52 gp to 109 gp."). Accept them; do not question or undo them.')
    if check.get('table_line'):
        steps.append('Ask proficiency_check.table_line once, as a question, never a ruling.')
    out['next_step'] = ' '.join(steps) or 'Tell the player in one line that the sheet is in.'
    return out


def _cli_stamps(items):
    out = {}
    for item in items or ():
        name, _, value = item.partition('=')
        try:
            out[name.strip()] = float(value)
        except ValueError:
            raise InvalidChange(f'--stamp takes NAME=EPOCH_SECONDS, got {item!r}') from None
    return out


def _carry_lobby_question(db, packet, turn_id):
    pending = kit_campaign.carry_question(db, turn_id)
    if pending:
        packet['lobby_question'] = {
            'id': pending['id'], 'table_line': pending['table_line'],
            'instruction': 'Not yet delivered from the lobby. Ask it in your own voice in this '
                           "turn's spoken, out of character, before or after the scene. Name each item "
                           'it asks about; its words do not count against the length caps. It is marked '
                           'asked only when your committed reply actually asks it.'}


def _lobby_question_delivery(args, result):
    """A lobby question not yet confirmed delivered rides on the next play packet (prepare, or the
    start --room opening); the commit of that turn confirms it only when the committed spoken
    actually asks it (docs/architecture/LOBBY_QUESTIONS.md)."""
    try:
        if args.command == 'prepare' and not args.table_talk and result.get('turn_id'):
            _carry_lobby_question(args.db, result, result['turn_id'])
        elif args.command == 'start' and isinstance(result.get('prepared'), dict) \
                and result['prepared'].get('turn_id'):
            _carry_lobby_question(args.db, result['prepared'], result['prepared']['turn_id'])
        elif args.command in ('complete', 'finish') and result.get('committed') is not False:
            if kit_campaign.confirm_question_delivered(args.db, turn_id=args.turn_id,
                                                       spoken=result.get('spoken')):
                result['lobby_question_delivered'] = True
            elif kit_campaign.carried_question(args.db, args.turn_id):
                result['lobby_question_delivered'] = False
                result['lobby_question_note'] = ('The reply did not ask the lobby question; it stays '
                                                 'pending and rides the next turn.')
    except Exception:  # noqa: BLE001 - bookkeeping must never break a turn
        pass


_EMIT = {}  # serialization time of the reply, for telemetry (set by _dumps)


def _dumps(result, **kwargs):
    """json.dumps for the CLI's play packets, timed for telemetry. Same output."""
    clock = time.perf_counter_ns()
    text = json.dumps(result, **kwargs)
    _EMIT['serialization_ns'] = _EMIT.get('serialization_ns', 0) + time.perf_counter_ns() - clock
    if isinstance(result, dict):
        prepared = result.get('prepared')
        _EMIT['turn_id'] = result.get('turn_id') or (prepared.get('turn_id') if isinstance(prepared, dict) else None)
    return text


def _telemetry_cli(argv):
    """kit_agent telemetry report|note --db kit.sqlite.

    report: medians and p95 from the JSONL. note: append one hand-timed record (kind manual),
    e.g. ``telemetry note --db kit.sqlite --condition D --run 3 --first-visible-ms 4200``."""
    parser = argparse.ArgumentParser(prog='kit_agent telemetry')
    parser.add_argument('action', choices=['report', 'note'])
    parser.add_argument('--db', default='kit.sqlite')
    parser.add_argument('--turn-id', help='note: the turn this timing belongs to')
    parser.add_argument('--condition', choices=kit_telemetry.CONDITIONS,
                        help='note: the experiment condition (docs/latency/experiment-protocol.md)')
    parser.add_argument('--run', type=int, help='note: the run number')
    parser.add_argument('--host', help='note: the host timed (else KIT_HOST)')
    parser.add_argument('--session-id', help='note: the session (else the last one in the file)')
    for name in kit_telemetry.HOST_ONLY:
        if name == 'cache_hit':
            parser.add_argument('--cache-hit', dest=name, choices=['yes', 'no'])
        elif name in ('input_tokens', 'output_tokens', 'retries'):
            parser.add_argument('--' + name.replace('_', '-'), dest=name, type=int)
        else:
            parser.add_argument('--' + name.replace('_', '-'), dest=name, type=float)
    args = parser.parse_args(argv)
    if args.action == 'report':
        print(json.dumps(kit_telemetry.report(args.db), indent=2, ensure_ascii=False))
        return 0
    values = {name: getattr(args, name) for name in kit_telemetry.HOST_ONLY}
    if values['cache_hit'] is not None:
        values['cache_hit'] = values['cache_hit'] == 'yes'
    if all(v is None for v in values.values()):
        parser.error('note: give at least one measured value (e.g. --first-visible-ms)')
    row = kit_telemetry.note(args.db, turn_id=args.turn_id, condition=args.condition, host=args.host,
                             run=args.run, session_id=args.session_id, **values)
    print(json.dumps(row, ensure_ascii=False))
    return 0


def _telemetry_flags(argv):
    """Pull --host and --session-id (telemetry only) out of argv; return (argv, host, session)."""
    out, host, session, items = [], None, None, iter(argv)
    for item in items:
        if item in ('--host', '--session-id'):
            value = next(items, None)
            host, session = (value, session) if item == '--host' else (host, value)
        elif item.startswith('--host='):
            host = item.split('=', 1)[1]
        elif item.startswith('--session-id='):
            session = item.split('=', 1)[1]
        else:
            out.append(item)
    return out, host, session


def _argv_value(argv, name):
    for i, item in enumerate(argv):
        if item == name and i + 1 < len(argv):
            return argv[i + 1]
        if item.startswith(name + '='):
            return item.split('=', 1)[1]
    return None


def _utf8_stdio():
    """Kit's replies are UTF-8 JSON whatever the console. A Windows console defaults to cp1252:
    the reply came out in that code page (unreadable as UTF-8 JSON) and any character outside it
    crashed the print (Codex's Book A speedrun: map-plan died with UnicodeEncodeError)."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, 'encoding', None) or '').replace('-', '').replace('_', '').lower()
        if encoding != 'utf8' and hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8')
            except (ValueError, OSError):  # a stream that already has output pending, or none
                pass


def main():
    """The CLI, with one telemetry record per call (runtime/kit_telemetry.py). The reply on
    stdout is byte for byte what _main prints; telemetry only appends to <db>.telemetry.jsonl."""
    import contextlib
    import io
    _utf8_stdio()
    if sys.argv[1:2] == ['telemetry']:
        return _telemetry_cli(sys.argv[2:])
    argv, host, session = _telemetry_flags(sys.argv[1:])
    sys.argv[1:] = argv
    if argv[:1] == ['play']:
        return _main()  # interactive: never buffer what the player reads
    _EMIT.clear()
    buffer = io.StringIO()
    clock = time.perf_counter_ns()
    code = None
    try:
        with contextlib.redirect_stdout(buffer):
            code = _main()
        return code
    except SystemExit as exc:
        code = exc.code
        raise
    except BaseException:
        code = 1  # an unhandled error exits 1; never record it as a success
        raise
    finally:
        total = time.perf_counter_ns() - clock
        text = buffer.getvalue()
        sys.stdout.write(text)
        sys.stdout.flush()
        db = _argv_value(argv, '--db') or 'kit.sqlite'
        command = ' '.join(argv[:2]) if argv[:1] == ['adventure'] else (argv[0] if argv else None)
        if command not in (None, 'persona') and Path(db).is_file():
            serial = _EMIT.get('serialization_ns')
            mode = None
            if command in ('start', 'prepare', 'rehydrate'):
                try:
                    import sqlite3
                    con = sqlite3.connect(db)
                    try:
                        mode = 'compact' if '--compact' in argv else kit_telemetry.packet_mode(con)
                        if '--full' in argv:
                            mode = 'unlayered'
                    finally:
                        con.close()
                except Exception:  # noqa: BLE001
                    mode = None
            kit_telemetry.record(
                db, command=command, turn_id=_EMIT.get('turn_id') or _argv_value(argv, '--turn-id'),
                host=host, session_id=session, packet_mode=mode,
                exit_code=code if isinstance(code, int) else (0 if code is None else 2),
                engine_ns=total - (serial or 0), serialization_ns=serial, packet=text)


RECORD_FIELDS = ('happened', 'revealed', 'facts', 'encounter', 'secrets')


def record_hand_beat(db, beat):
    """Bring a beat the host resolved by hand into the engine (one hand_beat event).

    ``beat``: {"happened": what happened at the table, "revealed": [names or creatures the
    player now knows], "facts": [facts the table established], "encounter": "started" |
    "ended" | null, "secrets": [{"secret", "how": found|told|judged, "by"?, "why"?}]}. Secrets go
    through the one reveal (runtime/kit_secrets.py): checked against their gate, a judged one tagged
    as the host's ruling; a secret no route opens is refused with its routes, and nothing is recorded.
    Revealed names leave the spoiler fence and hidden actors who match come
    out of hiding; an encounter flag lets later turns know a fight is on (rules questions go
    to Kit). Nothing is adjudicated and no combat is run here (v0.13). Any prepared,
    uncommitted turn is dropped: the hand ruling replaced it."""
    require(isinstance(beat, dict), 'record input is a JSON object with ' + ', '.join(RECORD_FIELDS))
    extra = sorted(set(beat) - set(RECORD_FIELDS))
    require(not extra, 'record input has unknown field %s. Fix: use only %s.' % (
        ', '.join(extra), ', '.join(RECORD_FIELDS)))
    runtime = Runtime(str(db))
    try:
        for (turn_id,) in runtime.db.execute('SELECT turn_id FROM kit_pending').fetchall():
            runtime.discard_pending_kit_turn(turn_id)
        revision, _state = runtime.load()
        event = {'type': 'hand_beat', 'happened': beat.get('happened'),
                 'revealed': list(beat.get('revealed') or []), 'facts': list(beat.get('facts') or []),
                 'encounter': beat.get('encounter'),
                 'evidence': 'Resolved by hand at the table and recorded by the host.'}
        reveals = []
        if beat.get('secrets'):
            from . import kit_secrets
            reveals = kit_secrets.declared_events(runtime.source(), _state,
                                                  kit_secrets.resolve_handles(runtime.source(), _state, beat['secrets']),
                                                  'Recorded by the host from a beat resolved by hand.')
        committed = runtime.commit('record-%d' % revision, revision, [event] + reveals)
        from . import kit_opening, kit_skim
        data, opening = kit_opening._load(runtime)
        folded = [str(term).strip().casefold() for term in event['revealed']]
        if opening and folded:
            ids = [person['id'] for person in opening.get('people') or ()
                   if person.get('id') and any(term in str(person.get(key) or '').casefold()
                                               for term in folded for key in ('id', 'name'))]
            if ids:
                kit_opening._reveal(opening, ids)
                data['beat'] = opening
                kit_skim._write(runtime.path, data)
        state = runtime.load()[1]
        return {'stage': 'recorded', 'revision': committed if isinstance(committed, int) else runtime.load()[0],
                'revealed': state.get('revealed_terms') or [], 'encounter': state.get('encounter')}
    finally:
        runtime.close()


def _record_main(argv):
    parser = argparse.ArgumentParser(prog='kit_agent record', description=record_hand_beat.__doc__)
    parser.add_argument('--db', required=True)
    parser.add_argument('--input-file', required=True, help='JSON: ' + ', '.join(RECORD_FIELDS))
    args = parser.parse_args(argv)
    try:
        beat = json.loads(Path(args.input_file).read_text(encoding='utf-8'))
        print(json.dumps(record_hand_beat(args.db, beat), ensure_ascii=False))
        return 0
    except (InvalidChange, ValueError, OSError) as exc:
        print(json.dumps({'stage': 'error', 'error': str(exc)}, ensure_ascii=False))
        return 2


def _reject(message, missing=()):
    """Refuse a command the host can fix. Exit 2, one JSON object on stderr, same as a bridge rejection.

    ``missing`` names the flags or fields the command cannot run without. The message is the
    sentence the CLI used to print after argparse's usage dump.
    """
    body = {'stage': 'rejected', 'committed': False, 'message': message}
    if missing:
        body['missing'] = list(missing)
    print(json.dumps(body, ensure_ascii=False), file=sys.stderr)
    return 2


def _main():
    if sys.argv[1:2] == ['record']:
        return _record_main(sys.argv[2:])
    if sys.argv[1:2] == ['adventure']:
        # Adventure ingestion (runtime/kit_adventure.py): import, compile, status, ingest.
        from . import kit_adventure
        return kit_adventure.main(sys.argv[2:])
    if sys.argv[1:2] == ['ingest']:
        # One host step: a PDF (or --text-file) -> index + first scene. Begin with status's next_command.
        from . import kit_adventure
        return kit_adventure.main(['ingest', *sys.argv[2:]])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['start', 'init', 'status', 'view', 'prepare', 'decide', 'finish', 'complete',
                                            'abandon', 'feedback', 'character', 'notes', 'play', 'trace',
                                            'timing', 'latency', 'persona', 'stamp', 'rehydrate', 'rest', 'save',
                                            'import-sheet', 'admit-source-actors'])
    parser.add_argument('--db', default='kit.sqlite')
    parser.add_argument('--actor', action='append', default=[],
                        help='admit-source-actors: source proposal ID to adopt privately; repeatable')
    parser.add_argument('--out', help='save: where to write the player-safe ZIP '
                                      '(default saves/<player>/<campaign>/ next to --db)')
    parser.add_argument('--recap-file', dest='recap_file',
                        help="save: Kit's recap for the journal (her voice, at most 120 words, public only)")
    parser.add_argument('--journal-mode', dest='journal_mode', choices=['campaign', 'character'],
                        help='save: one journal per campaign (default) or per character; it sticks')
    parser.add_argument('--save', help="start: resume from the player's save ZIP or folder (kit_agent save). "
                                       'Uses the live runtime or matching private checkpoint; legacy player-only saves restart the room.')
    parser.add_argument('--dm-checkpoint', help='start --save: matching private DM checkpoint for full world continuity; never a player download')
    parser.add_argument('--pdf', help='import-sheet: a character sheet PDF (a D&D Beyond export reads exactly)')
    parser.add_argument('--master-sheet', dest='master_sheet',
                        help="import-sheet/save: what the player named as their master sheet")
    parser.add_argument('--player', help='save: the player folder name under saves/ (default "player")')
    parser.add_argument('--kind', choices=['short', 'long'], help='rest: a short or a long rest (slots and uses '
                                                                  'come back; re-sending the sheet does not)')
    parser.add_argument('--room', help='start/init: a room file to mount. With no --room, start reports '
                                       'what Kit is available for and does not open a room (runtime/kit_campaign.py).')
    parser.add_argument('--regression', action='store_true',
                        help='start/init: mount a stub or fixture_only room. Engineering only. '
                             'Does nothing if --room is omitted.')
    parser.add_argument('--campaign',
                        help='start/init: a game the player asked for by name. '
                             'Omit it unless they named one. "dotmm" is Dungeon of the Mad Mage.')
    parser.add_argument('--intent', choices=kit_campaign.INTENTS,
                        help='start: the player chose play (Kit DMs) or build (DM assistant) at the greeting')
    parser.add_argument('--table', choices=kit_campaign.TABLE_MODES,
                        help='start: solo (one player) or shared (several players taking turns); '
                             'recorded in the save')
    parser.add_argument('--question-delivered', dest='question_delivered', metavar='ID',
                        help='start: confirm the lobby question with this question_id was shown to the player '
                             '(until confirmed, it is raised again)')
    parser.add_argument('--modules', help='start: a folder of module/room files the player attached '
                                          '(default: rooms/). Only loadable, non-stub files are offered.')
    parser.add_argument('--area', help='start: begin in this area of the room (default: its starting_area)')
    parser.add_argument('--start', help='start: a scene letter or room number from the ingested book '
                                        '(A, 1, or a line from starts). Omit for the book\'s first scene.')
    parser.add_argument('--model', help='Optional standalone Responses API model for play')
    parser.add_argument('--perception', type=int, help='Test character Wisdom (Perception) modifier')
    parser.add_argument('--insight', type=int, help='Test character Wisdom (Insight) modifier')
    parser.add_argument('--sleight-of-hand', dest='sleight_of_hand', type=int,
                        help='Test character Dexterity (Sleight of Hand) modifier, for card play')
    parser.add_argument('--no-memory', action='store_true', help='Ablation: hide Kit’s prior episodes from her decision stage')
    parser.add_argument('--one-pass', action='store_true', help='One model output for live chat; use complete to commit')
    parser.add_argument('--performance-variant', choices=PERFORMANCE_VARIANTS,
                        help=f'Performer instructions: for prepare --one-pass or decide (default '
                             f'{DEFAULT_BRIDGE_VARIANT}), or for play (default current)')
    parser.add_argument('--opening', action='store_true', help='Prepare the initial scene entry instead of a player action')
    parser.add_argument('--table-talk', dest='table_talk', action='store_true',
                        help='prepare: the host marks this line as table talk to Kit mid-scene (meta mode, '
                             'not adjudicated, not logged as the PC speaking; leak guards still apply)')
    parser.add_argument('--action', help='Player action for prepare')
    parser.add_argument('--action-file', help='UTF-8 player action file for prepare')
    parser.add_argument('--turn-id', help='Turn ID returned by prepare')
    parser.add_argument('--input-file', help='JSON plan, speech, or combined output; - reads stdin')
    parser.add_argument('--text', help='feedback: the player’s out-of-character comment')
    parser.add_argument('--evidence', action='append',
                        help='feedback: committed turn ID the comment is about (repeatable; '
                             'default: latest turn)')
    parser.add_argument('--name', help='character: the player character\'s name')
    parser.add_argument('--ancestry', help='character: the player character\'s ancestry (e.g. Harengon)')
    parser.add_argument('--class-name', dest='class_name', help='character: class (optional)')
    parser.add_argument('--level', type=int, help='character: level (optional)')
    parser.add_argument('--sheet', help='start/character: a character_sheet_v1 JSON file. '
                                        'Player-facing start does not load a character until this is passed.')
    parser.add_argument('--held', help='character: comma list of what the PC holds now ("" for nothing)')
    parser.add_argument('--active', help='character: comma list of spells/conditions active now')
    parser.add_argument('--replaces', default='none', help='feedback: note id this feedback supersedes')
    parser.add_argument('--degraded', action='store_true',
                        help=f'finish/complete: accept style misses as warnings (only after '
                             f'{DEGRADED_AFTER_REJECTIONS} rejections on the turn)')
    parser.add_argument('--stamp', action='append', default=[],
                        help='prepare/complete/stamp: a host time NAME=EPOCH_SECONDS, one of '
                             + ', '.join(HOST_STAMPS) + ' (docs/architecture/HOST_TIMING.md); repeatable')
    parser.add_argument('--message-at', dest='message_at', type=float,
                        help='latency: epoch seconds when the player message reached the host')
    parser.add_argument('--reply-at', dest='reply_at', type=float,
                        help='latency: epoch seconds when Kit\'s reply was shown')
    parser.add_argument('--rejections', type=int,
                        help='latency: how many complete attempts were rejected before the reply (0 if the first committed)')
    parser.add_argument('--full', action='store_true',
                        help='prepare --one-pass/start: send the whole packet, not the three layers '
                             '(docs/architecture/MANIFESTS.md)')
    parser.add_argument('--world-response', action='store_true', help='prepare: offer existing NPC responses (opt-in)')
    parser.add_argument('--compact', action='store_true',
                        help='start: record compact packets for this save; prepare: this turn compact '
                             '(docs/latency/experiment-protocol.md). Default: full')
    parser.add_argument('--pretty', action='store_true',
                        help='prepare/decide/finish/complete: indent the JSON for reading (default compact)')
    args = parser.parse_args()
    if args.command == 'admit-source-actors' and not args.actor:
        return _reject('admit-source-actors requires at least one --actor proposal ID', ('actor',))
    if args.command == 'persona':
        # Kit before any game: the persona text the bridge uses, with no database or scene.
        sys.stdout.write(persona_text())
        return 0
    if args.command == 'status':
        # Read-only: the lifecycle state from the save and the exact next command (kit_lifecycle).
        print(json.dumps(kit_lifecycle.status(args.db), ensure_ascii=False))
        return 0
    if args.command == 'latency':
        # Host wall-clock log (runtime/kit_latency_log.py). No game is opened.
        from . import kit_latency_log
        try:
            if args.message_at is None and args.reply_at is None and args.rejections is None:
                print(json.dumps(kit_latency_log.report(args.db), indent=2, ensure_ascii=False))
                return 0
            row = kit_latency_log.record(args.db, turn_id=args.turn_id, message_at=args.message_at,
                                         reply_at=args.reply_at, rejections=args.rejections)
        except ValueError as exc:
            print(json.dumps({'stage': 'rejected', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        print(json.dumps(row, ensure_ascii=False))
        return 0
    if args.command == 'start' and args.question_delivered:
        done = kit_campaign.confirm_question_delivered(args.db, question_id=args.question_delivered)
        print(json.dumps({'question_delivered': args.question_delivered, 'confirmed': done}))
        return 0 if done else 2
    if args.command == 'start' and args.save:
        # Resume from the player's save ZIP or folder; kit.sqlite never travels.
        try:
            if args.room and not args.regression:
                refusal = kit_campaign.player_room_refusal(args.room, kit_rooms.load_room(args.room))
                if refusal:
                    print(json.dumps(refusal, ensure_ascii=False), file=sys.stderr)
                    return 2
            result = kit_resume.resume(args.db, args.save, room=args.room, sheet=args.sheet,
                                       manifests=not args.full, private_checkpoint=args.dm_checkpoint)
        except kit_rooms.RoomMountError as exc:
            print(json.dumps(exc.host_view(), ensure_ascii=False), file=sys.stderr)
            return 2
        except (InvalidChange, PendingRuling, OSError, ValueError) as exc:
            print(json.dumps({'stage': 'rejected', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, **({'indent': 2} if args.pretty else {'separators': (',', ':')})))
        return 0
    if args.command == 'start':
        try:
            args.sheet = sheet_for_start(args.db, args.sheet)
            if args.start and not args.room:
                from . import kit_adventure
                chosen = kit_adventure.choose_start(args.db, args.start)
                if chosen.get('stage') in ('pick_start', 'kit_named') or not chosen.get('room'):
                    print(_dumps(chosen, ensure_ascii=False,
                                 **({'indent': 2} if args.pretty else {'separators': (',', ':')})))
                    return 0
                args.room = chosen['room']
            if args.room and not args.regression:
                source = kit_rooms.load_room(args.room)
                refusal = kit_campaign.player_room_refusal(args.room, source)
                if refusal:
                    print(json.dumps(refusal, ensure_ascii=False), file=sys.stderr)
                    return 2
                if not args.sheet:
                    print(json.dumps(kit_campaign.need_character(args.room, source), ensure_ascii=False))
                    return 0
            result = start_session(args.db, args.sheet, room=args.room, area=args.area,
                                   manifests=not args.full, campaign=args.campaign,
                                   intent=args.intent, table=args.table, modules=args.modules,
                                   compact=args.compact, world_response=args.world_response)
            if args.room and args.table and isinstance(result, dict):
                kit_campaign.record_table_mode(args.db, args.table)
                result['table_mode'] = args.table
            if args.room and isinstance(result, dict):
                _lobby_question_delivery(args, result)
        except kit_rooms.RoomMountError as exc:
            print(json.dumps(exc.host_view(), ensure_ascii=False), file=sys.stderr)
            return 2
        except (InvalidChange, PendingRuling) as exc:
            print(json.dumps({'stage': 'rejected', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        print(_dumps(result, ensure_ascii=False,
                     **({'indent': 2} if args.pretty else {'separators': (',', ':')})))
        return 0
    if args.command == 'import-sheet':
        if not args.pdf:
            parser.error('import-sheet requires --pdf')
        try:
            result = import_sheet(args.db, args.pdf, args.out, args.master_sheet)
        except (sheet_intake.IntakeError, InvalidChange, OSError) as exc:
            print(json.dumps({'stage': 'rejected', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == 'save':
        # The player-safe export. kit.sqlite itself is runtime-only and is never offered.
        try:
            recap = Path(args.recap_file).read_text(encoding='utf-8') if args.recap_file else None
            result = kit_save.save(args.db, out=args.out, player=args.player, campaign=args.campaign,
                                   journal_mode=args.journal_mode, recap=recap)
        except (kit_save.SaveError, OSError) as exc:
            print(json.dumps({'stage': 'rejected', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == 'init':
        if not args.room:
            print(json.dumps(kit_campaign.campaign_entry(args.db, args.sheet, campaign=args.campaign),
                             ensure_ascii=False))
            return 0
        try:
            source = kit_rooms.load_room(args.room)
        except kit_rooms.RoomMountError as exc:
            print(json.dumps(exc.host_view(), ensure_ascii=False), file=sys.stderr)
            return 2
        if not args.regression:
            refusal = kit_campaign.player_room_refusal(args.room, source)
            if refusal:
                print(json.dumps(refusal, ensure_ascii=False), file=sys.stderr)
                return 2
        runtime = Runtime(args.db)
        try:
            runtime.initialize(source, source['starting_area'])
            print(json.dumps(runtime.player_view(), indent=2, ensure_ascii=False))
        finally:
            runtime.close()
        return 0
    runtime = Runtime(args.db)
    try:
        if args.command == 'view':
            print(json.dumps(runtime.player_view(), indent=2, ensure_ascii=False))
        elif args.command == 'admit-source-actors':
            from . import kit_situation
            try:
                result = kit_situation.admit(runtime, args.actor)
            except (InvalidChange, OSError, ValueError) as exc:
                return _reject(str(exc))
            print(json.dumps(result, ensure_ascii=False))
        elif args.command == 'trace':
            print(json.dumps(runtime.recent_kit_turns(), indent=2, ensure_ascii=False))
        elif args.command == 'timing':
            print(json.dumps([{**row, 'latency': turn_latency(row)} for row in runtime.recent_kit_timings()],
                             indent=2, ensure_ascii=False))
        elif args.command == 'rehydrate':
            if not args.turn_id:
                return _reject('rehydrate requires --turn-id', ('turn-id',))
            try:
                print(_dumps(KitChatBridge(runtime).rehydrate(args.turn_id), ensure_ascii=False))
            except InvalidChange as exc:
                print(json.dumps({'stage': 'rejected', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
                return 2
        elif args.command == 'stamp':
            if not args.turn_id or not args.stamp:
                missing = [name for name, present in (('turn-id', args.turn_id), ('stamp', args.stamp)) if not present]
                return _reject('stamp requires --turn-id and at least one --stamp NAME=EPOCH_SECONDS', missing)
            try:
                print(json.dumps(KitChatBridge(runtime).stamp(args.turn_id, **_cli_stamps(args.stamp)),
                                 ensure_ascii=False))
            except (InvalidChange, ValueError) as exc:
                print(json.dumps({'stage': 'rejected', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
                return 2
        elif args.command == 'rest':
            if args.kind not in ('short', 'long'):
                return _reject('rest requires --kind short or --kind long', ('kind',))
            rested = runtime.rest(args.kind)
            if args.kind == 'long':
                rested['offer_sheet'] = 'Want to drop in a fresh sheet PDF?'
                rested['next_step'] = ('Offer offer_sheet once, in your own voice. If they upload one: '
                                       f'import-sheet --db {args.db} --pdf <file>.')
            print(json.dumps(rested, indent=2, ensure_ascii=False))
        elif args.command == 'notes':
            print(json.dumps(runtime.player_notes(), indent=2, ensure_ascii=False))
        elif args.command == 'character' and args.sheet:
            sheet = read_character_sheet(args.sheet)
            before = runtime.load()[1].get('player_sheet')
            loaded = runtime.set_player_sheet(sheet)
            loaded.update(sheet_review(args.db, before, sheet, args.sheet))
            print(json.dumps(loaded, indent=2, ensure_ascii=False))
        elif args.command == 'character' and (args.held is not None or args.active is not None):
            lists = {key: [v.strip() for v in value.split(',') if v.strip()]
                     for key, value in (('held', args.held), ('active', args.active)) if value is not None}
            print(json.dumps(runtime.set_pc_state(**lists), indent=2, ensure_ascii=False))
        elif args.command == 'character':
            if not (args.name and args.ancestry):
                return _reject('character requires --sheet, or --name and --ancestry',
                               ('sheet', 'name', 'ancestry'))
            print(json.dumps(runtime.set_player_character(args.name, args.ancestry, args.class_name,
                                                          args.level), indent=2, ensure_ascii=False))
        elif args.command in ('prepare', 'decide', 'finish', 'complete', 'abandon', 'feedback'):
            bridge = KitChatBridge(runtime, RoomAdjudicator(args.perception, args.insight,
                                                             sleight_of_hand=args.sleight_of_hand),
                                   manifests=not args.full, compact=True if args.compact else None)
            bridge.world_response = args.world_response
            try:
                if args.command == 'abandon':
                    if not args.turn_id:
                        return _reject('abandon requires --turn-id', ('turn-id',))
                    result = bridge.abandon(args.turn_id)
                elif args.command == 'feedback':
                    if not args.text:
                        return _reject('feedback requires --text', ('text',))
                    result = bridge.feedback(args.text, args.evidence, args.replaces)
                elif args.command == 'prepare':
                    if args.opening:
                        if args.action is not None or args.action_file is not None:
                            return _reject('--opening does not take an action')
                        action = None
                    else:
                        if (args.action is None) == (args.action_file is None):
                            return _reject('prepare requires exactly one of --action or --action-file',
                                           ('action', 'action-file'))
                        action = (args.action if args.action_file is None else
                                  Path(args.action_file).read_text(encoding='utf-8').strip())
                    if args.performance_variant and not args.one_pass:
                        return _reject('--performance-variant on prepare needs --one-pass; '
                                       'staged turns choose it at decide', ('one-pass',))
                    result = bridge.try_prepare(action, args.turn_id, use_memory=not args.no_memory,
                                                one_pass=args.one_pass, opening=args.opening,
                                                performance_variant=args.performance_variant,
                                                table_talk=args.table_talk, host_stamps=_cli_stamps(args.stamp))
                else:
                    if not args.turn_id or not args.input_file:
                        missing = [name for name, present in (('turn-id', args.turn_id),
                                                              ('input-file', args.input_file)) if not present]
                        return _reject(f'{args.command} requires --turn-id and --input-file', missing)
                    raw = sys.stdin.read() if args.input_file == '-' else Path(args.input_file).read_text(encoding='utf-8')
                    submitted = json.loads(raw)
                    variant = args.performance_variant or DEFAULT_BRIDGE_VARIANT
                    result = (bridge.decide(args.turn_id, submitted, variant) if args.command == 'decide' else
                              bridge.finish(args.turn_id, submitted, degraded=args.degraded)
                              if args.command == 'finish' else
                              bridge.complete(args.turn_id, submitted, degraded=args.degraded,
                                              host_stamps=_cli_stamps(args.stamp)))
            except PendingRuling as exc:
                result = pending_ruling_result(exc)
                if args.command == 'prepare':
                    result = bridge._with_book_ruling(result, locals().get('action'))
            except InvalidChange as exc:
                if args.command == 'prepare' and 'Initialize a session first' in str(exc):
                    from . import kit_skim
                    hinted = kit_skim.host_before_session(args.db, locals().get('action'))
                    if hinted:
                        print(_dumps(hinted, ensure_ascii=False,
                                     **({'indent': 2} if args.pretty else {'separators': (',', ':')})))
                        return 0
                message = str(exc).rstrip()
                if 'Fix:' not in message and not isinstance(exc, (HostSequenceError, StaleTurn)):
                    message = message + ' ' + rejection_fix_line(exc)  # a sequence error has its next_step
                rejected = {'stage': 'rejected', 'message': message, 'committed': False}
                if isinstance(exc, HostSequenceError):
                    rejected['next_step'] = exc.next_step
                elif isinstance(exc, StaleTurn):
                    rejected['next_step'] = 'prepare_again'
                if isinstance(exc, PerformanceRejected):
                    rejected.update(exc.guidance)
                if getattr(exc, 'untold', None):
                    rejected['untold'] = list(exc.untold)  # what she has not told the player yet
                fix = getattr(exc, 'fix', None)
                if fix is not None:
                    rejected['fix'] = fix
                    rejected['next_step'] = ('Paste fix into o.json and complete this same turn_id once. '
                                             'Do not prepare again and do not reread docs.')
                if args.command in ('finish', 'complete') and not isinstance(exc, StaleTurn):
                    pending = None
                    try:
                        pending = runtime.pending_kit_turn(args.turn_id)
                    except InvalidChange:
                        pass
                    if pending and pending['plan'] is not None:
                        rejected.update(decision_fixed=True, retry_instruction=retry_instruction(exc),
                                        host_retry=HOST_RETRY_NOTE)
                print(json.dumps(rejected, ensure_ascii=False), file=sys.stderr)
                return 2
            if isinstance(result, dict):
                _lobby_question_delivery(args, result)
            # Compact by default: the chat host reads this whole packet every turn, and
            # indentation alone added about a quarter to its size. --pretty for people.
            print(_dumps(result, ensure_ascii=False,
                         **({'indent': 2} if args.pretty else {'separators': (',', ':')})))
        else:
            if not args.model:
                return _reject('standalone play requires --model; for ChatGPT use prepare/decide/finish', ('model',))
            if not os.environ.get('OPENAI_API_KEY'):
                return _reject('standalone play requires OPENAI_API_KEY; for ChatGPT use prepare/decide/finish',
                               ('OPENAI_API_KEY',))
            model = OpenAIResponsesModel(args.model)
            agent = KitAgent(runtime, model, RoomAdjudicator(args.perception, args.insight,
                                                               sleight_of_hand=args.sleight_of_hand),
                             performance_variant=args.performance_variant or 'current')
            print(f"Kit's table: {runtime.source().get('id')}. Enter an action, or /quit. Private traces: separate trace command.")
            if runtime.load()[0] == 0:
                try:
                    print(agent.opening()['spoken'])
                except InvalidChange as exc:
                    print(f'Opening rejected; no state was saved: {exc}', file=sys.stderr)
                    return 2
            else:
                print(f"Resuming in {runtime.player_view()['area']}.")
            while True:
                try:
                    action = input('\nYou> ').strip()
                except EOFError:
                    break
                if action == '/quit':
                    break
                if not action:
                    continue
                try:
                    result = agent.turn(action, use_memory=not args.no_memory)
                    print(f"\n{result['spoken']}")
                except PendingRuling as exc:
                    print(f'\n{exc}')
                except InvalidChange as exc:
                    print(f'\nTurn rejected; no state was saved: {exc}', file=sys.stderr)
    finally:
        runtime.close()
    return 0

def _validate_sourced_performance(runtime, body, plan, performance):
    """Reject a Look or NPC line that invents book facts or uses instruction vocabulary.

    The host writes the line. Python does not recast book sentences into speech.
    """
    from . import kit_opening, kit_perform
    if not isinstance(performance, dict):
        return performance
    try:
        _data, beat = kit_opening._load(runtime)
    except Exception:
        return performance
    if not beat or not beat.get('source_verified'):
        return performance
    # The save decides who is still hidden, not the opening notebook: a person this turn reveals
    # (a passed Perception roll) is hers to name (tests/test_kit_source_ambush_gpt).
    try:
        revision, _ = runtime.load()
        after = runtime.preview_state(revision, list((body or {}).get('events') or []))
        actors, specs = after.get('actors') or {}, runtime.source().get('actors') or {}

        def seen(person):
            # A group in the notes ("bandit") is its numbered actors in the save (bandit_1, bandit_2).
            pid = str(person.get('id') or '')
            keys = [k for k in actors if k == pid or re.fullmatch(re.escape(pid) + r'_\d+', k)]
            return bool(keys) and not any(
                state_context.unperceived({**(specs.get(k) or {}), **actors[k]}) for k in keys)
        beat = {**beat, 'people': [{**person, 'revealed': True} if person.get('hidden') and seen(person)
                                   else person for person in beat.get('people') or ()]}
    except (InvalidChange, KeyError, TypeError):
        pass
    action = (body or {}).get('action') or ''
    try:
        facts = kit_perform.host_facts_for(runtime, action)
    except Exception:
        facts = None
    if not facts:
        # Still reject instruction vocabulary and DCs on sourced turns.
        facts = {'kind': kit_perform.infer_kind(beat, action)}
    problems = kit_perform.performance_problems(performance, facts, beat=beat, action=action)
    if problems:
        raise InvalidChange('; '.join(problems))
    return performance


def _remember_npc_replies(runtime, spoken):
    from . import kit_opening, kit_perform
    try:
        data, beat = kit_opening._load(runtime)
    except Exception:
        return
    if not beat:
        return
    replies = beat.setdefault('replies', {})
    changed = False
    for raw in (spoken or '').splitlines():
        if ':' not in raw:
            continue
        speaker, body = raw.split(':', 1)
        speaker, body = speaker.strip(), body.strip()
        if not speaker or speaker in ('Narrator', 'Kit') or not body:
            continue
        person = kit_opening._person_named(beat, speaker)
        key = (person or {}).get('id') or speaker
        bucket = replies.setdefault(key, [])
        if kit_perform._norm(body) not in {kit_perform._norm(item) for item in bucket}:
            bucket.append(body)
            changed = True
    if changed:
        data['beat'] = beat
        kit_opening._save(runtime, data)

if __name__ == '__main__':
    sys.exit(main())
