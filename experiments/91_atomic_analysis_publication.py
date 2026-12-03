"""062: run real production publication in a disposable cache and model."""
EXPERIMENT_INFO = {
    'description':'Patch 062: atomic production context publication, tested in isolated disposable storage.',
    'objective':'Analyze, Force proposal rejection/acceptance, and cached Legacy Preview without touching the original mod or cache.',
    'parameter_source':'saved','batch':True,'writes':False,
    'parameters':'Legacy / Pear: hips=1.20, butt=1.10, thighs=1.15, calves=1.05, Belly=0, Normal bounce.',
}
import contextlib,copy,os,pickle,shutil,time,tempfile,hashlib
from pathlib import Path
from unittest.mock import patch
import numpy as np
import cache_storage as storage
import detection_cache as dc
import morphology_context as mc
import thicc_edit as te
from analysis_context import AnalysisOptions,analysis_options
from experiment_worker import prepare_snapshot,saved_settings
FIXED={'preset':'pear','amounts':{'hips':1.20,'butt':1.10,'thighs':1.15,'calves':1.05},'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},'engine_profiles':{},'morphology_engine':'Legacy'}

def require(ok,message):
    if not ok: raise RuntimeError(message)

def fingerprint(mod):
    return {str(p.relative_to(mod)):storage.sha256(p) for p in sorted(list((mod/'Meshes').rglob('*'))+list(mod.glob('*.ini'))) if p.is_file()}

def analyze(mod,log,**kw):
    t=time.perf_counter()
    with log.open('w',encoding='utf8') as out,contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
        result=dc.diagnose(mod,te.run,te.find_ini,**kw)
    require(result.get('ready'),'Anatomy not ready: '+str(result.get('warnings')))
    return result,time.perf_counter()-t

def main():
    started=time.perf_counter();snapshot=Path(os.environ['THICC_MOD_DIR']).resolve()
    source=Path(os.environ['THICC_EXPERIMENT_SOURCE_MOD']).resolve()
    require(storage.is_private(snapshot) and source!=snapshot,'Private snapshot required')
    original_root=storage.CACHE_ROOT; uid=hashlib.sha256(storage.canonical_path(source).encode('utf8')).hexdigest()[:32]
    index=original_root/'mods'/uid/'cache.json'
    before_index=storage.sha256(index) if index.is_file() else None
    before_settings=copy.deepcopy(saved_settings(source)); before_source=fingerprint(source);before_snapshot=fingerprint(snapshot)
    opts=AnalysisOptions(analysis_profile='production',detection_mode='fast',debug=False)
    with tempfile.TemporaryDirectory(prefix='thicc-091-') as tmp:
        root=Path(tmp);model=root/'disposable-model';log=root/'analysis.log';prepare_snapshot(snapshot,model)
        # Run the production code path ONLY against a second disposable copy,
        # with all production-style cache writes redirected to a temporary root.
        (model/storage.PRIVATE_MARKER).unlink()
        try:
            with patch.object(storage,'CACHE_ROOT',root/'isolated-cache'),analysis_options(opts):
                ini=te.find_ini(str(model));settings=storage.read_section(model,'thicc.json',{}) or {}
                n=(model/'Meshes'/'Position.buf').stat().st_size//12
                initial,seconds=analyze(model,log,force=True,automatic_proposal=False,options=opts)
                directory=storage.mod_cache_dir(model); index_path=directory/'cache.json'
                expected=mc.normalized_key(model,ini,settings,opts)
                require(mc.load(model,expected,n) is not None,'Preserve context not published')
                require(storage.read_section(model,'thicc.json',{})==settings,'Preserve changed settings')
                print('[091] Force + Preserve -> analysis and numerical context published: PASS | %.3fs'%seconds,flush=True)
                def no_run(*a,**kw):raise RuntimeError('Analyze unexpectedly recalculated')
                hit=dc.diagnose(model,no_run,te.find_ini,options=opts)
                require(hit['_cache']['source']=='full_cache','Expected full analysis cache HIT')
                before=storage.read_json(index_path,{})
                proposal,seconds=analyze(model,log,force=True,options=opts)
                pending=storage.read_json(index_path,{})
                for name in ('settings','analysis','morphology_context','morphology_frame'):
                    require(before.get(name)==pending.get(name),'Pending proposal changed '+name)
                require(mc.load(model,expected,n) is not None,'Pending proposal destroyed old context')
                require(proposal.get('_proposal',{}).get('context_stage'),'No staged context in proposal')
                print('[091] Force proposal pending / rejected -> previous active context unchanged: PASS | %.3fs'%seconds,flush=True)
                # A proposal crosses the same pickle boundary as worker -> GUI.
                proposal=pickle.loads(pickle.dumps(proposal)); pending_bytes=index_path.read_bytes()
                with patch.object(storage,'atomic_json',side_effect=OSError('Injected index publication failure')):
                    try:dc.accept_proposal(model,copy.deepcopy(proposal),te.find_ini)
                    except OSError:pass
                    else:raise RuntimeError('Injected failure not raised')
                require(index_path.read_bytes()==pending_bytes,'Failed commit modified index')
                require(mc.load(model,expected,n) is not None,'Failed commit destroyed previous context')
                print('[091] Failed publication rollback: PASS',flush=True)
                dc.accept_proposal(model,proposal,te.find_ini)
                accepted=storage.read_section(model,'thicc.json',{})
                accepted_key=mc.normalized_key(model,ini,accepted,opts)
                require(mc.load(model,accepted_key,n) is not None,'Accepted context not published')
                require(dc.diagnose(model,no_run,te.find_ini,options=opts)['_cache']['source']=='full_cache','Accepted analysis not reusable')
                print('[091] Force accepted -> settings + analysis + NPZ committed: PASS',flush=True)
                t=time.perf_counter()
                with log.open('w',encoding='utf8') as out,contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
                    preview=te.run(str(model),'dry',config_override=copy.deepcopy(FIXED))
                require('[Context 059] HIT:' in log.read_text(encoding='utf8'),'Preview did not reuse committed context')
                for name in ('preview_positions','generated_vectors'):
                    arr=np.asarray(preview[name]);require(arr.size and np.isfinite(arr).all(),'Invalid '+name)
                print('[091] Legacy cached PREVIEW SUCCESS | %.3fs'%(time.perf_counter()-t),flush=True)
        except Exception:
            if log.exists(): print(log.read_text(encoding='utf8',errors='replace')[-14000:],flush=True)
            raise
    require(fingerprint(snapshot)==before_snapshot and fingerprint(source)==before_source,'Original model or snapshot changed')
    require(saved_settings(source)==before_settings and (storage.sha256(index) if index.is_file() else None)==before_index,'Production cache/settings changed')
    print('[091] Production settings, index, geometry and INI unchanged: PASS',flush=True)
    print('===== EXPERIMENT 91 — ATOMIC ANALYSIS PUBLICATION COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-started),flush=True)
if __name__=='__main__':
    try:main()
    except Exception:
        print('===== EXPERIMENT 91 — ATOMIC ANALYSIS PUBLICATION FAILED =====',flush=True);raise
