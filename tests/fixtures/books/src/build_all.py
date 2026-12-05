"""Build the three synthetic test modules and their answer keys.

    cd /home/claude/kit-work/books/src && python3 build_all.py [A B C]
    cd /home/claude/kit-work/books/src && python3 verify.py
"""
import json
import os
import sys

from reportlab import rl_config

# Real published PDFs compress page streams with FlateDecode only. reportlab's default adds an ASCII85 layer,
# which Kit's built-in reader (runtime/kit_pdf.py) cannot decode. KIT_BOOKS_A85=1 reproduces that variant.
rl_config.useA85 = 1 if os.environ.get('KIT_BOOKS_A85') == '1' else 0

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
sys.path.insert(0, HERE)


def build(letter):
    book = __import__('book_%s' % letter.lower())
    keymod = __import__('key_%s' % letter.lower())
    pdf = os.path.join(OUT, book.FILE)
    anchors, pages = book.build(pdf)
    key = keymod.key(anchors, pages)
    missing = _missing_pages(key)
    if missing:
        raise SystemExit('book %s: anchors with no page: %s' % (letter, missing))
    key_path = os.path.join(OUT, book.FILE.replace('.pdf', '.key.json'))
    with open(key_path, 'w', encoding='utf-8') as fh:
        json.dump(key, fh, indent=2, ensure_ascii=False)
        fh.write('\n')
    print('%s: %s (%d pages), %s' % (letter, pdf, pages, key_path))
    return key


def _missing_pages(obj, path=''):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == 'page' and v is None:
                out.append(path)
            else:
                out.extend(_missing_pages(v, path + '.' + str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            label = v.get('id') or v.get('name') if isinstance(v, dict) else i
            out.extend(_missing_pages(v, '%s[%s]' % (path, label)))
    return out


if __name__ == '__main__':
    for letter in (sys.argv[1:] or ['A', 'B', 'C']):
        build(letter)
