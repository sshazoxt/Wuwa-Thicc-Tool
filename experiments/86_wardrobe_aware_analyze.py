"""057 integration smoke test: normal Analyze routes to cache or Force+Preserve."""
EXPERIMENT_INFO = {
    'description': 'Patch 057: Wardrobe-aware Analyze, morphology-only cache hit and one real Preview.',
    'objective': 'Confirm automatic cache routing after a saved role edit without changing the original mod.',
    'parameter_source': 'saved', 'batch': True, 'writes': False,
    'parameters': 'Legacy / Pear: hips=1.20, butt=1.10, thighs=1.15, calves=1.05, Belly=0, Normal bounce.',
}
import contextlib
import copy
import hashlib
import io
import os
from pathlib import Path
import time
import numpy as np
import thicc_edit as te
from analysis_context import AnalysisOptions, analysis_options
from cache_storage import is_private, read_section, write_section
from detection_cache import diagnose, anatomy_settings

FIXED = {'preset':'pear','amounts':{'hips':1.20,'butt':1.10,'thighs':1.15,'calves':1.05},
         'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},
         'engine_profiles':{},'morphology_engine':'Legacy'}


def fingerprint(mod):
    paths = sorted([p for p in (mod/'Meshes').rglob('*') if p.is_file() and not p.name.endswith('.orig')] + list(mod.glob('*.ini')))
    return {str(p.relative_to(mod)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    started=time.perf_counter()
    mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    require(is_private(mod),'Run from Experiments: a private snapshot is required.')
    before=fingerprint(mod)
    original=copy.deepcopy(read_section(mod,'thicc.json'))
    if original is None:
        write_section(mod,'thicc.json',{})
    saved=copy.deepcopy(read_section(mod,'thicc.json',{}))
    opts=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='production')
    def no_run(*args,**kwargs):
        raise RuntimeError('Analyze unexpectedly called the engine on a cache HIT')
    def analyze(runner=te.run):
        log=io.StringIO()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                result=diagnose(mod,runner,te.find_ini,options=opts)
            except Exception:
                # Expose the actual engine diagnostic on errors only.
                import sys
                print(log.getvalue(),file=sys.__stdout__,flush=True)
                raise
        return result,log.getvalue()
    try:
        # The first call may be a hit if another script has used the same
        # private snapshot. Explicitly seed a valid cache for the route tests.
        res,log=analyze()
        require(isinstance(res,dict) and res.get('ready'), 'Initial anatomy not ready: '+str(res.get('warnings',[])))
        require('_proposal' not in res,'Private normal Analyze produced an automatic proposal')
        require(anatomy_settings(read_section(mod,'thicc.json',{}))==anatomy_settings(saved),'Private Analyze replaced saved Wardrobe')
        hit,log=analyze(no_run)
        require(hit['_cache']['source']=='full_cache','Unchanged Analyze did not hit cache')
        print('[086] Unchanged Analyze -> FULL CACHE: PASS',flush=True)
        settings=copy.deepcopy(saved)
        settings.update(copy.deepcopy(FIXED))
        write_section(mod,'thicc.json',settings)
        hit,log=analyze(no_run)
        require(hit['_cache']['source']=='full_cache','Morphology-only edit invalidated analysis')
        require(hit['cfg']['amounts']==FIXED['amounts'] and hit['cfg']['morphology_engine']=='Legacy','Cache restored stale morphology')
        print('[086] Morphology-only edit -> FULL CACHE: PASS',flush=True)
        # Pick a non-anatomical unsplit garment from this mod, never a fixed
        # component or a hard-coded Suoming draw. Change only its role.
        anatomy=set(res['cfg'].get('anatomy',[]))|set(settings.get('anatomy',[]))
        split=set(res.get('split_parents',[]))|set(settings.get('virtual_subparts',{}))
        def garment_candidate(row):
            n,role=row[:2]
            children=res.get('subparts',{}).get(n,[])
            return role=='garment' and n not in anatomy and n not in split and not any(c.get('anatomy') for c in children)
        candidate=next((row[0] for row in res['parts'] if garment_candidate(row)),None)
        require(candidate is not None,'No non-anatomical, unsplit Clothing part available for a safe test edit.')
        for key in ('skin','move','freeze'):
            settings[key]=[n for n in settings.get(key,[]) if n!=candidate]
        settings['freeze'].append(candidate)
        write_section(mod,'thicc.json',settings)
        expected=copy.deepcopy(settings)
        print('[086] Private Wardrobe edit: %s | Clothing -> Frozen'%candidate,flush=True)
        changed,log=analyze()
        require('[Analysis 057] Analyze MISS -> Force + Preserve' in log,'Wardrobe edit did not select Force + Preserve')
        require(changed['_cache']['source']=='real','Wardrobe edit did not recalculate detection')
        require('_proposal' not in changed,'Wardrobe edit was treated as an automatic proposal')
        require(dict((row[0],row[1]) for row in changed['parts']).get(candidate)=='frozen','Manual Frozen role not reflected in effective roles')
        require(anatomy_settings(read_section(mod,'thicc.json',{}))==anatomy_settings(expected),'Saved Wardrobe replaced')
        require(changed.get('ready'),'Edited anatomy is not ready: '+str(changed.get('warnings',[])))
        print('[086] Wardrobe edit -> FORCE + PRESERVE: PASS',flush=True)
        hit,log=analyze(no_run)
        require(hit['_cache']['source']=='full_cache','Edited Wardrobe snapshot was not reusable')
        require(dict((row[0],row[1]) for row in hit['parts']).get(candidate)=='frozen','Cached effective role lost the edit')
        print('[086] Analyze after Wardrobe edit -> FULL CACHE: PASS',flush=True)
        t=time.perf_counter()
        # Full production dry Preview, including vector generation; no GUI or render.
        with open(os.devnull,'w',encoding='utf-8') as quiet, analysis_options(opts), contextlib.redirect_stdout(quiet):
            result=te.run(str(mod),'dry',config_override=copy.deepcopy(FIXED))
        p=np.asarray(result['preview_positions']); v=np.asarray(result['generated_vectors'])
        require(p.ndim==2 and p.shape[1]==3 and len(p)>0 and np.isfinite(p).all(),'Invalid Preview positions')
        require(v.size>0 and np.isfinite(v).all(),'Invalid Preview vectors')
        require(fingerprint(mod)==before,'Preview changed a model buffer or INI')
        require(anatomy_settings(read_section(mod,'thicc.json',{}))==anatomy_settings(expected),'Preview replaced edited Wardrobe')
        print('[086] Legacy PREVIEW SUCCESS | %.3fs'%(time.perf_counter()-t),flush=True)
        print('[086] Geometry and INI unchanged: PASS',flush=True)
    finally:
        # This affects only the disposable snapshot. Do not leave test settings
        # behind for a subsequent script in the same experiment workspace.
        from cache_storage import write_sections
        write_sections(mod,{'thicc.json':original,'thicc_analysis_cache.json':None})
    print('===== EXPERIMENT 86 — WARDROBE AWARE ANALYZE COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-started),flush=True)

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 86 — WARDROBE AWARE ANALYZE FAILED =====',flush=True)
        raise
