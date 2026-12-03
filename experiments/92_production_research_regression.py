"""063: integrated regression of patches 056–062 on a disposable model."""
EXPERIMENT_INFO = {
    'description':'Patch 063: integrated Production/Research regression with both morphological engines.',
    'objective':'Verify analysis equivalence, cache identities, director scope, atomic publication and exact Legacy/ADS previews.',
    'parameter_source':'saved','batch':True,'writes':False,
    'parameters':'Pear: hips=1.20, butt=1.10, thighs=1.15, calves=1.05, Belly=0, Normal bounce; Legacy and ADS.',
}
import contextlib
import copy
import hashlib
import os
import pickle
import re
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
import numpy as np
import cache_storage as storage
import detection_cache as dc
import experiment_cache as ec
import morphology_context as mc
import thicc_edit as te
from analysis_context import AnalysisOptions, analysis_options
from experiment_analysis import ExperimentAnalysis, directed_analysis, analysis_result, current_policy
from experiment_worker import prepare_snapshot, saved_settings

FIXED={'preset':'pear','amounts':{'hips':1.20,'butt':1.10,'thighs':1.15,'calves':1.05},
       'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},'engine_profiles':{}}
MARKERS=('MESH SKELETON CONNECTIVITY','PELVIS / LEG BRANCH DIAGNOSTIC','HEAD PATH DIAGNOSTIC',
         'CLASSIFICATION PROVENANCE','LEG ROOT 3D DIAGNOSTIC','COMPONENT DIAGNOSTIC',
         'FILTER DIAGNOSTIC','COORDINATE DIAGNOSTIC','ANATOMY STRUCTURE')
PROD=AnalysisOptions(analysis_profile='production',detection_mode='fast',debug=False)
RESEARCH=AnalysisOptions(analysis_profile='research',detection_mode='fast',debug=False)

def require(ok,message):
    if not ok: raise RuntimeError(message)

def say(message): print('[092] '+message,flush=True)

def fingerprint(mod):
    return {str(p.relative_to(mod)):storage.sha256(p) for p in sorted(list((mod/'Meshes').rglob('*'))+list(mod.glob('*.ini'))) if p.is_file()}

def checksum(path): return storage.sha256(path) if path.is_file() else None

def no_run(*a,**kw): raise RuntimeError('Unexpected analysis recomputation on cache HIT')

def capture(log,call):
    t=time.perf_counter()
    try:
        with log.open('w',encoding='utf8') as out,contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
            result=call()
        return result,time.perf_counter()-t,log.read_text(encoding='utf8',errors='replace')
    except Exception:
        if log.exists(): print(log.read_text(encoding='utf8',errors='replace')[-16000:],flush=True)
        raise

def analyze(mod,opts,log,force=False,automatic=False,runner=te.run):
    result,seconds,report=capture(log,lambda:dc.diagnose(mod,runner,te.find_ini,force=force,automatic_proposal=automatic,options=opts))
    require(isinstance(result,dict) and result.get('ready'),'Anatomy not ready: '+str((result or {}).get('warnings')))
    return result,seconds,report

def timing(label,seconds,report):
    say('%s total %.3fs'%(label,seconds))
    patterns={'Weighted Detection':r'END WEIGHTED DETECTION \| ([\d.]+)s',
              'Individual Stickman':r'Individual Stickman stage:.*?\| ([\d.]+)s',
              'Welded':r'Welded stage:.*?\| ([\d.]+)s',
              'Indexed Topology':r'Indexed Topology stage:.*?\| ([\d.]+)s',
              'Shape':r'Shape stage:.*?\| ([\d.]+)s',
              'Virtual Subparts':r'Recognition time: ([\d.]+)s'}
    for name,pattern in patterns.items():
        values=re.findall(pattern,report)
        say('  %s: %s'%(name,', '.join(x+'s' for x in values) if values else 'not reported'))

def compare_analysis(a,b):
    fields=('parts','subparts','split_parents','landmarks','natural','warnings','ready','skeleton_status','central_axis','central_axis_available','central_axis_stickman_complete','full_body','arf_recovered')
    for k in fields: require(dc.canonical(a.get(k))==dc.canonical(b.get(k)),'Analysis differs: '+k)
    require(dc.canonical(dc.anatomy_settings(a['cfg']))==dc.canonical(dc.anatomy_settings(b['cfg'])),'Effective anatomy differs')
    keys=('role','score','coverage','contributions','score_bounds','partial_score','skipped_detectors')
    def votes(r): return {n:{k:e.get(k) for k in keys} for n,e in r['role_evidence'].items()}
    require(dc.canonical(votes(a))==dc.canonical(votes(b)),'Weighted evidence differs')

def preview(mod,engine,log):
    cfg=dict(copy.deepcopy(FIXED),morphology_engine=engine)
    result,seconds,report=capture(log,lambda:te.run(str(mod),'dry',config_override=cfg))
    require('[Context 059] HIT:' in report,'Preview did not reuse context: '+engine)
    require('Morphology engine: '+('ADS' if engine=='Direct Section' else 'Legacy') in report,'Wrong engine: '+engine)
    out={}
    for k in ('preview_positions','generated_vectors'):
        a=np.asarray(result[k]);require(a.size and np.isfinite(a).all(),'Invalid '+k)
        out[k]=(a.shape,a.dtype.str,hashlib.sha256(a.tobytes()).hexdigest())
    say('%s / %s PREVIEW SUCCESS | %.3fs'%(AnalysisOptions().analysis_profile,engine,seconds))
    return out

def main():
    start=time.perf_counter(); snapshot=Path(os.environ['THICC_MOD_DIR']).resolve()
    source=Path(os.environ['THICC_EXPERIMENT_SOURCE_MOD']).resolve()
    require(storage.is_private(snapshot) and not storage.is_private(source) and snapshot!=source,'Private snapshot required')
    uid=hashlib.sha256(storage.canonical_path(source).encode('utf8')).hexdigest()[:32]
    source_index=storage.CACHE_ROOT/'mods'/uid/'cache.json'
    original=(fingerprint(source),copy.deepcopy(saved_settings(source)),checksum(source_index))
    snapshot_before=(fingerprint(snapshot),copy.deepcopy(saved_settings(snapshot)))
    with tempfile.TemporaryDirectory(prefix='thicc-092-') as tmp:
        root=Path(tmp); log=root/'stage.log'; model=root/'production-model'; first=root/'experiment-one'; second=root/'experiment-two'
        for target in (model,first,second): prepare_snapshot(snapshot,target)
        (model/storage.PRIVATE_MARKER).unlink()
        with patch.object(storage,'CACHE_ROOT',root/'cache'):
            ini=te.find_ini(str(model)); settings=storage.read_section(model,'thicc.json',{}) or {}
            for target in (first,second): storage.write_section(target,'thicc.json',copy.deepcopy(settings))
            n=(model/'Meshes'/'Position.buf').stat().st_size//12
            with analysis_options(PROD):
                p,seconds,report=analyze(model,PROD,log,force=True)
                timing('Production Force Preserve',seconds,report)
                require(p['_cache']['source']=='real','Force must calculate')
                require(not any(m in report for m in MARKERS),'Production diagnostics leaked')
                key=mc.normalized_key(model,ini,settings,PROD)
                pc=mc.load(model,key,n);require(pc is not None,'Production context not published')
                require(pc['profile']=='production','Wrong production profile')
                hit,seconds,_=analyze(model,PROD,log,runner=no_run)
                require(hit['_cache']['source']=='full_cache','Expected production full HIT');compare_analysis(p,hit)
                say('Production Analyze + published NPZ HIT: PASS | %.3fs'%seconds)
                changed=dict(copy.deepcopy(settings),amounts=copy.deepcopy(FIXED['amounts']),morphology_engine='Direct Section')
                require(dc.analysis_key(model,te.find_ini,changed)==dc.analysis_key(model,te.find_ini,settings),'Morphology changed analysis key')
                require(mc.normalized_key(model,ini,changed,PROD)==key,'Morphology changed context key')
                measured=copy.deepcopy(settings); measured['landmarks']=dict(measured.get('landmarks',{}),waist=123.456)
                require(mc.normalized_key(model,ini,measured,PROD)!=key,'Measurement did not invalidate context key')
                require(dc.analysis_key(model,te.find_ini,measured)!=dc.analysis_key(model,te.find_ini,settings),'Measurement did not invalidate analysis')
                garment=next((row[0] for row in p['parts'] if row[1]=='garment' and row[0] not in p.get('split_parents',[]) and row[0] not in settings.get('anatomy',[])),None)
                if garment is not None:
                    edited=copy.deepcopy(settings);edited['move']=[x for x in edited.get('move',[]) if x!=garment];edited['freeze']=list(set(edited.get('freeze',[]))|{garment})
                    require(dc.analysis_key(model,te.find_ini,edited)!=dc.analysis_key(model,te.find_ini,settings),'Wardrobe did not invalidate analysis')
                    require(mc.load(model,mc.normalized_key(model,ini,edited,PROD),n) is None,'Wardrobe reused stale context')
                    say('Wardrobe invalidation: PASS')
                else: say('Wardrobe invalidation: SKIP (no independent garment candidate)')
                say('Measurement invalidation / morphology reuse: PASS')
                prod_outputs={e:preview(model,e,log) for e in ('Legacy','Direct Section')}
                require(storage.read_section(model,'thicc.json',{})==settings,'Production preserve changed settings')
            # Independent snapshots, independent experimental store, and real director scope.
            with ec.activate(first,source),analysis_options(RESEARCH):
                r,seconds,report=analyze(first,RESEARCH,log,force=True)
                timing('Research Force Preserve',seconds,report)
                require(r['_cache']['source']=='real','Research force did not calculate')
                require(all(m in report for m in ('COMPONENT DIAGNOSTIC','FILTER DIAGNOSTIC','COORDINATE DIAGNOSTIC')),'Research reports missing')
                compare_analysis(p,r)
                rk=mc.normalized_key(first,te.find_ini(str(first)),settings,RESEARCH)
                rc=mc.load(first,rk,n);require(rc is not None and rc['profile']=='research','Research context missing')
                require(pc['stickman']==rc['stickman'],'Stickman status differs')
                if pc['stickman']:
                    require(set(pc['rw'])==set(mc.PRODUCTION_REGIONS) and set(rc['rw'])==set(mc.REGIONS),'Weight inventory mismatch')
                    for name in pc['rw']: require(np.array_equal(pc['rw'][name],rc['rw'][name]),'Weight mismatch: '+name)
                for name in ('armw','skin_v','skin_core','skin_tri','central_axis'):
                    require(np.array_equal(pc[name],rc[name]),'Context array differs: '+name)
                akey=dc.analysis_key(first,te.find_ini,settings); rdir=ec.directory(first,akey,'analysis')
                with analysis_options(PROD): require(ec.directory(first,dc.analysis_key(first,te.find_ini,settings),'analysis')!=rdir,'Profile collision')
                with analysis_options(AnalysisOptions(debug=True,detection_mode='fast')): require(ec.directory(first,dc.analysis_key(first,te.find_ini,settings),'analysis')!=rdir,'Debug collision')
                with analysis_options(AnalysisOptions(debug=False,detection_mode='full',analysis_profile='research')): require(ec.directory(first,dc.analysis_key(first,te.find_ini,settings),'analysis')!=rdir,'Fast/Full collision')
                say('Production/Research analysis, regional arrays and axis identical: PASS')
                say('Profile / Fast / Full / Debug isolation: PASS')
            policy=ExperimentAnalysis(profile='research',action='analyze',detection_mode='fast',wardrobe_policy='preserve',persistent_cache=True)
            with directed_analysis(second,policy,run=no_run,find_ini=te.find_ini):
                require(current_policy()==policy and ec.active(second),'Director scope missing')
                result=analysis_result();require(result['_cache']['source']=='full_cache','Cross-snapshot analysis cache MISS')
                compare_analysis(r,result)
                require(mc.normalized_key(second,te.find_ini(str(second)),settings,RESEARCH)==rk,'Snapshot context key changed')
                require(mc.load(second,rk,n) is not None,'Cross-snapshot context cache MISS')
                say('Director + second snapshot full analysis and NPZ HIT: PASS')
                for e in ('Legacy','Direct Section'):
                    require(preview(second,e,log)==prod_outputs[e],e+' Production/Research preview bytes differ')
                    say(e+' Production/Research positions and vectors bit-identical: PASS')
            require(not ec.active(second),'Director cache scope leaked')
            require(saved_settings(first)==settings and saved_settings(second)==settings,'Experimental Wardrobe changed')
            with analysis_options(PROD):
                index=storage.mod_cache_dir(model)/'cache.json'; before=storage.read_json(index,{})
                proposal,seconds,report=analyze(model,PROD,log,force=True,automatic=True)
                timing('Production Force Automatic',seconds,report)
                pending=storage.read_json(index,{})
                for name in ('settings','analysis','morphology_context','morphology_frame'):
                    require(before.get(name)==pending.get(name),'Pending proposal replaced '+name)
                require(mc.load(model,key,n) is not None,'Old context lost')
                require(proposal.get('_proposal',{}).get('context_stage'),'Missing proposal stage')
                say('Pending / unaccepted proposal preserves active context: PASS')
                proposal=pickle.loads(pickle.dumps(proposal)); pending_bytes=index.read_bytes()
                with patch.object(storage,'atomic_json',side_effect=OSError('Injected commit failure')):
                    try: dc.accept_proposal(model,copy.deepcopy(proposal),te.find_ini)
                    except OSError: pass
                    else: raise RuntimeError('Injected failure not propagated')
                require(index.read_bytes()==pending_bytes and mc.load(model,key,n) is not None,'Failed commit replaced old context')
                say('Failed publication rollback: PASS')
                dc.accept_proposal(model,proposal,te.find_ini)
                accepted=storage.read_section(model,'thicc.json',{})
                require(mc.load(model,mc.normalized_key(model,ini,accepted,PROD),n) is not None,'Accepted context missing')
                require(analyze(model,PROD,log,runner=no_run)[0]['_cache']['source']=='full_cache','Accepted analysis not reusable')
                say('Accepted Wardrobe + analysis + NPZ published atomically: PASS')
            # Dry can create .orig files on first use; original source and input snapshot
            # must remain exactly unchanged. Disposable copies must preserve existing bytes.
            for target in (model,first,second):
                actual=fingerprint(target)
                require(all(actual.get(k)==v for k,v in snapshot_before[0].items()),'Disposable model changed original bytes: '+str(target))
        require((fingerprint(source),saved_settings(source),checksum(source_index))==original,'Real production data changed')
        require((fingerprint(snapshot),saved_settings(snapshot))==snapshot_before,'Input snapshot changed')
    say('Source geometry, INI, Wardrobe and production index unchanged: PASS')
    print('===== EXPERIMENT 92 — PRODUCTION RESEARCH REGRESSION COMPLETED | PASS | %.3fs ====='%(time.perf_counter()-start),flush=True)

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 92 — PRODUCTION RESEARCH REGRESSION FAILED =====',flush=True)
        raise
