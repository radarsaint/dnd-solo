"""Claims and knowers (docs/architecture/kit-claims-knowers.md). Room-agnostic.

A detail is not a string. It is a claim, and someone in the world holds it. Before a
detail is said, three questions: Source (adventure, canon, procedure, or Kit's choice
grown from a scene fact), Knower (who holds it, and how well), Motive (why this person
says it now: truth, lie, boast, bargain, hedge, or silence).

Brendon's rulings (2026-09-29), which this module implements:

- "Passive Perception is an AC against being snuck up on."
- "Passive Insight is an AC against an active Deception, and a shield against missing
  secrets."
- "Active skills are used when a player wants to do something that isn't automatically
  successful." The runtime never rolls a knowledge check on its own.
- Kit's asides tie to the PC's passive Insight: "the higher the Wisdom, the more she
  winks." Below the DC she stays in the narrator's band; at the DC she may point at where
  the tell is; at 5+ over she may name the kind of thing going on; she never names the
  secret.

Defaults: an NPC lie is a flat 10 + Deception against the PC's passive Insight, no
runtime roll (the PC rolls Insight against that same number only when the player asks);
an NPC who actively hides something brings a flat 10 + their concealing skill; any other
check the source gives no DC is 10 + floor(dungeon floor level / 3). A PC whose passive
meets the number succeeds without a roll.

Everything the PC side uses comes from whatever sheet is loaded (runtime/pc_sheet.py).
NPC numbers come from the actor's ``stats`` block in the room source (SRD 5.1 stat
blocks plus role fields). No model calls; deterministic Python.
"""
import re

from . import _lazy
from . import kit_rolls, pc_sheet
from .state_context import normalize_fact, require

SOURCES = ('adventure', 'canon', 'procedure', 'kit')
EXPOSURES = ('hidden', 'perceivable', 'public')
NPC_BANDS = ('knows', 'close', 'anchored', 'unaware')
STANCES = ('truth', 'lie', 'boast', 'bargain', 'hedge', 'silence', 'guess', 'fingerprint', 'wink')
# What each band lets a speaker do with a claim.
BAND_STANCES = {
    'knows': ('truth', 'lie', 'boast', 'bargain', 'hedge', 'silence'),
    'close': ('hedge', 'guess', 'silence', 'bargain'),
    'anchored': ('truth', 'boast', 'hedge', 'bargain', 'silence'),  # sincere, and wrong
    'unaware': ('silence', 'guess'),
}
MOTIVE_STANCES = ('lie', 'bargain', 'boast')
WINK_NAME_KIND_MARGIN = 5
SAID_LIMIT = 32
FIELD_MAX = 200
# Which ability works out a thing, and which skill sees through a person.
REASON_ABILITY = 'int'
_WORD = _lazy.regex(r"[a-z0-9']+")
_SMALL = frozenset('a an the and or but of to in on at is it its this that with for from by as be '
                   'are was were he she they them his her their you your i me my we our so not no'.split())


def _words(text):
    return {w for w in _WORD.findall((text or '').casefold()) if len(w) >= 3 and w not in _SMALL}


def _mod(score):
    return (score - 10) // 2


# ---------------------------------------------------------------------------
# Profiles: NPC numbers from stats plus role; the PC's from the loaded sheet
# ---------------------------------------------------------------------------
def npc_profile(actor):
    """Passive numbers for one actor, from its ``stats`` block (SRD stat block + role)."""
    stats = actor.get('stats') or {}
    abilities = stats.get('abilities') or {key: 10 for key in pc_sheet.ABILITIES}
    skills = stats.get('skills') or {}
    prof = stats.get('proficiency_bonus', 2)

    def bonus(skill):
        return skills.get(skill, _mod(abilities[pc_sheet.SKILLS[skill]]))
    return {'insight': 10 + bonus('insight'), 'perception': 10 + bonus('perception'),
            'int': _mod(abilities['int']), 'wis': _mod(abilities['wis']), 'cha': _mod(abilities['cha']),
            'deception': bonus('deception'), 'sleight_of_hand': bonus('sleight_of_hand'),
            'stealth': bonus('stealth'), 'proficiency_bonus': prof,
            'domains': list(stats.get('domains') or []), 'special': list(stats.get('special') or []),
            'wants': actor.get('motive', '')}



