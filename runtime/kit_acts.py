"""Structured player acts Kit declares in her decision (#97 design steer).

The engine no longer reads intent out of English to change the world on its own. When a turn
offers an act field (``body['acts'][field]``), Kit's decision may declare it, the declaration
is validated against what the engine offered, and only then does the engine act on it. A
cheap regex may put a ``hint`` in the offer so Kit can confirm it; a hint never fires a
trigger or reveals anything by itself.

Every field follows one pattern, so #101's ``react`` and ``flourish`` (Kit's read of a reply
to an open reaction or flourish window) sit beside ``handles`` without a second schema style:

* the offer: ``body['acts'][field]``, built by the engine at prepare (what may be declared
  this turn: ids, plus an optional hint), shown to Kit as ``acts.<field>`` in the packet;
* the declaration: ``plan[field]``. When a field is offered the decision must answer it
  (#97 review B): a declaration, or ``none`` for handles. Kit cannot leave it out and still
  narrate the thing happening. A field not offered must not be declared;
* the check: ``FIELDS[field](value, offer)`` returns the normalized declaration or None and
  raises InvalidChange (a rejection Kit can fix) when it names something not offered.

``handles: {target, act}``: the PC's hands go on a keyed feature this turn (pry the claw,
take the orb, climb onto the carcass, stab the hide). ``target`` is a feature id, one of its
parts, or the id of what it holds, as offered; ``act`` is from HANDLE_ACTS. A look, a step
toward it, cover behind it, a look at it, examining it, or a question about it is no
handling: ``{"target": "none", "act": "none"}``. The offer comes on every physical turn in an
area with a pending disturb trigger on a feature the PC knows about, so a pronoun ("I push it
open") or another word for it ("the stone slab") is Kit's to resolve.

``downed: {act}``: the PC is down at 0 hit points and foes act before his next turn. Kit says
whether they attack him (``attack``) or leave him be (``turn_away``); the engine runs their
turns on that call.
"""
import re

from .state_context import require

HANDLE_ACTS = ('take', 'pry', 'lift', 'move', 'push', 'roll', 'pull', 'break', 'cut', 'stab', 'kick',
               'climb', 'enter', 'open', 'search', 'hook', 'touch', 'other')
# Acts that shift the whole feature (its ``move`` line) unless a part is named; a climb or
# an entry is its ``enter`` line; a search its ``look`` line; anything else is ``handle``.
MOVE_ACTS = ('move', 'push', 'roll', 'lift', 'kick')
ENTER_ACTS = ('climb', 'enter')
SEARCH_ACTS = ('search', 'open')
# Mid-fight, a light touch is the turn's one free object interaction (SRD); the rest take the action.
OBJECT_ACTS = ('take', 'open', 'pull', 'hook', 'touch')
NONE = 'none'
# Why the PC's hands go on nothing offered, when handles is offered and Kit answers none
# (#97 review P1-B'): a bare none on a hands-on turn is no answer.
NONE_REASONS = ('blocked', 'too_heavy', 'not_the_feature', 'stopped_short', 'ooc')

HANDLES_SCHEMA = {'type': 'object', 'additionalProperties': False,
                  'properties': {'target': {'type': 'string'},
                                 'act': {'type': 'string', 'enum': list(HANDLE_ACTS) + [NONE]},
                                 # Only with none: why nothing offered is handled (none on a declaration).
                                 'reason': {'type': 'string', 'enum': list(NONE_REASONS) + [NONE]}},
                  'required': ['target', 'act']}
DOWNED_ACTS = ('attack', 'turn_away')
DOWNED_SCHEMA = {'type': 'object', 'additionalProperties': False,
                 'properties': {'act': {'type': 'string', 'enum': list(DOWNED_ACTS)}}, 'required': ['act']}
# The decision schema's act fields (PLAN_SCHEMA properties). Each is required only on a turn
# that offers it (check), so the schema keeps them optional.
def _combat_acts_schema():
    from . import kit_combat_acts
    return kit_combat_acts.SCHEMA


