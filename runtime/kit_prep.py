"""One-command adventure preparation with per-book caching (v0.11.1).

``adventure prepare <pdf> --db kit.sqlite`` runs ingest and the structural index in
one step and times each part. The finished preparation (and later the accepted
opening skim) is kept per book hash, so the same book never prepares twice: a
fresh save for a book already prepared restores it in about a second.

The cache holds the private retained PDF and its index. It lives outside the
repository (default ``~/.cache/kit-prep``, or ``KIT_PREP_CACHE``) and is never committed.
"""
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from . import kit_adventure

META = 'prep_cache.json'
# Discard legacy entries whose mutable JSON may have been shared between saves.
PREP_REVISION = 3  # 3: trigger-held read-aloud; areas named by their read-aloud place word


def cache_root(explicit=None):
    root = explicit or os.environ.get('KIT_PREP_CACHE') or str(Path.home() / '.cache' / 'kit-prep')
    return Path(root)


def _entry_name(sha, reader='auto'):
    """Cache entry for one book read by one reader: a prep made by another reader is not reused."""
    from . import kit_readers, srd_creatures
    selection = kit_readers.cache_tag() if reader == 'auto' else '%s-r%d' % (
        reader, kit_readers.READER_REVISION)
    return '%s-prep%d-%s-%s-srd%d' % (
        sha, PREP_REVISION, reader, selection, srd_creatures.SRD_REVISION)


def book_sha(pdf):
    digest = hashlib.sha256()
    with Path(pdf).open('rb') as source:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _rewrite(folder, old_folder, new_folder, old_db, new_db):
    """Cached files name the save they were made for; point them at this one."""
    pairs = [(str(old_folder), str(new_folder)), (str(old_db), str(new_db))]
    for path in folder.rglob('*.json'):
        try:
            text = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        changed = text
        for old, new in pairs:
            if old and old != new:
                changed = changed.replace(json.dumps(old)[1:-1], json.dumps(new)[1:-1])
        if changed != text:
            path.write_text(changed, encoding='utf-8')


def _copy(src, dst):
    def link_or_copy(a, b):
        # Only the content-addressed PDF is immutable. JSON contains session paths
        # and cursors: hard-linking it lets restore/reset mutate the cache and other saves.
        source = Path(a)
        if source.parent.name == 'pdf_sources' and source.suffix == '.pdf':
            try:
                os.link(a, b)
                return
            except OSError:
                pass
        shutil.copy2(a, b)
    shutil.copytree(str(src), str(dst), copy_function=link_or_copy)


def save(db, stage, root=None, reader=None):
    """Keep this save's preparation for its book hash. Returns the cache entry or None."""
    folder = kit_adventure.folder_for(db)
    receipt = folder / 'source.pdf.json'
    if not receipt.is_file():
        return None
    sha = json.loads(receipt.read_text(encoding='utf-8')).get('sha256')
    meta_here = folder / META
    if meta_here.is_file():
        prior = json.loads(meta_here.read_text(encoding='utf-8'))
        root = root or prior.get('root')
        reader = reader or prior.get('reader')
    reader = reader or 'auto'
    entry = cache_root(root) / _entry_name(sha, reader)
    tmp = entry.with_name(sha + '.tmp-%d' % os.getpid())
    try:
        if tmp.exists():
            shutil.rmtree(str(tmp))
        tmp.mkdir(parents=True)
        _copy(folder, tmp / 'adventure')
        (tmp / 'meta.json').write_text(json.dumps({
            'sha256': sha, 'stage': stage, 'db': str(Path(db).resolve()), 'folder': str(folder.resolve()),
            'saved_at': time.time()}), encoding='utf-8')
        if entry.exists():
            shutil.rmtree(str(entry))
        os.replace(str(tmp), str(entry))
    except OSError:
        shutil.rmtree(str(tmp), ignore_errors=True)
        return None
    (folder / META).write_text(json.dumps({'root': str(cache_root(root)), 'sha256': sha,
                                         'stage': stage, 'reader': reader}),
                               encoding='utf-8')
    return entry


