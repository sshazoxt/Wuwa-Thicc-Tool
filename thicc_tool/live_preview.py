"""Isolated, disposable live geometry preview. Never writes source mod files."""
from pathlib import Path
import json
import shutil
import sys
import pickle
import os
from cache_storage import copy_private_json

MESH_FILES=('Position.buf','Position.buf.orig','Vector.buf','Vector.buf.orig','Index.buf','Blend.buf','BlendRemapVertexVG.buf')

def signature(mod,ini,engine=None,cfg=None):
    from source_versions import live_key
    from context_fingerprint import accepted_fingerprint
    from generated_buffers import _source_records, source_geometry_hash, _expected_vertex_count
    from accepted_context import read_settings
    cfg = read_settings(mod) if cfg is None else cfg
    source = _source_records(mod,ini)
    n = _expected_vertex_count(source)
    if any((Path(mod)/'Meshes'/name).stat().st_size != n*stride for name,stride in (('Position.buf',12),('Vector.buf',8))):
        raise ValueError('Current buffer layout changed')
    return (("source_versions",live_key(engine)),
            ("original_geometry",source_geometry_hash(source)),
            ("anatomy_content",accepted_fingerprint(mod,cfg,n)))

def snapshot(mod,work,ini):
    source=Path(mod); root=Path(work)/'snapshot'; mesh=root/'Meshes'; mesh.mkdir(parents=True)
    for n in MESH_FILES:
        p=source/'Meshes'/n
        if p.is_file(): shutil.copyfile(p,mesh/n)
    if Path(ini).is_file(): shutil.copyfile(ini,root/Path(ini).name)
    copy_private_json(source,root)
    return root

def baseline_key(cfg):
    # Only Belly may change. Preserve every other config value conservatively.
    import morphology_pipeline as te
    cfg={**te.DEFAULT_CFG, **cfg}
    cfg.setdefault('virtual_subparts', {})
    cfg.pop('belly_morphology',None)
    cfg.pop('labels',None)  # presentation only
    cfg.pop('engine_profiles',None)  # active engine values are already present at the top level
    cfg.pop('waist_morphology',None)  # production does not execute experimental Waist
    return json.dumps(cfg,sort_keys=True,ensure_ascii=False,allow_nan=False)

def capture_baseline(d):
    import numpy as np
    return dict(key=baseline_key(d['cfg']), engine=d['cfg'].get('morphology_engine','Legacy'), original=d['P0'],
                base=np.asarray(d['new'],dtype=np.float32).copy(),
                central_axis=d.get('central_axis'), world_original=d.get('world_original'),
                base_exact=d['new'].copy() if len(d.get('central_axis',[])) else None,
                faces={n:d['tris'](n) for n in d['DRAWS']},
                data=dict(L=dict(d['L']),skin=list(d['SKIN']),garments=list(d['GARMENTS']),
                          active=list(d['reference']['active']),allow=d['allow'].copy(),
                          guard=d['guard'].copy(),arm=d['arm_influence'].copy(),H=d['H']))

def store_baseline(path,baseline,mod,ini,cfg=None,*,expected=None):
    current=signature(mod,ini,baseline.get('engine'),cfg)
    if expected is not None and current!=expected:
        raise ValueError('Live baseline inputs changed during generation')
    baseline=dict(baseline,signature=current)
    path=Path(path); tmp=path.with_suffix('.tmp')
    with tmp.open('wb') as f: pickle.dump(baseline,f,protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp,path)

def cached_belly(path,mod,ini,cfg):
    import numpy as np
    from morphology.belly import apply_belly
    if not path or not Path(path).is_file(): return None
    # Only accepts a cache created in the parent application's own temporary directory.
    try:
        with open(path,'rb') as f: b=pickle.load(f)
    except (OSError, ValueError, EOFError, pickle.UnpicklingError):
        return None
    if not isinstance(b,dict) or b.get('signature')!=signature(mod,ini,cfg.get('morphology_engine','Legacy'),cfg) or b.get('key')!=baseline_key(cfg): return None
    q,_=apply_belly(b['original'],b['base'],b['faces'],b['data'],cfg.get('belly_morphology',{}))
    if signature(mod,ini,cfg.get('morphology_engine','Legacy'),cfg)!=b['signature']:
        raise ValueError('Live context changed during cached generation')
    from central_bone_axis import to_world
    axis=b.get('central_axis')
    if axis is not None and len(axis):
        if b.get('base_exact') is not None:
            # Same rounding and untouched-vertex policy as the production pass.
            from morphology.belly import parameters
            if parameters(cfg.get('belly_morphology',{}))['depth']==0: q=b['base_exact']
        q=to_world(q,axis,b['world_original'],b['original'])
    return np.asarray(q,dtype=np.float32)

def run(mod,work,cache=None):
    import numpy as np
    import morphology_pipeline as te
    work=Path(work); cfg=json.loads((work/'request.json').read_text(encoding='utf-8'))
    ini=te.find_ini(mod)
    q=cached_belly(cache,mod,ini,cfg)
    if q is not None:
        print('[Live] Reused production baseline (Belly only).')
        np.save(work/'positions.npy',q,allow_pickle=False); return
    expected=signature(mod,ini,cfg.get('morphology_engine','Legacy'),cfg)
    root=snapshot(mod,work,ini)
    # Explicitly disable legacy Waist even if present in an old saved JSON.
    cfg['waist_morphology']={'enabled':False}
    baseline={}
    def observe(event,d):
        if event=='before_belly': baseline.update(capture_baseline(d))
    result=te.run_morphology(str(root),'dry',config_override=cfg,positions_only=True,observer=observe,persistent_context_source=mod)
    if not isinstance(result,dict) or result.get('preview_positions') is None: raise RuntimeError('Preview unavailable')
    np.save(work/'positions.npy',result['preview_positions'],allow_pickle=False)
    if baseline: store_baseline(work/'belly_baseline.pkl',baseline,mod,ini,cfg,expected=expected)

if __name__=='__main__': run(*sys.argv[1:])
