"""Kit's private notebook reads the saved threads, attitudes, and revealed facts."""

import re

from . import kit_attitude, kit_threads, state_context


_CARD_TEXT_LIMIT = 112
_LOOKUP_LIMIT = 8


def _sentence(prefix, text, limit=None):
    text = ' '.join(text.split())
    if limit is not None and len(text) > limit:
        text = text[:limit].rsplit(' ', 1)[0] + '…'
    return prefix + text + ('' if text.endswith(('.', '!', '?', '…')) else '.')


def _entries(source, state):
    specs = source.get('actors') or {}
    actors = state.get('actors') or {}
    hidden_names = set()
    for key in specs.keys() | actors.keys():
        actor = {**(specs.get(key) or {}), **(actors.get(key) or {})}
        if state_context.unperceived(actor):
            hidden_names.update((key, key.replace('_', ' '), actor.get('name') or key))
    hidden = (re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(name) for name in sorted(hidden_names)) + r')(?!\w)',
                         re.IGNORECASE) if hidden_names else None)

    # A promise Kit wants to come back to is recorded the same way as a planted lead.
    threads = kit_threads.travelling(source, state)
    for key, item in reversed(list(threads.items())):
        hint = item.get('hint') or ''
        if hint and not (hidden and hidden.search(hint)):
            yield 'promises threads leads', key, 'You still have this thread open. ', hint

    for key, entry in kit_attitude.attitudes_here(source, state).items():
        name = (specs.get(key) or {}).get('name') or key.replace('_', ' ')
        if hidden and (hidden.search(name) or hidden.search(key)):
            continue
        level = entry['attitude']
        yield 'attitudes people', key, '', f'{name} is {level} toward the player character.'

    facts = source.get('facts') or {}
    for key in reversed(state.get('known_facts') or []):
        fact = facts.get(key) or {}
        text = fact.get('text') or ''
        if not fact.get('visible') and text and not (hidden and hidden.search(text)):
            yield 'revealed facts secrets', key, 'The player learned this. ', text


def card_lines(source, state):
    """One short reminder of each kind, with more available on request."""
    by_topic = {}
    for topic, _, prefix, text in _entries(source, state):
        if topic not in by_topic:
            by_topic[topic] = _sentence(prefix, text, _CARD_TEXT_LIMIT)
    if not by_topic:
        return []
    return [*by_topic.values(), 'You can check these notes with `look_up` using "notebook" or a search like '
            '"notebook: bridge". Reading the notebook keeps your turn open.']


def look_up(source, state, query=''):
    """Search the same saved entries by topic, name, or words in the note."""
    terms = query.replace('_', ' ').casefold().split()
    matches = []
    for topic, key, prefix, text in _entries(source, state):
        haystack = f'{topic} {key.replace("_", " ")} {text}'.casefold()
        if all(term in haystack for term in terms):
            matches.append(_sentence(prefix, text))
    if not matches:
        return 'There are no matching entries in your notebook.'
    shown = matches[:_LOOKUP_LIMIT]
    if len(matches) > _LOOKUP_LIMIT:
        shown.append('A name or a few words from the entry will help narrow the search.')
    return '\n'.join(shown)
