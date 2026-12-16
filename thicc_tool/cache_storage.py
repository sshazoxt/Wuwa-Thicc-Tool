"""067: consumer-contract compatibility for production analysis/context.

064B universal identity, non-destructive migration and shared derived cache.

Instance settings and 062 transactional indexes remain independent. Immutable
derived snapshots are shared by verified content and compatible data contracts.
Detector/classifier/analysis code hashes are provenance, not production
acceptance criteria. Raw detector evidence and private experiments remain strict.
Never change installed meshes or INI while identifying or migrating a mod.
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
import threading
import zipfile

CACHE_ROOT = Path(__file__).resolve().parent.parent / 'cache'
SCHEMA = 1
MOD_JSON = ('thicc.json', 'thicc_detection_cache.json', 'thicc_analysis_cache.json',
            'thicc_shape_cache.json', '.thicc_surface_cache.json')
PRIVATE_MARKER = '.thicc-private-snapshot'
ORIGINAL_FILES = ('Position.buf', 'Vector.buf')
IDENTITY_SCHEMA = 1
STRUCTURE_FILES = ('Index.buf', 'Blend.buf', 'BlendRemapVertexVG.buf')
_HASH_MEMO = {}
_HASH_LOCK = threading.RLock()
_READY = set()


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


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def _stamp(path):
    s = path.stat()
    return (s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_dev, s.st_ino)


def _identity_record(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Symlink buffer is not supported for universal identity: ' + str(path))
    key = canonical_path(path)
    before = _stamp(path)
    with _HASH_LOCK:
        old = _HASH_MEMO.get(key)
        if old is not None and old[0] == before:
            return {'size': before[0], 'sha256': old[1]}
    digest = sha256(path)
    if _stamp(path) != before:
        raise ValueError('Buffer changed while computing identity: ' + str(path))
    with _HASH_LOCK:
        _HASH_MEMO[key] = (before, digest)
    return {'size': before[0], 'sha256': digest}


def _source_buffer_files(root, legacy_root):
    """Declared buffers plus the historic untyped .buf inventory.

    The compatibility fallback keeps existing UIDs for ordinary mods and
    canonical snapshots, including legacy INIs with incomplete declarations.
    Explicitly non-buffer resources do not enter the UID just by extension.
    """
    from wwmi_body_discovery import source_buffer_declarations
    declared, excluded = source_buffer_declarations(root)
    candidates = set(declared)
    def walk_error(exc):
        raise exc
    for folder, dirs, names in os.walk(legacy_root, followlinks=False, onerror=walk_error):
        dirs[:] = sorted(d for d in dirs if not (Path(folder)/d).is_symlink())
        candidates.update(Path(folder)/name for name in names if Path(name).suffix.casefold() == '.buf')
    return sorted((p for p in candidates - excluded if p.is_file()),
                  key=lambda p: p.relative_to(root).as_posix().casefold())


def mod_identity(mod):
    """Identity of original buffer content; relative names, not absolute paths."""
    mod = Path(mod).resolve()
    mesh = mod / 'Meshes'
    if not mesh.is_dir():
        raise ValueError('Not a mod folder: ' + str(mod))
    flags = [(mesh / (n + '.orig')).is_file() for n in ORIGINAL_FILES]
    records = {}
    multibuffer = None
    for p in _source_buffer_files(mod, mesh):
        name = Path(os.path.relpath(p, mesh)).as_posix().casefold()
        if name in records:
            raise ValueError('Ambiguous buffer name: ' + name)
        source = p
        if name in ('position.buf', 'vector.buf') and all(flags):
            source = p.with_name(p.name + '.orig')
        elif name not in ('position.buf', 'vector.buf'):
            backup = p.with_name(p.name + '.orig')
            if backup.is_file() and backup.stat().st_size == p.stat().st_size:
                if multibuffer is None:
                    from wwmi_multibuffer import find_multibuffer_ini
                    multibuffer = find_multibuffer_ini(mod) is not None
                if multibuffer:
                    source = backup
        records[name] = _identity_record(source)
    if not all(n.casefold() in records for n in ORIGINAL_FILES):
        raise ValueError('Position/Vector buffer pair is missing: ' + str(mesh))
    incomplete = any(flags) and not all(flags)
    manifest = {'schema': IDENTITY_SCHEMA, 'buffers': records}
    # A half-original pair is not a proven shared identity. Keep it isolated.
    if incomplete:
        manifest['incomplete_original_pair'] = True
    return {'uid': _digest(manifest), 'manifest': manifest,
            'original_pair': 'incomplete' if incomplete else ('orig' if all(flags) else 'baseline')}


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
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def atomic_json(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        # 071F: Experiment 94 variant C. Compact UTF-8, one buffered write.
        payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
        with tempfile.NamedTemporaryFile(mode='wb', dir=path.parent,
                                         prefix='.thicc-', suffix='.tmp', delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(payload)
            stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    if path.name == 'cache.json' and isinstance(data, dict) and data.get('universal_mod_id'):
        try:
            _publish_shared_index(path.parent, data)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            # The 062 local transaction is already committed. Sharing is an
            # optional acceleration, not a reason to undo or misreport it.
            print('[Shared Cache 064B] Local commit preserved; publication deferred:', str(exc), flush=True)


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
        if target.exists():
            if sha256(target) != expected:
                raise ValueError('Cache destination changed: ' + str(target))
        else:
            os.replace(tmp, target)
        if sha256(target) != expected:
            raise IOError('Cache copy verification failed: ' + str(target))
    finally:
        tmp.unlink(missing_ok=True)


SECTIONS = dict(zip(MOD_JSON, ('settings', 'detection', 'analysis', 'shape', 'surface')))
INDEX_SCHEMA = 1


def _migrate(mod, directory):
    """Import local JSON once by content; leave original legacy files untouched."""
    path = directory / 'cache.json'
    meta = read_json(path, {})
    seen = meta.setdefault('legacy_local_imports', {})
    changed = False
    for name, section in SECTIONS.items():
        source = Path(mod) / name
        if not source.is_file():
            continue
        digest = sha256(source)
        if digest in seen.get(name, []):
            continue
        target = directory / 'legacy_local' / digest / name
        _copy_verified(source, target, digest)
        try:
            value = read_json(target, {})
            json.dumps(value, allow_nan=False)
        except (ValueError, TypeError, OSError):
            value = None
        if value is not None and section not in meta:
            meta[section] = value
        elif value is not None and meta.get(section) != value:
            print('[Migration 064A] Local conflict preserved:', target, flush=True)
        seen.setdefault(name, []).append(digest)
        changed = True
        print('[Migration 064A] Local legacy JSON preserved:', name, flush=True)
    if changed:
        atomic_json(path, meta)


def _merge_legacy(directory, meta=None):
    """Import pre-049C wrappers without deleting or overriding prior data."""
    path = directory / 'cache.json'
    if meta is None:
        meta = read_json(path, {})
    if meta.get('index_schema', INDEX_SCHEMA) != INDEX_SCHEMA:
        raise ValueError('Unsupported unified cache schema: ' + str(path))
    changed = 'index_schema' not in meta
    meta['index_schema'] = INDEX_SCHEMA
    seen = meta.setdefault('legacy_section_imports', {})
    for name, section in SECTIONS.items():
        old = directory / name
        if not old.is_file():
            continue
        checksum = sha256(old)
        if checksum in seen.get(name, []):
            continue
        _copy_verified(old, directory/'legacy_local'/checksum/name, checksum)
        try:
            value = read_json(old, {})
            json.dumps(value, allow_nan=False)
        except (ValueError, TypeError, OSError):
            value = None
        if value is not None and section not in meta:
            meta[section] = value
        elif value is not None and meta[section] != value:
            print('[Migration 064A] Central legacy conflict preserved:', old, flush=True)
        seen.setdefault(name, []).append(checksum)
        changed = True
    if changed:
        atomic_json(path, meta)


def _valid_legacy_uid(uid):
    return isinstance(uid, str) and len(uid) == 32 and all(c in '0123456789abcdef' for c in uid)


def _legacy_evidence(meta, identity):
    """Compare the subset of geometry recorded by the old schema.

    A legacy record cannot prove unrecorded buffers. Such matches remain
    labelled partial, and existing cache readers still verify dependencies.
    """
    records = identity['manifest']['buffers']
    original = {n: records[n.casefold()] for n in ORIGINAL_FILES}
    structure = {n: records.get(n.casefold()) for n in STRUCTURE_FILES}
    revisions = []
    old = meta.get('original_revisions', {})
    if isinstance(old, dict):
        for r in old.values():
            if isinstance(r, dict):
                revisions.append((r.get('files'), r.get('structure')))
    history = meta.get('morphology_history', [])
    if isinstance(history, list):
        for row in history:
            if not isinstance(row, dict):
                continue
            for gen in row.get('generations', []):
                if not isinstance(gen, dict):
                    continue
                source = gen.get('source', {})
                if isinstance(source, dict):
                    revisions.append((source.get('original'), source.get('structure')))
    usable = [(a, b) for a, b in revisions if isinstance(a, dict) and
              all(n in a for n in ORIGINAL_FILES) and isinstance(b, dict)]
    if not usable:
        return 'unknown'
    for a, b in usable:
        if a == original and all(b.get(n) == structure[n] for n in STRUCTURE_FILES):
            return 'partial'
    return 'different'


def _copy_cache_tree(source, target):
    """Verified copy of persistent cache data. Locks/temp are not payloads."""
    source, target = Path(source), Path(target)
    for p in sorted(source.rglob('*')):
        rel = p.relative_to(source)
        if any(part == 'temp' or part.endswith('.lock') or part.endswith('.tmp') for part in rel.parts):
            continue
        if p.is_symlink():
            raise ValueError('Unsafe cache symlink: ' + str(p))
        if p.is_file():
            _copy_verified(p, target / rel)


def _archive_legacy(root, universal, uid, identity, canonical):
    """Preserve all matching legacy directories under one identity.

    Old directories and registry entries remain untouched. The archive is
    committed with a marker only after all persistent files were verified.
    """
    candidates = []
    with lock(root/'.registry.lock'):
        registry = read_json(root/'registry.json', {})
    old_entries = dict(registry.get('mods', {}))
    # Also discover unregistered old directories (e.g. an interrupted update).
    for p in (root/'mods').iterdir():
        if _valid_legacy_uid(p.name) and p.is_dir() and not p.is_symlink() and p.name not in old_entries:
            try:
                m = read_json(p/'cache.json', {})
                old_entries[p.name] = {'canonical_path': m.get('canonical_path'), 'path': m.get('mod_path')}
            except (OSError, ValueError):
                continue
    for old_uid, entry in sorted(old_entries.items()):
        if not _valid_legacy_uid(old_uid) or not isinstance(entry, dict):
            continue
        source = root/'mods'/old_uid
        if not source.is_dir() or source.is_symlink():
            continue
        old_path = entry.get('canonical_path') or entry.get('path')
        same_path = old_path == canonical
        try:
            with lock(source/'.mod.lock'):
                meta = read_json(source/'cache.json', {})
                evidence = _legacy_evidence(meta, identity)
                if evidence == 'different' or (evidence == 'unknown' and not same_path):
                    continue
                if old_path and (Path(old_path)/'Meshes').is_dir():
                    # Even matching old subset is insufficient when full content
                    # of a still-existing other copy proves it differs.
                    try:
                        full = mod_identity(old_path)
                    except (OSError, ValueError):
                        full = None
                    if full and full['uid'] != uid:
                        continue
                    if full and full['uid'] == uid and evidence == 'partial':
                        evidence = 'full-current-path'
                if evidence == 'unknown' and not same_path:
                    continue
                if identity['original_pair'] == 'incomplete' and not same_path:
                    continue
                archive = universal/'legacy'/old_uid
                marker = archive/'migration.json'
                if not marker.exists():
                    archive.parent.mkdir(parents=True, exist_ok=True)
                    stage = Path(tempfile.mkdtemp(prefix='.migration-', dir=archive.parent))
                    try:
                        _copy_cache_tree(source, stage)
                        atomic_json(stage/'migration.json', {'source_uid': old_uid, 'source_path': old_path,
                                                             'evidence': evidence, 'migrated_at': now()})
                        if archive.exists():
                            # Preserve an incomplete older archive rather than overwrite it.
                            prior = Path(tempfile.mkdtemp(prefix='.incomplete-', dir=archive.parent))
                            prior.rmdir()
                            archive.rename(prior)
                        stage.rename(archive)
                    finally:
                        if stage.exists():
                            shutil.rmtree(stage)
                    print('[Migration 064A] Preserved legacy cache:', old_uid, '('+evidence+')', flush=True)
                candidates.append((old_uid, old_path, archive, evidence))
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            print('[Migration 064A] Legacy cache retained; migration deferred:', old_uid, str(exc), flush=True)
    return candidates


def _initial_instance(universal, directory, identity, canonical, mod, candidates, *, body_scope=None):
    """Keep distinct settings and old histories. Seed a new physical instance.

    Prefer exact prior path, then an already-known identical instance, then
    one unambiguous legacy archive. Never choose between conflicting settings.
    """
    path = directory/'cache.json'
    if path.exists():
        return
    exact = [a for a in candidates if a[1] == canonical]
    source = exact[0][2] if len(exact) == 1 else None
    prior = []
    provenance = exact[0][3] if source else None
    if source is None and identity['original_pair'] != 'incomplete':
        prior = []
        for p in sorted((universal/'instances').glob('*/cache.json')):
            if p.parent == directory:
                continue
            try:
                m = read_json(p, {})
                if m.get('universal_mod_id') == identity['uid']:
                    prior.append((p.parent, m))
            except (OSError, ValueError):
                continue
        superseded = {old for _, m in prior for old in m.get('relocation_chain', [])}
        prior = [(p, m) for p, m in prior if str(p) not in superseded]
        missing = [(p, m) for p, m in prior if m.get('canonical_path') and not Path(m['canonical_path']).exists()]
        if len(missing) == 1:
            source, provenance = missing[0][0], 'relocated-universal-identity'
        elif len(prior) == 1:
            source, provenance = prior[0][0], 'same-universal-identity'
        elif prior and all(isinstance(m.get('settings'), dict) and m.get('settings') == prior[0][1].get('settings') for _, m in prior):
            # Multiple copies with identical settings are unambiguous.
            source, provenance = prior[0][0], 'same-universal-settings'
        elif not prior and len(candidates) == 1:
            source, provenance = candidates[0][2], candidates[0][3]
        elif len(prior) > 1 or len(candidates) > 1:
            print('[Migration 064A] Multiple prior instances preserved; no arbitrary settings selected.', flush=True)
    directory.mkdir(parents=True, exist_ok=True)
    meta = {}
    if source is not None:
        with lock(source/'.mod.lock'):
            try:
                meta = read_json(source/'cache.json', {})
                if body_scope is not None:
                    if meta.get('index_schema', INDEX_SCHEMA) != INDEX_SCHEMA:
                        raise ValueError('Unsupported legacy body cache schema')
                    old_scope = meta.get('body_scope')
                    if old_scope is not None and (old_scope.get('body_key') != body_scope['body_key'] or old_scope.get('ini') != body_scope['ini']):
                        raise ValueError('Legacy body cache ownership mismatch')
                # Copy payload before publishing cache.json, so interruption is
                # resumable without exposing references to missing files.
                for p in sorted(source.rglob('*')) if provenance != 'unknown' else ():
                    rel = p.relative_to(source)
                    if rel.as_posix() in ('cache.json', 'migration.json') or any(
                            x == 'temp' or x.endswith('.lock') or x.endswith('.tmp') for x in rel.parts):
                        continue
                    if p.is_symlink():
                        raise ValueError('Unsafe cache symlink: ' + str(p))
                    if p.is_file():
                        _copy_verified(p, directory/rel)
            except (ValueError, TypeError) as exc:
                print('[Migration 064A] Prior metadata retained at source:', str(exc), flush=True)
                raise
        # Unknown same-path data may contain unverified geometry/history. Keep
        # the complete old cache in the archive; recover only current settings.
        if provenance == 'unknown':
            # Settings-only history is harmless to restore; never expose a
            # generation without enough original geometry evidence.
            old_history = meta.get('morphology_history', [])
            settings_only = [r for r in old_history if isinstance(r, dict) and not r.get('generations')] if isinstance(old_history, list) else []
            meta = {k: v for k, v in meta.items() if k == 'settings'}
            meta['morphology_history'] = settings_only
    if source is None and identity['original_pair'] != 'incomplete' and prior:
        anatomical_keys = ('skin', 'freeze', 'move', 'anatomy', 'virtual_subparts', 'landmarks')
        common = []
        for _, prior_meta in prior:
            settings = prior_meta.get('settings')
            if not isinstance(settings, dict):
                common = []; break
            common.append({k: settings.get(k, {} if k in ('virtual_subparts', 'landmarks') else []) for k in anatomical_keys})
        if common and all(value == common[0] for value in common):
            meta['settings'] = common[0]
            print('[Migration 064B] Common anatomical settings recovered; conflicting morphology settings preserved in source instances.', flush=True)
    instance_uid = directory.name
    prior_path = meta.get('canonical_path')
    chain = meta.pop('relocation_chain', [])
    if source is not None and prior_path and prior_path != canonical and not Path(prior_path).exists():
        meta['relocation_chain'] = list(dict.fromkeys([*chain, str(source)]))
    meta.update(schema=SCHEMA, mod_uid=identity['uid'], instance_id=instance_uid, universal_mod_id=identity['uid'],
                mod_path=str(mod), canonical_path=canonical, display_name=mod.name,
                identity_schema=IDENTITY_SCHEMA)
    # Scope metadata belongs to the current instance, never to a peer.
    meta.pop('body_scope', None)
    if body_scope is not None:
        meta['body_scope'] = body_scope
        meta['display_name'] = Path(body_scope['source_path']).name + ' — ' + body_scope['ini']
    meta.setdefault('created_at', now())
    meta.setdefault('original_revisions', {})
    meta.setdefault('morphology_history', [])
    if source is not None:
        field = 'migration_02e' if body_scope is not None else 'migration_064a'
        meta[field] = {'source': str(source), 'evidence': provenance, 'at': now()}
    atomic_json(path, meta)
    if body_scope is None:
        print('[Identity 064A] Instance:', instance_uid, '|', mod, flush=True)
        if source is not None:
            print('[Migration 064A] Settings recovered:', int(isinstance(meta.get('settings'), dict)),
                  '| configurations:', len(meta.get('morphology_history', [])), flush=True)


def source_location_key(source):
    """Physical workspace/lock locator only; never a mod UID."""
    return hashlib.sha256(canonical_path(source).encode('utf-8')).hexdigest()


def source_content_identity(source):
    """Original buffer content of a complete mod, including sibling folders.

    Relative resource names disambiguate layouts. Absolute locations, INI
    visibility edits, current deformed bytes and timestamps are not identity.
    Output and 067 still independently validate originals and geometry.
    """
    root = Path(source).resolve()
    if not root.is_dir():
        raise ValueError('Source mod is unavailable: ' + str(root))
    records = {}
    for p in _source_buffer_files(root, root):
        rel = p.relative_to(root).as_posix().casefold()
        if rel in records:
            raise ValueError('Ambiguous source buffer: ' + rel)
        if p.is_symlink():
            raise ValueError('Symlink source buffer is not supported: ' + str(p))
        original = p.with_name(p.name+'.orig')
        if original.is_file() and original.stat().st_size == p.stat().st_size:
            p = original
        records[rel] = _identity_record(p)
    if not records:
        raise ValueError('Source mod has no original buffers')
    # Preserve the existing 064A monobuffer UID when the complete inventory
    # is its Meshes directory and the conventional pair is present.
    if (all(n.startswith('meshes/') for n in records)
            and all('meshes/'+n.casefold() in records for n in ORIGINAL_FILES)):
        return mod_identity(root)
    manifest = {'schema': IDENTITY_SCHEMA, 'kind': 'source_buffers', 'buffers': records}
    return {'uid': _digest(manifest), 'manifest': manifest, 'original_pair': 'source'}


def source_scope_key(source):
    return source_content_identity(source)['uid']


def body_scope_record(source, body, *, source_uid=None):
    """Content-owned body identity with a separate physical source locator."""
    key = body['body_key']
    ini = body['ini']
    if not _hex64(key) or not isinstance(ini, str) or not ini:
        raise ValueError('Invalid body cache identity')
    canonical = canonical_path(source)
    return {'schema': 1, 'source_path': canonical,
            'source_key': source_uid or source_scope_key(canonical),
            'body_key': key, 'ini': ini}


def _body_storage_identity(scope):
    # Original source content + logical body key. The physical instance path
    # never enters this manifest; 067 still verifies the actual canonical input.
    manifest = {'schema': IDENTITY_SCHEMA, 'kind': 'logical_body',
                'source_uid': scope['source_key'], 'body_key': scope['body_key']}
    return {'uid': _digest(manifest), 'manifest': manifest,
            'original_pair': 'prepared'}


def _register_body_scope(registry, scope, directory):
    """Registry locator only. The instance cache.json remains authoritative."""
    logical = _body_storage_identity(scope)
    entry = registry.setdefault('body_scopes', {}).setdefault(
        logical['uid'], {'manifest': logical['manifest'], 'created_at': now(), 'instances': {}})
    if entry.get('manifest') != logical['manifest']:
        raise ValueError('Registry body identity mismatch')
    instance = Path(directory).name
    info = {'path': scope['source_path'], 'canonical_path': scope['source_path'],
            'name': Path(scope['source_path']).name, 'body_scope': scope,
            'storage_uid': Path(directory).parent.parent.name}
    previous = entry.setdefault('instances', {}).get(instance, {})
    if all(previous.get(k) == v for k, v in info.items()):
        return False
    info['last_seen'] = now()
    entry['instances'][instance] = info
    return True


def _body_legacy_candidate(model, canonical, body_scope):
    """The 02D-B/C cache location is uniquely determined by the validated marker."""
    legacy = Path(model).parent / 'cache'
    if not legacy.exists():
        return []
    if legacy.is_symlink() or (legacy / 'cache.json').is_symlink():
        raise ValueError('Unsafe legacy body cache; existing files retained')
    if not (legacy / 'cache.json').is_file():
        # A genuinely empty/never-published legacy directory is harmless.
        # Retain unreferenced sidecars in place instead of inventing a manifest.
        return []
    return [(body_scope['body_key'], canonical, legacy, '02D-B exact body scope')]


def _prepared_evidence(model, marker):
    """Proof from immutable canonical inputs, not an old absolute source path."""
    from context_keys import ini_geometry_signature
    from wwmi_body_resources import _canonical_stamps
    model = Path(model)
    if not marker or _canonical_stamps(model) != marker.get('canonical_stamps'):
        return None
    identity = mod_identity(model)
    evidence = [identity['manifest'], ini_geometry_signature(model/'mod.ini'),
                marker['body'].get('layout'), marker['body'].get('default_states'),
                marker['body'].get('virtual_activation')]
    from wwmi_draw_uv import read_canonical_uv
    bank = read_canonical_uv(model,marker['body']['draw_ranges'],marker['body']['vertices']) if (model/'uv_manifest.json').exists() or (model/'uv0_streams.npz').exists() else None
    if bank is not None:
        evidence.append(bank.manifest())
    return _digest(evidence)


def legacy_body_candidates(model, scope):
    """Find old 02E (path-owned) or prior-revision indexes. Keep originals intact.

    A relocated old index needs matching canonical evidence. At the exact
    physical location, retain prior settings/history even across revisions;
    the existing 067 checks determine whether its numerical data still fits.
    """
    root = CACHE_ROOT.resolve()
    registry = read_json(root/'registry.json', {})
    current = read_json(Path(model)/'.thicc-body-input.json', {})
    evidence = _prepared_evidence(model, current)
    current_uid = _body_storage_identity(scope)['uid']
    result = []
    for uid, entry in registry.get('body_scopes', {}).items():
        if uid == current_uid or not _hex64(uid) or not isinstance(entry, dict):
            continue
        old_manifest = entry.get('manifest', {})
        if old_manifest.get('kind') != 'logical_body' or _digest(old_manifest) != uid:
            continue
        for instance, info in entry.get('instances', {}).items():
            old = info.get('body_scope', {})
            if old.get('body_key') != scope['body_key'] or old.get('ini') != scope['ini']:
                continue
            path = old.get('source_path'); stored = info.get('storage_uid')
            # Direct-root locators must not seed a prepared body's numerical
            # context. The existing direct-to-body role mapping owns that case.
            if (not isinstance(path, str) or stored != uid or not _valid_legacy_uid(instance)
                    or source_location_key(path)[:32] != instance
                    or old_manifest.get('body_key') != scope['body_key']
                    or old_manifest.get('source_uid', old_manifest.get('source_key')) != old.get('source_key')):
                continue
            directory = root/'mods'/stored/'instances'/instance
            try:
                meta = read_json(directory/'cache.json', {})
                if (directory.is_symlink() or (directory/'cache.json').is_symlink()
                        or read_json(directory.parent.parent/'identity.json', {}).get('manifest') != old_manifest
                        or not meta or meta.get('body_scope') != old or meta.get('universal_mod_id') != stored
                        or meta.get('canonical_path') != path):
                    continue
                if path == scope['source_path']:
                    proof = 'same-location prior logical body'
                else:
                    old_model = root/'body_sources'/source_location_key(path)/'bodies'/scope['body_key']/'model'
                    marker = read_json(old_model/'.thicc-body-input.json', {})
                    if marker.get('body_key') != scope['body_key'] or marker.get('source') is None or canonical_path(marker['source']) != path:
                        continue
                    if ('source_uid' in old_manifest and marker.get('source_uid') != old_manifest['source_uid']):
                        continue
                    if evidence is None or _prepared_evidence(old_model, marker) != evidence:
                        continue
                    proof = 'relocated canonical original content'
                result.append((uid, path, directory, proof))
            except (OSError, ValueError, KeyError, TypeError):
                continue
    # Existing current-location data wins. Otherwise prefer a uniquely moved
    # instance; never select between different saved Wardrobe configurations.
    exact = [r for r in result if r[1] == scope['source_path']]
    if len(exact) > 1:
        # Registry may include multiple source revisions. Prefer last committed
        # scope only when the prepared marker records its prior source UID.
        exact = [r for r in exact if r[0] == current.get('previous_body_uid')]
        if not exact:
            print('[02J-I-G1] Conflicting prior body revisions retained.', flush=True)
            return []
    if exact:
        if any(r[1] != scope['source_path'] for r in result):
            print('[02J-I-G1] Current instance settings retained; other proven copies remain archived.', flush=True)
        return exact
    missing = [r for r in result if not Path(r[1]).exists()]
    candidates = missing or result
    if len(candidates) > 1:
        print('[02J-I-G1] Multiple prior body instances retained; no arbitrary migration.', flush=True)
        return []
    return candidates


def group_record_directory(identity):
    """Permanent content UID plus a separate physical instance locator."""
    return (CACHE_ROOT.resolve()/'morphology_groups'/identity['source_key']/'instances'/
            source_location_key(identity['source_path'])/identity['group_key'])


def group_record_identity(source, group):
    keys = sorted(set(group['body_keys']))
    if not keys or len(keys) != len(group['body_keys']) or any(not _hex64(k) for k in keys):
        raise ValueError('Invalid morphology group membership')
    key = hashlib.sha256(json.dumps(keys, separators=(',', ':')).encode()).hexdigest()
    if key != group['group_key'] or bool(group['linked']) != (len(keys) > 1):
        raise ValueError('Invalid morphology group identity')
    return {'schema': 1, 'source_path': canonical_path(source),
            'source_key': source_scope_key(source), 'group_key': key, 'body_keys': keys}


def legacy_group_records(identity):
    base = CACHE_ROOT.resolve()/'morphology_groups'
    for folder in sorted(base.glob('*/'+identity['group_key'])):
        if not _hex64(folder.parent.name) or folder.is_symlink():
            continue
        record = read_json(folder/'settings.json', None) or read_json(folder/'fallback.json', None)
        old = record.get('identity', {}) if record else {}
        path = old.get('source_path')
        if (old.get('schema') == 1 and isinstance(path, str) and old.get('source_key') == folder.parent.name == source_location_key(path)
                and old.get('body_keys') == identity['body_keys'] and old.get('group_key') == identity['group_key']):
            yield folder, old


def migrate_group_records(identity, *, proven_legacy=(), previous_source_uid=None):
    """Recover settings and fallback ownership during explicit preparation."""
    if len(identity['body_keys']) < 2:
        return
    target = group_record_directory(identity)
    base = CACHE_ROOT.resolve()/'morphology_groups'
    with lock(target/'.settings.lock'):
        if (target/'settings.json').exists() or (target/'fallback.json').exists():
            return
        candidates = [(folder, old) for folder, old in legacy_group_records(identity)
                      if old['source_path'] == identity['source_path'] or old['source_path'] in proven_legacy]
        for uid in {identity['source_key'], previous_source_uid} - {None}:
            if not _hex64(uid):
                continue
            for folder in sorted((base/uid/'instances').glob('*/'+identity['group_key'])):
                if folder == target or folder.is_symlink():
                    continue
                rec = read_json(folder/'settings.json', None) or read_json(folder/'fallback.json', None)
                old = rec.get('identity', {}) if rec else {}
                if (old.get('schema') == 1 and old.get('source_key') == uid and old.get('group_key') == identity['group_key']
                        and old.get('body_keys') == identity['body_keys'] and isinstance(old.get('source_path'), str)
                        and folder.parent.name == source_location_key(old['source_path'])
                        and (uid == identity['source_key'] or old['source_path'] == identity['source_path'])):
                    candidates.append((folder, old))
        superseded = set()
        for folder, _ in candidates:
            for filename in ('settings.json','fallback.json'):
                rec = read_json(folder/filename, {})
                superseded.update(rec.get('relocation_chain', []))
        candidates = [r for r in candidates if str(r[0]) not in superseded]
        exact = [r for r in candidates if r[1]['source_path'] == identity['source_path']]
        missing = [r for r in candidates if not Path(r[1]['source_path']).exists()]
        candidates = exact or missing or candidates
        if not candidates:
            return
        snapshots = []
        for folder, old in candidates:
            values = {}
            for name in ('settings.json', 'fallback.json'):
                rec = read_json(folder/name, None)
                if rec is None:
                    continue
                if rec.get('identity') != old:
                    raise ValueError('Invalid legacy morphology group ownership; existing files retained')
                if name == 'settings.json' and not isinstance(rec.get('parameters'), dict):
                    raise ValueError('Invalid legacy group parameters')
                if name == 'fallback.json' and rec.get('body_key') not in identity['body_keys']:
                    raise ValueError('Invalid legacy fallback owner; Restore required')
                values[name] = dict(rec, identity=identity)
                if old['source_path'] == identity['source_path'] or not Path(old['source_path']).exists():
                    values[name]['relocation_chain'] = list(dict.fromkeys([*rec.get('relocation_chain', []), str(folder)]))
            snapshots.append(values)
        def effective(values):
            return (values.get('settings.json', {}).get('parameters'), values.get('fallback.json', {}).get('body_key'))
        if any(effective(v) != effective(snapshots[0]) for v in snapshots[1:]):
            raise ValueError('Conflicting prior morphology group settings or fallback; old records retained, no arbitrary migration')
        for name in ('fallback.json', 'settings.json'):
            if name in snapshots[0]:
                atomic_json(target/name, snapshots[0][name])
        print('[02J-I-G1] Linked morphology settings and output ownership recovered by UID.', flush=True)


def existing_cache_dir(mod):
    """Locate the established 067 instance without initializing or migrating it."""
    mod = Path(mod).resolve()
    if is_private(mod):
        raise ValueError('Production accepted context requires a production model')
    from wwmi_body_resources import scope_for_model
    prepared = scope_for_model(mod)
    scope = body_scope_record(prepared['source'], prepared['body'], source_uid=prepared.get('source_uid')) if prepared else None
    owner = Path(prepared['source']).resolve() if prepared else mod
    canonical = canonical_path(owner)
    identity = _body_storage_identity(scope) if scope else mod_identity(mod)
    uid = identity['uid']
    directory = CACHE_ROOT.resolve() / 'mods' / uid / 'instances' / hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]
    manifest = read_json(directory.parent.parent / 'identity.json', {})
    meta = read_json(directory / 'cache.json', {})
    if (manifest.get('manifest') != identity['manifest'] or meta.get('universal_mod_id') != uid
            or meta.get('canonical_path') != canonical or (scope is not None and meta.get('body_scope') != scope)):
        raise ValueError('Accepted body cache is missing or stale. Analyze explicitly in Wardrobe.')
    return directory


def mod_cache_dir(mod):
    """One persistent index/sidecar store for all production detector inputs.

    Conventional mods retain their verified content identity and existing
    instance paths. Prepared bodies use the original source + stable body key
    as their storage owner; their canonical workspace remains input-only.
    """
    mod = Path(mod).resolve()
    if is_private(mod):
        return mod
    from wwmi_body_resources import scope_for_model
    prepared = scope_for_model(mod)
    scope = body_scope_record(prepared['source'], prepared['body'], source_uid=prepared.get('source_uid')) if prepared else None
    if scope is not None and scope['body_key'] != prepared['body_key']:
        raise ValueError('Prepared body marker identity mismatch')
    owner = Path(prepared['source']).resolve() if prepared else mod
    root = CACHE_ROOT.resolve()
    canonical = canonical_path(owner)
    identity = _body_storage_identity(scope) if scope else mod_identity(mod)
    uid = identity['uid']
    instance_uid = hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]
    universal = root/'mods'/uid
    directory = universal/'instances'/instance_uid
    key = (str(root), uid, instance_uid)
    if key in _READY and (directory/'cache.json').is_file() and (root/'registry.json').is_file():
        return directory
    initialize()
    universal.mkdir(parents=True, exist_ok=True)
    with lock(universal/'.identity.lock'):
        manifest_path = universal/'identity.json'
        current = read_json(manifest_path, {})
        if current and current.get('manifest') != identity['manifest']:
            raise ValueError('Universal mod identity collision: ' + uid)
        if not current:
            atomic_json(manifest_path, {'uid': uid, 'manifest': identity['manifest'], 'created_at': now()})
        (universal/'instances').mkdir(exist_ok=True)
        # Only the matching legacy body scope can seed a prepared instance.
        # The generic physical-mod archive matcher requires original buffers,
        # and must never be asked to infer identity from canonical workspaces.
        if (directory/'cache.json').is_file():
            candidates = []
        elif scope:
            candidates = legacy_body_candidates(mod, scope) or _body_legacy_candidate(mod, canonical, scope)
        else:
            candidates = _archive_legacy(root, universal, uid, identity, canonical)
        directory.mkdir(parents=True, exist_ok=True)
        with lock(directory/'.mod.lock'):
            new_instance = not (directory/'cache.json').is_file()
            _initial_instance(universal, directory, identity, canonical, owner, candidates, body_scope=scope)
            meta = read_json(directory/'cache.json', {})
            if meta.get('universal_mod_id') != uid or meta.get('canonical_path') != canonical:
                raise ValueError('Cache instance identity mismatch: ' + str(directory))
            if scope is not None and meta.get('body_scope') != scope:
                raise ValueError('Cache body ownership mismatch: ' + str(directory))
            for name in ('original', 'buffers', 'context', 'temp'):
                (directory/name).mkdir(exist_ok=True)
            if meta.get('mod_uid') != uid or meta.get('instance_id') != instance_uid:
                meta.update(mod_uid=uid, instance_id=instance_uid)
                atomic_json(directory/'cache.json', meta)
            _merge_legacy(directory, meta)
            if not scope:
                # Root-level legacy JSON is not evidence for every sibling.
                # The input adapter already maps the proven root body roles.
                _migrate(mod, directory)
            try:
                _publish_shared_index(directory, read_json(directory/'cache.json', {}))
            except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
                print('[Shared Cache 064B] Existing instance retained; import deferred:', str(exc), flush=True)
        with lock(root/'.registry.lock'):
            registry = read_json(root/'registry.json', {})
            if scope:
                # Logical bodies are not independently installed mods.
                _register_body_scope(registry, scope, directory)
            else:
                identities = registry.setdefault('identities', {})
                entry = identities.setdefault(uid, {'manifest': identity['manifest'], 'created_at': now(), 'instances': {}})
                if entry.get('manifest') != identity['manifest']:
                    raise ValueError('Registry universal identity mismatch: ' + uid)
                entry.setdefault('instances', {})[instance_uid] = {'path': str(owner), 'canonical_path': canonical,
                                                                   'name': owner.name, 'last_seen': now()}
            atomic_json(root/'registry.json', registry)
        if scope:
            print('[02E] Body cache ready: '+owner.name+' — '+scope['ini'], flush=True)
            if candidates:
                print('[02E] Existing body settings, analysis and sidecars migrated; legacy cache retained.', flush=True)
            migrated = read_json(directory/'cache.json', {}).get('migration_02e')
            if new_instance and migrated:
                print('[Patch 02J-I-G1] UID-Based Cache Relocation completed | '+owner.name+' — '+scope['ini']+' | '+migrated['evidence'], flush=True)
        else:
            print('[Identity 064A] Universal Mod ID:', uid, '| originals:', identity['original_pair'], flush=True)
            print('[Patch 064A] Universal Mod Identity & Safe Migration completed.', flush=True)
            print('[Patch 064B] Shared Cache & Instance Management completed.', flush=True)
            print('[Patch 067] Consumer Contract Analysis & Context Cache completed.', flush=True)
            migrated = read_json(directory/'cache.json', {}).get('migration_064a')
            if new_instance and migrated and migrated.get('evidence') == 'relocated-universal-identity':
                print('[Patch 02J-I-G1] UID-Based Cache Relocation completed | '+owner.name, flush=True)
        _READY.add(key)
    return directory


def bind_direct_body(mod, body):
    """Record the same logical ownership on the existing conventional index.

    No key/payload rewriting, no second store, and no format-dependent detector
    or numerical context. A legacy direct fallback without a proven body does
    not receive invented ownership metadata.
    """
    if is_private(mod):
        return Path(mod).resolve()
    scope = body_scope_record(mod, body)
    directory = mod_cache_dir(mod)
    with lock(directory/'.mod.lock'):
        path = directory/'cache.json'
        meta = read_json(path, {})
        if meta.get('body_scope') != scope:
            meta['body_scope'] = scope
            atomic_json(path, meta)
    # Update only a locator, never copy or regenerate the direct analysis.
    root = CACHE_ROOT.resolve()
    with lock(root/'.registry.lock'):
        registry = read_json(root/'registry.json', {})
        if _register_body_scope(registry, scope, directory):
            atomic_json(root/'registry.json', registry)
    return directory



# 064B: shared immutable snapshots. The per-instance index remains the
# transactional writer used by 062. Only derived records cross instances;
# current settings, original files and installed buffers never do.
_SHARED_PUBLISHED = set()
_SHARED_EXPECTED = {}
_SHARED_SECTION_NAMES = ('detection', 'analysis', 'morphology_context', 'morphology_frame')

# 067 — The consumer contract is a REQUIRED DATA inventory, not a code hash.
# Extend these sets whenever a new mandatory Wardrobe or morphology input is
# introduced. Extend morphology_context._pack/_unpack at the same time for
# new numerical data. A changed meaning/layout of an existing value requires
# a schema change in the producing/consuming module, not a detector version bump.
# Optional diagnostic evidence and optional derived frames are not required to
# regenerate an already accepted Wardrobe/anatomy snapshot.
ANALYSIS_REQUIRED_FIELDS = frozenset((
    'parts', 'cfg', 'landmarks', 'natural', 'draw_meta', 'role_evidence',
    'ready', 'subparts', 'split_parents', 'full_body', 'ini', 'warnings',
    'height', 'stickman', 'skeleton_status',
))
CONTEXT_REQUIRED_FIELDS = frozenset((
    'names', 'draws', 'child_parent', 'skin', 'garments', 'frozen',
    'auto_frozen', 'morphology_refs', 'reference', 'height', 'landmarks',
    'natural', 'arm_note', 'stickman', 'anatomy_names', 'effective_anatomy',
    'virtual_subparts', 'profile', 'central_axis_available',
    'central_axis_stickman_complete', 'vertices',
))
CONTEXT_REQUIRED_ARRAYS = frozenset((
    'skin_v', 'skin_core', 'skin_tri', 'armw', 'central_axis',
))
REQUIRED_LANDMARKS = frozenset((
    'ankle', 'knee', 'crotch', 'apex', 'apex_y', 'waist', 'hip_half', 'hip_z', 'cy',
))
_CODE_PROVENANCE_067 = frozenset(('detectors_hash', 'classifier_hash', 'analysis_hash'))
# Key comparison at the storage boundary keeps the existing worker API and
# engine hash protocol intact. The record still retains its actual origin.
_CONTRACT_SECTIONS_067 = frozenset(('analysis', 'morphology_context', 'morphology_frame'))
_CONTEXT_CHECKS_067 = set()


def _contract_key(section, keys):
    if not isinstance(keys, dict):
        return None
    if section not in _CONTRACT_SECTIONS_067 or 'experiment_ini_hash' in keys:
        return dict(keys)
    # Keep EVERY other dependency, including new keys introduced in future.
    # Never discard actual input geometry, anatomy settings, or schema.
    return {k: v for k, v in keys.items()
            if k not in _CODE_PROVENANCE_067 and k != 'mod_path'}


def _compatible_record(section, record, expected, *, legacy_mesh_hash=None):
    keys = _shared_key(section, record)
    if keys is None:
        return False
    actual = _contract_key(section, keys)
    required = _contract_key(section, expected)
    if actual == required:
        return True
    # 02B: legacy identity is accepted only when the old content hash was
    # independently reproduced from the current source, never from a record.
    return (legacy_mesh_hash is not None and section in _CONTRACT_SECTIONS_067
            and 'experiment_ini_hash' not in expected
            and actual == dict(required, mesh_hash=legacy_mesh_hash))


def _require_fields(value, names, label):
    if not isinstance(value, dict):
        raise ValueError(label + ' is not a valid mapping')
    missing = sorted(set(names) - set(value))
    if missing:
        raise ValueError(label + ' missing required data: ' + ', '.join(missing))


def _validate_landmarks(value, label):
    import math
    _require_fields(value, REQUIRED_LANDMARKS, label)
    if any(isinstance(value[n], bool) or not isinstance(value[n], (float, int))
           or not math.isfinite(value[n]) for n in REQUIRED_LANDMARKS):
        raise ValueError(label + ' contains invalid numerical data')


def _validate_analysis_067(result, metadata):
    import math
    _require_fields(result, ANALYSIS_REQUIRED_FIELDS, 'Wardrobe/analysis')
    if result['ready'] is not True:
        raise ValueError('Analysis is not ready; incomplete anatomy is not a reusable result')
    for n in ('cfg', 'draw_meta', 'role_evidence', 'subparts', 'full_body'):
        if not isinstance(result[n], dict):
            raise ValueError('Invalid analysis field: ' + n)
    for n in ('parts', 'split_parents', 'warnings'):
        if not isinstance(result[n], list):
            raise ValueError('Invalid analysis field: ' + n)
    names = []
    for row in result['parts']:
        if not isinstance(row, (list, tuple)) or len(row) != 6 or row[1] not in ('skin', 'garment', 'frozen'):
            raise ValueError('Invalid Wardrobe part record')
        names.append(row[0])
        if not all(isinstance(v, (float, int)) and not isinstance(v, bool) and math.isfinite(v) for v in row[2:5]):
            raise ValueError('Invalid Wardrobe part measurements')
    if len(names) != len(set(names)) or set(names) != set(metadata) or not names:
        raise ValueError('Wardrobe part inventory differs from current geometry')
    if set(result['draw_meta']) != set(metadata):
        raise ValueError('Wardrobe draw metadata inventory differs')
    if not set(result['split_parents']) <= set(names):
        raise ValueError('Invalid virtual subpart parents')
    for parent in result['split_parents']:
        children = result['subparts'].get(parent)
        if not isinstance(children, list) or not children:
            raise ValueError('Missing split-part data: ' + parent)
        for child in children:
            _require_fields(child, ('id', 'role', 'anatomy', 'zmin', 'zmax', 'vertices'), 'Virtual subpart')
            if child['role'] not in ('skin', 'garment', 'frozen'):
                raise ValueError('Invalid virtual subpart role')
    _validate_landmarks(result['landmarks'], 'Analysis landmarks')
    _validate_landmarks(result['natural'], 'Analysis natural landmarks')
    if not isinstance(result['height'], (float, int)) or not math.isfinite(result['height']) or result['height'] <= 0:
        raise ValueError('Invalid analysis height')
    if not isinstance(result['stickman'], bool):
        raise ValueError('Invalid analysis Stickman state')
    _require_fields(result['cfg'], ('anatomy', 'virtual_subparts'), 'Analysis settings')
    if not isinstance(result['cfg']['anatomy'], list) or not isinstance(result['cfg']['virtual_subparts'], dict):
        raise ValueError('Invalid analysis anatomy inventory')
    return True


def _context_agrees_with_analysis(record, result):
    if result is None:
        return
    data = record['data']
    cfg = result['cfg']
    if (data['effective_anatomy'] != cfg['anatomy'] or
            data['virtual_subparts'] != cfg['virtual_subparts'] or
            data['landmarks'] != result['landmarks'] or
            data['natural'] != result['natural'] or
            data['height'] != result['height'] or
            data['stickman'] != result['stickman']):
        raise ValueError('Context measurements/anatomy do not belong to the cached Wardrobe')
    roles = {n: role for role, group in (('skin', 'skin'), ('garment', 'garments'), ('frozen', 'frozen'))
             for n in data[group]}
    if set(data['child_parent'].values()) != {row[0] for row in result['parts']}:
        raise ValueError('Context leaf inventory does not match Wardrobe')
    for row in result['parts']:
        parent, role = row[:2]
        if parent in result['split_parents']:
            for child in result['subparts'][parent]:
                if roles.get(child['id']) != child['role']:
                    raise ValueError('Context virtual subpart role differs: ' + child['id'])
        elif roles.get(parent) != role:
            raise ValueError('Context role differs: ' + parent)


def _validate_context_067(record, path, vertices, result=None):
    # Use the actual consumer decoder in addition to the explicit contract.
    # This catches new mandatory arrays/metadata, wrong types, index bounds,
    # shapes, non-finite data and semantic layout checks implemented there.
    import numpy as np
    from morphology_context import _unpack
    data = record.get('data')
    _require_fields(data, CONTEXT_REQUIRED_FIELDS, 'Numerical context')
    if data['profile'] != 'production':
        raise ValueError('Non-production context cannot satisfy production Analyze')
    if type(vertices) is not int or vertices <= 0 or data['vertices'] != vertices:
        raise ValueError('Context vertex count differs from original Position.buf')
    _validate_landmarks(data['landmarks'], 'Context landmarks')
    _validate_landmarks(data['natural'], 'Context natural landmarks')
    _context_agrees_with_analysis(record, result)
    if path.is_symlink() or not path.is_file() or path.stat().st_size != record['size']:
        raise ValueError('Context sidecar missing or invalid size')
    # Memoize only completed validation of a specific immutable payload +
    # metadata + file stamp. Any changed bytes/metadata invalidate this memo.
    stamp = _stamp(path)
    signature = (str(path.resolve()), stamp, record['sha256'], _digest(data), vertices,
                 tuple(sorted(CONTEXT_REQUIRED_FIELDS)), tuple(sorted(CONTEXT_REQUIRED_ARRAYS)), id(_unpack))
    if signature in _CONTEXT_CHECKS_067:
        return True
    if sha256(path) != record['sha256']:
        raise ValueError('Context sidecar SHA-256 mismatch')
    with np.load(path, allow_pickle=False) as z:
        missing = sorted(CONTEXT_REQUIRED_ARRAYS - set(z.files))
        if missing:
            raise ValueError('Numerical context missing required arrays: ' + ', '.join(missing))
        _unpack(data, z, vertices)
    if _stamp(path) != stamp:
        raise ValueError('Context sidecar changed during validation')
    if len(_CONTEXT_CHECKS_067) >= 256:
        _CONTEXT_CHECKS_067.clear()
    _CONTEXT_CHECKS_067.add(signature)
    return True


def _bind_context_067(record, expected):
    from copy import deepcopy
    if record.get('key') == expected:
        return record
    # This is an API compatibility binding only, NOT a claim that the old
    # snapshot was computed with the current detector. Keep actual origin.
    bound = deepcopy(record)
    bound.setdefault('compatibility_origin_key_067', deepcopy(record['key']))
    bound['key'] = dict(expected)
    bound['integrity'] = _context_integrity(bound)
    return bound


def _universal_directory(directory, meta=None):
    directory = Path(directory)
    if directory.parent.name != 'instances':
        return None
    universal = directory.parent.parent
    if len(universal.name) != 64 or any(c not in '0123456789abcdef' for c in universal.name):
        return None
    if universal.parent.resolve() != (CACHE_ROOT / 'mods').resolve():
        return None
    if meta is not None and meta.get('universal_mod_id') != universal.name:
        return None
    return universal


def _canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False, allow_nan=False).encode('utf-8')


def _wrapper_integrity(payload):
    # Exact detection_cache.digest([('payload', payload)]) protocol.
    return hashlib.sha256(_canonical_bytes('payload') + b'\0' +
                          _canonical_bytes(payload) + b'\0').hexdigest()


def _context_integrity(record):
    return _digest({k: v for k, v in record.items() if k != 'integrity'})


def _hex64(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _shared_key(section, record):
    """Validate the sealed record and return its original key protocol."""
    if not isinstance(record, dict):
        return None
    try:
        if section in ('analysis', 'detection'):
            payload = record.get('payload')
            from context_keys import ANALYSIS_SCHEMA as analysis_schema
            if record.get('schema') != analysis_schema or not isinstance(payload, dict):
                return None
            if record.get('integrity') != _wrapper_integrity(payload):
                return None
            if section == 'analysis':
                keys = payload.get('keys')
                if not isinstance(keys, dict) or not isinstance(payload.get('result'), dict):
                    return None
                keys = {k: v for k, v in keys.items() if k != 'mod_path'}
                if not all(_hex64(keys.get(k)) for k in ('mesh_hash', 'config_hash')):
                    return None
                return keys
            keys = {k: payload.get(k) for k in ('mesh_hash', 'detectors_hash')}
            if not all(_hex64(v) for v in keys.values()) or not isinstance(payload.get('parts'), dict):
                return None
            return keys
        if section in ('morphology_context', 'morphology_frame'):
            from morphology_context import SCHEMA as context_schema
            if record.get('schema') != context_schema or record.get('integrity') != _context_integrity(record):
                return None
            if not _hex64(record.get('sha256')) or not isinstance(record.get('size'), int) or record['size'] <= 0:
                return None
            rel = record.get('file')
            if section == 'morphology_frame':
                if rel != 'context/frame.npz' or not _hex64(record.get('parent_sha256')):
                    return None
            elif rel not in ('context/anatomy.npz', 'context/anatomy-' + record['sha256'] + '.npz'):
                return None
            keys = record.get('key')
            if not isinstance(keys, dict) or keys.get('schema') != context_schema:
                return None
            if not all(_hex64(keys.get(k)) for k in ('mesh_hash', 'settings_hash')):
                return None
            return keys
    except (ImportError, ValueError, TypeError, KeyError):
        return None
    return None


def _shared_bucket(universal, section, keys):
    stable = section in _CONTRACT_SECTIONS_067 and 'experiment_ini_hash' not in keys
    token = _digest(_contract_key(section, keys))
    return universal / 'shared_cache' / section / (('067-' if stable else '') + token)


def _record_stamp(section, record):
    if section in ('analysis', 'detection'):
        value = record.get('payload', {}).get('created_at', 0)
        try:
            return float(value)
        except (ValueError, TypeError):
            return 0.0
    try:
        return datetime.fromisoformat(record.get('created_at', '')).timestamp()
    except (ValueError, TypeError):
        return 0.0


def _publish_shared_record(universal, directory, section, record):
    keys = _shared_key(section, record)
    if keys is None or 'experiment_ini_hash' in keys:
        return False
    token = record['integrity']
    target = _shared_bucket(universal, section, keys) / (token + '.json')
    if target.is_file():
        return True
    # Immutable shared files; lock order is always instance -> shared. No
    # shared reader holds the shared lock while opening an instance lock.
    with lock(universal / 'shared_cache' / '.shared.lock'):
        if target.is_file():
            return True
        if section in ('morphology_context', 'morphology_frame'):
            source = directory / record['file']
            if not source.is_file() or source.is_symlink() or source.stat().st_size != record['size']:
                return False
            _copy_verified(source, universal / 'shared_cache' / 'payloads' / (record['sha256'] + '.npz'), record['sha256'])
        atomic_json(target, record)
    return True


def _publish_shared_index(directory, meta):
    universal = _universal_directory(directory, meta)
    if universal is None:
        return
    # The 064A half-original identity is deliberately isolated. It must not
    # be promoted to a shared identity or used to seed another instance.
    identity = read_json(universal / 'identity.json', {}).get('manifest', {})
    if 'incomplete_original_pair' in identity or identity.get('kind') == 'logical_body':
        # Logical scopes have no verified content peers. Do not create a
        # redundant immutable copy of their own numerical context.
        return
    for section in _SHARED_SECTION_NAMES:
        record = meta.get(section)
        if not isinstance(record, dict):
            continue
        token = record.get('integrity')
        if not _hex64(token):
            continue
        memo = (str(universal), section, token)
        if memo in _SHARED_PUBLISHED:
            continue
        if _publish_shared_record(universal, Path(directory), section, record):
            _SHARED_PUBLISHED.add(memo)


def _import_shared_peers(directory):
    """Lazy one-time import per instance revision; 064A data stays in place."""
    universal = _universal_directory(directory)
    if universal is None:
        return
    identity = read_json(universal / 'identity.json', {}).get('manifest', {})
    if identity.get('kind') == 'logical_body' or 'incomplete_original_pair' in identity:
        return
    for parent in ('instances', 'legacy'):
        for path in sorted((universal / parent).glob('*/cache.json')):
            if path.parent == directory or path.is_symlink() or path.parent.is_symlink():
                continue
            try:
                # Never hold the current instance lock while reading a peer.
                # A peer may publish simultaneously; atomic JSON is the commit.
                with lock(path.parent / '.mod.lock'):
                    stamp = _stamp(path)
                    memo = ('peer', str(path), stamp)
                    if memo in _SHARED_PUBLISHED:
                        continue
                    peer = read_json(path, {})
                    if parent == 'instances' and peer.get('universal_mod_id') != universal.name:
                        continue
                    if parent == 'legacy':
                        marker = read_json(path.parent / 'migration.json', {})
                        if marker.get('evidence') not in ('partial', 'full-current-path'):
                            continue
                    for section in _SHARED_SECTION_NAMES:
                        record = peer.get(section)
                        if not isinstance(record, dict):
                            continue
                        token = record.get('integrity')
                        if not _hex64(token):
                            continue
                        record_memo = (str(universal), section, token)
                        if record_memo not in _SHARED_PUBLISHED:
                            if _publish_shared_record(universal, path.parent, section, record):
                                _SHARED_PUBLISHED.add(record_memo)
                    _SHARED_PUBLISHED.add(memo)
            except (OSError, ValueError, TypeError, RuntimeError) as exc:
                print('[Shared Cache 064B] Peer retained; import skipped:', str(exc), flush=True)


def _shared_records(directory, section, keys, *, legacy=False):
    universal = _universal_directory(directory)
    if universal is None:
        return []
    identity = read_json(universal / 'identity.json', {}).get('manifest', {})
    if identity.get('kind') == 'logical_body' or 'incomplete_original_pair' in identity:
        return []
    bucket = _shared_bucket(universal, section, keys)
    if legacy:
        if section not in _CONTRACT_SECTIONS_067:
            return []
        # Old 064B buckets contain the exact detector/code hashes. Read them
        # only when normal candidates cannot satisfy the current contract.
        # Never purge or modify the old archive.
        paths = (p for p in bucket.parent.glob('*/*.json')
                 if _hex64(p.parent.name) and not p.parent.is_symlink())
    else:
        paths = bucket.glob('*.json')
    out = []
    for p in paths:
        if p.is_symlink():
            continue
        try:
            record = read_json(p, {})
            if p.stem == record.get('integrity') and _compatible_record(section, record, keys):
                out.append(record)
        except (OSError, ValueError, TypeError):
            continue
    out.sort(key=lambda r: _record_stamp(section, r), reverse=True)
    return out


def _candidate_records_067(directory, section, expected, local=None, cutoff=0, *, legacy_mesh_hash=None):
    # Prefer an accepted local result to any other copy's analysis. Never let
    # a newer detector on another instance silently replace valid Wardrobe.
    seen = set()
    def eligible(record):
        if not _compatible_record(section, record, expected, legacy_mesh_hash=legacy_mesh_hash):
            return False
        if cutoff and _record_stamp(section, record) <= cutoff:
            return False
        token = record['integrity']
        if token in seen:
            return False
        seen.add(token)
        return True
    if eligible(local):
        yield local
        # The same sealed sidecar record can have two physical payloads.
        # If the local bytes failed validation, still try the shared copy.
        if section in ('morphology_context', 'morphology_frame'):
            seen.discard(local['integrity'])
    variants = [expected]
    if legacy_mesh_hash is not None and legacy_mesh_hash != expected.get('mesh_hash'):
        variants.append(dict(expected, mesh_hash=legacy_mesh_hash))
    for variant in variants:
        for legacy in (False, True):
            for record in _shared_records(directory, section, variant, legacy=legacy):
                if eligible(record):
                    yield record


def _expected_shared(mod, cfg):
    """Use the production key builders, not a second detection algorithm.

    Reuse the expensive raw mesh digest inside this storage layer when the
    original content and semantic DrawIndexed inventory are unchanged.
    """
    import context_keys as dc
    from analysis_context import AnalysisOptions
    from source_versions import detection_keys
    from wwmi_ini import find_ini, parse_draws
    from context_config import DEFAULT_CFG, normalize_legacy_part_names
    from morphology_context import SCHEMA as context_schema, ANATOMICAL_SETTINGS
    from copy import deepcopy
    mod = Path(mod).resolve()
    options = AnalysisOptions()
    from wwmi_multibuffer import find_multibuffer_ini, analysis_inputs
    authored = find_multibuffer_ini(mod)
    if authored is not None:
        # Use the same authored geometry and settings key as the worker.
        # Code provenance is stripped only by the existing 067 contract.
        from morphology_context import normalized_key
        analysis = dc.analysis_key(mod, find_ini, cfg, authored_ini=authored,
                                   inputs=analysis_inputs(authored))
        context = normalized_key(mod, authored, cfg, options, geometry_hash=analysis['mesh_hash'])
        return str(authored), options, analysis, context
    ini = str(find_ini(str(mod)))
    signature = dc.ini_geometry_signature(ini)
    code = detection_keys(options.effective_detection_mode, options.debug)
    identity = mod_identity(mod)
    fingerprint = (identity['uid'], _digest(signature), _digest(code),
                   options.effective_detection_mode, bool(options.debug), options.analysis_profile)
    from wwmi_body_resources import scope_for_model
    scope = scope_for_model(mod)
    if scope is not None and scope['body'].get('virtual_activation'):
        fingerprint += (_digest(scope['body']['default_states']),)
    with _HASH_LOCK:
        base = _SHARED_EXPECTED.get(fingerprint)
    if base is None:
        base = dc.hashes(mod, ini, options)
        with _HASH_LOCK:
            _SHARED_EXPECTED[fingerprint] = dict(base)
    base = dict(base)
    analysis = dict(base, config_hash=dc.digest([('anatomy', dc.anatomy_settings(cfg))]), mod_path=str(mod))
    normalized = deepcopy(DEFAULT_CFG)
    normalized.update(deepcopy(cfg or {}))
    normalize_legacy_part_names(normalized, parse_draws(ini, {}, {}))
    anatomical = {k: normalized.get(k, {} if k in ('virtual_subparts', 'landmarks') else [])
                  for k in ANATOMICAL_SETTINGS}
    context = dict(schema=context_schema, **base, settings_hash=_digest(anatomical))
    return ini, options, analysis, context


def _rebind_analysis(record, expected, ini, *, legacy_mesh_hash=None):
    """Rebind only after input identity and required consumer data match.

    Wardrobe must never write to the source instance's INI or use stale line
    offsets/visibility flags. Historical console remains historical.
    """
    from copy import deepcopy
    from wwmi_ini import parse_draws
    from wwmi_ini import reconstruct
    keys = {k: v for k, v in expected.items() if k != 'mod_path'}
    if not _compatible_record('analysis', record, keys, legacy_mesh_hash=legacy_mesh_hash):
        return None
    candidate = deepcopy(record)
    payload = candidate['payload']
    result = payload['result']
    if not isinstance(payload.get('console'), str):
        raise ValueError('Missing analysis console payload')
    if result.get('multibuffer'):
        from wwmi_multibuffer import resource_report, analysis_inputs, geometry_signature, _input_stamps
        from wwmi_geometry import canonical_resource_layout, named_draws
        report = resource_report(Path(ini))
        layout = canonical_resource_layout(report)
        viewer = result['viewer_layout']  # packed JSON form
        origins = [[p, start, count] for p, _, start, count in layout]
        names = dict(named_draws(report))
        if ([(start, count) for _, start, count in viewer['origins']]
                != [(start, count) for _, start, count in origins]
                or viewer['size'] != sum(row[3] for row in layout)
                or set(viewer['faces']) != set(names)
                or set(result['draw_meta']) != set(names)
                or set(result['geometry_sources']) != set(names)):
            return None
        if any(result['draw_meta'][name].get('visible') != draw['visible']
               for name, draw in names.items()):
            return None
        _validate_analysis_067(result, result['draw_meta'])
        # Semantic identity includes ordered draws, original content, resource
        # layouts and skeleton/guard inputs. Rebind physical addresses only.
        # Never copy old absolute paths into a relocated instance's viewer.
        inputs = analysis_inputs(Path(ini), report=report)
        if geometry_signature(inputs) != expected['mesh_hash']:
            return None
        inis, buffers, mutable, _ = inputs
        viewer['origins'] = origins
        viewer['stamps'] = {str(p): list(stamp) if stamp is not None else None
                            for p, stamp in _input_stamps(inis | (buffers - mutable)).items()}
        result['geometry_sources'] = {name: [draw['source_file'], draw['source_line']]
                                      for name, draw in names.items()}
        result['ini'] = str(ini)
        if payload['keys'] != expected:
            payload.setdefault('compatibility_origin_keys_067', deepcopy(payload['keys']))
        payload['keys'] = dict(expected)
        candidate['integrity'] = _wrapper_integrity(payload)
        return candidate
    metadata = {}
    parse_draws(ini, {}, metadata)
    _validate_analysis_067(result, metadata)
    old_meta = result.get('draw_meta', {})
    if not isinstance(old_meta, dict) or set(metadata) != set(old_meta):
        return None
    # The geometry key ignores visibility and unrelated INI edits by design.
    # Refresh the cheap assembly resolver, but do not reclassify user roles.
    full_body = reconstruct(ini, metadata)
    old_body = result.get('full_body', {})
    if not isinstance(old_body, dict):
        return None
    # Guard/default changes affecting draws visible in both snapshots may
    # change ARF's reference assembly. Do not reuse such a full snapshot.
    common_visible = {n for n in metadata if metadata[n].get('visible', True) and old_meta[n].get('visible', True)}
    for field in ('active', 'uncertain'):
        if (set(old_body.get(field, [])) & common_visible) != (set(full_body.get(field, [])) & common_visible):
            return None
    result['ini'] = str(ini)
    result['draw_meta'] = metadata
    result['full_body'] = full_body
    if payload['keys'] != expected:
        payload.setdefault('compatibility_origin_keys_067', deepcopy(payload['keys']))
    payload['keys'] = dict(expected)
    candidate['integrity'] = _wrapper_integrity(payload)
    return candidate


def _verified_context_payload(universal, record):
    p = universal / 'shared_cache' / 'payloads' / (record['sha256'] + '.npz')
    try:
        if not p.is_file() or p.is_symlink() or p.stat().st_size != record['size'] or sha256(p) != record['sha256']:
            return None
        return p
    except OSError:
        return None


def _restore_context_payload_067(source, target, directory, checksum):
    """Restore a verified derived sidecar; preserve a damaged local copy."""
    if target.is_symlink():
        raise ValueError('Unsafe local context sidecar symlink')
    if not target.exists() or sha256(target) == checksum:
        _copy_verified(source, target, checksum)
        return
    previous = sha256(target)
    _copy_verified(target, directory / 'shared_previous' / previous / target.name, previous)
    fd, name = tempfile.mkstemp(prefix='.context-067-', suffix='.tmp', dir=target.parent)
    os.close(fd)
    staged = Path(name)
    staged.unlink()
    try:
        _copy_verified(source, staged, checksum)
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    print('[Context 067] Corrupt local sidecar archived; verified shared bytes restored.', flush=True)


def _restore_shared_context(directory, expected, *, force=False, vertices=None, analysis_result=None,
                            legacy_mesh_hash=None, migration=None):
    """Activate a validated consumer-compatible context for the current API.

    The local 062 writer remains transactional. Old code versions are kept as
    provenance. Check actual numerical data before a full Analyze HIT.
    Optional leg frames can be rebuilt without re-running part detection.
    """
    from copy import deepcopy
    import numpy as np
    from morphology_context import _read_frame
    universal = _universal_directory(directory)
    if universal is None or force:
        return False
    with lock(directory / '.mod.lock'):
        index_path = directory / 'cache.json'
        index = read_json(index_path, {})
        if migration is not None:
            previous, rebound, cfg = migration
            if index.get('analysis') != previous or index.get('settings', {}) != cfg:
                return False
        local = index.get('morphology_context')
        cutoff = index.get('shared_cache_invalidated', {})
        parent = None
        changed = False
        for record in _candidate_records_067(directory, 'morphology_context', expected,
                                              local, cutoff.get('morphology_context', 0),
                                              legacy_mesh_hash=legacy_mesh_hash):
            try:
                if record is local:
                    source = directory / record['file']
                else:
                    source = _verified_context_payload(universal, record)
                    if source is None:
                        raise ValueError('Shared context sidecar missing or corrupt')
                _validate_context_067(record, source, vertices, analysis_result)
                candidate = _bind_context_067(record, expected)
                if record is not local:
                    candidate = deepcopy(candidate)
                    candidate['file'] = 'context/anatomy-' + record['sha256'] + '.npz'
                    candidate['integrity'] = _context_integrity(candidate)
                    _restore_context_payload_067(source, directory / candidate['file'], directory, record['sha256'])
                    print('[Context 064B] Shared anatomy restored:', record['sha256'][:12], flush=True)
                if candidate != local:
                    index['morphology_context'] = candidate
                    # A frame remains eligible only for identical parent bytes.
                    if not isinstance(local, dict) or local.get('sha256') != candidate['sha256']:
                        index.pop('morphology_frame', None)
                    changed = True
                parent = candidate
                if record.get('key') != expected:
                    print('[Context 067] CONTRACT HIT: required anatomy data present; detector/code revision ignored.', flush=True)
                break
            except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError, RuntimeError, IndexError, OverflowError, zipfile.BadZipFile) as exc:
                print('[Context 067] Candidate rejected:', str(exc), flush=True)
                continue
        if parent is None:
            print('[Context 067] CONTRACT MISS: required compatible numerical data unavailable.', flush=True)
            return False
        frame = index.get('morphology_frame')
        local_frame = directory / 'context' / 'frame.npz'
        staged = rollback = None
        installed = False
        frame_selected = False
        try:
            for record in _candidate_records_067(directory, 'morphology_frame', expected,
                                                  frame, cutoff.get('morphology_frame', 0),
                                                  legacy_mesh_hash=legacy_mesh_hash):
                if record.get('parent_sha256') != parent['sha256']:
                    continue
                try:
                    source = local_frame if record is frame else _verified_context_payload(universal, record)
                    if source is None or source.is_symlink() or not source.is_file() or source.stat().st_size != record['size'] or sha256(source) != record['sha256']:
                        raise ValueError('Frame sidecar missing or corrupt')
                    with np.load(source, allow_pickle=False) as z:
                        _read_frame(record['groups'], z)
                except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError, RuntimeError, IndexError, OverflowError, zipfile.BadZipFile) as exc:
                    print('[Context 067] Optional frame rejected:', str(exc), flush=True)
                    continue
                bound = _bind_context_067(record, expected)
                if record is not frame:
                    if local_frame.is_file():
                        checksum = sha256(local_frame)
                        rollback = directory / 'shared_previous' / checksum / 'frame.npz'
                        _copy_verified(local_frame, rollback, checksum)
                    fd, name = tempfile.mkstemp(prefix='.frame-067-', suffix='.tmp', dir=local_frame.parent)
                    os.close(fd)
                    staged = Path(name)
                    staged.unlink()
                    _copy_verified(source, staged, record['sha256'])
                    os.replace(staged, local_frame)
                    installed = True
                    print('[Context 064B] Shared leg frame restored:', record['sha256'][:12], flush=True)
                if bound != frame:
                    index['morphology_frame'] = bound
                    changed = True
                if record.get('key') != expected:
                    print('[Context 067] FRAME CONTRACT HIT: existing axes and roots retained.', flush=True)
                frame_selected = True
                break
            if not frame_selected and frame is not None:
                index.pop('morphology_frame', None)
                changed = True
                print('[Context 067] Optional frame unavailable; will be rebuilt by morphology only.', flush=True)
            if migration is not None:
                index['analysis'] = rebound
                changed = True
            if changed:
                atomic_json(index_path, index)
            if migration is not None:
                print('[Cache 02B] Semantic identity migrated; existing numerical context retained.', flush=True)
        except BaseException:
            if installed:
                if rollback is not None:
                    fd, name = tempfile.mkstemp(prefix='.frame-rollback-', suffix='.tmp', dir=local_frame.parent)
                    os.close(fd)
                    tmp = Path(name)
                    try:
                        shutil.copyfile(rollback, tmp)
                        os.replace(tmp, local_frame)
                    finally:
                        tmp.unlink(missing_ok=True)
                else:
                    local_frame.unlink(missing_ok=True)
            raise
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
        return True


def _read_shared_section(mod, directory, section, local, cfg, invalidated=None):
    universal = _universal_directory(directory)
    if universal is None:
        return local
    try:
        identity = read_json(universal / 'identity.json', {}).get('manifest', {})
        scoped = identity.get('kind') == 'logical_body'
        if 'incomplete_original_pair' in identity:
            # Do not activate unverified cross-version/peer records for half
            # original pairs. Normal analysis owns the recovery decision.
            return {} if section == 'analysis' else local
        ini, options, expected, context = _expected_shared(mod, cfg)
        keys = ({k: v for k, v in expected.items() if k != 'mod_path'} if section == 'analysis'
                else {k: expected[k] for k in ('mesh_hash', 'detectors_hash')})
        _import_shared_peers(directory)
        cutoff = (invalidated or {}).get(section, 0)
        if section == 'analysis':
            if scoped and isinstance(local, dict):
                payload = local.get('payload', {})
                result = payload.get('result', {})
                if (result.get('ready') is False and not cutoff
                        and _compatible_record('analysis', local, keys)):
                    # Incomplete Wardrobe snapshots may be retained across
                    # code-only changes if their exact input assembly matches.
                    # This is not acceptance of a numerical morphology context.
                    from wwmi_body_resources import validate_result
                    from wwmi_ini import parse_draws
                    from wwmi_ini import reconstruct
                    from copy import deepcopy
                    if local.get('integrity') == _wrapper_integrity(payload):
                        rebound = deepcopy(local)
                        res = rebound['payload']['result']
                        validate_result(mod, res)
                        metadata = {}; parse_draws(ini, {}, metadata)
                        assembly = reconstruct(ini, metadata)
                        if res.get('draw_meta') == metadata and res.get('full_body') == assembly:
                            record = rebound['payload']
                            if record['keys'] != expected:
                                record.setdefault('compatibility_origin_keys_067', deepcopy(record['keys']))
                                record['keys'] = dict(expected)
                                rebound['integrity'] = _wrapper_integrity(record)
                            return rebound
            from wwmi_multibuffer import (find_multibuffer_ini, resource_report,
                                          analysis_inputs, legacy_geometry_signature)
            authored = find_multibuffer_ini(mod, preferred=ini)
            legacy_mesh_hash = None
            if authored is not None:
                from wwmi_geometry import canonical_vertex_count
                report = resource_report(authored)
                vertices = canonical_vertex_count(report)
                # Avoid even the old full-file hash on normal warm hits.
                if not report['namespace_conflicts'] and not _compatible_record('analysis', local, keys):
                    inputs = analysis_inputs(authored, report=report)
                    # The 02A hash covered only declared .buf files. Do not
                    # migrate a source if the new adapter covers extra streams
                    # for which the old hash could not prove content identity.
                    if all(p.suffix.casefold() == '.buf' for p in inputs[1]):
                        legacy_mesh_hash = legacy_geometry_signature(inputs)
            else:
                mesh = Path(mod) / 'Meshes'
                pos = mesh / 'Position.buf.orig'
                if not pos.is_file():
                    pos = mesh / 'Position.buf'
                size = pos.stat().st_size
                if size <= 0 or size % 12:
                    raise ValueError('Invalid original Position.buf layout')
                vertices = size//12
            for record in _candidate_records_067(directory, section, keys, local, cutoff,
                                                 legacy_mesh_hash=legacy_mesh_hash):
                try:
                    migrated = record['payload']['keys']['mesh_hash'] != expected['mesh_hash']
                    rebound = _rebind_analysis(record, expected, ini, legacy_mesh_hash=legacy_mesh_hash)
                    if rebound is None:
                        raise ValueError('Current draw inventory or active assembly differs')
                    if not _restore_shared_context(directory, context, vertices=vertices,
                                                   analysis_result=rebound['payload']['result'],
                                                   legacy_mesh_hash=legacy_mesh_hash,
                                                   migration=(local, rebound, cfg) if migrated else None):
                        raise ValueError('Required numerical context unavailable')
                except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError, RuntimeError, IndexError, OverflowError, zipfile.BadZipFile) as exc:
                    print('[Cache 067] Candidate rejected:', str(exc), flush=True)
                    continue
                old_keys = record['payload']['keys']
                changed = sorted(k for k in _CODE_PROVENANCE_067 if old_keys.get(k) != expected.get(k))
                print('[Cache 067] CONTRACT HIT — Wardrobe and required morphology data verified; accepted analysis retained.', flush=True)
                if changed:
                    print('[Cache 067] Ignored detector/code changes:', ', '.join(changed), flush=True)
                if record is not local or old_keys.get('mod_path') != expected['mod_path']:
                    print('[Cache 064B] SHARED FULL HIT — universal identity and data contract match.', flush=True)
                return rebound
            # Never fall through to a legacy exact-key hit after a contract
            # failure. diagnose() must rebuild, preserving accepted Wardrobe.
            if local and not _compatible_record(section, local, keys):
                old_keys = (local.get('payload') or {}).get('keys', {})
                differences = sorted(k for k in set(_contract_key(section, old_keys) or {}) | set(_contract_key(section, keys) or {})
                                     if (_contract_key(section, old_keys) or {}).get(k) != (_contract_key(section, keys) or {}).get(k))
                if differences:
                    print('[Cache 067] Input dependencies changed:', ', '.join(differences), flush=True)
            print('[Cache 067] CONTRACT MISS — missing, incompatible, invalid or explicitly invalidated required data.', flush=True)
            return {}
        # Raw detector evidence is only used when a genuine analysis is needed.
        # Keep its exact classifier/detector keys: a Force Analyze or experiment
        # must be able to evaluate the current detection algorithms faithfully.
        for record in _candidate_records_067(directory, section, keys, local, cutoff):
            if options.effective_detection_mode == 'fast' and record['payload'].get('classifier_hash') != expected['classifier_hash']:
                continue
            if record is not local:
                print('[Cache 064B] SHARED DETECTION HIT — universal identity and detector key match.', flush=True)
            return record
        # Respect explicit invalidation even if a raw local record survived.
        if cutoff:
            return {}
        return local
    except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, IndexError) as exc:
        print('[Shared Cache 067] Lookup unavailable:', str(exc), flush=True)
        return {} if section == 'analysis' else local

def cache_path(mod, name):
    """Legacy filesystem paths are supported ONLY for private snapshots."""
    if name not in MOD_JSON: raise ValueError('Unknown Thicc Tool JSON: ' + str(name))
    if not is_private(mod): raise ValueError('Use read_section/write_section for production cache')
    return Path(mod).resolve() / name


def read_section(mod, name, default=None, *, shared=True):
    section = SECTIONS[name]
    if is_private(mod): return read_json(cache_path(mod, name), default)
    directory = mod_cache_dir(mod)
    with lock(directory/'.mod.lock'):
        meta = read_json(directory/'cache.json', {})
        value = meta.get(section, default)
        if value is not None and not isinstance(value, dict):
            raise ValueError('Invalid cache section: ' + section)
        cfg = meta.get('settings', {})
        invalidated = meta.get('shared_cache_invalidated', {})
    if shared and section in ('analysis', 'detection'):
        return _read_shared_section(mod, directory, section, value, cfg, invalidated)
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
            if value is None:
                meta.pop(section, None)
                if section in _SHARED_SECTION_NAMES:
                    meta.setdefault('shared_cache_invalidated', {})[section] = time.time()
            else:
                meta[section] = value
        if invalidate_morphology_context:
            meta.pop('morphology_context',None)
            meta.pop('morphology_frame',None)
            invalidated = meta.setdefault('shared_cache_invalidated', {})
            invalidated['morphology_context'] = invalidated['morphology_frame'] = time.time()
        atomic_json(path, meta)
        if invalidate_morphology_context:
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


def _known_baseline_mismatch(mod):
    """Preserve 049A's protection after moving to content-based storage.

    If this path previously held the same indexed/skinned structure with a
    different protected original pair, missing .orig files are ambiguous.
    A new identity must not silently treat a known modified pair as pristine.
    """
    mesh = Path(mod)/'Meshes'
    if any((mesh/(n+'.orig')).is_file() for n in ORIGINAL_FILES):
        return False
    identity = mod_identity(mod)
    records = identity['manifest']['buffers']
    current = {n: records[n.casefold()] for n in ORIGINAL_FILES}
    structure = {n: records.get(n.casefold()) for n in STRUCTURE_FILES}
    canonical = canonical_path(mod)
    instance = hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]
    root = CACHE_ROOT
    paths = [root/'mods'/instance/'cache.json']
    registry = read_json(root/'registry.json', {})
    for uid, entry in registry.get('identities', {}).items():
        if uid == identity['uid'] or not isinstance(entry, dict):
            continue
        if instance in entry.get('instances', {}):
            paths.append(root/'mods'/uid/'instances'/instance/'cache.json')
    matched = False
    for path in paths:
        try:
            data = read_json(path, {})
        except (OSError, ValueError):
            continue
        revisions = data.get('original_revisions', {})
        if not isinstance(revisions, dict):
            continue
        for rev in revisions.values():
            if not isinstance(rev, dict):
                continue
            files, previous_structure = rev.get('files'), rev.get('structure')
            if not isinstance(files, dict) or not isinstance(previous_structure, dict):
                continue
            if not all(n in files for n in ORIGINAL_FILES):
                continue
            if all(previous_structure.get(n) == structure[n] for n in STRUCTURE_FILES):
                if files == current:
                    return False
                matched = True
    return matched


def backup_originals(mod, *, required=False):
    """Create a protected Position/Vector pair once per source revision.

    With no .orig files, a first-seen pair is only a baseline candidate, not
    proven pristine. A known baseline mismatch without .orig blocks Apply.
    Do not create, repair or restore .orig files here.
    """
    mod = Path(mod).resolve()
    if is_private(mod):
        return None
    from wwmi_body_resources import scope_for_model
    if scope_for_model(mod) is not None:
        if required:
            raise ValueError('Physical morphology export for prepared bodies is not enabled yet.')
        return None
    directory = mod_cache_dir(mod)
    mesh = mod / 'Meshes'
    if _known_baseline_mismatch(mod):
        reason = 'Known original geometry differs and .orig is absent; original backup not created.'
        print('[Cache 064A] '+reason, flush=True)
        if required:
            raise ValueError(reason)
        return None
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
        structure = {n: _file_record(mesh / n) for n in STRUCTURE_FILES if (mesh / n).is_file()}
        revision = hashlib.sha256(json.dumps([records, structure], sort_keys=True).encode('utf-8')).hexdigest()
        if revision not in revisions and revisions and not all(flags):
            return unavailable('Current buffers differ from a protected original revision and .orig is absent; automatic recovery is not implemented.')
        target = directory / 'original' / revision
        if revision in revisions:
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