# ``go: {exit, how}`` (docs/rebuild/KIT_NAMES_THE_MOVE.md): the PC leaves by a known exit this
# turn, however he says it ("I follow the trail to the mountain", "I fly up to the cave", "we
# swim for the far shore"). ``exit`` is an offered exit id, or none; ``how`` is how he goes. The
# engine checks the exit is known and leads from here, then moves him; a blocked exit stays
# blocked. A hidden exit is never offered.
GO_WAYS = ('walk', 'climb', 'swim', 'fly', 'magic', 'other')
GO_SCHEMA = {'type': 'object', 'additionalProperties': False,
             'properties': {'exit': {'type': 'string'},
                            'to': {'type': 'string'},
                            'how': {'type': 'string', 'enum': list(GO_WAYS)},
                            'into': {'type': 'boolean'}}}
# ``fight_over: {why}``: the fight the tools hold open has ended in her story (they fled, fell, gave
# up, or the talking ended it). The tools close it; go opens again. A purchased book, 2026-12-30: a
# fight the engine opened sat "awaiting initiative" for ten turns after she had fought and finished
# it in her words, and every move she narrated was refused.
FIGHT_OVER_SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {'why': {'type': 'string'}}}
SCHEMAS = {'handles': HANDLES_SCHEMA, 'downed': DOWNED_SCHEMA, 'combat_acts': _combat_acts_schema(),
           'go': GO_SCHEMA, 'fight_over': FIGHT_OVER_SCHEMA}
# Offered fields Kit may leave out: the engine's own read stands (combat_acts, #122; go; fight_over).
OPTIONAL_FIELDS = ('combat_acts', 'go', 'fight_over')

HANDLES_RULE = ('handles: when the player physically works one of the listed features this turn (pries, lifts, '
                'pushes, takes, climbs, opens or stabs it; "it" can be enough), handles records which one and '
                'what they do, as {"target": "<a listed feature>", "act": "<what they do>"}. Looking, examining, '
                'stepping toward it or asking about it is not handling, so handles is best left out then. Until '
                'a feature is handled, the tools keep it as it was and keep anything it hides under wraps, so a '
                'line that has it move or open, or shows what it hides, comes back to you.')
DOWNED_RULE = ('downed: the player character is at zero hit points and the listed foes act before their next turn. '
               'What the foes want is the best guide: {"act": "attack"} if they keep after the downed character (a '
               'hit is a critical hit, two failed death saves), or {"act": "turn_away"} if they leave the character be.')


def _combat_acts_rule():
    from . import kit_combat_acts
    return kit_combat_acts.RULE


GO_RULE = ('go: when the player leaves here this turn by one of the listed exits, however they say it, go '
           'records it as {"exit": "<a listed exit>", "how": one of ' + ', '.join('"%s"' % way for way in GO_WAYS) +
           '}. The hint is the tools\' reading of which exit they mean: confirm it, pick another listed exit, or '
           'send {"exit": "none"} when they stay (a step toward something, a look down the trail, following a '
           'person here). If it is unclear where they mean and it matters, a question (ask_player) usually saves a '
           'wrong turn. Without go they have not moved, so your words are best kept where they still are. Arrival works '
           'as at the table: an open place (a yard, a road) they walk straight into; a building, door or guarded '
           'way they reach at its threshold, seeing only what the doorway shows. Add "into": true when your words '
           'carry them through that threshold in the same move. From a threshold, the exit labelled "Into ..." is '
           'the way in. Before you describe a place they walk into, look_up its name (for example "the grinding '
           'floor") and the tools tell you what anyone there can see, so your words match the book. When the '
           'tools read their words as leaving, your card shows it as a flag: a short list of what it might be, '
           'each a letter. Answer with flags, for example {"1": "a"}, or {"1": {"pick": "a", "why": "..."}} to '
           'give a reason. A flag you leave unanswered changes nothing (they stay where they are). The two ignores '
           'change nothing either; "the tools misread the player" also goes on the list of their mistakes. '
           'Picking "his words were unclear" means your question goes in ask_player. An exit you send in go '
           'yourself wins over the flag. When your words walk them back through places they have been, more '
           'than one way on ("back up the stair and out to the yard"), go {"to": "<one of the listed places>"} '
           'walks the whole known way in one move, and they arrive inside it; anyone travelling with them '
           '(with_party) comes along.')
