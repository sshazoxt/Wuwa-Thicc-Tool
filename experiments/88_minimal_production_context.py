"""059: real context save/load in an isolated temporary store, and Preview regression."""
EXPERIMENT_INFO = {
    'description': 'Patch 059: verify the minimal production context and cached Legacy/ADS Preview.',
    'objective': 'Measure NPZ/metadata reduction; compare cold and cached Legacy; execute cached ADS.',
    'parameter_source': 'saved', 'batch': True, 'writes': False,
    'parameters': 'Pear, hips=1.20, butt=1.10, thighs=1.15, calves=1.05, Belly=0, Normal bounce.',
}
import contextlib
import copy
import hashlib
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import numpy as np
import thicc_edit as te
import morphology_context as mc
from analysis_context import AnalysisOptions, analysis_options
from cache_storage import is_private, read_section, write_sections
from detection_cache import canonical

FIXED = {'preset':'pear','amounts':{'hips':1.20,'butt':1.10,'thighs':1.15,'calves':1.05},
         'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},
         'engine_profiles':{},'morphology_engine':'Legacy'}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fingerprint(mod):
    paths=sorted([p for p in (mod/'Meshes').rglob('*') if p.is_file() and not p.name.endswith('.orig')] + list(mod.glob('*.ini')))
    result={}
    for p in paths:
        h=hashlib.sha256()
        with p.open('rb') as f:
            for block in iter(lambda:f.read(1024*1024),b''):
                h.update(block)
        result[str(p.relative_to(mod))]=h.hexdigest()
    return result


def preview_ok(result):
    p=np.asarray(result['preview_positions']); v=np.asarray(result['generated_vectors'])
    require(p.ndim==2 and p.shape[1]==3 and len(p)>0 and np.isfinite(p).all(),'Invalid preview positions')
    require(v.size>0 and np.isfinite(v).all(),'Invalid preview vectors')
    return p,v


