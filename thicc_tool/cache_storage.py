"""049A: centralized per-mod storage; private experiment snapshots stay isolated.

049C stores all administrative sections in one per-mod cache.json. Never use the
central original backup as an automatic recovery source in this phase.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

CACHE_ROOT = Path(__file__).resolve().parent.parent / 'cache'
SCHEMA = 1
MOD_JSON = ('thicc.json', 'thicc_detection_cache.json', 'thicc_analysis_cache.json',
            'thicc_shape_cache.json', '.thicc_surface_cache.json')
PRIVATE_MARKER = '.thicc-private-snapshot'
ORIGINAL_FILES = ('Position.buf', 'Vector.buf')


def now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def canonical_path(mod):
    return os.path.normcase(str(Path(mod).resolve()))


@contextmanager
def lock(path):
    """OS-owned lock; released even if a worker is killed. Windows + POSIX."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b'\0'); stream.flush()
        deadline = time.monotonic() + 30
        while True:
            try:
                stream.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError('Cache lock busy: ' + str(path))
                time.sleep(.05)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def atomic_json(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.thicc-', suffix='.tmp', delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def read_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON object: ' + str(path))
    return value


def initialize():
    root = CACHE_ROOT
    (root / 'mods').mkdir(parents=True, exist_ok=True)
    path = root / 'registry.json'
    with lock(root / '.registry.lock'):
        registry = read_json(path, {'schema': SCHEMA, 'mods': {}, 'version_history': []})
        if registry.get('schema') != SCHEMA or not isinstance(registry.get('mods'), dict):
            raise ValueError('Unsupported cache registry schema: ' + str(path))
        if not path.exists():
            atomic_json(path, registry)
    return root


def is_private(mod):
    return (Path(mod) / PRIVATE_MARKER).is_file()


def mark_private(mod):
    """Only call for a newly created, disposable copy, never the source mod."""
    mod = Path(mod)
    mod.mkdir(parents=True, exist_ok=True)
    (mod / PRIVATE_MARKER).touch(exist_ok=True)
    return mod


def _copy_verified(source, target, expected=None):
    """Publish a complete copy, never replace an existing target."""
    source, target = Path(source), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    expected = expected or sha256(source)
    if target.exists():
        if sha256(target) != expected:
            raise ValueError('Existing cache file has different content: ' + str(target))
        return
    fd, name = tempfile.mkstemp(prefix='.thicc-', suffix='.tmp', dir=target.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, 'wb') as out, source.open('rb') as inp:
            shutil.copyfileobj(inp, out, length=1024 * 1024)
            out.flush(); os.fsync(out.fileno())
        if sha256(tmp) != expected or sha256(source) != expected:
            raise RuntimeError('Source changed during verified copy: ' + str(source))
        # All callers hold the per-mod lock; never overwrite an existing copy.
        if target.exists():
            if sha256(target) != expected:
                raise ValueError('Cache destination changed: ' + str(target))
        else:
            os.replace(tmp, target)
        if sha256(target) != expected:
            raise IOError('Cache copy verification failed: ' + str(target))
    finally:
        tmp.unlink(missing_ok=True)


def _migrate(mod, directory):
    for name in MOD_JSON:
        source, target = mod / name, directory / name
        if not source.is_file():
            continue
        digest = sha256(source)
        if target.exists() and sha256(target) != digest:
            # The central file is authoritative. Preserve the conflicting legacy
            # file verbatim for manual review rather than silently replacing it.
            target = directory / 'migration_conflicts' / digest / name
            print('[Cache 049A] Legacy conflict preserved:', target, flush=True)
        _copy_verified(source, target, digest)
        if sha256(source) != digest:
            raise RuntimeError('Legacy JSON changed during migration: ' + str(source))
        source.unlink()
        print('[Cache 049A] Migrated:', name, '->', target, flush=True)


