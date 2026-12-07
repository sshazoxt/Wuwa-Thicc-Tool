"""Install a verified set of WWMI buffers with per-resource backups and rollback."""
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import Path
import tempfile


PAIR_FILES = ('Position.buf', 'Vector.buf')


def input_stamps(paths):
    """Physical source snapshot shared by both resource layouts."""
    stamps = {}
    for path in paths:
        try:
            st = path.stat()
        except FileNotFoundError:
            stamps[path] = None
        else:
            stamps[path] = (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)
    return stamps


def validate_generation_layout(mod, source, records):
    """Check the canonical result against independently resolved source sizes."""
    if 'vertex_count' in source:
        n = source['vertex_count']
        if type(n) is not int or n <= 0:
            raise ValueError('Invalid canonical vertex count')
        if records[PAIR_FILES[0]]['size'] != n * 12 or records[PAIR_FILES[1]]['size'] != n * 8:
            raise ValueError('Cached canonical output layout differs')
        return
    mesh = Path(mod) / 'Meshes'
    if any((mesh / name).is_symlink() or (mesh / name).stat().st_size != records[name]['size']
           for name in PAIR_FILES):
        raise ValueError('Current buffer layout differs; cached Apply/Preview blocked')


def install_pair(mesh, data, records, source_valid):
    """Install a conventional pair through the same physical transaction."""
    mesh = Path(mesh).resolve()
    for name in PAIR_FILES:
        payload = data[name]
        if {'size': len(payload), 'sha256': sha256(payload).hexdigest()} != records[name]:
            raise ValueError('Generated buffer differs from manifest: ' + name)
    outputs = {mesh / name: data[name] for name in PAIR_FILES}
    paths = set(outputs) | {Path(str(path) + '.orig') for path in outputs}
    return bool(install(outputs, input_stamps(paths), input_stamps, boundary=mesh,
                        verify_settings=source_valid, ensure_backups=False))


def install_generation(mod, source, data, records, source_valid):
    """Translate canonical bytes to physical files only at the I/O boundary."""
    validate_generation_layout(mod, source, records)
    if 'resource_layout' not in source:
        return install_pair(Path(mod) / 'Meshes', data, records, source_valid)
    from wwmi_multibuffer import _mod_boundary
    from time import perf_counter

    started = perf_counter()
    for name in PAIR_FILES:
        payload = data[name]
        if {'size': len(payload), 'sha256': sha256(payload).hexdigest()} != records[name]:
            raise ValueError('Generated buffer differs from manifest: ' + name)
    ini = Path(source['ini'])
    physical = split_generation(source['physical_layout'], data, source['vertex_count'])
    # The normal dependency check compares this entire manifest before reuse.
    # The transaction rechecks it via source_valid, and checks file stamps
    # before and after writing. No resource resolver runs in this I/O layer.
    inputs = {Path(p) for p in source['input_files']}
    if not set(physical) <= inputs:
        raise ValueError('Physical output is missing from source dependencies')
    stamps = input_stamps(inputs | {Path(str(p) + '.orig') for p in physical})
    prepared = perf_counter()
    changed = install(physical, stamps, input_stamps, boundary=_mod_boundary(ini),
                      verify_settings=source_valid)
    print(f'[Resource I/O] Apply mapping {prepared-started:.3f}s | installation {perf_counter()-prepared:.3f}s', flush=True)
    return bool(changed)


def split_generation(layout, data, vertex_count):
    """Slice verified canonical bytes using the source manifest, no geometry load."""
    result = {}
    offset = 0
    for position, vector, start, count in layout:
        if start != offset or type(count) is not int or count <= 0:
            raise ValueError('Invalid canonical resource interval')
        for name, path, stride in zip(PAIR_FILES, (position, vector), (12, 8)):
            path = Path(path)
            payload = data[name][start*stride:(start+count)*stride]
            if len(payload) != count*stride:
                raise ValueError('Incomplete canonical output interval')
            if path in result and result[path] != payload:
                raise ValueError('Conflicting outputs for shared resource: ' + str(path))
            result[path] = payload
        offset += count
    if offset != vertex_count or any(len(data[n]) != vertex_count*s for n,s in zip(PAIR_FILES,(12,8))):
        raise ValueError('Canonical output does not cover source layout')
    return result


