"""056 smoke test: independent analysis policy and unchanged Preview engines."""
EXPERIMENT_INFO = {
    'description': 'Patch 056: force/preserve, cache hit and fixed-parameter Preview smoke test.',
    'objective': 'Check analysis options and successful Legacy/ADS dry previews without modifying the source mod.',
    'parameter_source': 'saved', 'batch': True, 'writes': False,
    'parameters': 'Fixed pear: hips=1.2, butt=1.1, thighs=1.15, calves=1.05; Belly=0; normal bounce.',
}
import contextlib
import copy
import hashlib
import os
from pathlib import Path
import time
import numpy as np
import thicc_edit as te
from analysis_context import AnalysisOptions, analysis_options
from cache_storage import is_private, read_section, write_section
from detection_cache import diagnose, anatomy_settings, hashes


def fingerprint(mod):
    paths = sorted([p for p in (mod/'Meshes').rglob('*') if p.is_file() and not p.name.endswith('.orig')] + list(mod.glob('*.ini')))
    return {str(p.relative_to(mod)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main():
    started=time.perf_counter()
    mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    if not is_private(mod):
        raise RuntimeError('Run from Experiments: a private snapshot is required.')
    before=fingerprint(mod)
    if read_section(mod,'thicc.json') is None:
        # Prevent the dry engine from persisting initial defaults; private only.
        write_section(mod,'thicc.json',{})
    saved=copy.deepcopy(read_section(mod,'thicc.json',{}))
    opts=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='production')
    research=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='research')
    assert AnalysisOptions(debug=True).analysis_profile=='research'
    assert AnalysisOptions(debug=True).effective_detection_mode=='full'
    ini=te.find_ini(str(mod))
    assert hashes(mod,ini,opts)['detectors_hash'] != hashes(mod,ini,research)['detectors_hash']
    with analysis_options(research):
        assert AnalysisOptions()==research
    assert AnalysisOptions().analysis_profile=='production'
    print('[085] Profile scope and cache identity: PASS',flush=True)
    # This is the exact future Wardrobe-aware action, invoked explicitly here.
    with open(os.devnull,'w',encoding='utf-8') as quiet:
        with contextlib.redirect_stdout(quiet):
            res=diagnose(mod,te.run,te.find_ini,force=True,automatic_proposal=False,options=opts)
        if not isinstance(res,dict) or not res.get('ready'):
            raise RuntimeError('Analysis not ready: '+str((res or {}).get('warnings',[])))
        assert '_proposal' not in res
        assert res['_cache']['source']=='real',res['_cache']
        assert anatomy_settings(read_section(mod,'thicc.json',{}))==anatomy_settings(saved),'Wardrobe settings changed'
        print('[085] Force + Preserve: PASS',flush=True)
        def no_run(*args,**kwargs):
            raise AssertionError('Analyze unexpectedly recalculated instead of using the private cache')
        with contextlib.redirect_stdout(quiet):
            hit=diagnose(mod,no_run,te.find_ini,options=opts)
        assert hit['_cache']['source']=='full_cache'
        assert res['parts']==hit['parts'] or [list(x) for x in res['parts']]==[list(x) for x in hit['parts']]
        print('[085] Analyze cache HIT: PASS',flush=True)
        # Real Preview path (not positions_only): includes shading/vector generation.
        fixed={'preset':'pear','amounts':{'hips':1.2,'butt':1.1,'thighs':1.15,'calves':1.05},
               'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},'engine_profiles':{}}
        for engine in ('Legacy','Direct Section'):
            t=time.perf_counter()
            with analysis_options(opts), contextlib.redirect_stdout(quiet):
                result=te.run(str(mod),'dry',config_override={**fixed,'morphology_engine':engine})
            p=np.asarray(result['preview_positions']); v=np.asarray(result['generated_vectors'])
            assert p.ndim==2 and p.shape[1]==3 and len(p)>0 and np.isfinite(p).all()
            assert v.size>0 and np.isfinite(v).all()
            assert fingerprint(mod)==before,'Preview changed a model buffer or INI'
            assert anatomy_settings(read_section(mod,'thicc.json',{}))==anatomy_settings(saved),'Preview changed Wardrobe'
            print('[085] %s PREVIEW SUCCESS | %.3fs'%('ADS' if engine=='Direct Section' else engine,time.perf_counter()-t),flush=True)
    print('===== EXPERIMENT 85 — ANALYSIS POLICY PREVIEW COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-started),flush=True)

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 85 — ANALYSIS POLICY PREVIEW FAILED =====',flush=True)
        raise
