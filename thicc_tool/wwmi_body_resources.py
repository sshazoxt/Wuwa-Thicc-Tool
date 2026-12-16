"""Neutral identity, source validation and physical reads of prepared bodies."""
from pathlib import Path
import re
import numpy as np
import cache_storage as storage
from wwmi_body_discovery import iter_ini_files
from wwmi_buffer_install import input_stamps

MARKER = '.thicc-body-input.json'
SCHEMA = 1
HEX = re.compile(r'[0-9a-f]{64}\Z')


def source_key(root):
    return storage.source_scope_key(root)


def source_directory(root):
    return storage.CACHE_ROOT.resolve() / 'body_sources' / storage.source_location_key(root)


def body_directory(root, key):
    if not isinstance(key, str) or not HEX.fullmatch(key):
        raise ValueError('Invalid body key')
    return source_directory(root) / 'bodies' / key


def scope_for_model(model):
    """Recognize only our controlled cache input, never a marker in a game mod."""
    model = Path(model).resolve()
    base = storage.CACHE_ROOT.resolve() / 'body_sources'
    if not model.is_relative_to(base):
        return None
    rel = model.relative_to(base).parts
    if len(rel) != 4 or rel[1] != 'bodies' or rel[3] != 'model':
        raise ValueError('Unexpected path inside body input storage')
    meta = storage.read_json(model / MARKER, {})
    if (meta.get('schema') != SCHEMA or meta.get('body_key') != rel[2]
            or not HEX.fullmatch(rel[2]) or not isinstance(meta.get('source'), str)
            or storage.source_location_key(meta['source']) != rel[0]
            or ('source_uid' in meta and not storage._hex64(meta['source_uid']))
            or not isinstance(meta.get('body'), dict)
            or meta['body'].get('body_key') != rel[2]
            or not isinstance(meta['body'].get('ini'), str)):
        raise ValueError('Missing or invalid prepared body identity')
    return meta


def _stamps(paths):
    return {str(p): list(s) if s is not None else None
            for p, s in sorted(input_stamps(set(paths)).items(), key=lambda item: str(item[0]))}


def _ini_stamps(root):
    return _stamps(iter_ini_files(root))


def _source_stamps(root, inventory, report):
    # Auxiliary INIs may supply default namespace variables. Include them in
    # preparation checks, not in the anatomy cache's semantic geometry key.
    from wwmi_multibuffer import analysis_inputs
    inis, buffers, _, _ = analysis_inputs(Path(report['ini']), report=report)
    paths = set(inis) | set(buffers)
    paths.update(Path(str(p)+'.orig') for p in buffers)
    paths.update(Path(p) for p in report.get('included_files', []))
    paths.update(root / row['ini'] for row in inventory['inis'])
    return _stamps(paths)


def _canonical_stamps(model):
    model = Path(model)
    from wwmi_draw_uv import UV_FILES
    paths = [model / 'mod.ini', *sorted((model / 'Meshes').glob('*.buf')),
             *(model/name for name in UV_FILES if (model/name).exists())]
    return {Path(p).relative_to(model).as_posix(): s for p, s in _stamps(paths).items()}


def _original_sources_match(model, meta, current):
    """02J-E: current Position/Vector writes do not change original anatomy.

    Keep the existing stamp contract for every other dependency. For a changed
    mutable pair, prove its effective original against the immutable canonical
    slice, without publishing new stamps or rebuilding any prepared input.
    """
    recorded = meta['source_stamps']
    if recorded == current:
        return True
    if recorded.keys() != current.keys():
        return False
    from wwmi_buffer_install import PAIR_FILES
    layout = layout_for(meta['source'], meta['body'])
    mutable = {p for row in layout for p in row[:2]}
    changed = {p for p in recorded if recorded[p] != current[p]}
    if not changed <= (mutable | {p+'.orig' for p in mutable}):
        return False
    affected = {p for p in mutable if p in changed or p+'.orig' in changed}
    model = Path(model)
    for name, column, stride in zip(PAIR_FILES, (0, 1), (12, 8)):
        relevant = [row for row in layout if row[column] in affected]
        if not relevant:
            continue
        with (model/'Meshes'/name).open('rb') as canonical:
            for row in relevant:
                path, offset, count = row[column], row[2], row[3]
                backup = path+'.orig'
                live_stamp, backup_stamp = current[path], current[backup]
                # Losing a recorded backup is not a benign current-buffer edit.
                if recorded[backup] is not None and backup_stamp is None:
                    return False
                if (live_stamp is None or live_stamp[0] != count*stride or
                        (backup_stamp is not None and backup_stamp[0] != count*stride)):
                    return False
                original = Path(backup if backup_stamp is not None else path)
                if original.is_symlink() or not original.is_file():
                    return False
                # If the previously recorded backup has not changed, its
                # identity already proves the effective original. Otherwise
                # compare exact bytes, including a newly created backup.
                if backup_stamp is not None and backup_stamp == recorded[backup]:
                    continue
                canonical.seek(offset*stride)
                if original.read_bytes() != canonical.read(count*stride):
                    return False
    return _stamps(Path(p) for p in current) == current