def current_floor_level(source, area=None):
    """Return the dungeon floor for an area, defaulting to floor 1.

    Area data may carry ``floor_level``; a fixture-level value is the fallback for
    sources whose areas share one floor.
    """
    area_data = ((source or {}).get('areas') or {}).get(area, {}) if area else {}
    level = area_data.get('floor_level', (source or {}).get('floor_level', 1))
    return level if type(level) is int and level >= 1 else 1


def default_dc(floor_level=1):
    """Brendon's rule for any check the source gives no DC: 10 + floor(floor level / 3).

    Settled (Brendon has decided this more than once): when the
    source names no DC, Kit sets it at DM discretion and this is the baseline. It is not
    an open decision; never raise an unnamed DC to Brendon as a question."""
    return 10 + floor_level // 3


def npc_skill(actor, skill):
    """An NPC's bonus in any skill: the stat block's printed skill, else the ability modifier."""
    stats = (actor or {}).get('stats') or {}
    abilities = stats.get('abilities') or {key: 10 for key in pc_sheet.ABILITIES}
    return (stats.get('skills') or {}).get(skill, _mod(abilities[pc_sheet.SKILLS[skill]]))


def npc_passive(actor, skill):
    """Flat 10 + skill: the number an NPC brings to any opposed check (no NPC dice)."""
    return 10 + npc_skill(actor, skill)


def claim_dc(claim, actors, floor_level=1):
    """One number per secret, used by every path (passive shield, active look, card table):

    1. the adventure's DC (``dc``);
    2. else, when an NPC actively hides it (``concealer`` + ``conceal_skill``), that NPC's
       flat 10 + skill, because NPCs never roll in opposed checks;
    3. else the default for any check the source gives no DC: 10 + floor(floor level / 3).
    """
    if type(claim.get('dc')) is int:
        return claim['dc']
    concealer = (actors or {}).get(claim.get('concealer') or '')
    if concealer and claim.get('conceal_skill') in pc_sheet.SKILLS:
        return npc_passive(concealer, claim['conceal_skill'])
    return default_dc(floor_level)


def pc_check(dc, modifier, passive_score, roll):
    """A called PC check against a fixed number (a DC or an NPC's flat 10 + skill): the player
    rolls d20 + modifier and meeting the number succeeds (5e: meet or beat).

    The passive never answers a check (Brendon, 2026-12-13, docs/rebuild/KIT_RULES_THE_TURN.md,
    "Passive scores are armor class"): it is the PC's armor class against someone else's secret
    roll, never an automatic success and never a floor under the player's own roll.
    ``passive_score`` is kept in the signature for callers; it does not decide anything here."""
    die = roll()
    # A stated Avrae total is worked back with the sheet's bonus, so the "die" can sit
    # outside 1-20 when the table added something the sheet lacks (Bless, Guidance).
    require(type(die) is int, 'Invalid d20 roll')
    total = die + modifier
    return {'auto': False, 'die': die, 'modifier': modifier, 'dc': dc, 'total': total, 'success': total >= dc}


def check_evidence(skill, result):
    """The numbers behind a check, for the ledger only. Public text never carries a DC, a
    total, or a modifier (Brendon's table call 4, 2026-10-02): a success is told as what
    the character notices, a failure as what they don't."""
    name = skill.replace('_', ' ').title()
    return f'{name} d20 {result["die"]} + {result["modifier"]} = {result["total"]} vs DC {result["dc"]}'


