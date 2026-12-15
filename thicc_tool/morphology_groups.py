"""02H: one morphology configuration per connected writable-resource group.

This is configuration ownership, not analysis/generation caching. Body-local
Wardrobe, measurements and numerical contexts are never copied across bodies.
Singletons retain their existing settings index. Linked groups have a small
atomic settings record, independent of the prepared geometry's lifetime.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import cache_storage as storage

# GUI controls plus the existing persisted engine-only options. Runtime flags
# (e.g. _direct_section_045), labels, landmarks and anatomy are not settings
# of a morphology group. Engine profiles use this same whitelist recursively.
PARAMETERS = frozenset((
    'bounce', 'surface_shading', 'morphology_engine', 'deformation_field',
    'displacement_smoothing', 'final_regularization', 'advanced_arm_protection',
    'advanced_clothing', 'coupled_hips', 'hip_profile', 'relative_silhouette',
    'silhouette_strength', 'directional_enabled', 'directional_values',
    'directional_expansion', 'preset', 'amounts', 'inner_fill', 'inner_gap_mode',
    'belly_morphology', 'virtual_inguinal', 'surface_rounding', 'direct_depth',
    'legacy_hip_repair', 'seam_guard', 'waist_morphology',
))
KEYS = PARAMETERS | {'engine_profiles'}
SCHEMA = 1


def morphology_values(cfg):
    result = {k: deepcopy(v) for k, v in cfg.items() if k in PARAMETERS}
    if 'engine_profiles' in cfg:
        profiles = cfg['engine_profiles']
        if not isinstance(profiles, dict) or any(not isinstance(v, dict) for v in profiles.values()):
            raise ValueError('Invalid saved morphology engine profiles')
        result['engine_profiles'] = {
            k: {n: deepcopy(v) for n, v in profile.items() if n in PARAMETERS}
            for k, profile in profiles.items()
        }
    json.dumps(result, allow_nan=False)
    return result


def replace_morphology(cfg, values):
    """Replace, not merge, a profile so absent fields cannot leak from a sibling."""
    return {**{k: deepcopy(v) for k, v in cfg.items() if k not in KEYS},
            **morphology_values(values)}


def edited_parameters(saved, controls):
    """Replace visible values, keep engine-only settings and inactive profiles."""
    values = morphology_values(saved)
    current = morphology_values(controls)
    values.update({k: v for k, v in current.items() if k != 'engine_profiles'})
    profiles = values.setdefault('engine_profiles', {})
    for engine, profile in current.get('engine_profiles', {}).items():
        profiles.setdefault(engine, {}).update(profile)
    # Same retired Waist setting policy as the existing GUI writer.
    values.pop('waist_morphology', None)
    for profile in profiles.values():
        profile.pop('waist_morphology', None)
    return values


def group_for(inventory, body_key):
    groups = [g for g in inventory['morphology_groups'] if body_key in g['body_keys']]
    if len(groups) != 1:
        raise ValueError('Body must belong to exactly one morphology group')
    return groups[0]


def _identity(source, group):
    keys = sorted(set(group['body_keys']))
    if (not keys or len(keys) != len(group['body_keys'])
            or any(not storage._hex64(k) for k in keys)):
        raise ValueError('Invalid morphology group membership')
    key = hashlib.sha256(json.dumps(keys, separators=(',', ':')).encode()).hexdigest()
    if key != group['group_key'] or bool(group['linked']) != (len(keys) > 1):
        raise ValueError('Invalid morphology group identity')
    return {'schema': SCHEMA, 'source_path': storage.canonical_path(source),
            'source_key': storage.source_scope_key(source), 'group_key': key,
            'body_keys': keys}


def _record_path(identity):
    return (storage.CACHE_ROOT.resolve() / 'morphology_groups' /
            identity['source_key'] / identity['group_key'] / 'settings.json')


def _read(path, identity):
    record = storage.read_json(path, None)
    if record is not None:
        if record.get('identity') != identity or not isinstance(record.get('parameters'), dict):
            raise ValueError('Invalid morphology group settings; existing file retained')
        if morphology_values(record['parameters']) != record['parameters']:
            raise ValueError('Invalid non-morphology fields in group settings; existing file retained')
    return record


def _saved_body_values(source, body):
    """Read an existing proven scope, without preparing or analyzing a sibling."""
    scope = storage.body_scope_record(source, body)
    uid = storage._body_storage_identity(scope)['uid']
    instance = hashlib.sha256(scope['source_path'].encode('utf-8')).hexdigest()[:32]
    directory = storage.CACHE_ROOT.resolve() / 'mods' / uid / 'instances' / instance
    index = directory / 'cache.json'
    if index.is_file():
        with storage.lock(directory / '.mod.lock'):
            data = storage.read_json(index, {})
            if data.get('body_scope') != scope:
                raise ValueError('Sibling cache ownership mismatch; settings retained')
            return morphology_values(data.get('settings', {}))
    # Before 02E the same body's private index may still be awaiting migration.
    from wwmi_body_resources import body_directory, scope_for_model
    folder = body_directory(source, body['body_key'])
    old = folder / 'cache' / 'cache.json'
    if old.is_file():
        marker = scope_for_model(folder / 'model')
        if marker is None or marker['body_key'] != body['body_key']:
            raise ValueError('Unverified legacy sibling settings')
        with storage.lock(old.parent / '.mod.lock'):
            return morphology_values(storage.read_json(old, {}).get('settings', {}))
    return {}


def load(source, inventory, body_key, model, cfg):
    """Return authoritative parameters and a compare-and-swap revision.

    Existing group records win. On first linkage, prefer the explicitly
    selected body's saved parameters, otherwise a nonempty sibling's saved
    parameters. Conflicts are reported; no body-local record is rewritten.
    """
    from wwmi_body_resources import scope_for_model
    if storage.is_private(model):
        raise ValueError('Private snapshots do not own persistent morphology groups')
    group = group_for(inventory, body_key)
    identity = _identity(source, group)
    scope = scope_for_model(model)
    if scope is None:
        if group['linked'] or storage.canonical_path(model) != identity['source_path']:
            raise ValueError('Unverified morphology body input')
    elif (scope['body_key'] != body_key or
          storage.canonical_path(scope['source']) != identity['source_path']):
        raise ValueError('Morphology body input ownership mismatch')
    if not group['linked']:
        current = morphology_values(storage.read_section(model, 'thicc.json', {}) or {})
        return {'identity': identity, 'linked': False, 'parameters': current,
                'model': str(model), 'body_key': body_key, 'messages': []}
    if not group.get('inventory_complete'):
        raise ValueError('Cannot link morphology settings: unresolved group resources')
    path = _record_path(identity)
    messages = []
    with storage.lock(path.parent / '.settings.lock'):
        record = _read(path, identity)
        if record is None:
            bodies = {b['body_key']: b for b in inventory['bodies']}
            # Read only persisted settings (not detector defaults in cfg).
            selected = morphology_values(storage.read_section(model, 'thicc.json', {}) or {})
            candidates = {body_key: selected}
            for key in identity['body_keys']:
                if key != body_key:
                    candidates[key] = _saved_body_values(source, bodies[key])
            nonempty = [key for key, values in candidates.items() if values]
            seed = body_key if selected or not nonempty else min(nonempty, key=lambda k: (bodies[k]['ini'], k))
            values = candidates[seed] or morphology_values(cfg)
            conflicts = [key for key in nonempty if candidates[key] != values]
            record = {'identity': identity, 'parameters': values,
                      'seed_body_key': seed, 'updated_at': storage.now()}
            storage.atomic_json(path, record)
            messages.append('Linked settings initialized from '+bodies[seed]['ini']+'. Original body settings retained.')
            if conflicts:
                messages.append('Different previous morphology settings retained in: '+', '.join(bodies[k]['ini'] for k in conflicts)+'. The linked group uses '+bodies[seed]['ini']+' as its initial configuration.')
    return {'identity': identity, 'linked': True, 'parameters': deepcopy(record['parameters']),
            'model': str(model), 'body_key': body_key, 'messages': messages}


def effective_config(cfg, binding):
    """Common downstream configuration: own anatomy + authoritative morphology."""
    return replace_morphology(cfg, binding['parameters'])


def save(binding, values):
    """Publish morphology only, preserving body-local analysis and context.

    A stale editor cannot overwrite newer parameters from another process.
    """
    values = morphology_values(values)
    expected = binding['parameters']
    if values == expected:
        return False
    if binding['linked']:
        identity = binding['identity']; path = _record_path(identity)
        require_output_owner(identity,binding['body_key'])
        with storage.lock(path.parent / '.settings.lock'):
            require_output_owner(identity,binding['body_key'])
            record = _read(path, identity)
            if record is None or record['parameters'] != expected:
                raise ValueError('Linked morphology settings changed elsewhere. Reopen the body before editing.')
            record['parameters'] = values
            record['updated_at'] = storage.now()
            storage.atomic_json(path, record)
    else:
        model = binding['model']
        cfg = storage.read_section(model, 'thicc.json', {}) or {}
        if morphology_values(cfg) != expected:
            raise ValueError('Body morphology settings changed elsewhere. Reopen the body before editing.')
        storage.write_sections(model, {'thicc.json': replace_morphology(cfg, values)},
                               expected_settings=cfg, check_settings=True)
    binding['parameters'] = deepcopy(values)
    return True


# 02J-G: durable output restriction, independent of anatomy and settings.
# Serialized by the source output lock in wwmi_body_output.run. Readers see
# either the old or the new atomic record; no analysis cache is rewritten.
def fallback_owner(identity):
    if len(identity['body_keys']) < 2:
        return None
    path = _record_path(identity).with_name('fallback.json')
    record = storage.read_json(path, None)
    if record is None:
        return None
    if record.get('identity') != identity or record.get('body_key') not in identity['body_keys']:
        raise ValueError('Invalid single-state fallback record; Restore original required.')
    return record['body_key']


def restrict_output(identity, key):
    if len(identity['body_keys']) < 2 or key not in identity['body_keys']:
        raise ValueError('Invalid single-state fallback selection')
    path=_record_path(identity).with_name('fallback.json')
    with storage.lock(path.parent/'.settings.lock'):
        owner = fallback_owner(identity)
        if owner is not None and owner != key:
            raise ValueError('Another body is restricted to morphological output. Restore original first.')
        if owner is None:
            storage.atomic_json(path,{'identity':identity,'body_key':key})


def clear_output_restriction(identity):
    path=_record_path(identity).with_name('fallback.json')
    with storage.lock(path.parent/'.settings.lock'):
        path.unlink(missing_ok=True)


def require_output_owner(identity,key):
    owner = fallback_owner(identity)
    if owner is not None and owner != key:
        raise ValueError('Morphological changes disabled for this state until Restore original. Shared elements may already be modified.')
    return owner