FIGHT_OVER_RULE = ('fight_over: a fight is open in your tools. When it has ended in your story (the foes fled, fell, '
                   'surrendered or were talked down, or it never really started), fight_over closes it, as {"why": "<one '
                   'line on how it ended>"}. Until it is closed, the tools still treat every turn as a fight: moving '
                   'on is a combat move, and go is offered only together with fight_over. A move out of the fight in '
                   'the same turn is go as usual, sent alongside fight_over. While the fight is still going in your '
                   'story, leave fight_over out.')
RULES = {'handles': HANDLES_RULE, 'downed': DOWNED_RULE, 'combat_acts': _combat_acts_rule(), 'go': GO_RULE,
         'fight_over': FIGHT_OVER_RULE}
REMINDERS = {
    'handles': 'This turn offers handles: if the player works a listed feature, you can record it (see act_rules).',
    'downed': 'This turn offers downed: how the listed foes act while the player character is down is yours (see act_rules).',
    'combat_acts': "This turn offers combat_acts: the player's combat actions, in his order (see act_rules).",
    'go': 'This turn offers go: if the player leaves by a listed exit, you can record it (see act_rules).',
    'fight_over': 'This turn offers fight_over: a fight is still open in your tools; if it has ended in your story, '
                  'you can close it (see act_rules).',
}


def reminder(field, offer):
    """Her card's line for one offered act. A go the tools read as a move is a question for her."""
    if field == 'go' and (offer or {}).get('after_fight'):
        return ('This turn offers go, but a fight is still open in your tools: if it has ended in your story and the '
                'player moves on, send go together with fight_over (see act_rules).')
    if field == 'go' and (offer or {}).get('hint'):
        label = str(((offer.get('exits') or {}).get(offer['hint'])) or offer['hint']).rstrip('.')
        label = label[:1].lower() + label[1:]
        return ('The tools read the player\'s words as leaving here (%s). Whether they go is yours to say: '
                'confirm it in go, pick another listed exit, or send go as {"exit": "none"} if they stay '
                '(see act_rules).' % label)
    return REMINDERS[field]


def _is_none(value):
    return isinstance(value, dict) and set(value) in ({'target', 'act'}, {'target', 'act', 'reason'}) and \
        str(value.get('target')).strip().casefold() == NONE and str(value.get('act')).strip().casefold() == NONE


def none_reason(plan):
    """The reason on a handles none answer, else None."""
    value = (plan or {}).get('handles')
    if not _is_none(value):
        return None
    reason = str(value.get('reason') or '').strip().casefold()
    return reason if reason in NONE_REASONS else None


def declared(plan, field):
    """The raw declaration, or None when it says none."""
    value = (plan or {}).get(field)
    if value in (None, NONE) or (field == 'combat_acts' and value == []):
        return None
    if field == 'go' and isinstance(value, dict) and str(value.get('exit') or '').strip().casefold() == NONE:
        return None
    if field == 'handles' and _is_none(value):
        return None
    if isinstance(value, dict) and set(value) == {'target', 'act'} and \
            str(value.get('target')).strip().casefold() == NONE and str(value.get('act')).strip().casefold() == NONE:
        return None
    return value