def mod_cache_dir(mod):
    mod = Path(mod).resolve()
    if is_private(mod):
        return mod
    if not (mod / 'Meshes').is_dir():
        raise ValueError('Not a mod folder: ' + str(mod))
    root = initialize()
    canonical = canonical_path(mod)
    # Stable for this canonical location; never merge two copies just by name.
    uid = hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]
    directory = root / 'mods' / uid
    directory.mkdir(parents=True, exist_ok=True)
    meta_path = directory / 'cache.json'
    with lock(directory / '.mod.lock'):
        meta = read_json(meta_path, {'schema': SCHEMA, 'mod_uid': uid,
                                   'mod_path': str(mod), 'canonical_path': canonical,
                                   'display_name': mod.name, 'created_at': now(),
                                   'original_revisions': {}, 'morphology_history': []})
        if meta.get('schema') != SCHEMA or meta.get('canonical_path') != canonical or meta.get('mod_uid') != uid:
            raise ValueError('Cache identity mismatch: ' + str(directory))
        if not meta_path.exists():
            atomic_json(meta_path, meta)
        for name in ('original', 'buffers', 'context', 'temp'):
            (directory / name).mkdir(exist_ok=True)
        _migrate(mod, directory)
        _merge_legacy(directory, meta)
    with lock(root / '.registry.lock'):
        path = root / 'registry.json'; registry = read_json(path, {})
        entry = registry['mods'].get(uid)
        if entry is not None and entry.get('canonical_path') != canonical:
            raise ValueError('Registry identity collision: ' + uid)
        if entry is None:
            registry['mods'][uid] = {'name': mod.name, 'path': str(mod),
                                      'canonical_path': canonical, 'registered_at': now()}
            atomic_json(path, registry)
    return directory


# The original wrapper schemas remain intact inside their sections. The
# registry and protected-original metadata keep their 049A schema.
SECTIONS = dict(zip(MOD_JSON, ('settings', 'detection', 'analysis', 'shape', 'surface')))
INDEX_SCHEMA = 1


def _merge_legacy(directory, meta=None):
    """Caller owns .mod.lock. Commit first, verify, then remove old files."""
    path = directory / 'cache.json'
    if meta is None: meta = read_json(path, {})
    if meta.get('index_schema', INDEX_SCHEMA) != INDEX_SCHEMA:
        raise ValueError('Unsupported unified cache schema: ' + str(path))
    changed = 'index_schema' not in meta
    if not changed and not any((directory/name).is_file() for name in SECTIONS): return
    meta['index_schema'] = INDEX_SCHEMA
    pending = []
    for name, section in SECTIONS.items():
        old = directory / name
        if not old.is_file(): continue
        checksum = sha256(old)
        try:
            value = read_json(old, {})
            # Reject non-standard NaN/Infinity before committing.
            json.dumps(value, allow_nan=False)
        except (ValueError, TypeError, OSError):
            _copy_verified(old, directory/'migration_conflicts'/checksum/name, checksum)
            pending.append((old, checksum, None, None)); continue
        if section in meta and meta[section] != value:
            _copy_verified(old, directory/'migration_conflicts'/checksum/name, checksum)
            pending.append((old, checksum, None, None)); continue
        if section not in meta:
            meta[section] = value; changed = True
        pending.append((old, checksum, section, value))
    if changed: atomic_json(path, meta)
    verified = read_json(path, {})
    for old, checksum, section, value in pending:
        if section is not None and verified.get(section) != value:
            raise RuntimeError('Unified cache migration verification failed: ' + str(old))
        if sha256(old) != checksum:
            raise RuntimeError('Legacy file changed during migration: ' + str(old))
        old.unlink()
        print('[Cache 049C] Unified:', old.name, '->', section or 'migration_conflicts', flush=True)


def cache_path(mod, name):
    """Legacy filesystem paths are supported ONLY for private snapshots."""
    if name not in MOD_JSON: raise ValueError('Unknown Thicc Tool JSON: ' + str(name))
    if not is_private(mod): raise ValueError('Use read_section/write_section for production cache')
    return Path(mod).resolve() / name


def read_section(mod, name, default=None):
    section = SECTIONS[name]
    if is_private(mod): return read_json(cache_path(mod, name), default)
    directory = mod_cache_dir(mod)
    with lock(directory/'.mod.lock'):
        value = read_json(directory/'cache.json', {}).get(section, default)
        if value is not None and not isinstance(value, dict):
            raise ValueError('Invalid cache section: ' + section)
        return value


