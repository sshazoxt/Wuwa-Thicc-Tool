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


from wwmi_body_resources import catalog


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


def _recover_group_records(root, data, selected, model, previous):
    """Prove legacy relocation using canonical geometry, not Detection.

    Sibling exports are temporary evidence only; no context is published.
    """
    groups = [g for g in data['inventory']['morphology_groups'] if selected['body_key'] in g['body_keys']]
    if len(groups) != 1 or not groups[0]['linked']:
        return
    group = groups[0]
    identity = storage.group_record_identity(root, group)
    target = storage.group_record_directory(identity)
    if (target/'settings.json').exists() or (target/'fallback.json').exists():
        return
    proven = []
    bodies = {b['body_key']: b for b in data['inventory']['bodies']}
    for _, old in storage.legacy_group_records(identity):
        old_path = old['source_path']
        if old_path == identity['source_path']:
            continue
        try:
            if Path(old_path).is_dir() and storage.source_scope_key(old_path) == identity['source_key']:
                proven.append(old_path)
                continue
            with tempfile.TemporaryDirectory(prefix='.relocation-', dir=Path(model).parent) as tmp:
                for key in [selected['body_key']] + [k for k in group['body_keys'] if k != selected['body_key']]:
                    old_model = body_directory(old_path, key)/'model'
                    old_marker = storage.read_json(old_model/MARKER, {})
                    if (old_marker.get('body_key') != key or not isinstance(old_marker.get('source'), str)
                            or storage.canonical_path(old_marker['source']) != old_path):
                        break
                    evidence = storage._prepared_evidence(old_model, old_marker)
                    if evidence is None:
                        break
                    if key == selected['body_key']:
                        actual = storage._prepared_evidence(model, storage.read_json(Path(model)/MARKER, {}))
                    else:
                        body = deepcopy(bodies[key]); fresh = Path(tmp)/key
                        export_body(root, body, data['reports'][body['id']], fresh)
                        actual = storage._prepared_evidence(fresh, {'body':body, 'canonical_stamps':_canonical_stamps(fresh)})
                    if actual != evidence:
                        break
                else:
                    proven.append(old_path)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    storage.migrate_group_records(identity, proven_legacy=proven, previous_source_uid=previous.get('source_uid'))


def _prepare_body_input(data, key):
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
    source_uid = storage.source_scope_key(root)
    folder = body_directory(root, key)
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve().is_relative_to(root):
        raise ValueError('Body storage must be outside the source mod')
    model = folder / 'model'
    with storage.lock(folder / '.body.lock'):
        stamps = _source_stamps(root, inv, report)
        old = storage.read_json(model / MARKER, {})
        old_draws = old.get('body', {}).get('draws') or []
        current_draws = b['draws']
        conditional_changed = ((old.get('body', {}).get('unreachable_draws') or []) != (b.get('unreachable_draws') or [])
                               or (any('conditional_binding' in d or 'per_draw_uv' in d for d in old_draws + current_draws)
                                   and old_draws != current_draws))
        if (not conditional_changed and old.get('schema') == SCHEMA and old.get('body_key') == key
                and old.get('preparation_revision') == PREPARATION_REVISION
                and old.get('source') == str(root)
                and old.get('ini_stamps') == data['ini_stamps']
                and old.get('canonical_stamps') == _canonical_stamps(model)
                # Preserve recording of newly created/lost backups on explicit
                # preparation (including the existing Apply refresh path).
                and all((old['source_stamps'].get(p) is None) == (stamp is None)
                        for p, stamp in stamps.items() if p.endswith('.orig'))
                and _original_sources_match(model, old, stamps)):
            # Upgrade the identity metadata without re-exporting unchanged
            # canonical geometry, including a legacy prepared input.
            if old.get('source_uid') != source_uid:
                previous = storage._body_storage_identity(storage.body_scope_record(root, old['body'], source_uid=old['source_uid']))['uid'] if old.get('source_uid') else storage._digest({'schema':storage.IDENTITY_SCHEMA,'kind':'logical_body','source_key':storage.source_location_key(root),'body_key':key})
                storage.atomic_json(model/MARKER, dict(old, source_uid=source_uid, previous_body_uid=previous))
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
                                source=str(root), source_uid=source_uid, body_key=key, body=b,
                                previous_body_uid=(storage._body_storage_identity(storage.body_scope_record(root, old['body'], source_uid=old['source_uid']))['uid']
                                                   if old.get('source_uid') and old.get('body') else None),
                                source_stamps=stamps, ini_stamps=data['ini_stamps'],
                                canonical_stamps=_canonical_stamps(model))
                    if storage.source_scope_key(root) != source_uid:
                        raise ValueError('Original source identity changed during preparation')
                    storage.atomic_json(model / MARKER, meta)
                    assert_current(model)
                except BaseException:
                    if model.exists(): shutil.rmtree(model)
                    if rollback.exists(): os.replace(rollback, model)
                    raise
        _recover_group_records(root, data, b, model, old)
        _migrate_root_settings(root, inv, b, report, model)
    return str(model), b


