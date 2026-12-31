"""Dice Kit rolls herself (decision.roll; docs/rebuild/KIT_RULES_THE_TURN.md, her toolset row 3).

At the table: a DM decides when a roll matters and rolls it (a goblin's Stealth, a random
encounter, whether the rope holds); Kit had no way to roll. What a good DM does: rolls behind
the screen, honestly, and lives with the result. Who owns it: Kit decides to roll and what it
means; these tools only roll honestly and keep a record. Nothing here changes the game.

Notation: ``NdM`` with an optional ``khK``/``klK`` (keep the highest or lowest K, for advantage
or disadvantage) and an optional ``+B``/``-B``: ``1d20+2``, ``2d6``, ``d8-1``, ``2d20kh1+3``.
"""
import re
import secrets

from .state_context import InvalidChange

MAX_ROLLS = 12     # rolls in one ask: six monsters' attacks and damage (kf4: five icicles were refused)
MAX_DICE = 20      # dice in one roll
MAX_SIDES = 100
MAX_BONUS = 50

_NOTATION = re.compile(r'^(\d{0,2})d(\d{1,3})(?:k([hl])(\d{1,2}))?(?:([+-])(\d{1,3}))?$', re.I)

WHAT_WORKS = ('What works: how many dice, "d", the number of sides, and a plus or minus if there is one, '
              'like "1d20+2", "2d6" or "d8-1"; "2d20kh1+3" keeps the highest one (advantage) and "2d20kl1" '
              'the lowest (disadvantage). Up to %d dice of 2 to %d sides, a bonus up to %d, and up to %d rolls '
              'at once, each as {"dice": "1d20+2", "for": "what it is for"}.' % (MAX_DICE, MAX_SIDES, MAX_BONUS,
                                                                                  MAX_ROLLS))


def honest_die(sides):
    """One fair die from the operating system's random source."""
    return secrets.randbelow(sides) + 1


def _refuse(why):
    raise InvalidChange(f'roll: {why} {WHAT_WORKS}')


def parse(text):
    """(count, sides, keep, bonus) for one dice string, or a plain refusal quoting it."""
    if not isinstance(text, str) or not text.strip():
        _refuse('each roll needs its dice written out, and one came without any.')
    match = _NOTATION.match(re.sub(r'\s+', '', text))
    if not match:
        _refuse(f'"{text[:60]}" is not dice the tools can read.')
    count, sides = int(match.group(1) or 1), int(match.group(2))
    keep = (match.group(3).lower(), int(match.group(4))) if match.group(3) else None
    bonus = int(match.group(6) or 0) * (-1 if match.group(5) == '-' else 1)
    if not 1 <= count <= MAX_DICE or not 2 <= sides <= MAX_SIDES or abs(bonus) > MAX_BONUS:
        _refuse(f'"{text[:60]}" is outside what the tools roll.')
    if keep and not 1 <= keep[1] <= count:
        _refuse(f'"{text[:60]}" keeps more dice than it rolls, or none.')
    return count, sides, keep, bonus


def roll(asks, die=None):
    """Roll each ask honestly with ``die(sides)`` (default: the system's random source; tests
    pass a seeded one). Returns one plain record per roll, in the order she asked."""
    die = die or honest_die
    asks = [asks] if isinstance(asks, (dict, str)) else asks
    if not isinstance(asks, list) or not asks:
        _refuse('roll is a list of the rolls you want.')
    if len(asks) > MAX_ROLLS:
        _refuse(f'that asks for {len(asks)} rolls at once.')
    parsed = []
    for ask in asks:
        ask = {'dice': ask} if isinstance(ask, str) else ask
        if not isinstance(ask, dict):
            _refuse('each roll is written like {"dice": "1d20+2", "for": "the goblins\' Stealth"}.')
        purpose = ask.get('for', '')
        if not isinstance(purpose, str):
            _refuse('"for" is a few words saying what the roll is for.')
        parsed.append((ask.get('dice'), purpose.strip()[:120], parse(ask.get('dice'))))
    told = []
    for text, purpose, (count, sides, keep, bonus) in parsed:
        dice = [int(die(sides)) for _ in range(count)]
        kept = sorted(dice, reverse=keep[0] == 'h')[:keep[1]] if keep else dice
        total = sum(kept) + bonus
        shown = ', '.join(str(d) for d in dice)
        words = (f'For {purpose}: ' if purpose else '') + f'{text.strip()} rolled {shown}'
        if keep:
            words += f' (kept {", ".join(str(d) for d in kept)})'
        if bonus:
            words += f', {"plus" if bonus > 0 else "minus"} {abs(bonus)}'
        if sides == 20 and count - (len(dice) - len(kept)) == 1:
            # One d20 that counts: its face is a table moment when it is a 20 or a 1 (rule of cool).
            face = kept[0]
            words += ' (a natural 20!)' if face == 20 else ' (a natural 1)' if face == 1 else ''
        told.append({'for': purpose, 'dice': text.strip(), 'rolled': dice,
                     **({'kept': kept} if keep else {}), 'modifier': bonus, 'total': total,
                     'in_words': f'{words}: total {total}.'})
    return told
