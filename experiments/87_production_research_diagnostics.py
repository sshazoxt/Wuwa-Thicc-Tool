"""058: compare Production and Research with identical Fast detection and one real Preview."""
EXPERIMENT_INFO = {
    'description': 'Patch 058: verify diagnostic gating without changing functional analysis or Preview.',
    'objective': 'Compare forced Production and Research (both Fast), then run Legacy Preview.',
    'parameter_source': 'saved', 'batch': True, 'writes': False,
    'parameters': 'Pear, Legacy, hips=1.20, butt=1.10, thighs=1.15, calves=1.05, Belly=0, Normal bounce.',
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
from cache_storage import is_private, read_section, write_sections
from detection_cache import diagnose, canonical, anatomy_settings

MARKERS = ('MESH SKELETON CONNECTIVITY', 'PELVIS / LEG BRANCH DIAGNOSTIC',
           'HEAD PATH DIAGNOSTIC', 'CLASSIFICATION PROVENANCE', 'LEG ROOT 3D DIAGNOSTIC',
           'COMPONENT DIAGNOSTIC', 'FILTER DIAGNOSTIC', 'COORDINATE DIAGNOSTIC', 'ANATOMY STRUCTURE')
FIXED = {'preset':'pear','amounts':{'hips':1.20,'butt':1.10,'thighs':1.15,'calves':1.05},
         'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},
         'engine_profiles':{},'morphology_engine':'Legacy'}

def require(condition, message):
    if not condition: raise RuntimeError(message)

def fingerprint(mod):
    paths = sorted([p for p in (mod/'Meshes').rglob('*') if p.is_file() and not p.name.endswith('.orig')] + list(mod.glob('*.ini')))
    return {str(p.relative_to(mod)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}

def main():
    started=time.perf_counter()
    mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    require(is_private(mod),'Run through Experiments with a private snapshot.')
    before=fingerprint(mod)
    sections=('thicc.json','thicc_detection_cache.json','thicc_analysis_cache.json')
    saved={k:copy.deepcopy(read_section(mod,k)) for k in sections}
    prod=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='production')
    research=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='research')
    def fresh(opts):
        buf=io.StringIO(); t=time.perf_counter()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            result=diagnose(mod,te.run,te.find_ini,force=True,automatic_proposal=False,options=opts)
        if not isinstance(result,dict) or not result.get('ready'):
            print(buf.getvalue()); raise RuntimeError('Anatomy not ready: '+str(result))
        require(result['_cache']['source']=='real','Expected fresh analysis')
        return result,buf.getvalue(),time.perf_counter()-t
    try:
        if saved['thicc.json'] is None: write_sections(mod,{'thicc.json':{}})
        expected=anatomy_settings(read_section(mod,'thicc.json',{}))
        a,log_a,ta=fresh(prod)
        unexpected=[m for m in MARKERS if m in log_a]
        require(not unexpected,'Production emitted gated diagnostics: '+str(unexpected))
        print('[087] Production diagnostics omitted: PASS | %.3fs'%ta,flush=True)
        b,log_b,tb=fresh(research)
        present=[m for m in MARKERS if m in log_b]
        require('COMPONENT DIAGNOSTIC' in present and 'FILTER DIAGNOSTIC' in present and 'COORDINATE DIAGNOSTIC' in present,'Research diagnostics not restored: '+str(present))
        print('[087] Research diagnostics enabled: PASS | %.3fs | %d/%d report types'%(tb,len(present),len(MARKERS)),flush=True)
        for key in ('parts','subparts','split_parents','landmarks','natural','warnings','ready','skeleton_status','central_axis','central_axis_available','central_axis_stickman_complete','full_body','arf_recovered'):
            require(canonical(a.get(key))==canonical(b.get(key)),'Functional result differs: '+key)
        require(canonical(anatomy_settings(a['cfg']))==canonical(anatomy_settings(b['cfg'])),'Effective Wardrobe differs')
        def votes(r):
            return {n:{k:e.get(k) for k in ('role','score','coverage','contributions','score_bounds','partial_score','skipped_detectors')} for n,e in r['role_evidence'].items()}
        require(canonical(votes(a))==canonical(votes(b)),'Weighted evidence differs')
        print('[087] Roles, weighted scores, subparts, landmarks and central axis identical: PASS',flush=True)
        require(anatomy_settings(read_section(mod,'thicc.json',{}))==expected,'Saved Wardrobe changed')
        print('[087] Production %.3fs | Research %.3fs | Research - Production %+.3fs'%(ta,tb,tb-ta),flush=True)
        t=time.perf_counter()
        with analysis_options(prod), open(os.devnull,'w',encoding='utf-8') as quiet, contextlib.redirect_stdout(quiet):
            preview=te.run(str(mod),'dry',config_override=copy.deepcopy(FIXED))
        p=np.asarray(preview['preview_positions']); v=np.asarray(preview['generated_vectors'])
        require(p.ndim==2 and p.shape[1]==3 and len(p)>0 and np.isfinite(p).all(),'Invalid positions')
        require(v.size>0 and np.isfinite(v).all(),'Invalid vectors')
        require(fingerprint(mod)==before,'Geometry or INI changed')
        require(anatomy_settings(read_section(mod,'thicc.json',{}))==expected,'Saved Wardrobe changed during Preview')
        print('[087] Legacy PREVIEW SUCCESS | %.3fs'%(time.perf_counter()-t),flush=True)
        print('[087] Geometry, INI and Wardrobe unchanged: PASS',flush=True)
    finally:
        write_sections(mod,saved)
    print('===== EXPERIMENT 87 — PRODUCTION RESEARCH DIAGNOSTICS COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-started),flush=True)

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 87 — PRODUCTION RESEARCH DIAGNOSTICS FAILED =====',flush=True)
        raise