# ---------------------------------------------------------------------------
# Compile at init
# ---------------------------------------------------------------------------
def compile_claims(source):
    """Claims from the room source's ``claims`` block, checked. Keyed by the thing."""
    claims = {}
    for key, claim in ((source or {}).get('claims') or {}).items():
        if key.startswith('_'):
            continue
        require(claim.get('source') in SOURCES, f'Claim {key}: unknown source')
        require(claim.get('exposure') in EXPOSURES, f'Claim {key}: unknown exposure')
        require(isinstance(claim.get('about'), str) and '/' in claim['about'],
                f'Claim {key}: about reads "<kind>:<thing>/<facet>"')
        require(claim.get('roots') and all(r in source['facts'] or r.split(':', 1)[-1] in source.get('actors', {})
                                           for r in claim['roots']),
                f'Claim {key}: roots must cite source facts or actors')
        if claim.get('fact'):
            require(claim['fact'] in source['facts'], f'Claim {key}: unknown fact')
        if claim.get('numeric_fact'):
            require(claim['numeric_fact'] in (source.get('numeric_facts') or {}),
                    f'Claim {key}: unknown numeric fact')
        for holder, band in (claim.get('holders') or {}).items():
            require(holder in source.get('actors', {}) and band in NPC_BANDS,
                    f'Claim {key}: holder {holder} needs a live actor and a band')
        require(claim.get('pc_check') in pc_sheet.SKILLS,
                f'Claim {key}: pc_check names the skill that finds it')
        if 'pc_checks' in claim:
            require(isinstance(claim['pc_checks'], list) and claim['pc_check'] in claim['pc_checks'] and
                    all(skill in pc_sheet.SKILLS for skill in claim['pc_checks']),
                    f'Claim {key}: pc_checks lists every skill that finds it, pc_check among them')
        for tier in claim.get('perception_details') or ():
            require(isinstance(tier, dict) and tier.get('fact') in source['facts'] and
                    type(tier.get('min_margin', 0)) is int,
                    f'Claim {key}: each perception detail names a source fact and an integer min_margin')
        require(claim.get('pc_access') in ('passive', 'roll'),
                f'Claim {key}: pc_access is passive (a shield: Insight/Perception) or roll (player-initiated)')
        claims[key] = claim
    return claims


def established_claims(state):
    """Durable definitions, with a fallback for pre-fix snapshots' said records."""
    claims = state.get('claims') or {}
    established = dict(claims.get('established') or {})
    for record in claims.get('said') or ():
        if record.get('claim') == 'new' and record.get('new'):
            definition = record['new']
            established.setdefault(definition['about'].strip().casefold(), definition)
    return established


def check_new_definition(definition, established):
    """A subject's first committed truth is immutable, including within one batch."""
    for key in ('about', 'truth'):
        value = definition.get(key)
        require(isinstance(value, str) and 0 < len(value.strip()) <= FIELD_MAX,
                f'A new claim {key} must be 1-{FIELD_MAX} characters')
    subject = definition['about'].strip().casefold()
    require('/' in subject, 'A new claim about reads "<kind>:<thing>/<facet>"')
    prior = established.get(subject)
    require(prior is None or normalize_fact(prior['truth']) == normalize_fact(definition['truth']),
            f'Claim {subject} is already established; its truth cannot be redefined')
    return subject


# ---------------------------------------------------------------------------
# Bands
# ---------------------------------------------------------------------------
def npc_band(claim, actor_id, actors, area=None, floor_level=1):
    actor = actors.get(actor_id) or {}
    if area and actor.get('location') != area:
        return 'unaware'
    listed = (claim.get('holders') or {}).get(actor_id)
    if listed:
        return listed
    profile = npc_profile(actor)
    if set(profile['special']) & set(claim.get('granted_by') or ()):
        return 'knows'  # e.g. Read Thoughts (open question: passive, or only when used)
    ability = claim.get('npc_check', 'insight')
    score = profile['insight'] if ability == 'insight' else 10 + profile[REASON_ABILITY]
    if set(profile['domains']) & set(claim.get('domains') or ()):
        score += profile['proficiency_bonus']
    short = claim_dc(claim, actors, floor_level) - score
    if short <= 0:
        return 'knows'
    return 'close' if short <= 4 else 'anchored'


def pc_band(claim_id, claim, sheet, state, floor_level=1):
    """learned (a player roll succeeded or it came out in play), earnable (there to be seen),
    else blind. A hidden claim is never caught by his passive on its own (Brendon, 2026-12-14:
    "you are making tools for kit the dm. ones for her to use"): if Kit judges it worth a
    secret roll against his passive and the roll falls short, check_claims opens its
    fingerprint for that turn (caught_by_her_roll)."""
    learned = set(state.get('known_facts') or []) | set((state.get('claims') or {}).get('learned') or [])
    if claim_id in learned or (claim.get('fact') and claim['fact'] in learned):
        return 'learned'
    if claim.get('exposure') == 'perceivable':
        # There to be seen where it is: earnable, not yet learned. Showing it delivers it (the
        # narrator's truth, or decision.reveals found); before that it is not the PC's (S2).
        return 'earnable' if claim.get('fact') else 'blind'
    if claim.get('exposure') != 'hidden':
        return 'learned'
    return 'blind'


