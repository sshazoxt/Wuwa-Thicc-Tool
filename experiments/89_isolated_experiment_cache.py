"""060: cross-snapshot isolated persistent cache and real Preview regression."""
EXPERIMENT_INFO = {
    'description':'Patch 060: isolated persistent experiment cache across disposable snapshots.',
    'objective':'Force production/research analyses, restore across snapshots, verify isolation and cached Preview.',
    'parameter_source':'saved', 'batch':True, 'writes':False,
    'parameters':'Legacy / Pear: hips=1.20, butt=1.10, thighs=1.15, calves=1.05, Belly=0, Normal bounce.',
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
import detection_cache as dc
import experiment_cache as ec
import morphology_context as mc
import thicc_edit as te
from analysis_context import AnalysisOptions, analysis_options
from experiment_worker import prepare_snapshot, saved_settings

FIXED={'preset':'pear','amounts':{'hips':1.20,'butt':1.10,'thighs':1.15,'calves':1.05},
       'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},
       'engine_profiles':{},'morphology_engine':'Legacy'}


def require(ok,message):
    if not ok: raise RuntimeError(message)


def fingerprint(mod):
    paths=sorted([p for p in (mod/'Meshes').rglob('*') if p.is_file() and p.suffix.lower()=='.buf']+list(mod.glob('*.ini')))
    return {str(p.relative_to(mod)):storage.sha256(p) for p in paths}


def production_index(source):
    uid=hashlib.sha256(storage.canonical_path(source).encode('utf-8')).hexdigest()[:32]
    return storage.CACHE_ROOT/'mods'/uid/'cache.json'


def checksum(path):
    return storage.sha256(path) if path.is_file() else None


def input_context_key(mod,opts):
    cfg=copy.deepcopy(te.DEFAULT_CFG)
    cfg.update(copy.deepcopy(storage.read_section(mod,'thicc.json',{}) or {}))
    ini=te.find_ini(str(mod)); draws=te.parse_draws(ini,{}, {})
    te.normalize_legacy_part_names(cfg,draws)
    return mc.key(mod,ini,cfg,opts)


def run_analysis(mod,opts,log,force=False,runner=te.run):
    t=time.perf_counter()
    try:
        with log.open('w',encoding='utf-8') as stream,contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
            result=dc.diagnose(mod,runner,te.find_ini,force=force,automatic_proposal=False,options=opts)
        require(result.get('ready'),'Analysis not ready: '+str(result.get('warnings')))
    except Exception:
        if log.exists(): print(log.read_text(encoding='utf-8',errors='replace')[-14000:],flush=True)
        raise
    return result,time.perf_counter()-t


def no_run(*a,**kw):
    raise RuntimeError('Cache HIT unexpectedly called the engine')


def main():
    t=time.perf_counter(); mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    source=Path(os.environ['THICC_EXPERIMENT_SOURCE_MOD']).resolve()
    require(storage.is_private(mod) and not storage.is_private(source),'Private snapshot and original source required')
    original_index=production_index(source); before_index=checksum(original_index)
    before_settings=copy.deepcopy(saved_settings(source)); before=fingerprint(mod)
    source_before=fingerprint(source)
    saved=copy.deepcopy(storage.read_section(mod,'thicc.json',{}) or {})
    if storage.read_section(mod,'thicc.json') is None: storage.write_section(mod,'thicc.json',saved)
    prod=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='production')
    research=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='research')
    with tempfile.TemporaryDirectory(prefix='thicc-089-') as tmp:
        root=Path(tmp); log=root/'analysis.log'; second=root/'model'
        # Two separate actual disposable models; no temporary path is in the persistent key.
        prepare_snapshot(mod,second)
        results={}; dirs={}; context_keys={}
        for opts in (prod,research):
            label=opts.analysis_profile
            with ec.activate(mod,source),analysis_options(opts):
                expected=dc.analysis_key(mod,te.find_ini,saved)
                dirs[label]=ec.directory(mod,expected,'analysis')
                result,seconds=run_analysis(mod,opts,log,force=True)
                require(result['_cache']['source']=='real','Force did not recalculate')
                require((dirs[label]/'analysis.json').is_file(),'Persistent analysis not saved')
                context_keys[label]=input_context_key(mod,opts)
                ctxdir=ec.context_directory(mod,context_keys[label])
                require((ctxdir/'context'/'anatomy.npz').is_file(),'Persistent numerical context not saved')
                results[label]=result
                print('[089] %s FORCE -> isolated analysis + context saved: PASS | %.3fs'%(label,seconds),flush=True)
            with ec.activate(second,source),analysis_options(opts):
                require(ec.directory(second,dc.analysis_key(second,te.find_ini,saved),'analysis')==dirs[label],'Snapshot path changed cache identity')
                hit,seconds=run_analysis(second,opts,log,runner=no_run)
                require(hit['_cache']['source']=='full_cache','Second snapshot did not hit full analysis')
                require(dc.canonical(hit['parts'])==dc.canonical(result['parts']),'Cached roles differ')
                require(Path(hit['ini']).resolve()==Path(te.find_ini(str(second))).resolve(),'Cached INI path points to old snapshot')
                context=mc.load(second,context_keys[label],len(np.fromfile(second/'Meshes'/'Position.buf',dtype=np.float32))//3)
                require(context is not None and context['profile']==label,'Numerical context not restored')
                require(set(context['rw'] or {})==set((mc.PRODUCTION_REGIONS if label=='production' else mc.REGIONS) if context['stickman'] else ()), 'Wrong regional weight inventory')
                print('[089] %s second snapshot -> FULL CACHE + NPZ HIT: PASS | %.3fs'%(label,seconds),flush=True)
        require(dirs['production']!=dirs['research'] and context_keys['production']!=context_keys['research'],'Profile collision')
        with ec.activate(second,source),analysis_options(prod):
            cfg=copy.deepcopy(saved); cfg.update(FIXED)
            require(dc.analysis_key(second,te.find_ini,cfg)==dc.analysis_key(second,te.find_ini,saved),'Morphology change invalidates key')
            changed=copy.deepcopy(saved); changed['landmarks']=dict(changed.get('landmarks',{}),waist=123.456)
            require(ec.directory(second,dc.analysis_key(second,te.find_ini,changed),'analysis')!=dirs['production'],'Anatomy change reused old signature')
            debug=AnalysisOptions(debug=True,detection_mode='fast',analysis_profile='research')
            with analysis_options(debug):
                require(ec.directory(second,dc.analysis_key(second,te.find_ini,saved),'analysis') not in dirs.values(),'Debug key collision')
            print('[089] Profiles / Debug / Wardrobe isolation and morphology reuse: PASS',flush=True)
            t0=time.perf_counter()
            try:
                with log.open('w',encoding='utf-8') as stream,contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
                    preview=te.run(str(second),'dry',config_override=copy.deepcopy(FIXED))
                require('[Context 059] HIT:' in log.read_text(encoding='utf-8'),'Preview did not restore numerical context')
                p=np.asarray(preview['preview_positions']); v=np.asarray(preview['generated_vectors'])
                require(p.ndim==2 and p.shape[1]==3 and p.size and v.size and np.isfinite(p).all() and np.isfinite(v).all(),'Invalid Preview')
            except Exception:
                if log.exists(): print(log.read_text(encoding='utf-8',errors='replace')[-14000:],flush=True)
                raise
            print('[089] Legacy cached PREVIEW SUCCESS | %.3fs'%(time.perf_counter()-t0),flush=True)
        require(not ec.active(second),'Experimental scope leaked')
        require(storage.read_section(mod,'thicc.json',{})==saved and storage.read_section(second,'thicc.json',{})==saved,'Wardrobe changed')
        require(fingerprint(mod)==before and fingerprint(second)==before and fingerprint(source)==source_before,'Geometry or INI changed')
        require(checksum(original_index)==before_index and saved_settings(source)==before_settings,'Production cache or settings changed')
        print('[089] Production index, settings, geometry and INI unchanged: PASS',flush=True)
    print('===== EXPERIMENT 89 — ISOLATED EXPERIMENT CACHE COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-t),flush=True)

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 89 — ISOLATED EXPERIMENT CACHE FAILED =====',flush=True)
        raise
