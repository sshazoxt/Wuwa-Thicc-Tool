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


def _evidence_differences(left, right, *, limit=32):
    """Bounded diagnostic of exact differing leaves; no report modification."""
    missing = object()
    result = []
    count = 0

    def walk(a, b, path):
        nonlocal count
        if a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(a.keys() | b.keys(), key=str):
                walk(a.get(key, missing), b.get(key, missing), path + [key])
        elif isinstance(a, (list, tuple)) and type(a) is type(b):
            for index in range(max(len(a), len(b))):
                walk(a[index] if index < len(a) else missing,
                     b[index] if index < len(b) else missing, path + [index])
        else:
            count += 1
            if len(result) < limit:
                def preview(v):
                    return '<absent>' if v is missing else repr(v)[:300]
                result.append({'path': path, 'physical': preview(a), 'catalog': preview(b)})
    walk(left, right, [])
    return {'count': count, 'samples': result, 'truncated': count > limit}


def reconcile_input_evidence(physical, authored, blocked_references):
    """02L-E1: compare the same authored CPU input, not texture availability.

    The only permitted asymmetry is a DDS texture filename/path removed by
    LocalSource.sanitized, with matching recorded resource and target. No
    bindings, geometry, palette, environment, identities, layouts or other
    fields may differ. The original catalog remains authoritative for output.
    Neither descriptor is mutated; no excluded file is opened.
    """
    from wwmi_draw_resources import declared_buffer, report_buffer_paths, normalize_dxgi_format
    raw = _evidence_differences(physical, authored)
    result = {'exact_match': raw['count'] == 0, 'matches': False,
              'raw_differences': raw, 'excluded_texture_paths': [],
              'remaining_differences': raw}
    if raw['count'] == 0 and isinstance(physical, dict) and isinstance(authored, dict):
        result['matches'] = True
        return result
    if not isinstance(physical, dict) or not isinstance(authored, dict):
        return result
    expected = deepcopy(authored)
    # Keep ALL declared buffer paths, including ambiguous alternatives, and
    # every binding outside pixel shader texture slots (including skeletons).
    from physical_input_validation import global_namespace_declared
    try:
        dependencies = report_buffer_paths(authored)
        if (report_buffer_paths(physical) != dependencies or
                global_namespace_declared(physical) != global_namespace_declared(authored)):
            return result
    except (KeyError, TypeError, ValueError):
        return result
    protected = set()
    for draw in authored.get('draws', []):
        for slot, keys in draw.get('bindings', {}).items():
            if not re.fullmatch(r'ps-t\d+', slot, re.I):
                protected.update(keys)
        protected.update(draw.get('skeleton_bindings', []))
        for field in ('position', 'index'):
            if draw.get(field):
                dependencies.add(Path(draw[field]))
    # A resource may be declared in an include. The recorded target, not
    # the resource's name or a guessed relative path, must agree exactly.
    omissions = set()
    for item in blocked_references:
        if item.get('kind') == 'resource':
            try:
                omissions.add((item['source'], Path(item['target']).resolve()))
            except (OSError, RuntimeError, ValueError, TypeError, KeyError):
                continue
    for key, path in authored['resource_paths'].items():
        if key in physical['resource_paths'] or key not in physical['resources']:
            continue
        values = authored['resources'][key]
        local = physical['resources'][key]
        target = Path(path)
        if ('filename' not in values or 'filename' in local or
                target.suffix.casefold() != '.dds' or
                key in protected or target in dependencies or
                declared_buffer(values) or 'stride' in values or
                values.get('type', '').strip().casefold() not in ('', 'texture2d', 'texture2darray', 'texturecube', 'texturecubearray', 'texture1d', 'texture1darray', 'texture3d') or
                normalize_dxgi_format(values.get('format', '')) in ('R16G16_FLOAT', 'R32G32_FLOAT') or
                (key, target) not in omissions):
            continue
        # No other change to the declaration is allowed, even a texture format.
        stripped = dict(values)
        stripped.pop('filename')
        if stripped != local:
            continue
        expected['resources'][key] = stripped
        del expected['resource_paths'][key]
        result['excluded_texture_paths'].append({'resource': key, 'path': path,
                                                  'filename': values['filename']})
    remaining = _evidence_differences(physical, expected)
    result['remaining_differences'] = remaining
    result['matches'] = remaining['count'] == 0
    return result