def main():
    started=time.perf_counter()
    mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    require(is_private(mod),'Run from Experiments with a private model snapshot.')
    before=fingerprint(mod)
    names=('thicc.json','thicc_detection_cache.json','thicc_analysis_cache.json')
    saved={k:copy.deepcopy(read_section(mod,k)) for k in names}
    prod=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='production')
    research=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='research')
    original_load=mc.load
    actual_private=mc.storage.is_private
    # Only the context store is redirected, and only during its explicit calls.
    # The production engine and source mod always retain their normal guards.
    with tempfile.TemporaryDirectory(prefix='thicc-088-context-') as folder:
        directory=Path(folder).resolve()
        (directory/'context').mkdir()
        capture={}
        def local_directory(owner):
            require(Path(owner).resolve()==mod,'Unexpected context owner in experiment')
            return directory
        def local_private(owner):
            return False if Path(owner).resolve()==mod else actual_private(owner)
        @contextlib.contextmanager
        def isolated_store():
            require(actual_private(mod),'Snapshot marker missing')
            with patch.object(mc.storage,'mod_cache_dir',side_effect=local_directory), patch.object(mc.storage,'is_private',side_effect=local_private):
                yield
        def observe(event,d):
            if event!='before_field' or capture:
                return
            # Capture from the real cold production run, before the field is applied.
            require(d['rw'] is not None,'Select a mod with reconstructed Stickman to measure regional-weight savings.')
            pm,pa=mc._pack(d)
            rm,ra=mc._pack(dict(d,options=research))
            require(set(pa)==set(ra)-{'rw_head','rw_arm_l','rw_arm_r'},'Unexpected production inventory')
            require(set(pm)==set(rm)-{'central_bone_graph'},'Unexpected metadata inventory')
            require('central_bone_graph' in rm and 'central_bone_graph' not in pm,'Full graph not isolated')
            require(all(np.array_equal(pa[k],ra[k]) and pa[k].dtype==ra[k].dtype for k in pa),'Functional arrays differ')
            ref=directory/'research_reference.npz'
            np.savez(ref,**ra)
            with np.load(ref,allow_pickle=False) as z:
                full=mc._unpack(rm,z,d['N'])
            require(set(full['rw'])==set(mc.REGIONS),'Research weight inventory incomplete')
            require(np.array_equal(full['central_axis'],d['central_axis']),'Research axis differs')
            expected=mc.key(mod,d['ini'],d['context_input_cfg'],prod)
            with isolated_store():
                require(mc.save(mod,expected,d),'Production sidecar could not be saved')
                minimal=original_load(mod,expected,d['N'])
            require(minimal is not None,'Production sidecar could not be loaded')
            require(set(minimal['rw'])==set(mc.PRODUCTION_REGIONS),'Minimal weight inventory differs')
            require(np.array_equal(minimal['central_axis'],full['central_axis']),'Validated axis differs')
            require('central_bone_graph' not in minimal,'Research graph persisted in production')
            # No data from a different model or a different anatomy key is allowed.
            with isolated_store():
                require(original_load(mod,dict(expected,settings_hash='invalid'),d['N']) is None,'Invalid key was accepted')
            prod_size=(directory/'context'/'anatomy.npz').stat().st_size
            research_size=ref.stat().st_size
            capture.update(key=expected,vertices=d['N'],production_bytes=prod_size,research_bytes=research_size,
                           metadata_saved=len(canonical(rm))-len(canonical(pm)),anchors=len(minimal['central_axis']),hits=0)
        def checked_load(owner,expected,N):
            require(expected==capture['key'] and N==capture['vertices'],'Preview requested a different anatomical context')
            with isolated_store():
                result=original_load(owner,expected,N)
            require(result is not None,'Expected a real disk context HIT; refusing to silently recompute')
            capture['hits']+=1
            return result
        def run(engine,*,cold=False):
            t=time.perf_counter()
            kwargs={'config_override':copy.deepcopy(dict(FIXED,morphology_engine=engine))}
            if cold:
                kwargs['observer']=observe
                ctx=contextlib.nullcontext()
            else:
                kwargs['persistent_context_source']=str(mod)
                ctx=patch.object(mc,'load',side_effect=checked_load)
            # Keep a detailed log available on failure, without replaying large reports on success.
            logfile=directory/'preview.log'
            try:
                with logfile.open('w',encoding='utf-8') as quiet, analysis_options(prod), ctx, contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                    result=te.run(str(mod),'dry',**kwargs)
                p,v=preview_ok(result)
            except Exception:
                if logfile.exists(): print(logfile.read_text(encoding='utf-8',errors='replace')[-12000:],flush=True)
                raise
            return p,v,time.perf_counter()-t
        try:
            if saved['thicc.json'] is None:
                write_sections(mod,{'thicc.json':{}})
            settings=copy.deepcopy(read_section(mod,'thicc.json',{}))
            p0,v0,t0=run('Legacy',cold=True)
            require(bool(capture),'Real Preview never reached the context capture point')
            print('[088] Production / Research inventory: PASS',flush=True)
            print('[088] Real NPZ save + load + invalid-key rejection: PASS',flush=True)
            a,b=capture['research_bytes'],capture['production_bytes']
            print('[088] NPZ full %.3f MB | production %.3f MB | saved %.3f MB (%.2f%%)'%(a/1e6,b/1e6,(a-b)/1e6,100*(a-b)/a),flush=True)
            print('[088] Graph/metadata saved %.3f MB | central axis %d anchors: PASS'%(capture['metadata_saved']/1e6,capture['anchors']),flush=True)
            print('[088] Legacy cold PREVIEW SUCCESS | %.3fs'%t0,flush=True)
            p1,v1,t1=run('Legacy')
            require(p0.dtype==p1.dtype and v0.dtype==v1.dtype and p0.tobytes()==p1.tobytes() and v0.tobytes()==v1.tobytes(),'Cold and cached Legacy buffers differ')
            require(capture['hits']==1,'Legacy did not restore the disk context')
            print('[088] Legacy cached PREVIEW SUCCESS | %.3fs | positions and vectors bit-identical'%t1,flush=True)
            del p0,v0,p1,v1
            p2,v2,t2=run('Direct Section')
            require(capture['hits']==2,'ADS did not restore the disk context')
            print('[088] ADS cached PREVIEW SUCCESS | %.3fs'%t2,flush=True)
            del p2,v2
            require(fingerprint(mod)==before,'Geometry or INI changed')
            require(canonical(read_section(mod,'thicc.json',{}))==canonical(settings),'Saved Wardrobe or settings changed')
            print('[088] Geometry, INI and saved settings unchanged: PASS',flush=True)
        finally:
            write_sections(mod,saved)
    print('===== EXPERIMENT 88 — MINIMAL PRODUCTION CONTEXT COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-started),flush=True)


if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 88 — MINIMAL PRODUCTION CONTEXT FAILED =====',flush=True)
        raise
