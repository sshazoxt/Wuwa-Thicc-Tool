"""Existing cache identity and serialization protocol, independent of detector execution."""
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from analysis_context import AnalysisOptions

ANALYSIS_SCHEMA = 3

def plain(x):
    if isinstance(x, np.ndarray): return plain(x.tolist())
    if isinstance(x, np.generic): return plain(x.item())
    if isinstance(x, float) and not math.isfinite(x): return None
    if isinstance(x, dict): return {str(k): plain(v) for k,v in x.items()}
    if isinstance(x, (list,tuple)): return [plain(v) for v in x]
    return x

def canonical(x):
    return json.dumps(plain(x), sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')

def digest(items):
    h=hashlib.sha256()
    for name,value in items:
        h.update(canonical(name)); h.update(b'\0')
        if isinstance(value,Path):
            if value.is_file():
                h.update(b'file\0')
                with value.open('rb') as f:
                    for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
            else: h.update(b'missing\0')
        else: h.update(canonical(value))
        h.update(b'\0')
    return h.hexdigest()

def ini_geometry_signature(ini):
    from wwmi_ini import parse_draws

    comps = {}
    metadata = {}
    draws = parse_draws(str(ini), comps, metadata)

    return [
        (
            name,
            comps[name],
            first_index,
            index_count,
            int(metadata[name]['draw'].split(',')[2].strip())
            if len(metadata[name]['draw'].split(',')) > 2
            else 0
        )
        for name, (first_index, index_count) in draws.items()
    ]

def hashes(mod, ini, options=None, *, geometry_hash=None):
    options = options or AnalysisOptions()
    mode = options.effective_detection_mode

    mod = Path(mod)
    mesh = mod / 'Meshes'
    pos = mesh / 'Position.buf.orig'

    if not pos.is_file():
        pos = mesh / 'Position.buf'

    from source_versions import detection_keys

    keys = detection_keys(mode, options.debug)
    if options.analysis_profile == 'research':
        from cache_storage import is_private
        if not is_private(mod):
            raise ValueError('Research analysis requires a private experiment snapshot')
        for field in ('detectors_hash', 'analysis_hash'):
            keys[field] = digest([(field, keys[field]), ('profile', 'research')])

    keys['mesh_hash'] = geometry_hash if geometry_hash is not None else digest([
        ('geometry', ini_geometry_signature(ini)),
        ('position', pos),
        ('Index.buf', mesh / 'Index.buf'),
        ('Blend.buf', mesh / 'Blend.buf'),
        ('BlendRemapVertexVG.buf',
         mesh / 'BlendRemapVertexVG.buf')
    ])

    # Canonical body activation changes ARF/default-reference inputs even
    # when all geometry bytes and DrawIndexed ranges are identical. Keep the
    # historical key for unaffected bodies and conventional mods.
    from wwmi_body_resources import scope_for_model
    scope = scope_for_model(mod)
    if scope is not None and scope['body'].get('virtual_activation'):
        keys['mesh_hash'] = digest([
            ('geometry', keys['mesh_hash']),
            ('body_default_states', scope['body']['default_states']),
        ])

    from experiment_cache import active
    if active(mod):
        # Branch conditions may change without changing DrawIndexed ranges.
        keys['experiment_ini_hash'] = digest([('ini',Path(ini))])
    return keys

def anatomy_settings(cfg):
    from context_config import ANATOMICAL_SETTINGS
    return {k: cfg.get(k, {} if k in ('virtual_subparts', 'landmarks') else [])
            for k in ANATOMICAL_SETTINGS}

def analysis_key(mod, find_ini, cfg, *, authored_ini=None, inputs=None, _hashes=hashes):
    if authored_ini is None:
        h = _hashes(mod, find_ini(str(mod)))
    else:
        from wwmi_multibuffer import analysis_inputs, geometry_signature, legacy_geometry_signature
        from experiment_cache import active
        signature = (lambda data: legacy_geometry_signature(data, experiment=True)) if active(mod) else geometry_signature
        geometry_hash = signature(analysis_inputs(authored_ini) if inputs is None else inputs)
        h = _hashes(mod, authored_ini, geometry_hash=geometry_hash)
    h['config_hash'] = digest([('anatomy', anatomy_settings(cfg))])
    from experiment_cache import identity
    h['mod_path'] = identity(mod)
    return h

def refresh_cached_config(result, current):
    # Keep analyzed roles/policies (including normalized legacy names), but
    # never restore obsolete sliders, engine profiles, labels or other UI settings.
    import copy
    from context_config import DEFAULT_CFG, normalize_legacy_part_names
    from context_config import ANATOMICAL_SETTINGS
    cfg = copy.deepcopy(DEFAULT_CFG)
    cfg.update(copy.deepcopy(current))
    normalize_legacy_part_names(cfg, {row[0] for row in result['parts']})
    for k in ANATOMICAL_SETTINGS:
        if k in result['cfg']:
            cfg[k] = copy.deepcopy(result['cfg'][k])
    result['cfg'] = cfg
    return result