def caught_by_her_roll(claim_id, entry, her_rolls):
    """(band, wink) a hidden claim earns this turn from Kit's own secret roll, else None.

    Her roll (decision.roll, "for" naming the claim) is the concealer's, made against his
    passive as his armor class: meet or beat it and it stays hidden; below it he may catch
    its fingerprint, and the further below, the more she may wink ("the higher the Wisdom,
    the more she winks"): point, or name_kind at 5 or more short. Whether to roll at all,
    and the bonus, are hers."""
    passive = entry.get('passive')
    passive = int(str(passive).rsplit(' ', 1)[-1]) if passive is not None else None
    if entry.get('pc_band') != 'blind' or passive is None:
        return None
    totals = [roll.get('total') for roll in her_rolls or ()
              if claim_id.casefold() in str(roll.get('for') or '').casefold() and isinstance(roll.get('total'), int)]
    if not totals or min(totals) >= passive:
        return None
    short = passive - min(totals)
    return 'fingerprint', 'name_kind' if short >= WINK_NAME_KIND_MARGIN else 'point'


def lie_dc(speaker_profile):
    """The DC of the player's ACTIVE Insight roll against an NPC's lie, when he asks to read
    it: 10 + Deception. It is never compared with his passive Insight (Brendon, 2026-12-13:
    a passive never answers a check; a secret roll against it is Kit's call, see if_they_lie_note)."""
    return 10 + speaker_profile['deception']


def lie_odds(speaker_profile, sheet):
    """What Kit knows before an NPC deceives: its Deception bonus and the PC's passive Insight."""
    return {'deception_bonus': speaker_profile['deception'],
            'passive_insight': pc_sheet.passive(sheet, 'insight') if sheet else 10}


# ---------------------------------------------------------------------------
# prepare: claims_here
# ---------------------------------------------------------------------------
def claims_here(source, state, sheet):
    """Every claim in this area with each present NPC's band, the PC's band, and the
    wink tier. The narrator's band is exactly the PC's band."""
    claims = compile_claims(source)
    area = state['area']
    actors = state.get('actors') or {}
    level = current_floor_level(source, area)
    # Passives use the PC as they stand now: the player's word, else the situation's default.
    situation = pc_sheet.situation_of(state)
    raw, sheet = sheet, pc_sheet.situated(sheet, situation)
    present = [key for key, actor in actors.items() if actor.get('location') == area and actor.get('status') not in ('fled', 'hidden')]
    out = {}
    for key, claim in claims.items():
        fact = source['facts'].get(claim.get('fact') or '', {})
        if fact and fact.get('area') != area:
            continue
        band = pc_band(key, claim, sheet, state, level)
        entry = {'about': claim['about'], 'truth': claim['truth'], 'source': claim['source'],
                 'dc': claim_dc(claim, actors, level), 'pc_band': band, 'wink': 'none',
                 'npc_bands': {actor: npc_band(claim, actor, actors, area, level) for actor in present}}
        if band == 'blind' and sheet and claim.get('pc_access') == 'passive':
            # His passive and the book's suggested bonus; what they are for is in her instructions.
            entry['passive'] = f"{claim['pc_check'].title()} {pc_sheet.passive(sheet, claim['pc_check'])}"
            entry['bonus'] = entry['dc'] - 10
            if claim.get('fingerprint'):
                entry['fingerprint'] = claim['fingerprint']
        if claim.get('anchored_version'):
            entry['anchored_version'] = claim['anchored_version']
        if claim.get('pc_access') == 'roll':
            entry['player_roll'] = f"{claim['pc_check']} DC {entry['dc']}, only when the player asks"
        out[key] = entry
    lies = {actor: lie_odds(npc_profile(actors[actor]), sheet) for actor in present}
    packet = {'pc': pc_sheet.private_summary(raw, situation) if raw else None, 'claims': out,
              'if_they_lie': lies,
              'said': (state.get('claims') or {}).get('said', [])[-8:]}
    established = established_claims(state)
    if established:
        packet['established'] = established
    return packet


