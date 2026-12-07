"""Install a verified set of WWMI buffers with per-resource backups and rollback."""
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import Path
import tempfile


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


def install(outputs, stamps, stamp_files, *, boundary, restore=False, verify_settings=None):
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
            desired[path] = original.read_bytes() if restore else outputs[path].tobytes()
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
            if stamp_files(stamps) != stamps or (verify_settings and not verify_settings()):
                raise ValueError('Mod resources or settings changed while staging.')
            expected = dict(stamps)
            if not restore:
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
            if stamp_files(unchanged) != unchanged:
                raise ValueError('Source resources changed during installation.')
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
