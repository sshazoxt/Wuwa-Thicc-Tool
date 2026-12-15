"""02D-B: connect discovered bodies to the existing production analysis.

Canonical inputs live outside the game directory. The common cache manager
resolves their stable source/body ownership and stores persistent data centrally;
never register a canonical input as a separate installed mod. Physical export
is not routed through these inputs until the shared-resource coordinator is implemented.
"""
from copy import deepcopy
from pathlib import Path
import os
import re
import shutil
import tempfile

import cache_storage as storage
from wwmi_body_discovery import discover_bodies, iter_ini_files
from wwmi_body_input import direct_input, export_body, select_body
from wwmi_buffer_install import input_stamps

from wwmi_body_resources import (MARKER, SCHEMA, HEX, source_key, source_directory, body_directory,
                                 scope_for_model, _stamps, _ini_stamps, _source_stamps, _canonical_stamps,
                                 _original_sources_match, assert_current)

PREPARATION_REVISION = 2


def catalog(root):
    """Discover before any cache/engine path is chosen. Standard route stays direct."""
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
    if not direct and len(bodies) <= 1 and not inventory['inventory_complete']:
        # Legacy conventional INIs sometimes cannot be resolved by the newer
        # resource interpreter. Preserve the established path ONLY if there is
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


def _migrate_root_settings(root, inventory, body, report, model):
    """Carry manual roles only from the proven previously selected root INI.

    Never copy settings from one state to another. Existing root cache remains
    untouched; numerical context is not assumed compatible with a new layout.
    """
    from wwmi_ini import find_ini
    from wwmi_multibuffer import find_multibuffer_ini, _mapped_config
    if not (root / 'Meshes').is_dir() or Path(body['ini']).parent != Path('.'):
        return
    if sum(b['ini'] == body['ini'] for b in inventory['bodies']) != 1:
        return
    if storage.read_section(model, 'thicc.json', None, shared=False) is not None:
        return
    try:
        old_ini = find_multibuffer_ini(root) or find_ini(str(root))
        if Path(old_ini).resolve() != (root / body['ini']).resolve():
            return
        old = storage.read_section(root, 'thicc.json', None, shared=False)
    except (ValueError, OSError, SystemExit):
        return
    if not old:
        return
    from wwmi_geometry import load
    try:
        geometry = load(root / body['ini'], original=True, report=report)
        cfg = _mapped_config(old, geometry, Path(old_ini))
    except (ValueError, OSError, KeyError) as exc:
        raise ValueError('Saved Wardrobe could not be mapped safely; original settings retained: ' + str(exc)) from exc
    storage.write_section(model, 'thicc.json', cfg)
    print('[02D-B] Existing root Wardrobe mapped to '+body['ini']+'; source cache retained.', flush=True)


def prepare_body(data, key):
    """Return stable detector input and body metadata; never mutate live buffers."""
    root = Path(data['source']).resolve()
    inv = data['inventory']
    if data['direct']:
        return str(root), (inv['bodies'][0] if inv['bodies'] else None)
    b = deepcopy(select_body(inv, key))
    if b.get('errors'):
        raise ValueError('; '.join(b['errors']))
    if _ini_stamps(root) != data['ini_stamps']:
        raise ValueError('Mod INIs changed after discovery; Analyze again')
    report = data['reports'][b['id']]
    folder = body_directory(root, key)
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve().is_relative_to(root):
        raise ValueError('Body storage must be outside the source mod')
    model = folder / 'model'
    with storage.lock(folder / '.body.lock'):
        stamps = _source_stamps(root, inv, report)
        old = storage.read_json(model / MARKER, {})
        if (old.get('schema') == SCHEMA and old.get('body_key') == key
                and old.get('preparation_revision') == PREPARATION_REVISION
                and old.get('source') == str(root)
                and old.get('ini_stamps') == data['ini_stamps']
                and old.get('canonical_stamps') == _canonical_stamps(model)
                # Preserve recording of newly created/lost backups on explicit
                # preparation (including the existing Apply refresh path).
                and all((old['source_stamps'].get(p) is None) == (stamp is None)
                        for p, stamp in stamps.items() if p.endswith('.orig'))
                and _original_sources_match(model, old, stamps)):
            # Reuse the prepared geometry, not a second analysis cache.
            assert_current(model)
            b = old['body']
        else:
            with tempfile.TemporaryDirectory(prefix='.prepare-', dir=folder) as tmp:
                candidate = Path(tmp) / 'model'
                export_body(root, b, report, candidate)
                if b.get('detector_input') not in ('verified_canonical', 'local_only_canonical'):
                    raise ValueError('Unverified bone namespace: body input unavailable')
                if (_source_stamps(root, inv, report) != stamps or _ini_stamps(root) != data['ini_stamps']):
                    raise ValueError('Source changed while preparing body')
                # Directory rename preserves file stamps. Capture them after
                # installation as Windows rename semantics may update ctime.
                rollback = Path(tmp) / 'previous'
                if model.exists(): os.replace(model, rollback)
                try:
                    os.replace(candidate, model)
                    meta = dict(schema=SCHEMA, preparation_revision=PREPARATION_REVISION,
                                source=str(root), body_key=key, body=b,
                                source_stamps=stamps, ini_stamps=data['ini_stamps'],
                                canonical_stamps=_canonical_stamps(model))
                    storage.atomic_json(model / MARKER, meta)
                    assert_current(model)
                except BaseException:
                    if model.exists(): shutil.rmtree(model)
                    if rollback.exists(): os.replace(rollback, model)
                    raise
        _migrate_root_settings(root, inv, b, report, model)
    return str(model), b


