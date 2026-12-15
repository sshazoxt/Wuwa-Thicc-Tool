"""Read-only consumer of the existing 067 accepted analysis/context contract.

No producer, peer import, repair, publication, preparation or detector call.
A shared accepted analysis may be read when its matching numerical context is
already active locally. Activation/recovery belongs to explicit Analyze.
"""
from pathlib import Path
import zipfile
import cache_storage as storage
from wwmi_body_resources import validate_result


def read_settings(model):
    directory = storage.existing_cache_dir(model)
    with storage.lock(directory / '.mod.lock'):
        return storage.read_json(directory / 'cache.json', {}).get('settings', {}) or {}


def read_accepted(model, cfg):
    """Validate existing data and return a transient rebound snapshot, or {}.

    Uses the same 067 input and numerical validators as Analyze, without
    allowing the read to repair/activate a different anatomical context.
    """
    try:
        directory = storage.existing_cache_dir(model)
        ini, options, expected, context_key = storage._expected_shared(model, cfg)
        from wwmi_multibuffer import find_multibuffer_ini, resource_report
        authored = find_multibuffer_ini(model, preferred=ini)
        if authored is not None:
            from wwmi_geometry import canonical_vertex_count
            vertices = canonical_vertex_count(resource_report(authored))
        else:
            pos = Path(model) / 'Meshes' / 'Position.buf.orig'
            if not pos.is_file():
                pos = pos.with_name('Position.buf')
            size = pos.stat().st_size
            if size <= 0 or size % 12:
                return {}
            vertices = size // 12
        with storage.lock(directory / '.mod.lock'):
            index = storage.read_json(directory / 'cache.json', {})
            from context_keys import anatomy_settings
            if anatomy_settings(index.get('settings', {}) or {}) != anatomy_settings(cfg):
                return {}
            invalidated = index.get('shared_cache_invalidated', {})
            parent = index.get('morphology_context')
            if not storage._compatible_record('morphology_context', parent, context_key):
                return {}
            cutoff = invalidated.get('morphology_context', 0)
            if cutoff and storage._record_stamp('morphology_context', parent) <= cutoff:
                return {}
            path = directory / parent['file']
            for record in storage._candidate_records_067(directory, 'analysis', expected,
                    index.get('analysis'), invalidated.get('analysis', 0)):
                try:
                    rebound = storage._rebind_analysis(record, expected, ini)
                    if rebound is None:
                        continue
                    payload = rebound['payload']
                    result = payload['result']
                    validate_result(model, result)
                    storage._validate_context_067(parent, path, vertices, result)
                    print('[02J-I-B] Accepted context HIT | read only | no anatomy reconstruction.', flush=True)
                    return payload
                except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError,
                        RuntimeError, IndexError, OverflowError, zipfile.BadZipFile):
                    continue
    except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError,
            RuntimeError, IndexError, OverflowError, zipfile.BadZipFile, SystemExit):
        pass
    return {}
