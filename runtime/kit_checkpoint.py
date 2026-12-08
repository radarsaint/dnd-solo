"""Private DM continuation, separate from the spoiler-free player save.

SQLite backup preserves committed state, ledger and pending turns. The private
adventure accompanies it. Relocation changes file routing, never historical events.
This archive contains spoilers and licensed source: never offer it as a player save.
"""
import hashlib
from contextlib import closing
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import tempfile
import time
import uuid
import zipfile

SCHEMA = 'kit_dm_checkpoint_v1'
MAX_FILES = 10000
MAX_BYTES = 2 * 1024 ** 3
PATH_KEYS = frozenset(('path', 'room', 'file', 'folder', 'root', 'db', 'retained'))


class CheckpointError(ValueError):
    pass


def digest(path):
    sha = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def rebase(value, roots, key=None):
    """Resolve typed filesystem fields only; leave story text and source quotes intact."""
    if isinstance(value, dict):
        return {k: rebase(v, roots, k) for k, v in value.items()}
    if isinstance(value, list):
        return [rebase(v, roots, key) for v in value]
    if isinstance(value, str) and (key in PATH_KEYS or str(key).endswith(('_path', '_file'))):
        normal = value.replace('\\', '/')
        for old, new in sorted(roots, key=lambda pair: len(pair[0]), reverse=True):
            prefix = old.replace('\\', '/').rstrip('/')
            if normal == prefix or normal.startswith(prefix + '/'):
                return str(Path(new).joinpath(*normal[len(prefix):].lstrip('/').split('/')))
    return value


def _adventure(db, runtime):
    from . import kit_adventure
    candidates = [kit_adventure.folder_for(Path(db).resolve())]
    current = (runtime.load()[1].get('room') or {}).get('path')
    if current:
        candidates.extend(Path(current).resolve().parents)
    expected = runtime.source()['_module_map']['source_sha256']
    for folder in candidates:
        if (folder / 'index.json').is_file() and (folder / 'source.txt').is_file():
            index = json.loads((folder / 'index.json').read_text(encoding='utf-8'))
            text = (folder / 'source.txt').read_text(encoding='utf-8')
            if index.get('sha256') == expected and hashlib.sha256(text.encode()).hexdigest() == expected:
                return folder
    raise CheckpointError('The private adventure matching this game is missing; full continuation was not saved.')