from wwmi_body_resources import validate_result


def inventory_result(model, reason):
    """Geometry-only Wardrobe fallback, not an alternative anatomy detector."""
    import numpy as np
    from thicc_edit import parse_draws, DEFAULT_CFG
    from anatomical_reconstruction import reconstruct
    model = Path(model)
    cfg = deepcopy(DEFAULT_CFG)
    cfg.update(storage.read_section(model, 'thicc.json', {}) or {})
    metadata = {}; draws = parse_draws(str(model/'mod.ini'), {}, metadata)
    P = np.fromfile(model/'Meshes'/'Position.buf', dtype='<f4').reshape(-1,3)
    I = np.fromfile(model/'Meshes'/'Index.buf', dtype='<u4')
    parts = []
    anatomy = set(cfg.get('anatomy', [])) & set(draws)
    cfg['anatomy'] = sorted(anatomy)
    for name, (start, count) in draws.items():
        ids = np.unique(I[start:start+count])
        z = P[ids,2]
        role = ('skin' if name in cfg.get('skin', []) else 'frozen' if name in cfg.get('freeze', []) else 'garment')
        parts.append((name, role, float(z.min()), float(z.max()), len(ids), 'Unclassified'))
    ini = str(model/'mod.ini')
    return dict(parts=parts, cfg=cfg, draw_meta=metadata, ini=ini,
                ready=False, skeleton_status='pending', stickman=False,
                warnings=['Detector analysis unavailable; review all parts manually: '+str(reason)],
                landmarks={}, natural={}, height=0.0, role_evidence={}, subparts={},
                split_parents=[], full_body=reconstruct(ini, metadata), arf_recovered=[],
                _cache={'source':'inventory_only', 'seconds':0})


def diagnose_prepared(model, run, find_ini, **kwargs):
    """Use the unchanged detector; keep scope locked during its actual work."""
    from detection_cache import diagnose
    scope = scope_for_model(model)
    if scope is None:
        return diagnose(model, run, find_ini, **kwargs)
    with storage.lock(Path(model).parent / '.body.lock'):
        assert_current(model)
        print('[02D-B] Analyze body: '+scope['body']['ini'], flush=True)
        # Preserve the existing 102 policy for ordinary body Analyze. Initial
        # incomplete anatomy must still publish its complete Wardrobe inventory.
        # Explicit Force retains the normal proposal/acceptance transaction.
        if not kwargs.get('force') and kwargs.get('automatic_proposal') is None:
            kwargs['automatic_proposal'] = False
        try:
            result = validate_result(model, diagnose(model, run, find_ini, **kwargs))
        except (Exception, SystemExit) as exc:
            import traceback
            traceback.print_exc()
            result = inventory_result(model, exc)
        assert_current(model)
        print('[02D-B] Body inventory: %d/%d DrawIndexed | %s' %
              (len(result['parts']), len(scope['body']['draw_ranges']), 'ready' if result.get('ready') else 'review'), flush=True)
        return result
