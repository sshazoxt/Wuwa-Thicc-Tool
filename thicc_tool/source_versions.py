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

# ADS uses residual Legacy glutes/calves and shared postprocessing: those
# modules deliberately affect both engines. Shared thicc_edit.py is conservative.
UI_ONLY = {'thicc_tool_gui.pyw', 'viewer3d.py', 'morphology_help.py',
           'environment_check.py', 'experiment_parameters.py', 'experiment_runner.py',
           'experiment_worker.py', 'experiment_workspace.py', 'library_experiment_analysis.py',
           'test_runner.py', 'morphology/engine.py', 'morphology/regional.py', 'morphology/viewer.py',
           'live_preview.py', 'analysis_worker.py', 'morphology_history.py', 'morphology_history_dialog.py', 'generated_buffers.py'}
DETECTION = {'analysis_context.py', 'wwmi_role_evidence.py', 'wwmi_structure.py',
             'skeleton.py', 'shape_recognition.py', 'surface_classifier.py',
             'surface_evidence.py', 'surface_profile.py', 'surface_relations.py',
             'torso_profile.py', 'detection_cache.py', 'cache_storage.py', 'source_versions.py'}
ANATOMY = {'anatomical_reconstruction.py', 'virtual_subparts.py', 'joint_profile.py', 'morphology_context.py', 'central_bone_axis.py'}
MEASURE = {'morphology/calibration.py', 'morphology/geometry.py'}
ADS = {'morphology/ads.py', 'morphology/ads_curves.py', 'morphology/ads_profiles.json',
       'morphology/direct_hips.py', 'morphology/direct_thighs.py'}
LEGACY = {'morphology/legacy_hip_repair.py'}
FIELD_SHARED = {'continuous_field.py', 'hip_thigh_profile.py', 'silhouette_target.py',
                'morphology/glutes.py', 'morphology/hips.py', 'morphology/legs.py',
                'morphology/rounding.py', 'morphology/refinement.py'}
POST = {'anatomical_transition.py', 'arm_protection.py', 'clothing_adaptation.py',
        'displacement_smoothing.py', 'final_regularization.py', 'inner_thigh.py',
        'seam_guard.py', 'waist_morphology.py', 'morphology/belly.py'}
EXPORT = {'adaptive_normals.py', 'morphology/experimental_apply.py'}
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
    tree = ast.parse(raw)
    parts = [ast.dump(n, include_attributes=False) for n in ast.walk(tree)
             if (isinstance(n, ast.FunctionDef) and n.name in ('find_ini','parse_draws','load_bones','verts','tris','normalize_legacy_part_names','draw_triangles') or
                 isinstance(n, ast.Assign) and any(isinstance(t,ast.Name) and t.id=='DRAW_RE' for t in n.targets))]
    # Include the actual production loading pipeline: original positions,
    # index/base-vertex validation, options, and construction of AnalysisContext.
    run = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
    for n in run.body:
        parts.append(ast.dump(n, include_attributes=False))
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('automatic_evidence','cached_context') for t in n.targets):
            break
    # If the detection boundary disappears in a future refactor the entire
    # run is hashed, rather than risking silently stale detector evidence.
    return parts


def inventory(root=ROOT):
    paths = files(root); before = stamps(paths)
    raw = {n:p.read_bytes() for n,p in paths.items()}
    if before != stamps(files(root)):
        raise RuntimeError('Thicc Tool source changed while hashing; restart the application.')
    hashes = {n:hashlib.sha256(data).hexdigest() for n,data in raw.items()}
    env = {'schema': VERSION_SCHEMA, 'storage_schema':storage.SCHEMA, 'python': sys.version,
           'numpy': np.__version__, 'scipy': scipy.__version__}
    cls, det = ast_parts(raw['detection002/fusion.py'])
    loader = loader_ast(raw['thicc_edit.py'])
    known = UI_ONLY | DETECTION | ANATOMY | MEASURE | ADS | LEGACY | FIELD_SHARED | POST | EXPORT | RUNTIME_FILES | {'thicc_edit.py'}
    # New modules not yet assigned are shared conservatively, never ignored.
    unknown = {n for n in hashes if n not in known and not n.startswith('detection002/')}
    common = unknown | {'requirements.txt'}
    def group(names):
        return {n: hashes[n] for n in sorted(names) if n in hashes}
    def key(names, **deps):
        return digest({'env':env, 'files':group(names), 'dependencies':deps})
    detector_files = DETECTION | common | {n for n in hashes if n.startswith('detection002/') and n!='detection002/fusion.py'}
    detection = key(detector_files, fusion=det, loader=loader)
    classifier = key(set(), classifier=cls)
    # Subpart recognition calls measurement/contour code before final Anatomy.
    anatomy = key(ANATOMY | MEASURE | common | {'thicc_edit.py'}, detection=detection, classifier=classifier)
    measurements = key(MEASURE | common, anatomy=anatomy)
    analysis = key(set(), anatomy=anatomy, measurements=measurements)
    post = key(POST | common)
    export = key(EXPORT | common)
    shared = key(FIELD_SHARED | common, analysis=analysis, postprocessing=post)
    # Legacy imports ENGINES from direct_hips, but not the DirectHipField.
    direct = ast.parse(raw['morphology/direct_hips.py']) if 'morphology/direct_hips.py' in raw else None
    engines = [ast.dump(n, include_attributes=False) for n in direct.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='ENGINES' for t in n.targets)] if direct else []
    legacy = key(LEGACY, shared=shared, engines=engines)
    ads = key(ADS, shared=shared)
    application = digest({'env':env,'files':hashes})
    return {'schema':VERSION_SCHEMA,'application_hash':application,'detection_hash':detection,
            'classification_hash':classifier,'anatomy_hash':anatomy,'measurements_hash':measurements,
            'analysis_hash':analysis,'legacy_hash':legacy,'ads_hash':ads,
            'postprocessing_hash':post,'export_hash':export,'environment':env,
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
    if pin: os.environ[SESSION_ENV] = _SESSION['application_hash']
    if publish: register(_SESSION)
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
    keys = ['analysis_hash','export_hash','postprocessing_hash']
    keys += ['ads_hash'] if engine in ('ADS','Direct Section') else ['legacy_hash'] if engine=='Legacy' else ['ads_hash','legacy_hash']
    return digest({'dependencies':{k:v[k] for k in keys},
                   'baseline_protocol':{n:v['files'].get(n) for n in ('live_preview.py','analysis_worker.py')}})