def write_sections(mod, updates, *, expected_settings=None, check_settings=False, invalidate_morphology_context=False):
    """Merge under lock, preserving originals, history and unrelated sections."""
    for name, value in updates.items():
        if name not in SECTIONS or (value is not None and not isinstance(value, dict)):
            raise ValueError('Invalid cache section update: ' + str(name))
    if is_private(mod):
        if check_settings and read_section(mod, 'thicc.json', {}) != expected_settings:
            raise ValueError('Settings changed during analysis')
        for name, value in updates.items():
            path = cache_path(mod, name)
            if value is None: path.unlink(missing_ok=True)
            else: atomic_json(path, value)
        return
    directory = mod_cache_dir(mod)
    with lock(directory/'.mod.lock'):
        path = directory/'cache.json'; meta = read_json(path, {})
        if check_settings and meta.get('settings', {}) != expected_settings:
            raise ValueError('Settings changed during analysis')
        for name, value in updates.items():
            section = SECTIONS[name]
            if value is None: meta.pop(section, None)
            else: meta[section] = value
        if invalidate_morphology_context:
            meta.pop('morphology_context',None)
            meta.pop('morphology_frame',None)
        atomic_json(path, meta)
        if invalidate_morphology_context:
            # The manifest is authoritative. Old unreferenced sidecars are safe
            # even if Windows temporarily prevents removal.
            for filename in ('anatomy.npz','frame.npz'):
                try: (directory/'context'/filename).unlink(missing_ok=True)
                except OSError as exc: print('[Context 049D] Old sidecar cleanup deferred:',exc,flush=True)
            print('[Context 049D] Invalidated by accepted Force Analyze.',flush=True)


def write_section(mod, name, value):
    write_sections(mod, {name: value})


def section_digest(mod, name):
    value = read_section(mod, name)
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def copy_private_json(source, target, names=('thicc.json', 'thicc_detection_cache.json')):
    """Materialize isolated legacy JSON only inside a disposable snapshot."""
    target = mark_private(target)
    for name in names:
        value = read_section(source, name)
        if value is not None: atomic_json(target/name, value)


def _file_record(path):
    return {'sha256': sha256(path), 'size': Path(path).stat().st_size}


def backup_originals(mod, *, required=False):
    """Create a protected Position/Vector pair once per source revision.

    With no .orig files, a first-seen pair is only a baseline candidate, not
    proven pristine. A known baseline mismatch without .orig blocks Apply.
    Do not create, repair or restore .orig files here.
    """
    mod = Path(mod).resolve()
    if is_private(mod):
        return None
    directory = mod_cache_dir(mod)
    mesh = mod / 'Meshes'
    with lock(directory / '.mod.lock'):
        meta_path = directory / 'cache.json'; meta = read_json(meta_path, {})
        revisions = meta.setdefault('original_revisions', {})
        originals = [mesh / (name + '.orig') for name in ORIGINAL_FILES]
        flags = [p.is_file() for p in originals]
        def unavailable(reason):
            print('[Cache 049A] Original backup unavailable:', reason, flush=True)
            if required:
                raise ValueError(reason)
            return None
        if any(flags) and not all(flags):
            return unavailable('Incomplete .orig pair. No original backup was created.')
        sources = originals if all(flags) else [mesh / name for name in ORIGINAL_FILES]
        if not all(p.is_file() for p in sources):
            return unavailable('Position/Vector original pair is missing.')
        sizes = [p.stat().st_size for p in sources]
        if sizes[0] == 0 or sizes[0] % 12 or sizes[1] != sizes[0] // 12 * 8:
            return unavailable('Invalid original Position/Vector layout (expected 12/8 bytes per vertex).')
        import numpy as np
        positions = np.memmap(sources[0], dtype='<f4', mode='r')
        try:
            if not np.isfinite(positions).all():
                return unavailable('Non-finite original Position buffer.')
        finally:
            del positions
        records = {n: _file_record(p) for n, p in zip(ORIGINAL_FILES, sources)}
        structure = {n: _file_record(mesh / n) for n in ('Index.buf', 'Blend.buf', 'BlendRemapVertexVG.buf') if (mesh / n).is_file()}
        revision = hashlib.sha256(json.dumps([records, structure], sort_keys=True).encode('utf-8')).hexdigest()
        if revision not in revisions and revisions and not all(flags):
            return unavailable('Current buffers differ from a protected original revision and .orig is absent; automatic recovery is not implemented.')
        target = directory / 'original' / revision
        if revision in revisions:
            # A damaged central backup is not silently repaired or replaced.
            for n, record in records.items():
                p = target / n
                if not p.is_file() or _file_record(p) != record:
                    return unavailable('Protected backup is missing or corrupt: ' + str(p))
            return target
        for n, source in zip(ORIGINAL_FILES, sources):
            _copy_verified(source, target / n, records[n]['sha256'])
        revisions[revision] = {'created_at': now(), 'source': 'mod .orig' if all(flags) else 'first-seen baseline (not independently verified)',
                               'files': records, 'structure': structure,
                               'folder': str(Path('original') / revision)}
        meta['latest_original_revision'] = revision
        atomic_json(meta_path, meta)
        print('[Cache 049A] Protected original pair saved:', target, flush=True)
        if not all(flags):
            print('[Cache 049A] No .orig pair: first-seen baseline is not proof of pristine geometry.', flush=True)
        return target