# ---------------------------------------------------------------------------
# decide: the claims block
# ---------------------------------------------------------------------------
_LINE = {'type': 'string'}
CLAIMS_SCHEMA = {'type': 'array', 'items': {
    'type': 'object', 'additionalProperties': False,
    'properties': {'claim': _LINE,        # a claims_here id, or "new"
                   'about': _LINE, 'truth': _LINE, 'roots': {'type': 'array', 'items': _LINE},
                   'holder': _LINE,       # new Kit claims: who holds it
                   'speaker': _LINE,      # actor id, narrator, or kit
                   'stance': {'type': 'string', 'enum': list(STANCES)},
                   'version': _LINE,      # what the speaker says (never the stance)
                   'why': _LINE},         # the speaker's want that makes them say it
    'required': ['claim', 'about', 'truth', 'roots', 'holder', 'speaker', 'stance', 'version', 'why']}}
MAX_CLAIMS = 4


def check_claims(items, packet, source, state):
    """Structure only: source and roots exist; the speaker's band permits the stance;
    every lie, boast, or bargain cites the speaker's want; narrator and Kit stay inside
    the PC's band and wink tier."""
    require(isinstance(items, list) and len(items) <= MAX_CLAIMS, f'claims: at most {MAX_CLAIMS} entries')
    here = (packet or {}).get('claims') or {}
    actors = state.get('actors') or {}
    established = established_claims(state)
    for item in items:
        require(isinstance(item, dict) and set(item) == set(CLAIMS_SCHEMA['items']['required']),
                'Each claim needs ' + ', '.join(CLAIMS_SCHEMA['items']['required']))
        for key in ('claim', 'speaker', 'stance', 'version', 'why'):
            require(isinstance(item[key], str) and item[key].strip() and len(item[key]) <= FIELD_MAX,
                    f'claim {key} must be 1-{FIELD_MAX} characters')
        require(item['stance'] in STANCES, f'Unknown stance {item["stance"]!r}')
        speaker = item['speaker'].strip()
        if item['claim'] == 'new':
            # Kit's choice: grown from a scene fact, held by someone, written once.
            require(isinstance(item['roots'], list) and item['roots'] and
                    all(r in source.get('facts', {}) or r in (state.get('canon') or {}) or
                        r.split(':', 1)[-1] in actors for r in item['roots']),
                    'A new claim with no source is nonsense: roots must cite scene facts, canon, or actors')
            require(item['holder'] in actors or item['holder'] == 'room',
                    'A new claim names a holder in the scene (an actor id, or room for what anyone can see)')
            subject = check_new_definition(item, established)
            established.setdefault(subject, item)
            band = 'knows' if speaker == item['holder'] else None
            pc = 'learned' if item['holder'] == 'room' else 'blind'
            wink = 'none'
        else:
            require(item['claim'] in here, f'Unknown claim {item["claim"]!r}; use a claims_here id or "new"')
            entry = here[item['claim']]
            band = entry['npc_bands'].get(speaker)
            pc, wink = caught_by_her_roll(item['claim'], entry, (packet or {}).get('her_rolls')) or \
                (entry['pc_band'], entry['wink'])
        if speaker == 'narrator':
            allowed = {'learned': ('truth',), 'earnable': ('truth', 'fingerprint'), 'fingerprint': ('fingerprint',),
                       'blind': ()}[pc]
            require(item['stance'] in allowed,
                    f'The narrator knows only what the player character has earned: this claim is '
                    f'{pc} for them' + (', so show only its fingerprint (deniable evidence, never the label)'
                                        if pc == 'fingerprint' else '') + '.')
            continue
        if speaker == 'kit':
            require(item['stance'] == 'wink' and wink != 'none',
                    'Kit\'s asides hint at a hidden thing only after your own secret roll for it falls '
                    'below their passive (see your instructions on passives); none has here')
            continue
        require(speaker in actors, f'Unknown speaker {speaker!r}: an actor id, narrator, or kit')
        band = band or 'unaware'
        require(item['stance'] in BAND_STANCES[band],
                f'{speaker} is {band} on this claim: they may {", ".join(BAND_STANCES[band])}')
        if band == 'anchored' and item['claim'] != 'new':
            require(_words(item['version']) - _words(here[item['claim']]['truth']),
                    'An anchored speaker says their wrong version, grown from the obvious feature')
        if item['stance'] in MOTIVE_STANCES:
            wants = _words(npc_profile(actors[speaker])['wants']) | _words(actors[speaker].get('immediate_goal'))
            require(len(item['why'].split()) >= 4 and _words(item['why']) & wants,
                    f'A {item["stance"]} needs a why that cites {speaker}\'s want')


