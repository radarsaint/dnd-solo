"""Compatibility CLI for the live Module Map validator, not a second projector."""
import argparse
import json
import sys
import tempfile
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('map', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('--project', type=Path,
                        help='Also import source and install/project the Map using this checkout')
    args = parser.parse_args(argv)
    root = (args.project or Path(__file__).resolve().parents[2]).resolve()
    sys.path.insert(0, str(root))
    from runtime import kit_adventure, kit_module_map
    try:
        doc = json.loads(args.map.read_text(encoding='utf-8'))
        source = args.source.read_text(encoding='utf-8')
        problems = kit_module_map.check(doc, source)
        if problems:
            print(json.dumps({'status': 'invalid', 'problems': problems}, ensure_ascii=False))
            return 1
        if args.project:
            with tempfile.TemporaryDirectory(prefix='kit-map-check-') as tmp:
                db = Path(tmp) / 'kit.sqlite'
                kit_adventure.import_adventure(db, text=source)
                report = kit_module_map.install(db, doc)
                print(json.dumps({'status': 'valid', 'locations': report['locations'],
                                  'rooms': report['rooms']}, ensure_ascii=False))
        else:
            print(json.dumps({'status': 'valid'}))
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps({'status': 'invalid', 'problems': getattr(exc, 'problems', [str(exc)])},
                         ensure_ascii=False))
        return 1


if __name__ == '__main__':
    sys.exit(main())