def prepare_body(data, key):
    """Explicit Analyze preparation also relocates previously known siblings.

    Morphology remains a read-only consumer. No anatomical calculation is
    launched for siblings; 067 verifies their restored data before use.
    """
    selected = _prepare_body_input(data, key)
    if data['direct']:
        return selected
    root = Path(data['source']).resolve()
    registry = storage.read_json(storage.CACHE_ROOT/'registry.json', {})
    known = {info.get('body_scope', {}).get('body_key')
             for entry in registry.get('body_scopes', {}).values()
             for info in entry.get('instances', {}).values()}
    source_uid = storage.source_scope_key(root)
    for body in data['inventory']['bodies']:
        sibling = body['body_key']
        if sibling == key or sibling not in known or body.get('errors'):
            continue
        scope = storage.body_scope_record(root, body, source_uid=source_uid)
        sibling_model = body_directory(root, sibling)/'model'
        try:
            if sibling_model.is_dir():
                marker = scope_for_model(sibling_model)
                if marker.get('source_uid') == source_uid:
                    assert_current(sibling_model)
                    storage.existing_cache_dir(sibling_model)
                    continue
        except (ValueError, OSError, KeyError, TypeError):
            pass
        # Restrict preparation to bodies with either a matching content UID
        # or a historical canonical input of the same logical body.
        uid = storage._body_storage_identity(scope)['uid']
        matching = uid in registry.get('body_scopes', {}) or any(
            info.get('body_scope', {}).get('body_key') == sibling
            and (body_directory(info['body_scope']['source_path'], sibling)/'model'/MARKER).is_file()
            for entry in registry.get('body_scopes', {}).values()
            for info in entry.get('instances', {}).values()
            if isinstance(info.get('body_scope', {}).get('source_path'), str))
        if not matching:
            continue
        try:
            candidate, _ = _prepare_body_input(data, sibling)
            # Do not initialize an empty index for a different mod with the
            # same body key. Only adopt a verifiable old or content peer.
            if uid in registry.get('body_scopes', {}) or storage.legacy_body_candidates(candidate, scope):
                storage.mod_cache_dir(candidate)
                from accepted_context import read_accepted, read_settings
                if read_accepted(candidate, read_settings(candidate)).get('result', {}).get('ready'):
                    print('[02J-I-G1] Accepted sibling context recovered: '+body['ini'], flush=True)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            print('[02J-I-G1] Sibling cache retained; recovery unavailable: '+body['ini']+' | '+str(exc), flush=True)
    return selected


from wwmi_body_resources import validate_result


def inventory_result(model, reason):
    """Geometry-only Wardrobe fallback, not an alternative anatomy detector."""
    import numpy as np
    from wwmi_ini import parse_draws
    from context_config import DEFAULT_CFG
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