def told_truths(items, packet, source):
    """Claim ids a decision has an actor who knows them tell as the truth (E6)."""
    out = []
    for item in items or ():
        if not isinstance(item, dict):
            continue
        entry = ((packet or {}).get('claims') or {}).get(item.get('claim')) or {}
        if item.get('stance') == 'truth' and item.get('claim') in ((source or {}).get('claims') or {}) and \
                (entry.get('npc_bands') or {}).get(item.get('speaker')) == 'knows' and item['claim'] not in out:
            out.append(item['claim'])
    return out


def learned_events(source, state, claim_id, evidence, reveal_fact=False, cause='check', by=None):
    """The events for the player character learning ``claim_id``.

    A Module Map secret has one reveal (kit_secrets): secret_revealed, whose reducer records it
    book-wide, opens every way it opens in this room and reveals its fact where the PC stands.
    The engine has already gated these callers (its own check, a truth told by a knower), so the
    event carries their cause. Elsewhere: claim_learned, and, when the claim reveals a way
    (``reveals_exit``), reveal_exit for that way from here (E2). ``reveal_fact``: its fact here is
    revealed too (a truth told in conversation, E6; a passed check reveals it at its own call site)."""
    from . import kit_secrets
    if claim_id in kit_secrets.table(source):
        if claim_id in kit_secrets.learned(state):
            return []
        event = {'type': 'secret_revealed', 'secret': claim_id, 'cause': cause, 'learners': ['pc'],
                 'evidence': evidence}
        if by:
            event['by'] = by
        return [event]
    events = [{'type': 'claim_learned', 'claim': claim_id, 'evidence': evidence}]
    claim = ((source or {}).get('claims') or {}).get(claim_id) or {}
    fact = ((source or {}).get('facts') or {}).get(claim.get('fact') or '')
    if reveal_fact and fact and fact.get('area') == (state or {}).get('area') and \
            claim['fact'] not in ((state or {}).get('known_facts') or ()):
        events.append({'type': 'reveal_fact', 'fact': claim['fact'], 'evidence': evidence})
    way = claim.get('reveals_exit')
    edge = ((source or {}).get('exits') or {}).get(way) if isinstance(way, str) else None
    if edge and way not in ((state or {}).get('known_exits') or ()) and \
            (state or {}).get('area') in (edge.get('areas') or ()):
        events.append({'type': 'reveal_exit', 'exit': way,
                       'evidence': f'{evidence} Learning it reveals the way {way}.'})
    return events


def said_events(items, turn_id, packet, state, source=None):
    """Public history with a private stance, so a lie can be caught later. A truth told by an
    actor who knows the claim is learned by the player character (E6), as a passed check is."""
    events = []
    actors = state.get('actors') or {}
    sheet = pc_sheet.sheet_now(state)
    told = set()
    for item in items or ():
        entry = ((packet or {}).get('claims') or {}).get(item['claim']) or {}
        if source is not None and item['speaker'] == 'narrator' and item['stance'] == 'truth' and \
                entry.get('pc_band') == 'earnable' and item['claim'] not in told:
            # The narrator shows what is there to be seen: the PC has found it.
            told.add(item['claim'])
            events += learned_events(source, state, item['claim'],
                                     f'The narrator showed {item["claim"]} on turn {turn_id}.', reveal_fact=True,
                                     cause='found')
        if item['stance'] == 'silence' or (item['speaker'] in ('narrator', 'kit') and item['claim'] != 'new'):
            continue
        record = {'claim': item['claim'], 'by': item['speaker'], 'to': 'pc', 'version': item['version'],
                  'stance': item['stance'], 'why': item['why'], 'turn': turn_id}
        if item['claim'] == 'new':
            record['new'] = {'about': item['about'], 'truth': item['truth'], 'roots': item['roots'],
                             'holder': item['holder']}
        events.append({'type': 'claim_said', 'said': record,
                       'evidence': f'Claim said with turn {turn_id}.'})
        entry = ((packet or {}).get('claims') or {}).get(item['claim']) or {}
        if source is not None and item['speaker'] in actors and item['claim'] not in told and \
                item['claim'] in told_truths([item], packet, source) and entry.get('pc_band') != 'learned':
            told.add(item['claim'])
            events += learned_events(source, state, item['claim'],
                                     f'{item["speaker"]} told the player character the truth of '
                                     f'{item["claim"]} on turn {turn_id}.', reveal_fact=True,
                                     cause='told', by=item['speaker'])
    return events