def check_handles(value, offer):
    """{feature, part, act} for a valid declaration (part: the part word or held id named)."""
    require(isinstance(value, dict) and set(value) - {'reason'} == {'target', 'act'},
            'handles is {target, act}, or {"target": "none", "act": "none", "reason": ...}')
    require(str(value.get('reason') or NONE).strip().casefold() == NONE,
            'handles.reason goes only with none: a declaration fires, it needs no reason.')
    require(NONE not in (str(value['target']).strip().casefold(), str(value['act']).strip().casefold()),
            'handles says none with both: {"target": "none", "act": "none"}')
    require(offer, 'Nothing here can be handled this turn: omit handles.')
    act = str(value['act']).strip().casefold()
    require(act in HANDLE_ACTS, f'handles.act is one of {", ".join(HANDLE_ACTS)}')
    target = str(value['target']).strip().casefold()
    for feature, words in (offer.get('targets') or {}).items():
        if target == feature:
            return {'feature': feature, 'part': None, 'act': act}
        if target in words:
            return {'feature': feature, 'part': target, 'act': act}
    raise_names = ', '.join(sorted(offer.get('targets') or {}))
    require(False, f'handles.target {value["target"]!r} is not offered here: one of {raise_names} '
                   'or a part listed with it.')


# -- react / flourish: Kit's read of the player's reply to an open window (#101) ----------------
# The offer is the open window (``body['acts']['react']`` = {'options': [reaction ids]},
# ``body['acts']['flourish']`` = {'target': id}); the engine checks the declared choice is legal
# (offered, still available) and never reads the reply's words itself.
REACT_FIXED = ('decline', 'unclear')
FLOURISH_READS = ('describe', 'new_action', 'unclear')
# Kit's ruling for a reaction the engine does not resolve itself: one effect from a closed set,
# checked against the reaction's own sheet text (kit_reactions.allowed_effects) and applied by the engine.
EFFECT_SCHEMA = {'type': 'object', 'additionalProperties': False,
                 'properties': {'type': {'type': 'string', 'enum': ['reduce_damage', 'negate_hit', 'impose_disadvantage',
                                                                    'force_reroll', 'deal_damage', 'move',
                                                                    'succeed_save', 'none']},
                                'roll': {'type': ['integer', 'null']},
                                'save': {'type': ['string', 'null']},
                                'feet': {'type': ['integer', 'null']}},
                 'required': ['type']}
REACT_SCHEMA = {'type': 'object', 'additionalProperties': False,
                'properties': {'choice': {'type': 'string'}, 'cast_in_avrae': {'type': 'boolean'},
                               'slot_level': {'type': ['integer', 'null']},
                               'roll': {'type': ['integer', 'null']},
                               'effect': EFFECT_SCHEMA},
                'required': ['choice']}
FLOURISH_SCHEMA = {'type': 'string', 'enum': list(FLOURISH_READS)}
# The window_answer packet's decision schema: one act field per window kind.
WINDOW_SCHEMAS = {'react': REACT_SCHEMA, 'flourish': FLOURISH_SCHEMA}
REACT_RULE = ('react {choice, cast_in_avrae, slot_level, roll, effect}: choice is an offered reaction id, decline, '
              'or unclear (then ask, one short question). cast_in_avrae true only when the reply shows the spell cast '
              'in Avrae; slot_level only when the reply names an upcast slot. roll: the number the player rolled for '
              'the reaction in Avrae (Deflect Missiles, Parry, Hellish Rebuke damage, a Counterspell check), copied '
              'from the reply, never made up. effect, only for a reaction marked "Kit declares the effect": one of '
              'reduce_damage (roll), negate_hit, impose_disadvantage, force_reroll, deal_damage (roll, save), move '
              '(feet), succeed_save, none, as its sheet text says; the engine applies it. Anything else they say with '
              'the answer is resolved as their act after the window.')
FLOURISH_RULE = ('flourish: describe (the reply describes the kill), new_action (the player does something '
                 'else instead), or unclear (then ask, one short question).')