def _matching_enrichment(data, body, enrichment):
    """Bind the current physical overlay to the existing authored catalog.

    The latter retains ownership of write destinations and body/group identity.
    Never substitute the offline projection for the original authored report.
    """
    if enrichment.source != data['source']:
        raise ValueError('Physical inventory belongs to a different mod')
    report = enrichment.preparation_report(body['body_key'])
    authored = data['reports'].get(body['id'])
    evidence = reconcile_input_evidence(report, authored, enrichment.blocked_references)
    if not evidence['matches']:
        fields = ', '.join('.'.join(map(str, item['path'])) or '<report>'
                           for item in evidence['remaining_differences']['samples'][:4])
        raise ValueError('INI evidence differs from Analyze catalog; Refresh buffers first'
                         + (' | differing fields: ' + fields if fields else ''))
    if _ini_stamps(Path(data['source'])) != data['ini_stamps']:
        raise ValueError('Mod INIs changed after discovery; Refresh buffers first')
    if evidence['excluded_texture_paths']:
        print('[02L-E1] Reconciled omitted non-input DDS declarations | '
              + ', '.join(item['resource'] for item in evidence['excluded_texture_paths'])
              + ' | original catalog retained', flush=True)
    return authored


def _materialize_candidate(data, body, report, candidate, enrichment):
    """Use D's validated bytes in the existing stable installation transaction.

    This is only for bodies with the already valid production output layout.
    A private preparation is never registered as an installed mod.
    """
    if enrichment is None:
        return export_body(data['source'], body, report, candidate)
    from physical_input_preparation import prepare_body as prepare_physical
    _matching_enrichment(data, body, enrichment)
    with prepare_physical(enrichment, body['body_key'], workspace=candidate.parent) as prepared:
        if prepared['preparation_status'] != 'pass':
            raise ValueError(prepared.get('reason', 'Physical resource preparation blocked'))
        if prepared['preparation_route'] != 'existing_adapter':
            raise ValueError('Offline projection is not an authorized production output layout')
        canonical = prepared['body']
        blocks = prepared['mapping']['physical_blocks']
        layout = [(r['position'], r['vector'], r['offset'], r['count']) for r in body['layout']]
        if layout != [(r['position'], r['vector'], r['canonical_start'], r['vertices']) for r in blocks]:
            raise ValueError('Prepared physical layout differs from the existing output layout')
        if list(canonical['draw_ranges']) != [r['name'] for r in body['draws']]:
            raise ValueError('Prepared draw inventory differs from the existing output inventory')
        # The conventional writer produced these fields. Preserve the existing
        # catalog's original draw metadata, source_files and ownership records.
        for field in ('vertices', 'triangles', 'global_bones_verified', 'local_bones_verified',
                      'local_conflict', 'bounds', 'draw_ranges', 'virtual_activation',
                      'detector_input', 'default_states'):
            body[field] = deepcopy(canonical[field])
        shutil.copytree(prepared['model'], candidate, ignore=shutil.ignore_patterns(storage.PRIVATE_MARKER))
        if storage.is_private(candidate):
            raise ValueError('Private marker must not enter the stable body model')
        print('[02L-E] Reused validated physical preparation | '+body['ini'], flush=True)
        return body