def _stage(path, payload):
    fd, name = tempfile.mkstemp(prefix=f'.thicc-{path.name}-', suffix='.tmp', dir=path.parent)
    staged = Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        return staged
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def install(outputs, stamps, stamp_files, *, boundary, restore=False, verify_settings=None,
            ensure_backups=True):
    from cache_storage import CACHE_ROOT, lock

    paths = sorted(outputs, key=lambda p: os.path.normcase(str(p)))
    if not paths:
        raise ValueError('No physical buffers resolved.')
    with ExitStack() as locks:
        for path in paths:
            if not path.is_relative_to(boundary) or path.is_symlink():
                raise ValueError('Cannot write a buffer outside the mod: ' + str(path))
            key = sha256(os.fsencode(os.path.normcase(str(path)))).hexdigest()
            locks.enter_context(lock(CACHE_ROOT / 'resource_locks' / (key + '.lock')))
        if stamp_files(stamps) != stamps or (verify_settings and not verify_settings()):
            raise ValueError('Mod resources or settings changed. Run the operation again.')

        backups = {path: Path(str(path) + '.orig') for path in paths}
        old = {}
        desired = {}
        for path in paths:
            original = backups[path]
            if original.is_symlink():
                raise ValueError('Cannot use a symbolic link as an original backup: ' + str(original))
            old[path] = path.read_bytes()
            if original.exists() and original.stat().st_size != len(old[path]):
                raise ValueError('Original backup size differs: ' + str(original))
            if restore and not original.is_file():
                raise ValueError('Original backup missing: ' + str(original))
            if restore:
                desired[path] = original.read_bytes()
            else:
                payload = outputs[path]
                desired[path] = payload if isinstance(payload, bytes) else payload.tobytes()
            if len(desired[path]) != len(old[path]):
                raise ValueError('Output buffer size differs: ' + str(path))

        staged, rollback = {}, {}
        replaced = []
        preserve = set()
        try:
            for path in paths:
                if old[path] != desired[path]:
                    staged[path] = _stage(path, desired[path])
                    rollback[path] = _stage(path, old[path])
                    if staged[path].read_bytes() != desired[path] or rollback[path].read_bytes() != old[path]:
                        raise OSError('Staged buffer verification failed: ' + str(path))
            if stamp_files(stamps) != stamps or (verify_settings and not verify_settings()):
                raise ValueError('Mod resources or settings changed while staging.')
            expected = dict(stamps)
            if not restore and ensure_backups:
                for path, original in backups.items():
                    if not original.exists():
                        # A completed stage is linked exclusively, preserving
                        # any .orig created by another process in the meantime.
                        backup_stage = _stage(original, old[path])
                        try:
                            os.link(backup_stage, original)
                        finally:
                            backup_stage.unlink(missing_ok=True)
                        expected.update(stamp_files([original]))
            if stamp_files(expected) != expected:
                raise ValueError('Mod resources changed before installation.')
            for path, source in staged.items():
                os.replace(source, path)
                replaced.append(path)
            if any(path.read_bytes() != desired[path] for path in paths):
                raise OSError('Installed buffers failed verification.')
            unchanged = {path: stamp for path, stamp in expected.items() if path not in replaced}
            if stamp_files(unchanged) != unchanged or (verify_settings and not verify_settings()):
                raise ValueError('Source resources or settings changed during installation.')
            return len(replaced)
        except BaseException:
            for path in reversed(replaced):
                try:
                    os.replace(rollback[path], path)
                except OSError:
                    preserve.add(rollback[path])
            if preserve:
                raise RuntimeError('Buffer rollback failed. Recovery files: ' +
                                   ', '.join(str(p) for p in sorted(preserve)))
            raise
        finally:
            for path in (*staged.values(), *rollback.values()):
                if path not in preserve:
                    path.unlink(missing_ok=True)