def check_react(value, offer):
    """{'react': id|decline|unclear, 'cast_in_avrae': bool, 'slot_level'?} for a legal read."""
    require(offer, 'No reaction window is open: omit react.')
    require(isinstance(value, dict) and 'choice' in value and set(value) <= set(REACT_SCHEMA['properties']),
            'react is {choice, cast_in_avrae?, slot_level?, roll?, effect?}')
    allowed = list(offer.get('options') or ()) + list(REACT_FIXED)
    require(value['choice'] in allowed, f'react.choice must be one of {allowed}')
    out = {'react': value['choice'], 'cast_in_avrae': value.get('cast_in_avrae') is True}
    level = value.get('slot_level')
    if level is not None:
        require(type(level) is int and 1 <= level <= 9, 'react.slot_level is 1-9 or null')
        out['slot_level'] = level
    roll = value.get('roll')
    if roll is not None:
        require(type(roll) is int and 0 <= roll <= 200, 'react.roll is the Avrae total (0-200) or null')
        out['roll'] = roll
    effect = value.get('effect')
    if effect is not None:
        types = EFFECT_SCHEMA['properties']['type']['enum']
        require(isinstance(effect, dict) and effect.get('type') in types and
                set(effect) <= set(EFFECT_SCHEMA['properties']), f'react.effect.type is one of {types}')
        out['effect'] = {k: v for k, v in effect.items() if v is not None}
    return out


def check_flourish(value, offer):
    require(offer, 'No flourish window is open: omit flourish.')
    require(value in FLOURISH_READS, f'flourish must be one of {", ".join(FLOURISH_READS)}')
    return {'flourish': value}




def check_downed(value, offer):
    """{act, foes} for Kit's call on foes acting while the PC is down."""
    require(isinstance(value, dict) and set(value) == {'act'} and value.get('act') in DOWNED_ACTS,
            'downed is {"act": "attack"} or {"act": "turn_away"}')
    require(offer, 'Nobody is acting on a downed PC this turn: leave downed out.')
    return {'act': value['act'], 'foes': list(offer.get('foes') or ())}


def check_combat_acts(value, offer):
    """Kit's declared combat acts this turn (runtime/kit_combat_acts.py): shape and ids checked
    against the offer; the rules are the engine's at resolve."""
    from . import kit_combat_acts
    return kit_combat_acts.check(value, offer)


def check_go(value, offer):
    """{exit, how, into} for a declared exit that this turn offered."""
    require(isinstance(value, dict) and ('exit' in value) != ('to' in value) and
            set(value) <= {'exit', 'to', 'how', 'into'},
            'go is {exit, how, into}, {"to": "<a listed place>"}, or {"exit": "none"}')
    require(value.get('into', False) in (True, False), 'go.into is true or false')
    require(offer, 'No exit is offered this turn: leave go out.')
    how = str(value.get('how') or 'walk').strip().casefold()
    if how not in GO_WAYS:
        how = 'other'  # how he moves is only recorded: her word never costs her the move
    if 'to' in value:
        places = offer.get('places') or {}
        said = ' '.join(str(value['to']).replace('_', ' ').split()).casefold()
        place = next((key for key, p in places.items()
                      if said in (' '.join(key.replace('_', ' ').split()).casefold(),
                                  str((p or {}).get('name') or '').casefold())), None)
        if place:
            return {'to': place, 'how': how}
        # A place one step away is reached by the exit that leads there, named as she says it.
        step = next((key for key, names in (offer.get('ends') or {}).items()
                     if key in (offer.get('exits') or {}) and
                     said in {' '.join(str(n).replace('_', ' ').split()).casefold() for n in names}), None)
        if step:
            return {'exit': step, 'how': how, **({'into': True} if value.get('into') is True else {})}
        known = sorted({(p or {}).get('name') or k for k, p in places.items()} |
                       {names[-1] for names in (offer.get('ends') or {}).values()})
        require(False, f'go.to {value["to"]!r} is not a place they know the way to from here: '
                       + (f'one of {", ".join(known)}.' if known else 'none are listed this turn.'))
    key = str(value['exit']).strip()
    exits = offer.get('exits') or {}
    require(key in exits, f'go.exit {value["exit"]!r} is not offered here: one of {", ".join(sorted(exits))}, '
                          'or "none".')
    return {'exit': key, 'how': how, **({'into': True} if value.get('into') is True else {})}