def assert_current(model):
    meta = scope_for_model(model)
    if meta is None:
        return
    if ((meta.get('source_uid') is not None and source_key(meta['source']) != meta['source_uid'])
            or _ini_stamps(Path(meta['source'])) != meta['ini_stamps']
            or _canonical_stamps(model) != meta['canonical_stamps']
            or not _original_sources_match(model, meta, _stamps(Path(p) for p in meta['source_stamps']))):
        raise ValueError('Body source or prepared input changed. Analyze the source mod again.')


def layout_for(root, body):
    root = Path(root).resolve()
    layout = []
    for row in body['layout']:
        paths = [root / row[k] for k in ('position', 'vector')]
        if any(not p.resolve().is_relative_to(root) or p.is_symlink() or p != p.resolve() for p in paths):
            raise ValueError('Unsafe physical resource path')
        layout.append([str(p) for p in paths] + [row['offset'], row['count']])
    if not layout or sum(r[3] for r in layout) != body['vertices']:
        raise ValueError('Incomplete physical layout')
    return layout


def current_positions(model):
    meta = scope_for_model(model)
    assert_current(model)
    layout = layout_for(meta['source'], meta['body'])
    paths = {Path(row[0]) for row in layout}
    before = input_stamps(paths)
    chunks = []
    for p, _, _, count in layout:
        a = np.fromfile(p, dtype='<f4')
        if a.size != count*3 or not np.isfinite(a).all():
            raise ValueError('Invalid current physical Position buffer: '+p)
        chunks.append(a.reshape(-1,3))
    if input_stamps(paths) != before:
        raise ValueError('Physical positions changed while reading')
    return np.concatenate(chunks)




def validate_result(model, result):
    """Inventory invariant: detector output must contain every canonical draw."""
    from wwmi_ini import parse_draws
    meta = scope_for_model(model)
    if meta is None:
        return result
    expected = {name: tuple(r) for name, r in meta['body']['draw_ranges'].items()}
    draws = parse_draws(str(Path(model) / 'mod.ini'))
    actual = [r[0] for r in result.get('parts', [])] if isinstance(result, dict) else []
    if draws != expected or len(actual) != len(expected) or set(actual) != set(expected):
        raise ValueError('Body detector result does not preserve the full DrawIndexed inventory')
    return result


def catalog(root):
    """Discover before any cache/engine path is chosen. Standard route stays direct."""
    from wwmi_body_discovery import discover_bodies
    from wwmi_body_input import direct_input
    from wwmi_ini import find_ini, parse_draws
    from wwmi_multibuffer import find_multibuffer_ini
    root = Path(root).resolve()
    before = _ini_stamps(root)
    inventory, reports = discover_bodies(root, validate=False)
    if _ini_stamps(root) != before:
        raise ValueError('INI inventory changed during discovery; retry Analyze')
    bodies = inventory['bodies']
    direct = len(bodies) == 1 and direct_input(root, inventory, bodies[0])
    if direct and find_multibuffer_ini(root) is None:
        # Do not let the conventional reader silently drop discovered draws.
        direct = len(parse_draws(str(root / bodies[0]['ini']))) == len(bodies[0]['draws'])
    if (not direct and len(bodies) <= 1 and not inventory['inventory_complete']
            and not any(b.get('unreachable_draws') or any('conditional_binding' in draw or 'per_draw_uv' in draw for draw in b.get('draws', ())) for b in bodies)):
        # Legacy conventional INIs sometimes cannot be resolved by the newer
        # resource interpreter. Known conditional stream ambiguity cannot be
        # represented by that fallback. Preserve the established path ONLY if there is
        # exactly one authored indexed-draw source at the root, not multiple.
        candidates = [row for row in inventory['inis'] if row['textual_indexed_draws']
                      and row['classification'] != 'included_dependency']
        if len(candidates) == 1 and Path(candidates[0]['ini']).parent == Path('.'):
            try:
                old_ini = find_multibuffer_ini(root) or find_ini(str(root))
                direct = (root / candidates[0]['ini']).resolve() == Path(old_ini).resolve()
            except (OSError, ValueError, SystemExit):
                pass
    if not direct and not bodies:
        raise ValueError('No usable body discovered: ' + '; '.join(inventory['issues']))
    if direct and len(bodies) == 1 and inventory['inventory_complete'] and not storage.is_private(root):
        storage.bind_direct_body(root, bodies[0])
    return {'source': str(root), 'inventory': inventory, 'reports': reports,
            'ini_stamps': before, 'direct': direct}