def restore(db, sha, root=None, reader='auto'):
    """Restore a cached preparation into a fresh save. Returns the cached stage or None."""
    entry = cache_root(root) / _entry_name(sha, reader)
    meta_path = entry / 'meta.json'
    folder = kit_adventure.folder_for(db)
    if not meta_path.is_file() or folder.exists():
        return None
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    try:
        _copy(entry / 'adventure', folder)
    except OSError:
        shutil.rmtree(str(folder), ignore_errors=True)
        return None
    _rewrite(folder, meta.get('folder'), folder.resolve(), meta.get('db'), Path(db).resolve())
    (folder / META).write_text(json.dumps({'root': str(cache_root(root)), 'sha256': sha,
                                           'stage': meta.get('stage'), 'reader': reader}), encoding='utf-8')
    _fresh_session(db)
    return meta.get('stage')


# What one session did with the opening, never part of the book's preparation: a restored
# save starts like a cold one (landing, sheet, the ready line, Yes, then the opening).
SESSION_FLAGS = ('speak_now', 'burst_spoken', 'sheet', 'knowledge_result', 'screen_failed')


def _fresh_session(db):
    from . import kit_skim
    data = kit_skim._read(db)
    if not data:
        return
    changed = False
    for key in SESSION_FLAGS:
        if key in data:
            data.pop(key)
            changed = True
    beat = data.get('beat')
    if isinstance(beat, dict) and beat.get('heard'):
        beat['heard'] = 0
        changed = True
    if changed:
        kit_skim._write(db, data)


def prepare(db, pdf, reader='auto', root=None):
    """Ingest plus index in one step, timed, cached per book hash."""
    from . import kit_skim
    steps = {}
    clock = time.perf_counter()
    sha = book_sha(pdf)
    steps['hash_ms'] = round((time.perf_counter() - clock) * 1000, 1)
    tick = time.perf_counter()
    stage = restore(db, sha, root, reader=reader)
    steps['cache_ms'] = round((time.perf_counter() - tick) * 1000, 1)
    if stage:
        readiness = kit_adventure.readiness(db)
        skim = kit_skim._read(db)
        out = {
            'stage': 'adventure_prepared', 'cached': True, 'source_pdf_sha256': sha,
            'skim_status': skim.get('status') or 'not_started',
            'index_complete': readiness.get('index_complete'),
            # The same first line as a cold prepare: the player hands over the sheet first;
            # the ready line comes from start, and the opening only after Yes.
            'table_line': kit_skim.LANDING,
        }
        out.update(map_route(db, legacy_accepted=skim.get('status') == 'accepted'))
        out['table_line'] = landing_line(out)
        out.update(steps_ms=steps, total_ms=round((time.perf_counter() - clock) * 1000, 1))
        return out
    tick = time.perf_counter()
    report = kit_adventure.ingest_adventure(db, pdf=str(pdf), reader=reader)
    steps['ingest_ms'] = round((time.perf_counter() - tick) * 1000, 1)
    tick = time.perf_counter()
    deep = kit_adventure.deepen_index(db, reader=report.get('reader') or reader)
    steps['index_ms'] = round((time.perf_counter() - tick) * 1000, 1)
    tick = time.perf_counter()
    saved = save(db, 'indexed', root, reader=reader)
    steps['cache_save_ms'] = round((time.perf_counter() - tick) * 1000, 1)
    out = {
        'stage': 'adventure_prepared', 'cached': False, 'source_pdf_sha256': sha,
        'reader': report.get('reader'), 'title': report.get('title'),
        'index_complete': deep.get('index_complete'), 'locations': deep.get('locations'),
        'start_location': report.get('start_location'),
        'first_scene_page': report.get('first_scene_page'),
        'table_line': kit_skim.LANDING, 'skim_status': 'not_started',
        'cache_saved': bool(saved),
    }
    from . import kit_readers
    hint = kit_readers.install_hint() if reader in (None, 'auto') else None
    if hint:
        out['layout_reader'] = hint
    out.update(map_route(db))
    out['table_line'] = landing_line(out)
    out.update(steps_ms=steps, total_ms=round((time.perf_counter() - clock) * 1000, 1))
    return out


def _q(db):
    import shlex
    return shlex.quote(str(db))