def create(db, checkpoint_id, public_sha, expected_revision, public_files=None, player_sheet=None, public_restore=None):
    from .state_context import Runtime
    runtime = Runtime(str(db))
    root = Path(db).resolve().parent / '.kit-dm-checkpoints'
    root.mkdir(parents=True, exist_ok=True)
    target = root / (checkpoint_id + '.zip')
    try:
        folder = _adventure(db, runtime)
        with tempfile.TemporaryDirectory(dir=str(root)) as tmp:
            tmp = Path(tmp)
            snapshot = tmp / 'runtime.sqlite'
            with closing(sqlite3.connect(str(snapshot))) as dest:
                runtime.db.backup(dest)
                revision = dest.execute('SELECT MAX(revision) FROM snapshots').fetchone()[0]
                if revision != expected_revision:
                    raise CheckpointError('The game advanced while saving; retry save at the current revision.')
            # Player-owned edits accepted by save must also reach the private copy.
            if player_sheet is not None or public_restore is not None:
                staged = Runtime(str(snapshot))
                try:
                    # Caller supplies a sheet only for an explicitly detected edit.
                    # An edited current HP can legitimately equal the old base HP.
                    changed_sheet = player_sheet is not None
                    if changed_sheet or public_restore is not None:
                        if staged.db.execute('SELECT 1 FROM kit_pending').fetchone():
                            raise CheckpointError('Finish or abandon the pending turn before saving an edited sheet.')
                        if changed_sheet:
                            # The edited download is a current sheet; the runtime stores
                            # a base sheet plus room consequences that fold on export.
                            from .kit_rooms import _room_totals
                            current = staged.load()[1]
                            totals, _ = _room_totals(current)
                            folded = (current.get('room') or {}).get('folded') or {'damage': 0, 'gold': 0}
                            base_sheet = dict(player_sheet)
                            for field, total in [('hp', 'damage'), ('gold_gp', 'gold')]:
                                if isinstance(base_sheet.get(field), (int, float)) and not isinstance(base_sheet[field], bool):
                                    delta = totals[total] - folded[total]
                                    base_sheet[field] += delta if field == 'hp' else -delta
                            staged.set_player_sheet(base_sheet)
                        if public_restore is not None:
                            staged.restore_campaign(**public_restore)
                        revision = staged.load()[0]
                finally:
                    staged.close()
            paths = [('runtime.sqlite', snapshot)]
            for path in sorted(folder.rglob('*')):
                if path.is_symlink():
                    raise CheckpointError('A private adventure contains a symlink; checkpoint not written.')
                if path.is_file():
                    paths.append(('adventure/' + path.relative_to(folder).as_posix(), path))
            if len(paths) > MAX_FILES or sum(p.stat().st_size for _, p in paths) > MAX_BYTES:
                raise CheckpointError('The private adventure exceeds the checkpoint size limit.')
            hashes = {name: digest(path) for name, path in paths}
            metadata = {'schema': SCHEMA, 'id': checkpoint_id, 'public_sha256': public_sha,
                        'public_files': public_files or {},
                        'revision': revision, 'adventure_root': str(folder.resolve()),
                        'source_sha256': runtime.source()['_module_map']['source_sha256'],
                        'files': hashes}
            archive = tmp / 'checkpoint.zip'
            with zipfile.ZipFile(str(archive), 'w', zipfile.ZIP_DEFLATED) as out:
                out.writestr('checkpoint.json', json.dumps(metadata, sort_keys=True))
                for name, path in paths:
                    out.write(str(path), name)
            # A changing prep tree cannot silently enter an otherwise valid checkpoint.
            if any(digest(path) != hashes[name] for name, path in paths):
                raise CheckpointError('Adventure preparation changed during save; retry when preparation is idle.')
            os.replace(str(archive), str(target))
    finally:
        runtime.close()
    return str(target)


def find(db, save_path, checkpoint_id):
    if not isinstance(checkpoint_id, str) or not re.fullmatch(r'[0-9a-f]{32}', checkpoint_id):
        return None
    parents = [Path(db).resolve().parent, *list(Path(save_path).resolve().parents)[:5]]
    for parent in parents:
        path = parent / '.kit-dm-checkpoints' / (checkpoint_id + '.zip')
        if path.is_file():
            return path
    return None


def _safe(name):
    path = PurePosixPath(name)
    return (not path.is_absolute() and path.as_posix() == name and '\\' not in name
            and all(p not in ('', '.', '..') and ':' not in p for p in path.parts)
            and (name == 'runtime.sqlite' or name == 'checkpoint.json' or name.startswith('adventure/')))