def read_inspection_cache(data, key, enrichment):
    """Return already accepted Wardrobe/console for a blocked input, read-only.

    The normal worker owns cache lookup/activation for usable inputs. A blocked
    output cannot enter that worker (which may rebuild on a MISS). Here reuse
    the existing 067 read-only consumer, never publish, prepare or register
    anything, and project only exactly matched authored draw identities.
    """
    from accepted_context import read_accepted, read_settings
    from context_keys import anatomy_settings, refresh_cached_config
    from physical_ini_enrichment import LocalSource
    from physical_wardrobe import ManualAssignment
    from wwmi_ini import find_ini
    from wwmi_multibuffer import find_multibuffer_ini
    from wwmi_geometry import named_draws

    root = Path(data['source']).resolve()
    inventory = data['inventory']
    body = select_body(inventory, key)
    report = _matching_enrichment(data, body, enrichment)
    stamps = _source_stamps(root, inventory, report)
    names = tuple(d['name'] for d in body['draws'])
    if not names or len(set(names)) != len(names):
        raise ValueError('No unique authored draw inventory for saved Wardrobe')
    overlay_names = tuple(d['name'] for d in enrichment.draws.values()
                          if d['body_key'] == key and d['status'] != 'unreachable')
    if names != overlay_names:
        raise ValueError('Saved Wardrobe cannot be matched to the current physical inventory')
    # The view must still describe the same physical resources. Do not accept
    # a cache read against a newly changed source and project onto old rows.
    check = LocalSource(enrichment.inventory)
    check.hashes.update(check.known)
    check.hashes.update(enrichment._src.hashes)

    def verify_source():
        if (_ini_stamps(root) != data['ini_stamps'] or
                _source_stamps(root, inventory, report) != stamps):
            raise ValueError('Source changed while reading saved Wardrobe; Refresh buffers first')
        check.verify()

    def address(d):
        # Ignore resolver confidence, not a different physical range or
        # authored draw identity. Cached canonical stamps verify source bytes.
        return tuple(d.get(k) for k in ('name','source_file','source_section',
                     'source_line','component','position','index','start','count','base_vertex'))

    # Body-local identity first. A direct root cache is only a candidate for
    # the uniquely selected root INI, never a sibling or a different body.
    candidates = [(body_directory(root, key) / 'model', True)]
    if (Path(body['ini']).parent == Path('.') and
            sum(b['ini'] == body['ini'] for b in inventory['bodies']) == 1 and
            (root/'Meshes').is_dir()):
        candidates.append((root, False))

    reasons = []
    for model, canonical in candidates:
        label = 'body' if canonical else 'root'
        try:
            if not model.is_dir():
                raise ValueError('No existing prepared input')
            if canonical:
                scope = scope_for_model(model)
                if (not scope or scope['body_key'] != key or
                        storage.canonical_path(scope['source']) != storage.canonical_path(root)):
                    raise ValueError('Prepared body identity differs')
                assert_current(model)
                old = scope['body']
                if ([address(d) for d in old['draws']] != [address(d) for d in body['draws']] or
                        tuple(old['draw_ranges']) != names):
                    raise ValueError('Prepared draw addresses differ')
                mapping = {n:n for n in names}
            else:
                # Use the existing readers and existing exact direct-name
                # reconciliation; never infer a conventional interpretation.
                authored = find_multibuffer_ini(root)
                ini = Path(authored or find_ini(str(root))).resolve()
                if ini != (root/body['ini']).resolve():
                    raise ValueError('Root cache belongs to another INI')
                if authored is None:
                    mapping = ManualAssignment(enrichment,key,names,{}).direct_names(root)
                else:
                    # The 067 reader rebinds and validates the current full
                    # multibuffer layout and resource addresses before use.
                    from wwmi_multibuffer import resource_report
                    if tuple(n for n,_ in named_draws(resource_report(ini))) != names:
                        raise ValueError('Root cache draw inventory differs')
                    mapping = {n:n for n in names}
            cfg = read_settings(model)
            cached = read_accepted(model, cfg)
            result = cached.get('result', {})
            if not cached.get('keys') or not result.get('ready'):
                raise ValueError('No compatible accepted analysis/context')
            roles = {r[0]:r[1] for r in result['parts']}
            if (len(result['parts']) != len(roles) or len(mapping) != len(names) or
                    set(mapping.values()) != set(roles)):
                raise ValueError('Accepted cache draws differ from authored components')
            current = read_settings(model)
            if anatomy_settings(cfg) != anatomy_settings(current):
                raise ValueError('Saved Wardrobe changed while reading cache')
            refresh_cached_config(result, current)
            anatomy = set(result['cfg']['anatomy'])
            if not anatomy <= set(roles):
                raise ValueError('Accepted cache Anatomy differs from authored components')
            if canonical:
                assert_current(model)
            verify_source()
            return {'roles': {n:roles[mapping[n]] for n in names},
                    'anatomy': [n for n in names if mapping[n] in anatomy],
                    'labels': {n:result['cfg']['labels'][mapping[n]] for n in names
                               if mapping[n] in result['cfg'].get('labels',{})},
                    'mixed': bool(result.get('split_parents')),
                    'console': cached['console'], 'origin': label}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, SystemExit) as exc:
            reasons.append(label+': '+str(exc))
    return {'reason': '; '.join(reasons) or 'No eligible existing instance'}


