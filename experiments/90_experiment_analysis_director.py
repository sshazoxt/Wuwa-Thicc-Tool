"""061: real director preflight and cached Preview, without manual activation."""
EXPERIMENT_INFO = {
    'description': 'Patch 061: declarative analysis director and private persistent cache.',
    'objective': 'Verify automatic propagation of policy, preflight result and cached Legacy Preview.',
    'parameter_source': 'saved', 'batch': True, 'writes': False,
    'parameters': 'Legacy/Pear: hips=1.20, butt=1.10, thighs=1.15, calves=1.05, Belly=0.',
    'analysis': {'profile': 'research', 'action': 'analyze', 'detection_mode': 'fast',
                 'debug': False, 'wardrobe_policy': 'preserve', 'persistent_cache': True},
}
import contextlib
import copy
import hashlib
import os
from pathlib import Path
import tempfile
import time
import numpy as np
import cache_storage as storage
import experiment_cache as ec
import thicc_edit as te
from analysis_context import AnalysisOptions
from experiment_analysis import current_policy, analysis_result
from experiment_worker import saved_settings

FIXED={'preset':'pear','amounts':{'hips':1.20,'butt':1.10,'thighs':1.15,'calves':1.05},
       'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},
       'engine_profiles':{},'morphology_engine':'Legacy'}


def require(ok,message):
    if not ok: raise RuntimeError(message)


def fingerprint(mod):
    paths=sorted([p for p in (mod/'Meshes').rglob('*') if p.is_file() and p.suffix.lower()=='.buf']+list(mod.glob('*.ini')))
    return {str(p.relative_to(mod)):storage.sha256(p) for p in paths}


def main():
    started=time.perf_counter(); mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    source=Path(os.environ['THICC_EXPERIMENT_SOURCE_MOD']).resolve()
    require(storage.is_private(mod) and not storage.is_private(source),'Private snapshot required')
    policy=current_policy(); opts=AnalysisOptions()
    require(policy.profile=='research' and policy.action=='analyze' and policy.wardrobe_policy=='preserve' and policy.persistent_cache,'Wrong director policy')
    require(opts.analysis_profile=='research' and opts.effective_detection_mode=='fast' and not opts.debug and ec.active(mod),'Options/cache scope not propagated')
    result=analysis_result(); require(result.get('ready') and not result.get('_proposal'),'Invalid preflight')
    print('[090] Declarative policy + active research scope: PASS',flush=True)
    print('[090] Director preflight ready | source=%s | %.3fs'%(result['_cache']['source'],result['_cache']['seconds']),flush=True)
    uid=hashlib.sha256(storage.canonical_path(source).encode('utf8')).hexdigest()[:32]
    index=storage.CACHE_ROOT/'mods'/uid/'cache.json'; checksum=lambda:storage.sha256(index) if index.is_file() else None
    before_index=checksum(); before_settings=copy.deepcopy(saved_settings(source)); before=fingerprint(mod); source_before=fingerprint(source)
    private_settings=copy.deepcopy(storage.read_section(mod,'thicc.json',{}))
    # No manual activation, no explicit options, no repeated diagnose.
    t=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='thicc-090-') as tmp:
        log=Path(tmp)/'preview.log'
        try:
            with log.open('w',encoding='utf8') as stream,contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
                preview=te.run(str(mod),'dry',config_override=copy.deepcopy(FIXED))
            p=np.asarray(preview['preview_positions']); v=np.asarray(preview['generated_vectors'])
            require(p.ndim==2 and p.shape[1]==3 and p.size and v.size and np.isfinite(p).all() and np.isfinite(v).all(),'Invalid Preview')
            require('[Context 059] HIT:' in log.read_text(encoding='utf8'),'Preview did not restore director context')
        except Exception:
            if log.exists(): print(log.read_text(encoding='utf8',errors='replace')[-14000:],flush=True)
            raise
    print('[090] Legacy cached PREVIEW SUCCESS | %.3fs'%(time.perf_counter()-t),flush=True)
    require(storage.read_section(mod,'thicc.json',{})==private_settings,'Private Wardrobe changed during Preview')
    require(fingerprint(mod)==before and fingerprint(source)==source_before and checksum()==before_index and saved_settings(source)==before_settings,'Production or snapshot inputs changed during Preview')
    print('[090] Geometry, INI and saved settings unchanged during Preview: PASS',flush=True)
    print('===== EXPERIMENT 90 — EXPERIMENT ANALYSIS DIRECTOR COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-started),flush=True)

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 90 — EXPERIMENT ANALYSIS DIRECTOR FAILED =====',flush=True)
        raise