def planned_amounts(items, speaker_labels):
    """Amounts keyed by speaker AND claim, retaining currency and excluding silence."""
    from . import kit_guards
    found = {}
    for item in items or ():
        if item['stance'] == 'silence':
            continue
        label = speaker_labels.get(item['speaker'], item['speaker'].capitalize())
        found.setdefault(label, {}).setdefault(item['claim'], set()).update(
            kit_guards.spoken_amounts(item['version']))
    return found


# ---------------------------------------------------------------------------
# Player-initiated knowledge rolls
# ---------------------------------------------------------------------------
_RECALL = _lazy.regex(r"\b(appraise|apprais\w+|history|recall|remember|know (?:about|anything)|"
                     r"what do i know|identify|arcana|study the)\b")


# Skills that find something in front of the PC (a look, a read) rather than recall it.
OBSERVATION_SKILLS = ('perception', 'insight', 'investigation')


def _mentions(text, claim):
    return any(re.search(rf"\b{re.escape(w.casefold())}\b", text) for w in claim.get('subject_words') or ())


def roll_target(action, source):
    """(claim id, claim) a player's knowledge roll (History, Arcana...) is aimed at, or None."""
    text = (action or '').casefold()
    if not _RECALL.search(text):
        return None
    for key, claim in compile_claims(source).items():
        if claim.get('pc_access') == 'roll' and claim['pc_check'] not in OBSERVATION_SKILLS and \
                _mentions(text, claim):
            return key, claim
    return None


# A plain look ("I look at the fresco", "I look around") is free description, never a check
# (Brendon's table call 2): only a searching look qualifies.
_LOOK = _lazy.regex(r"\b(look(?:s|ed|ing)? (?:for|closely|closer|carefully|hard|over|under|behind|into|through|"
                   r"for anything|again)|(?:close|careful|closer|hard) look|search\w*|inspect\w*|examin\w*|stud(?:y|ies|ying)|check\w*|peer\w*|"
                   r"scrutini[sz]\w*|insight|perception|investigat\w*|notice|watch\w*|"
                   r"see (?:if|whether|through)|tell (?:if|whether)|are they|is he|is she)\b")


def claim_skills(claim):
    """Every skill that can find this claim: ``pc_checks`` when listed, else ``pc_check``."""
    return tuple(claim.get('pc_checks') or (claim['pc_check'],))


# Brendon's skill rule (2026-10-03): a player may use any skill, but each skill gates what it
# reveals. Perception notices what is there; Investigation deduces from physical clues;
# Insight (Wisdom) reads motive and the why. A named skill wins; else the verb implies one.
_SKILL_NAMED = (('insight', re.compile(r'\binsight\b')),
                ('investigation', re.compile(r'\binvestigation\b')),
                ('perception', re.compile(r'\bperception\b')))
_SKILL_IMPLIED = (
    ('insight', re.compile(r"\b(?:motives?|why (?:they|he|she|would)|what (?:they|he|she)(?:'re| are|'s| is) "
                           r"(?:after|really after|up to)|what (?:they|he|she) wants?|read(?:s|ing)? (?:him|her|them|"
                           r"the (?:dealer|players?|table|room|group))|sense (?:his|her|their))\b")),
    ('investigation', re.compile(r"\b(?:investigat\w*|examin\w*|inspect\w*|search\w*|deduc\w*|clues?|"
                                 r"work out|figure out|piece together)\b")),
    ('perception', re.compile(r"\b(?:notic\w*|spot\w*|peer\w*|look(?:s|ed|ing)? (?:closely|closer|carefully|hard|"
                              r"for|over)|(?:close|careful|closer|hard) look)\b")),
)


