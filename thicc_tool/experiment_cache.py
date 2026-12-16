"""060: opt-in persistent storage for private experiment snapshots only.

The source path identifies a model, never a writable destination. The caller
owns the temporary snapshot and chooses the analysis options. No production
settings, history, backups or numerical context are written here.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import hashlib
import json
import os
import cache_storage as storage

PROTOCOL = 1
_ACTIVE = ContextVar('thicc_experiment_cache_060', default=None)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def active(mod):
    state = _ACTIVE.get()
    return bool(state is not None and storage.is_private(mod) and
                Path(mod).resolve() == state['snapshot'])


@contextmanager
def activate(mod, source=None):
    """Explicit opt-in. Legacy scripts and production remain unchanged."""
    snapshot = Path(mod).resolve()
    if not storage.is_private(snapshot):
        raise ValueError('Experiment cache requires a private model snapshot')
    source = source or storage.read_json(snapshot/'.thicc-experiment-origin.json',{}).get('source') or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD')
    if not source:
        raise ValueError('Experiment source identity is missing')
    source = storage.canonical_path(source)
    if source == storage.canonical_path(snapshot):
        raise ValueError('Experiment source must not be the disposable snapshot')
    state = {'snapshot': snapshot, 'source': source,
             'uid': storage.source_scope_key(source if Path(source).is_dir() else snapshot)}
    token = _ACTIVE.set(state)
    try:
        yield state['uid']
    finally:
        _ACTIVE.reset(token)


def identity(mod):
    return _ACTIVE.get()['uid'] if active(mod) else str(mod)


def directory(mod, expected, kind):
    """Separate exact keys for detector evidence, full analysis and context.

    The full INI digest also protects branch/exclusivity evidence; it is
    intentionally stricter than the production visibility policy.
    """
    if not active(mod):
        raise ValueError('No active private experiment cache')
    if kind not in ('detection', 'analysis', 'context') or not isinstance(expected, dict):
        raise ValueError('Invalid experimental cache key')
    # Include the exact INI digest calculated with the other analysis inputs.
    # Do not recompute it here: a write must refer to the original key.
    if 'experiment_ini_hash' not in expected:
        raise ValueError('Experimental key missing INI identity')
    state = _ACTIVE.get()
    signature = _digest({'protocol': PROTOCOL, 'kind': kind, 'key': expected})
    path = storage.CACHE_ROOT / 'experiments' / state['uid'] / signature
    path.mkdir(parents=True, exist_ok=True)
    return path


def read(mod, name, expected):
    kind = {'thicc_detection_cache.json':'detection', 'thicc_analysis_cache.json':'analysis'}[name]
    path = directory(mod, expected, kind)
    with storage.lock(path/'.mod.lock'):
        result=storage.read_json(path/(kind+'.json'), {})
    if result: print('[Cache 060] Experiment %s record found: %s'%(kind,path.name[:12]),flush=True)
    return result


def write(mod, name, expected, wrapper):
    kind = {'thicc_detection_cache.json':'detection', 'thicc_analysis_cache.json':'analysis'}[name]
    path = directory(mod, expected, kind)
    with storage.lock(path/'.mod.lock'):
        storage.atomic_json(path/(kind+'.json'), wrapper)
    print('[Cache 060] Experiment %s saved: %s'%(kind,path.name[:12]),flush=True)


def context_directory(mod, expected):
    path = directory(mod, expected, 'context')
    (path/'context').mkdir(exist_ok=True)
    return path