def landing_line(route):
    """Kit's first line for a prepared book: she says she is reading it while the Map still
    needs preparing (not started or partial), so the player knows why the opening takes a minute.
    Either way she asks for the character."""
    from . import kit_skim
    if route.get('map_state') in ('not_started', 'partial') and not route.get('legacy_start'):
        return kit_skim.READING_LANDING
    return kit_skim.LANDING


def map_route(db, legacy_accepted=False):
    """The one next step for a prepared book: always the Module Map, by where its preparation
    stands. ``map_state`` is not_started (no plan yet), partial (batches still to map, or the
    opening not yet play-ready), ready (map-status can_play, with its start_command) or invalid
    (the saved Map could not be read: an actionable error, never a quiet fall back to the skim).
    A book whose legacy opening skim was already accepted, and that has no Map plan, keeps that
    deliberately chosen legacy start. The legacy skim is otherwise only named, never offered as next."""
    from . import kit_map_prep
    q = _q(db)
    plan_cmd = 'python3 -m runtime.kit_agent adventure map-plan --db %s' % q
    status_cmd = 'python3 -m runtime.kit_agent adventure map-status --db %s' % q
    legacy = 'python3 -m runtime.kit_agent adventure skim --db %s' % q
    base = {'map_status_command': status_cmd, 'legacy_skim_command': legacy}
    if not (kit_adventure.folder_for(db) / kit_map_prep.PLAN_FILE).is_file():
        if legacy_accepted:
            return dict(base, map_state='not_started', legacy_start=True,
                        next='Legacy opening already accepted for this book (no Module Map). Run status, then start '
                             'with the sheet. To prepare a Map instead, use a fresh save and run map_command.',
                        map_command=plan_cmd,
                        status_command='python3 -m runtime.kit_agent status --db %s' % q)
        return dict(base, map_state='not_started', map_command=plan_cmd,
                    next='Say table_line now. Then run map_command and map each batch it returns '
                         '(map-submit) while the player answers, until map-status reports can_play.')
    try:
        status = kit_map_prep.status(db)
    except Exception as exc:  # a broken plan or Map is reported, never mistaken for "no Map"
        detail = '; '.join(getattr(exc, 'problems', None) or []) or str(exc) or type(exc).__name__
        return dict(base, stage='map_invalid', map_state='invalid', map_error=detail,
                    next='The saved Module Map for this book could not be read (%s). Do not skim or start. '
                         'Run map_status_command for detail; if it cannot be repaired, prepare the book '
                         'into a fresh save.' % detail)
    summary = {'start': status.get('start'), 'can_play': bool(status.get('can_play')),
               'batches_done': len(status.get('batches_done') or ()),
               'batches_total': status.get('batches_total'), 'next_batch': status.get('next_batch'),
               'mapped': status.get('mapped')}
    if status.get('can_play') and status.get('start_command'):
        more = summary['next_batch']
        return dict(base, map_state='ready', module_map=summary, start_command=status['start_command'],
                    map_command=status.get('next_command'),
                    next=('The Module Map is play-ready; no skim. When the player hands over the sheet, run '
                          'start_command with it. It opens at the Map start (%s).' % status.get('start'))
                    + (' The book is not fully mapped: keep mapping batch %s onward (map_command) between '
                       'turns.' % more if more else ''))
    cmd = status.get('next_command') or status_cmd
    needed = [n for n in status.get('needed_for_play') or () if n.get('batch')]
    why = status.get('play') or 'the opening is not play-ready yet'
    return dict(base, map_state='partial', module_map=summary, map_command=cmd,
                needed_for_play=needed[:10],
                next='Say table_line now. Module Map preparation is unfinished (%d of %s batches; %s). '
                     'Continue it with map_command, then map-status for the start_command. Do not skim.'
                     % (summary['batches_done'], summary['batches_total'], why))


def after_skim(db, result):
    """Keep an accepted opening with the book's cached preparation (only for prepared saves)."""
    if isinstance(result, dict) and result.get('stage') == 'skim_accepted' and \
            (kit_adventure.folder_for(db) / META).is_file():
        save(db, 'skim_accepted')
    return result