def chosen_skill(action, implied=True):
    """The observation skill the player chose for a look or a read, or None: a stated roll
    in Perception, Insight, or Investigation (Avrae's "makes an Insight check!"), else the
    skill they name, else (with ``implied``) the one their verb implies. Only a stated or
    named skill gates a reveal; an implied one only picks which claim a look is aimed at."""
    from . import kit_rolls
    stated = kit_rolls.stated_skill(action or '')
    if stated in OBSERVATION_SKILLS:
        return stated
    text = kit_rolls.without_rolls(action or '')
    # The skill named first, skipping the one being swapped out ("Investigation instead of
    # Perception", "rather than Insight").
    named = sorted((match.start(), skill) for skill, pattern in _SKILL_NAMED for match in pattern.finditer(text)
                   if not re.search(r'\b(?:instead of|rather than|not)\s+(?:my\s+|a\s+|an\s+)?$',
                                    text[max(0, match.start() - 16):match.start()]))
    if named:
        return named[0][1]
    for skill, pattern in _SKILL_IMPLIED if implied else ():
        if pattern.search(text):
            return skill
    return None


def perception_details(claim, margin):
    """The observed details an active Perception check sees on this claim at ``margin`` over
    its DC, as fact ids, or None when the claim lists none. Brendon's rule: Perception is a
    snapshot (details without context, more and sharper with the result, each a hook for
    an Investigation or Insight follow-up); it never yields the claim's conclusion."""
    tiers = claim.get('perception_details')
    if not tiers:
        return None
    return [tier['fact'] for tier in sorted(tiers, key=lambda t: t.get('min_margin', 0))
            if margin >= tier.get('min_margin', 0)]


def gated_claim(source, state, claim_id, claim, skill):
    """(id, claim) this skill can reveal about the same thing as ``claim``: the claim itself
    when the skill finds it, else a hidden sibling here that the skill finds and that is
    linked to it (one cites the other's fact in its roots). None when this skill reveals
    nothing about it."""
    if skill is None or skill in claim_skills(claim):
        return claim_id, claim
    area = (state or {}).get('area')
    learned = set((state or {}).get('known_facts') or []) | set(((state or {}).get('claims') or {}).get('learned') or [])
    for key, other in compile_claims(source).items():
        if key == claim_id or other.get('exposure') != 'hidden' or skill not in claim_skills(other):
            continue
        fact = (source.get('facts') or {}).get(other.get('fact') or '', {})
        if area and fact and fact.get('area') != area:
            continue
        linked = (claim.get('fact') and claim['fact'] in (other.get('roots') or ())) or \
            (other.get('fact') and other['fact'] in (claim.get('roots') or ()))
        if linked and key not in learned and other.get('fact') not in learned:
            return key, other
    return None


def check_target(action, source, state=None):
    """(claim id, claim) an active look or read is aimed at, by the claim's own subject
    words, or None. Only hidden claims found by observation (Perception, Insight,
    Investigation) qualify; what the check can reveal is exactly that claim, never another.
    When the player chose a skill, a claim that skill finds comes first (each skill gates
    what it reveals; ``gated_claim`` settles a skill that finds none of them)."""
    text = (action or '').casefold()
    if not _LOOK.search(text):
        return None
    area = (state or {}).get('area')
    found = []
    for key, claim in compile_claims(source).items():
        fact = (source.get('facts') or {}).get(claim.get('fact') or '', {})
        if area and fact and fact.get('area') != area:
            continue
        if claim.get('exposure') == 'hidden' and set(claim_skills(claim)) & set(OBSERVATION_SKILLS) and \
                _mentions(text, claim):
            found.append((key, claim))
    if not found:
        return None
    skill = chosen_skill(action)
    for key, claim in found:
        if skill in claim_skills(claim):
            return key, claim
    return found[0]


_LIE_WORDS = _lazy.regex(r"\b(lying|lie|lies|lied|liar|truth\w*|honest\w*|sincere\w*|straight with|"
                        r"mean(?:s)? it|level(?:ing)? with|bullshit\w*|deceiv\w*|decept\w*)\b")
_READ_WORDS = _lazy.regex(r"\b(insight|read|reading|sense|tell|judge|gauge|study|studying|watch|watching|"
                         r"whether|if|is he|is she|are they|are you)\b")


def is_lie_read(action):
    """An Insight read on whether someone is lying (unquoted narration only)."""
    text = (action or '').casefold()
    return bool(_LIE_WORDS.search(text) and _READ_WORDS.search(text))