def check_fight_over(value, offer):
    """{why} for a fight Kit says has ended in her story."""
    require(isinstance(value, dict) and set(value) <= {'why'} and isinstance(value.get('why'), str) and
            0 < len(value['why'].strip()) <= 300,
            'fight_over is {"why": "<one line on how the fight ended>"}')
    require(offer, 'No fight is open in the tools this turn: leave fight_over out.')
    return {'why': value['why'].strip()}


FIELDS = {'handles': check_handles, 'react': check_react, 'flourish': check_flourish,
          'downed': check_downed, 'combat_acts': check_combat_acts, 'go': check_go,
          'fight_over': check_fight_over}


def check(plan, body):
    """Every act field the decision declares, validated against this turn's offers:
    {field: normalized} (only the declared ones). An offered field must be answered (a
    question to the player answers none of them and declares nothing)."""
    offers = (body or {}).get('acts') or {}
    asked = bool((plan or {}).get('ask_player'))
    out = {}
    for field, checker in FIELDS.items():
        if offers.get(field) and not asked and (field not in OPTIONAL_FIELDS or offers[field].get('required')):
            require(field in (plan or {}),
                    f'acts.{field} is offered this turn: answer it'
                    + (' ({target, act}, or {"target": "none", "act": "none", "reason": ...} when their hands go on nothing '
                       'listed).' if field == 'handles' else
                       ': the engine did not read this message, so declare every act in it (an object or '
                       'environment act as kind object).' if field == 'combat_acts' else
                       ': the tools read their words as leaving by %s; say whether they go ({"exit": "%s"}), '
                       'by another listed exit, or stays ({"exit": "none"}).' % (
                           offers[field].get('hint'), offers[field].get('hint')) if field == 'go' else
                       ' ({"act": "attack"} or {"act": "turn_away"}).'))
        value = declared(plan, field)
        if value is None:
            if field == 'handles' and offers.get(field) and not asked and \
                    (plan or {}).get(field) not in (None,) and none_reason(plan) is None:
                require(False, 'acts.handles none needs a reason: {"target": "none", "act": "none", "reason": '
                               f'one of {", ".join(NONE_REASONS)}}}. If their hands go on a listed thing, '
                               'declare it instead.')
            continue
        require(not asked, f'A question to the player declares no {field}.')
        if field == 'go' and (offers.get('go') or {}).get('after_fight'):
            require(declared(plan, 'fight_over') is not None,
                    'A fight is still open in your tools, so go needs fight_over alongside it: close the fight '
                    '({"why": ...}) if it has ended in your story, or move them as a combat move if it has not.')
        out[field] = checker(value, offers.get(field))
    return out


def model_view(offers):
    """The turn's private act offers, with their procedures in the session briefing."""
    view = {}
    for field, offer in (offers or {}).items():
        if field == 'handles' and offer:
            view['handles'] = {'targets': offer['targets'], **({'hint': offer['hint']} if offer.get('hint') else {})}
        elif field == 'combat_acts' and offer:
            view['combat_acts'] = {key: list(offer.get(key) or ()) for key in ('targets', 'weapons', 'spells', 'reactions')}
            if offer.get('tools_read'):
                view['combat_acts']['tools_read'] = offer['tools_read']  # what the tools made of his words
        elif field == 'go' and offer:
            view['go'] = {'exits': dict(offer['exits']), **({'hint': offer['hint']} if offer.get('hint') else {}),
                          **({'after_fight': True} if offer.get('after_fight') else {}),
                          **({'doors': list(offer['doors'])} if offer.get('doors') else {}),
                          **({'tools_read': offer['tools_read']} if offer.get('tools_read') else {}),
                          **({'places': {key: place['label'] for key, place in offer['places'].items()}}
                             if offer.get('places') else {})}
        elif field == 'fight_over' and offer:
            view['fight_over'] = {'status': offer.get('status'), 'foes': list(offer.get('foes') or ())}
        elif field == 'roll' and offer:
            view['roll'] = {'skill': offer['skill']}
        elif field == 'downed' and offer:
            view['downed'] = {'foes': list(offer.get('names') or offer.get('foes') or ())}
            if offer.get('companions'):
                # attack: each foe keeps on whoever it fights (a companion in its reach or who
                # hurt it), else the PC; turn_away: they leave the PC and fight the companions.
                view['downed']['companions'] = list(offer['companions'])
    return view