class DetectionReview:
    """Lease for a private offline proposal; never accepted or an output model.

    The existing worker is the only classifier. Lease stays alive until the
    GUI process transport finalizes, including failure and cancellation.
    """
    def __init__(self, data, key, enrichment, *, workspace=None):
        from physical_input_preparation import prepare_body as prepare_physical
        self.data=data; self.key=key; self.body=deepcopy(select_body(data['inventory'], key))
        if self.body.get('errors') != ['Unresolved or invalid DrawIndexed resource bindings']:
            raise ValueError('Body is not eligible for offline detection review')
        report=_matching_enrichment(data, self.body, enrichment)
        self.root=Path(data['source']); self.report=report
        self.stamps=_source_stamps(self.root,data['inventory'],report)
        self._cm=prepare_physical(enrichment,key,workspace=workspace)
        self._open=False
        result=self._cm.__enter__(); self._open=True
        try:
            if result['preparation_status']!='pass':
                raise ValueError(result.get('reason','Physical resource preparation blocked'))
            if result['preparation_route']!='independent_offline_projection' or not storage.is_private(result['model']):
                raise ValueError('No private offline projection for review')
            self.model=str(result['model']); self.expected=list(result['body']['draw_ranges'])
            if self.expected!=[d['name'] for d in self.body['draws']]:
                raise ValueError('Offline draw inventory differs from original authored body')
            self.verify_source()
        except BaseException:
            self.close(); raise

    def verify_source(self):
        if (_ini_stamps(self.root)!=self.data['ini_stamps'] or
                _source_stamps(self.root,self.data['inventory'],self.report)!=self.stamps):
            raise ValueError('Source changed during detection review; Refresh buffers first')

    def roles(self, result):
        self.verify_source()
        if not isinstance(result,dict) or not result.get('_proposal'):
            raise ValueError('Expected an unaccepted automatic detection proposal')
        parts=result.get('parts',[])
        names=[r[0] for r in parts]
        if len(names)!=len(self.expected) or set(names)!=set(self.expected):
            raise ValueError('Detection proposal does not preserve authored draw inventory')
        roles={r[0]:r[1] for r in parts}
        if any(role not in ('skin','garment','frozen') for role in roles.values()):
            raise ValueError('Unexpected detection proposal role')
        return roles

    def configure_manual(self, assignment):
        if not self._open or assignment.source!=str(self.root) or assignment.body_key!=self.key or tuple(self.expected)!=assignment.names:
            raise ValueError('Manual assignment differs from private review lease')
        self.verify_source()
        if not storage.is_private(self.model):raise ValueError('Review is not private')
        assignment.install_settings(self.model,private=True)
        self.manual=assignment

    def manual_result(self,result):
        self.verify_source()
        from physical_input_validation import explicit_roles
        if not getattr(self,'manual',None) or not isinstance(result,dict) or result.get('_proposal'):
            raise ValueError('Expected an explicit Wardrobe result')
        expected=explicit_roles(self.manual.cfg,self.expected)
        parts=result.get('parts',[]); roles={r[0]:r[1] for r in parts}
        if len(parts)!=len(expected) or roles!=expected or set(result.get('cfg',{}).get('anatomy',[]))!=set(self.manual.cfg['anatomy']):
            raise ValueError('Manual result did not preserve explicit assignments')
        return roles

    def close(self):
        if self._open:
            self._open=False; self._cm.__exit__(None,None,None)


def _prepare_body_input(data, key, *, enrichment=None):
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
                _materialize_candidate(data, b, report, candidate, enrichment)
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


def prepare_body(data, key, *, enrichment=None):
    """Explicit Analyze preparation also relocates previously known siblings.

    Morphology remains a read-only consumer. No anatomical calculation is
    launched for siblings; 067 verifies their restored data before use.
    """
    selected = _prepare_body_input(data, key, enrichment=enrichment)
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
