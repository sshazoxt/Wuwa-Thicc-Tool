"""049B: session-pinned source versions and dependency-aware cache keys.

Keep the dependency inventory conservative for shared/unknown modules. No
historical buffers or user settings are deleted by this module.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np
import scipy
import cache_storage as storage

ROOT = Path(__file__).resolve().parent
VERSION_SCHEMA = 1
SESSION_ENV = 'THICC_SESSION_SOURCE_HASH'
_SESSION = None
_STAMPS = None

# ADS uses residual Legacy glutes/calves and shared postprocessing.
# The independent morphology pipeline is hashed in full only for generated morphology.
UI_ONLY = {'viewer_diagnostics.py', 'viewer_full_body.py', 'workspace72.py',
           'morphology_body_selection.py', 'mod_library_sources.py', 'experiment_analysis.py',
           'thicc_tool_gui.pyw', 'physical_wardrobe.py', 'viewer3d.py', 'viewer_request.py', 'wardrobe_geometry.py', 'morphology_help.py',
           'environment_check.py', 'experiment_parameters.py', 'experiment_runner.py',
           'experiment_worker.py', 'experiment_workspace.py', 'library_experiment_analysis.py',
           'test_runner.py', 'morphology_defaults.py', 'morphology/__init__.py', 'morphology/engine.py', 'morphology/regional.py', 'morphology/viewer.py',
           'live_preview.py', 'analysis_worker.py', 'morphology_worker.py', 'worker_process.py', 'morphology_history.py', 'morphology_history_dialog.py', 'generated_buffers.py', 'morphology_library.py', 'morphology_reuse_ui.py'}
# Input preparation only; its outputs are validated before any detector or
# engine sees them. Not an engine algorithm or common numeric dependency.
INPUT_BOUNDARY = {'wwmi_body_input.py', 'wwmi_body_analysis.py', 'wwmi_body_resources.py', 'wwmi_body_discovery.py', 'wwmi_geometry_inventory.py',
                  'physical_buffer_discovery.py', 'physical_mesh_association.py', 'physical_inventory.py', 'physical_ini_enrichment.py', 'physical_ini_ranges.py', 'physical_input_validation.py', 'physical_input_preparation.py'}
DETECTION = {'wwmi_ini.py', 'analysis_context.py', 'wwmi_role_evidence.py', 'wwmi_structure.py',
             'wwmi_draw_resources.py', 'wwmi_geometry.py', 'wwmi_canonical.py', 'wwmi_multibuffer.py', 'wwmi_draw_uv.py',
             'wwmi_buffer_install.py',
             'skeleton.py', 'shape_recognition.py', 'surface_classifier.py',
             'surface_evidence.py', 'surface_profile.py', 'surface_relations.py',
             'torso_profile.py', 'island_recovery.py'}
CACHE_INFRA = {'detection_cache.py', 'cache_storage.py', 'source_versions.py', 'context_keys.py', 'accepted_context.py', 'experiment_cache.py', 'context_fingerprint.py'}
ANATOMY = {'detection_pipeline.py', 'engine_input.py', 'anatomy_geometry.py', 'context_config.py', 'wwmi_ini.py', 'anatomical_reconstruction.py', 'virtual_subparts.py', 'joint_profile.py', 'morphology_context.py', 'central_bone_axis.py'}
MEASURE = {'anatomy_geometry.py'}
ADS = {'morphology/ads.py', 'morphology/ads_curves.py', 'morphology/ads_profiles.json',
       'morphology/direct_hips.py', 'morphology/direct_thighs.py'}
LEGACY = {'morphology/legacy_hip_repair.py'}
FIELD_SHARED = {'morphology/geometry.py', 'morphology/calibration.py', 'continuous_field.py', 'hip_thigh_profile.py', 'silhouette_target.py',
                'morphology/glutes.py', 'morphology/hips.py', 'morphology/legs.py',
                'morphology/rounding.py', 'morphology/refinement.py'}
POST = {'anatomical_transition.py', 'arm_protection.py', 'clothing_adaptation.py',
        'displacement_smoothing.py', 'final_regularization.py', 'inner_thigh.py',
        'seam_guard.py', 'waist_morphology.py', 'morphology/belly.py'}
EXPORT = {'morphology_groups.py', 'wwmi_body_output.py', 'wwmi_unified_body.py', 'adaptive_normals.py', 'morphology/experimental_apply.py'}
RUNTIME_FILES = {'requirements.txt', 'Launch_direct.bat', 'Setup_environment.bat',
                 'bootstrap.ps1', 'launcher.ps1'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def files(root):
    root = Path(root)
    paths = {}
    excluded = {'__pycache__','venv','env','cache','logs','temp','tests','experiments','assets','build','dist','site-packages'}
    generated_json=set(storage.MOD_JSON)|{'thicc_tool_settings.json','thicc_environment_cache.json'}
    # Discover new production packages too, without walking a local venv or
    # hashing generated settings, caches, logs and bytecode.
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in excluded and not d.startswith('.'))
        for n in names:
            p = Path(folder)/n
            rel = p.relative_to(root).as_posix()
            if (p.suffix in ('.py','.pyw') or rel in RUNTIME_FILES or
                (p.suffix=='.json' and not n.startswith('.') and n not in generated_json)):
                paths[rel] = p
    return dict(sorted(paths.items()))

def stamps(paths):
    result = {}
    for n,p in paths.items():
        st = p.stat()
        result[n] = (st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    return result


def ast_parts(raw):
    tree = ast.parse(raw)
    cls, det = [], []
    for node in tree.body:
        is_cls = (isinstance(node, ast.FunctionDef) and node.name == 'classify_part' or
                  isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'WEIGHTS' for t in node.targets))
        (cls if is_cls else det).append(ast.dump(node, include_attributes=False))
    return cls, det


def loader_ast(raw):
    # Hash the actual shared loader and bone-reading helper, not the
    # morphology entry point. Keep parser dependencies in DETECTION.
    return (selected_functions(raw['engine_input.py'], {'load_input'}) +
            selected_functions(raw['anatomy_geometry.py'], {'load_bones'}))


def analysis_ast(raw, nodes=False):
    # The producer is now a module, not a prefix of thicc_edit.run().
    parts = [n for n in ast.parse(raw['detection_pipeline.py']).body
             if isinstance(n, (ast.FunctionDef, ast.Import, ast.ImportFrom))]
    return ast.Module(body=parts, type_ignores=[]) if nodes else [ast.dump(n, include_attributes=False) for n in parts]


def selected_functions(raw, names):
    return [ast.dump(n, include_attributes=False) for n in ast.parse(raw).body
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]


def code_group(raw, names):
    # Comments, formatting and unused version labels are not detector changes.
    result = {}
    for n in sorted(names):
        if n not in raw: continue
        if not n.endswith(('.py', '.pyw')):
            result[n] = hashlib.sha256(raw[n]).hexdigest(); continue
        tree = ast.parse(raw[n])
        used = {x.id for x in ast.walk(tree) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)}
        nodes = [x for x in tree.body if not (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant) and isinstance(x.value.value, str))
                 and not (isinstance(x, ast.Assign) and all(isinstance(t, ast.Name) and t.id in ('VERSION', '__version__') and t.id not in used for t in x.targets))]
        result[n] = digest([ast.dump(x, include_attributes=False) for x in nodes])
    return result


def imported_unknown(raw, roots, unknown, extra_nodes=()):
    """Include new dependencies only when referenced by the relevant code."""
    modules = {n.removesuffix('/__init__.py').removesuffix('.py').replace('/', '.'): n
               for n in unknown if n.endswith('.py')}
    found = set()
    pending = list(roots)
    trees = list(extra_nodes)
    seen = set()
    while pending or trees:
        if pending:
            name = pending.pop()
            if name in seen or name not in raw or not name.endswith('.py'): continue
            seen.add(name)
            tree = ast.parse(raw[name])
        else:
            tree = trees.pop()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                candidates = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ''
                candidates = [base] + [base + '.' + a.name if base else a.name for a in node.names]
            else:
                continue
            for module in candidates:
                path = modules.get(module)
                if path and path not in found:
                    found.add(path); pending.append(path)
    return found


def inventory(root=ROOT):
    paths = files(root); before = stamps(paths)
    raw = {n:p.read_bytes() for n,p in paths.items()}
    if before != stamps(files(root)):
        raise RuntimeError('Thicc Tool source changed while hashing; restart the application.')
    hashes = {n:hashlib.sha256(data).hexdigest() for n,data in raw.items()}
    env = {'schema': VERSION_SCHEMA, 'storage_schema':storage.SCHEMA, 'python': sys.version,
           'numpy': np.__version__, 'scipy': scipy.__version__}
    cls, det = ast_parts(raw['detection002/fusion.py'])
    loader = loader_ast(raw)
    known = UI_ONLY | INPUT_BOUNDARY | DETECTION | CACHE_INFRA | ANATOMY | MEASURE | ADS | LEGACY | FIELD_SHARED | POST | EXPORT | RUNTIME_FILES | {'thicc_edit.py', 'morphology_pipeline.py'}
    # New modules not yet assigned are shared conservatively, never ignored.
    unknown = {n for n in hashes if n not in known and not n.startswith('detection002/')}
    common = unknown | {'requirements.txt'}
    def group(names):
        return {n: hashes[n] for n in sorted(names) if n in hashes}
    def key(names, **deps):
        return digest({'env':env, 'files':group(names), 'dependencies':deps})
    detector_files = DETECTION | {n for n in hashes if n.startswith('detection002/') and n!='detection002/fusion.py'}
    detector_files |= imported_unknown(raw, detector_files | {'detection002/fusion.py'}, unknown)
    anatomy_files = ANATOMY | MEASURE
    anatomy_files |= imported_unknown(raw, anatomy_files, unknown, [analysis_ast(raw, nodes=True)])
    # No release/application version or unrelated morphology code in detection keys.
    detection = digest({'code': code_group(raw, detector_files), 'fusion': det, 'loader': loader,
                        'dispatch': selected_functions(raw['detection_cache.py'], {'detection'}) + selected_functions(raw['context_keys.py'], {'hashes','ini_geometry_signature','digest','canonical','plain'})})
    classifier = digest(cls)
    anatomy = digest({'code': code_group(raw, anatomy_files - {'morphology/calibration.py', 'morphology_context.py','central_bone_axis.py'}),
                      'axis_producer': [ast.dump(n,include_attributes=False) for n in ast.parse(raw['central_bone_axis.py']).body if not isinstance(n,ast.FunctionDef) or n.name not in ('center_x','to_local','to_world')],
                      'measurement_helpers': selected_functions(raw['anatomy_geometry.py'], {'torso_half', 'measure', 'band_stats', 'vnormals', 'contour'}),
                      'context_constants': [ast.dump(n, include_attributes=False) for n in ast.parse(raw['morphology_context.py']).body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ('SCHEMA', 'FIELD', 'ANATOMICAL_SETTINGS', 'REGIONS') for t in n.targets)],
                      'context_protocol': selected_functions(raw['morphology_context.py'], {'key', '_canonical', '_seal', '_pack', '_indices', '_weights', '_unpack', '_manifest', 'load', 'save'}),
                      'diagnostic': analysis_ast(raw),
                      'protocol': selected_functions(raw['detection_cache.py'], {'diagnose', 'accept_proposal'}) + selected_functions(raw['context_keys.py'], {'anatomy_settings', 'analysis_key', 'refresh_cached_config'}),
                      'detection': detection, 'classifier': classifier})
    measurements = digest({'code': code_group(raw, MEASURE - {'morphology/calibration.py'}), 'anatomy': anatomy})
    analysis = digest([anatomy, measurements])
    post = key(POST | common)
    export = key(EXPORT | common | {'wwmi_buffer_install.py'})
    # Hash consumers, not the origin of their already accepted numerical input.
    # Mixed modules contribute only the production consumer operations where
    # practical; genuinely shared parsing/input code remains a dependency.
    consumer = {
        'axis': selected_functions(raw['central_bone_axis.py'], {'center_x','to_local','to_world'}),
        'virtual_mapping': selected_functions(raw['virtual_subparts.py'], {'islands','tolerance','identity','partition'}),
        'virtual_constants': [ast.dump(n,include_attributes=False) for n in ast.parse(raw['virtual_subparts.py']).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PREFIX' for t in n.targets)],
        'geometry_helpers': selected_functions(raw['anatomy_geometry.py'], {'contour','torso_half','vnormals','load_bones'}),
        'context_constants': [ast.dump(n,include_attributes=False) for n in ast.parse(raw['morphology_context.py']).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('SCHEMA','REGIONS','PRODUCTION_REGIONS') for t in n.targets)],
        'context': selected_functions(raw['morphology_context.py'], {'_indices','_weights','_unpack','restore_axis','load','_manifest','_read_context_directory'}),
        'multibuffer': selected_functions(raw['wwmi_multibuffer.py'], {
            '_candidate','_candidate_version','_resource_candidates','resource_report','find_multibuffer_ini',
            '_ini_members','_watch_current','_buffer_sizes','_mod_boundary',
            '_mapped_config','_geometry_snapshot','canonical_model','analysis_inputs','geometry_signature','preview','apply'}),
    }
    shared = key(FIELD_SHARED | common | {'morphology_pipeline.py', 'engine_input.py',
                 'context_config.py', 'analysis_context.py', 'wwmi_ini.py', 'wwmi_geometry.py',
                 'wwmi_draw_resources.py', 'wwmi_canonical.py',
                 'wwmi_body_resources.py', 'wwmi_body_discovery.py'}, consumer=consumer, postprocessing=post)
    # Legacy imports ENGINES from direct_hips, but not the DirectHipField.
    direct = ast.parse(raw['morphology/direct_hips.py']) if 'morphology/direct_hips.py' in raw else None
    engines = [ast.dump(n, include_attributes=False) for n in direct.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='ENGINES' for t in n.targets)] if direct else []
    legacy = key(LEGACY, shared=shared, engines=engines)
    ads = key(ADS, shared=shared)
    frame = key({'morphology_pipeline.py','anatomy_geometry.py'}, axis=consumer['axis'])
    application = digest({'env':env,'files':hashes})
    return {'schema':VERSION_SCHEMA,'application_hash':application,'detection_hash':detection,
            'classification_hash':classifier,'anatomy_hash':anatomy,'measurements_hash':measurements,
            'analysis_hash':analysis,'legacy_hash':legacy,'ads_hash':ads,
            'postprocessing_hash':post,'export_hash':export,'frame_hash':frame,'environment':env,
            'files':hashes}, before


def register(version):
    root = storage.initialize(); path = root/'registry.json'
    with storage.lock(root/'.registry.lock'):
        registry = storage.read_json(path,{})
        current = registry.get('current_version',{})
        if current.get('application_hash') == version['application_hash']:
            return False
        changed = [k for k,v in version.items() if k.endswith('_hash') and current.get(k)!=v]
        record = dict(version, registered_at=storage.now())
        history = registry.setdefault('version_history',[])
        if not isinstance(history,list): raise ValueError('Invalid source version history')
        history.append(record)
        registry['current_version'] = record
        storage.atomic_json(path,registry)
    print('[Version 049B] Registered source:',version['application_hash'][:12], '| changed:', ', '.join(changed),flush=True)
    return True


def session(*, publish=False, pin=False):
    global _SESSION, _STAMPS
    if _SESSION is None:
        version, snapshot = inventory()
        expected = os.environ.get(SESSION_ENV)
        if expected and not pin and expected != version['application_hash']:
            raise RuntimeError('Thicc Tool source differs from the GUI session. Close and restart Thicc Tool.')
        _SESSION, _STAMPS = version, snapshot
    assert_unchanged()
    if pin:
        os.environ[SESSION_ENV] = _SESSION['application_hash']
        # The existing GUI pins the session before constructing App. Bind the
        # 064E UI adapter there; workers and headless consumers never install it.
        main=sys.modules.get('__main__')
        if Path(getattr(main,'__file__','') or '').name.lower()=='thicc_tool_gui.pyw':
            from morphology_reuse_ui import install
            install(main.App,main.te)

    if publish: register(_SESSION)
    if pin: print('[Patch 02J-I-G] Independent Hashes & Cache Dependencies completed | source inventory pinned',flush=True)
    return _SESSION


def assert_unchanged():
    global _STAMPS
    if _SESSION is None:
        return session()
    current = stamps(files(ROOT))
    if current != _STAMPS:
        version, current = inventory()
        if version['application_hash'] != _SESSION['application_hash']:
            raise RuntimeError('Thicc Tool source changed during this session. Close and restart Thicc Tool.')
        _STAMPS = current
    return _SESSION


def detection_keys(mode, debug):
    v = session()
    return {'detectors_hash':digest([v['detection_hash'],mode,bool(debug),v['classification_hash'] if mode=='fast' else None]),
            'classifier_hash':v['classification_hash'],
            'analysis_hash':digest([v['analysis_hash'],mode,bool(debug)])}


def morphology_key(engine=None):
    v = session()
    # Unknown engine is used by the Live signature: conservatively include both.
    keys = ['export_hash','postprocessing_hash']
    keys += ['ads_hash'] if engine in ('ADS','Direct Section') else ['legacy_hash'] if engine=='Legacy' else ['ads_hash','legacy_hash']
    return digest({'dependencies':{k:v[k] for k in keys},
                   'worker_protocol':v['files'].get('morphology_worker.py')})


def live_key(engine=None):
    v=session()
    return digest({'engine':morphology_key(engine),'baseline_protocol':v['files'].get('live_preview.py')})