def handle_line(handling, decl):
    """The room file's line for a declared handling, else None."""
    act, part = decl['act'], decl.get('part')
    if act in ENTER_ACTS:
        order = ('enter', 'handle', 'move')
    elif act in SEARCH_ACTS:
        order = ('look', 'handle', 'move')
    elif act in MOVE_ACTS and not part:
        order = ('move', 'handle', 'look')
    else:
        order = ('handle', 'move', 'look')
    return next((handling[key] for key in order if handling.get(key)), None)


# -- the regex hint (never acts by itself) ---------------------------------------------------
HINT_VERBS = {
    'pry': 'pry|pries|prise|prises|prize|lever|levers|wrench|wrenches|force|forces|unclench|unclenches',
    'take': 'take|takes|grab|grabs|snatch|snatches|pluck|plucks|pick up|picks up|remove|removes|'
            'extract|extracts',
    'pull': 'pull|pulls|yank|yanks|tug|tugs|drag|drags|twist|twists',
    'lift': 'lift|lifts|raise|raises|heave|heaves',
    'move': 'move|moves|shift|shifts|nudge|nudges|tip|tips|flip|flips|overturn|overturns',
    'push': 'push|pushes|shove|shoves|prod|prods|poke|pokes',
    'roll': 'roll|rolls',
    'break': 'break|breaks|snap|snaps|smash|smashes|crack|cracks',
    'cut': 'cut|cuts|saw|saws|slice|slices|carve|carves|peel|peels',
    'stab': 'stab|stabs|hit|hits|strike|strikes|hack|hacks|slash|slashes|whack|whacks',
    'kick': 'kick|kicks|stomp|stomps',
    'climb': 'climb|climbs|clamber|clambers|scramble|scrambles|mount|mounts|stand on|stands on|sit on|sits on',
    # Not examine, inspect or check: looking closely is not handling (#97 review).
    'search': 'search|searches|rummage|rummages|feel|feels',
    'open': 'open|opens|unseal|unseals',
    'hook': 'hook|hooks|fish|fishes|lever out',
    'touch': 'touch|touches|tap|taps|stroke|strokes|rub|rubs|grip|grips|grasp|grasps',
}
# Words between the verb and the noun that mean it is not the verb's own object: a step
# toward it, cover behind it, a look at it, a path around it ('take a step toward the claw').
NOT_OBJECT = re.compile(r"\b(?:toward|towards|to|at|near|by|beside|behind|around|past|from|away|wide|of|"
                        r"over|under|along|with|step|steps|look|looks|glance|cover|line|sight|breath|"
                        r"spot|way|path|run|back|closer|far|myself|lantern|torch|light|nothing)\b")


def hint(words, nouns):
    """{act, word} when a hands-on verb's own object is one of ``nouns`` (word -> any), else None.
    Questions and quoted speech are stripped by the caller."""
    best = None
    for act, verbs in HINT_VERBS.items():
        for match in re.finditer(r'\b(?:' + verbs + r')\b', words):
            tail = words[match.end():match.end() + 60]
            for noun in nouns:
                found = re.search(r"^((?:\s+[\w'-]+){0,4}?)\s+" + re.escape(noun) + r's?\b', tail)
                if not found or NOT_OBJECT.search(found.group(1)):
                    continue
                at = match.start()
                if best is None or at < best[0] or (at == best[0] and found.end() < best[3]):
                    best = (at, act, noun, found.end())
    return {'act': best[1], 'word': best[2]} if best else None
