"""Verify the three test books with pdfplumber.

    cd /home/claude/kit-work/books/src && python3 verify.py

Checks: page count; first 300 chars of pages 1-3; copyright footer on every page; for the two-column book, each
column cropped separately reads top-to-bottom; every load-bearing key string (triggers, timed text, ending) occurs
in the PDF text; every location heading appears on the page the key says.
"""
import glob
import json
import os
import re

import pdfplumber

OUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOOTER = '© Synthetic Test Press — not for distribution'


def norm(text):
    text = text.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    text = re.sub(r'-\s*\n\s*', '-', text)
    return re.sub(r'\s+', ' ', text).strip()


def plain(markup):
    return norm(re.sub(r'<[^>]+>', '', markup))


def column_text(page):
    mid = page.width / 2.0
    left = page.crop((0, 0, mid, page.height)).extract_text() or ''
    right = page.crop((mid, 0, page.width, page.height)).extract_text() or ''
    return left, right


def main():
    problems = []
    for key_path in sorted(glob.glob(os.path.join(OUT, '*.key.json'))):
        key = json.load(open(key_path, encoding='utf-8'))
        pdf_path = os.path.join(OUT, key['file'])
        print('=' * 100)
        print('%s  (%s)' % (key['file'], key['title']))
        with pdfplumber.open(pdf_path) as pdf:
            print('pages: %d (key says %d)' % (len(pdf.pages), key['pages']))
            if len(pdf.pages) != key['pages']:
                problems.append('%s: page count mismatch' % key['file'])
            texts = []
            two_col = key['book'] == 'B'
            for i, page in enumerate(pdf.pages):
                if two_col:
                    left, right = column_text(page)
                    texts.append(left + '\n' + right)
                else:
                    texts.append(page.extract_text() or '')
                if FOOTER not in (page.extract_text() or ''):
                    problems.append('%s p%d: footer missing' % (key['file'], i + 1))
            for i in range(min(3, len(pdf.pages))):
                raw = pdf.pages[i].extract_text() or ''
                print('--- page %d, plain extract_text, first 300 chars:' % (i + 1))
                print(raw[:300])
                if two_col:
                    left, right = column_text(pdf.pages[i])
                    print('--- page %d, LEFT column (cropped), first 300 chars:' % (i + 1))
                    print(left[:300])
                    print('--- page %d, RIGHT column (cropped), first 300 chars:' % (i + 1))
                    print(right[:300])
            whole = norm('\n'.join(texts))
            # load-bearing strings from the key must occur verbatim (whitespace/quotes normalised)
            strings = [key['ending']['condition']]
            strings += [e['trigger'] for e in key['encounters'] if len(e['trigger']) > 60]
            for t in key['timed_events']:
                if 'text' in t:
                    strings.append(t['text'])
                for step in t.get('steps', []):
                    strings.append(step['text'])
            missing = [s[:70] for s in strings if plain(s) not in whole]
            print('load-bearing key strings found in PDF text: %d/%d' % (len(strings) - len(missing), len(strings)))
            for m in missing:
                problems.append('%s: key text not in PDF: %s...' % (key['file'], m))
            # headings on the page the key claims
            bad = []
            for loc in key['locations']:
                page_text = norm(texts[loc['page'] - 1])
                if norm(loc['heading']).replace('’', "'") not in page_text:
                    bad.append(loc['id'])
            print('location headings found on keyed page: %d/%d %s' % (len(key['locations']) - len(bad),
                                                                     len(key['locations']), bad or ''))
            problems += ['%s: heading for %s not on page' % (key['file'], b) for b in bad]
            print('locations=%d npcs=%d encounters=%d (hidden=%d) clues=%d timed=%d speedrun=%d start_points=%d' % (
                len(key['locations']), len(key['npcs']), len(key['encounters']),
                sum(1 for e in key['encounters'] if e['hidden']), len(key['clues']), len(key['timed_events']),
                len(key['speedrun_path']), len(key['start_points'])))
            kinds = sorted({x['kind'] for l in key['locations'] for x in l['exits']})
            print('exit kinds present: %s' % kinds)
    print('=' * 100)
    print('PROBLEMS: %d' % len(problems))
    for p in problems:
        print('  ' + p)
    return 1 if problems else 0


if __name__ == '__main__':
    raise SystemExit(main())