def restore(db, checkpoint, checkpoint_id, public_text, public_files=None):
    """Validate before installation; never overwrite an existing runtime or preparation."""
    from . import kit_adventure
    from .state_context import Runtime
    db = Path(db).resolve()
    folder = kit_adventure.folder_for(db)
    if db.exists() or folder.exists():
        raise CheckpointError('Full continuation needs a fresh --db with no existing adventure; nothing was replaced.')
    db.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(db.parent)) as tmp:
        tmp = Path(tmp)
        try:
            with zipfile.ZipFile(str(checkpoint)) as archive:
                entries = archive.infolist()
                names = [e.filename for e in entries]
                if len(entries) > MAX_FILES + 1 or len(names) != len(set(names)) or \
                        any(not _safe(n) for n in names) or sum(e.file_size for e in entries) > MAX_BYTES:
                    raise CheckpointError('Invalid or oversized private checkpoint.')
                if 'checkpoint.json' not in names or archive.getinfo('checkpoint.json').file_size > 2_000_000:
                    raise CheckpointError('Missing or oversized checkpoint manifest.')
                meta = json.loads(archive.read('checkpoint.json').decode('utf-8'))
                if not isinstance(meta, dict):
                    raise CheckpointError('Invalid checkpoint manifest.')
                if meta.get('schema') != SCHEMA or meta.get('id') != checkpoint_id or \
                        meta.get('public_sha256') != hashlib.sha256(public_text.encode('utf-8')).hexdigest():
                    raise CheckpointError('This checkpoint does not match the player save, or that save was edited. Nothing was replaced.')
                public_hashes = meta.get('public_files')
                if not isinstance(public_hashes, dict):
                    raise CheckpointError('The checkpoint player-file inventory is missing.')
                for name, expected in public_hashes.items():
                    actual = (public_files or {}).get(name)
                    if actual is None or hashlib.sha256(actual.encode('utf-8')).hexdigest() != expected:
                        raise CheckpointError('The player record or sheet was edited after this checkpoint. Reconcile those edits on the original game and save again; nothing was replaced.')
                hashes = meta.get('files')
                if not isinstance(hashes, dict) or set(hashes) != set(names) - {'checkpoint.json'} or \
                        'runtime.sqlite' not in hashes:
                    raise CheckpointError('The checkpoint file inventory is incomplete.')
                for name in hashes:
                    target = tmp / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as src, target.open('wb') as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
                    if digest(target) != hashes[name]:
                        raise CheckpointError('A private checkpoint file failed its integrity check.')
        except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CheckpointError('Could not read the private checkpoint.') from exc
        source = tmp / 'adventure'
        if not source.is_dir():
            raise CheckpointError('The private adventure is missing from this checkpoint.')
        index = json.loads((source / 'index.json').read_text(encoding='utf-8'))
        text = (source / 'source.txt').read_text(encoding='utf-8')
        if index.get('sha256') != meta.get('source_sha256') or \
                hashlib.sha256(text.encode()).hexdigest() != meta.get('source_sha256'):
            raise CheckpointError('The checkpoint adventure source does not match its identity.')
        staged_db = tmp / 'runtime.sqlite'
        runtime = Runtime(str(staged_db))
        try:
            if runtime.db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or \
                    runtime.load()[0] != meta.get('revision') or \
                    runtime.source().get('_module_map', {}).get('source_sha256') != meta.get('source_sha256'):
                raise CheckpointError('The checkpoint runtime does not match its manifest.')
            previous = runtime.db.execute('SELECT old_root, new_root FROM runtime_file_roots').fetchall()
            roots = [(old, str(folder)) for old, _ in previous] + [(meta['adventure_root'], str(folder))]
            with runtime.db:
                for old, new in roots:
                    runtime.db.execute('INSERT OR REPLACE INTO runtime_file_roots VALUES (?, ?)', (old, new))
        finally:
            runtime.close()
        for path in source.rglob('*.json'):
            data = json.loads(path.read_text(encoding='utf-8'))
            fixed = rebase(data, roots)
            if fixed != data:
                path.write_text(json.dumps(fixed, ensure_ascii=False, indent=1), encoding='utf-8')
        # The DB is the activation marker. A failed activation removes only our new tree.
        for attempt in range(5):
            try:
                os.rename(str(source), str(folder))
                break
            except PermissionError:
                if attempt == 4 or folder.exists():
                    raise
                time.sleep(0.05 * (attempt + 1))
        try:
            # Same-volume hard link publishes atomically and refuses an existing DB.
            os.link(str(staged_db), str(db))
        except BaseException:
            shutil.rmtree(str(folder))
            raise
    return meta


def new_id():
    return uuid.uuid4().hex
