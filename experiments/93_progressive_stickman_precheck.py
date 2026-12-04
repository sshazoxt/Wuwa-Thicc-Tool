"""93: forced production A/B of mathematically bounded Individual Stickman prechecks."""
EXPERIMENT_INFO = {
    'description': '93 - Progressive Stickman Precheck A/B',
    'objective': 'Compare forced automatic analysis, votes, roles and anatomy; measure geometry/centroid prechecks and graph reuse.',
    'visual': 'Per-mod JSON, CSV, raw analysis logs and comparison',
    'batch': True, 'writes': False, 'parameter_source': 'saved',
    'parameters': 'Production Fast; Debug off; two isolated forced automatic proposals; no Apply or Preview.'
}
import contextlib
import copy
import csv
import hashlib
import inspect
import json
import os
from pathlib import Path
import tempfile
import time
import traceback
from unittest.mock import patch
import numpy as np


def plain(x):
    if isinstance(x, np.ndarray): return plain(x.tolist())
    if isinstance(x, np.generic): return plain(x.item())
    if isinstance(x, float) and not np.isfinite(x): return str(x)
    if isinstance(x, dict): return {str(k): plain(v) for k,v in x.items()}
    if isinstance(x, (tuple,list)): return [plain(v) for v in x]
    if isinstance(x, set): return sorted(plain(v) for v in x)
    if isinstance(x, Path): return str(x)
    return x


def save(path, value):
    path.write_text(json.dumps(plain(value), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf8')


def replace_once(source, old, new):
    if source.count(old) != 1: raise RuntimeError('Experiment 93 incompatible with installed source: '+old[:100])
    return source.replace(old,new,1)


def mass_centroids(P, bi, bw, min_w=.5):
    # Exactly the original slot order, dtype and arithmetic.
    nb=int(bi.max())+1; W=np.zeros(nb); C=np.zeros((nb,3))
    for k in range(bi.shape[1]):
        np.add.at(W,bi[:,k],bw[:,k])
        np.add.at(C,bi[:,k],bw[:,k,None]*P)
    ok=W>min_w; C[ok]/=W[ok,None]
    return W,C,ok


def precheck(P,bi,bw,H):
    """Return (reason, prepared). None reason means run the original graph.
    Fail open on malformed inputs or borderline numerical conditions.
    """
    if not len(P) or H<=0 or not np.isfinite(H): return None,None
    if not (np.isfinite(P).all() and np.isfinite(bw).all() and (bw>=0).all() and (bi>=0).all()): return None,None
    # A graph with zero active bones would raise in the original: do not turn
    # that into a negative vote. At least one weight > .5 guarantees activity.
    # For other cases verify activity with the cheap exact mass accumulation.
    eps=1e-7*max(1.,abs(H),float(np.max(np.abs(P))))
    x,z=P[:,0],P[:,2]; side=max(1.,.10*H)
    reasons=[]
    if z.max()<.80*H-eps: reasons.append('head_zmax')
    if z.min()>.20*H+eps: reasons.append('feet_zmin')
    if x.max()<side-eps: reasons.append('right_xmax')
    if x.min()>-side+eps: reasons.append('left_xmin')
    if bw.sum()<400.-1e-7*max(400.,float(bw.sum())): reasons.append('total_mass')
    if reasons and np.any(bw>.5): return 'geometry:'+','.join(reasons),None
    W,C,ok=mass_centroids(P,bi,bw)
    prepared=(W,C,ok)
    if not ok.any(): return None,prepared
    if reasons: return 'geometry:'+','.join(reasons),prepared
    c=C[ok]; x,z=c[:,0],c[:,2]
    tests={'head':z>=.80*H-eps,
           'foot_r':(x>=1.-eps)&(z<=.20*H+eps),
           'foot_l':(x<=-1.+eps)&(z<=.20*H+eps),
           'hand_r':(x>=side-eps)&(z>=.30*H-eps)&(z<=.80*H+eps),
           'hand_l':(x<=-side+eps)&(z>=.30*H-eps)&(z<=.80*H+eps)}
    missing=[name for name,mask in tests.items() if not mask.any()]
    return ('centroid:'+','.join(missing) if missing else None),prepared


def instrument(f,sk,optimized,stats):
    """Experiment-local functions compiled from installed source; no disk edits."""
    original_graph=sk.bone_graph; original_evaluate=f.evaluate
    state={'prepared':None,'scope':'other','name':None}
    def check(P,bi,bw,H,ids,name):
        start=time.perf_counter(); state['prepared']=None
        try:
            q,b,w=P[ids],bi[ids],bw[ids]
            try: reason,prepared=precheck(q,b,w,H)
            except (ValueError, IndexError, FloatingPointError, OverflowError):
                stats['precheck_fallbacks']+=1
                return None
            if prepared is not None and reason is None: state['prepared']=(q,b,w,prepared)
            if reason: stats['rejected'][name]=reason
            return reason
        finally: stats['precheck_seconds']+=time.perf_counter()-start
    def mass(P,bi,bw,min_w):
        entry=state['prepared']; state['prepared']=None
        if entry is not None and min_w==.5 and all(np.array_equal(a,b) for a,b in zip(entry[:3],(P,bi,bw))):
            stats['centroid_reuses']+=1
            return entry[3]
        return mass_centroids(P,bi,bw,min_w)
    graph=original_graph
    if optimized:
        src=inspect.getsource(original_graph)
        old=src[src.index('    nb = int(bi.max()) + 1'):src.index('    adj = {}')]
        expected=['np.add.at(W, bi[:, k], bw[:, k])','np.add.at(C, bi[:, k], bw[:, k, None] * P)','C[ok] /= W[ok, None]']
        if not all(s in old for s in expected): raise RuntimeError('Unsupported bone_graph mass implementation')
        src=replace_once(src,old,'    nb = int(bi.max()) + 1\n    W, C, ok = _exp93_mass(P, bi, bw, min_w)\n\n')
        env=dict(sk.__dict__,_exp93_mass=mass); exec(compile(src,'<experiment93 bone_graph>','exec'),env); graph=env['bone_graph']
    def timed_graph(*a,**kw):
        start=time.perf_counter(); scope=state['scope']; stats['graph_calls'][scope]+=1
        try:
            return (graph if optimized and state['prepared'] is not None else original_graph)(*a,**kw)
        finally:
            elapsed=time.perf_counter()-start; stats['graph_seconds'][scope]+=elapsed
            if scope=='individual': stats['individual_graph_seconds'][state['name']]=elapsed
    def set_scope(scope,name=None):
        state['scope']=scope; state['name']=name; state['prepared']=None
    src=inspect.getsource(original_evaluate)
    src=replace_once(src,"            calls['stickman']+=1\n            try:","            calls['stickman']+=1\n            _exp93_scope('individual',n)\n            _exp93_stats['individual_entered']+=1\n            try:")
    if optimized:
        src=replace_once(src,"                rw,s,good=stick([n]); fractions={k:float(x.mean()) for k,x in rw.items()}","                reason=_exp93_check(P,bi,bw,H,V[n],n)\n                if reason:\n                    details[n].update(stickman_complete=False)\n                    evidence[n]['stickman']=0.0\n                    return\n                rw,s,good=stick([n]); fractions={k:float(x.mean()) for k,x in rw.items()}")
    src=replace_once(src,"        pending[n].discard('stickman')", "            finally:\n                pending[n].discard('stickman')\n                _exp93_scope('other')\n        pending[n].discard('stickman')")
    src=replace_once(src,"        try: global_st=stick(filtered,True)","        _exp93_scope('global')\n        try: global_st=stick(filtered,True)")
    src=replace_once(src,"        except Exception as ex: print('[Detection] filtered Stickman',ex)","        except Exception as ex: print('[Detection] filtered Stickman',ex)\n        finally: _exp93_scope('other')")
    env=dict(f.__dict__,_exp93_scope=set_scope,_exp93_stats=stats,_exp93_check=check)
    exec(compile(src,'<experiment93 evaluate>','exec'),env); evaluate=env['evaluate']
    def capture(*a,**kw):
        start=time.perf_counter(); stats['weighted_calls']+=1
        try:
            result=evaluate(*a,**kw); stats['weighted_snapshot']=plain(result); return result
        finally: stats['weighted_seconds']+=time.perf_counter()-start
    return timed_graph,capture


def new_stats():
    return dict(graph_calls={k:0 for k in ('global','individual','other')},graph_seconds={k:0. for k in ('global','individual','other')},precheck_seconds=0.,precheck_fallbacks=0,centroid_reuses=0,individual_graph_seconds={},individual_entered=0,rejected={},weighted_calls=0,weighted_seconds=0.,weighted_snapshot={})


def clean_result(result):
    # Transaction/cache metadata contains times and snapshot paths. Keep all
    # functional fields, including full detector evidence, separately.
    return plain({k:v for k,v in result.items() if k not in ('_cache','_proposal','_context_stage','ini')})


def differences(a,b,path=''):
    if isinstance(a,dict) and isinstance(b,dict):
        out=[]
        for k in sorted(set(a)|set(b)):
            p=path+'/'+k
            if k not in a or k not in b: out.append({'path':p,'A':a.get(k),'B':b.get(k),'missing':True})
            else: out.extend(differences(a[k],b[k],p))
        return out
    return [] if a==b else [{'path':path,'A':a,'B':b}]


def normalize_pair(a,b,rejected):
    a,b=copy.deepcopy(a),copy.deepcopy(b)
    # Only these diagnostics are intentionally omitted for proven negatives.
    for name in rejected:
        for obj in (a,b):
            for records in (obj.get('weighted',{}),obj.get('analysis',{}).get('role_evidence',{})):
                if name in records:
                    for key in ('stickman_regions','stickman_seeds'): records[name].pop(key,None)
    return a,b


def main():
    import thicc_edit as te
    import detection_cache as dc
    import cache_storage as storage
    import experiment_cache as ec
    from experiment_worker import prepare_snapshot, signature
    from analysis_context import AnalysisOptions
    from detection002 import fusion as f, skeleton as sk
    start=time.perf_counter(); mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    if not storage.is_private(mod): raise RuntimeError('Run through Experiment Director: private snapshot required')
    output=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).resolve().parents[1]/'experiment_results'/('93_'+time.strftime('%Y%m%d_%H%M%S')))
    output.mkdir(parents=True,exist_ok=True); stem=os.environ.get('THICC_EXPERIMENT_STEM','93_progressive_stickman_precheck')
    opts=AnalysisOptions(analysis_profile='production',detection_mode='fast',debug=False)
    trials={}; errors={}; initial_signature=signature(mod)
    with tempfile.TemporaryDirectory(prefix='thicc-093-') as tmp:
        for variant in ('A_current','B_precheck'):
            target=Path(tmp)/variant; stats=new_stats(); logpath=output/f'{stem}_{variant}.txt'
            print('[093] '+variant+' — preparing isolated forced analysis',flush=True)
            try:
                prepare_snapshot(mod,target)
                graph,evaluate=instrument(f,sk,variant=='B_precheck',stats)
                if ec.active(target): raise RuntimeError('Unexpected persistent experiment cache scope')
                with logpath.open('w',encoding='utf8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log),patch.object(sk,'bone_graph',graph),patch.object(f,'evaluate',evaluate):
                    t=time.perf_counter(); result=dc.diagnose(target,te.run,te.find_ini,force=True,automatic_proposal=True,options=opts); stats['diagnose_seconds']=time.perf_counter()-t
                if not isinstance(result,dict) or not stats['weighted_snapshot'] or stats['weighted_calls']!=1: raise RuntimeError('Expected exactly one real weighted detection')
                if result.get('_cache',{}).get('source')=='full_cache': raise RuntimeError('Unexpected cache hit')
                snapshot={'weighted':stats.pop('weighted_snapshot'),'analysis':clean_result(result),'cacheable':result.get('_proposal',{}).get('cacheable'),'has_proposal':bool(result.get('_proposal'))}
                trial={'metrics':stats,'snapshot':snapshot}; save(output/f'{stem}_{variant}.json',trial); trials[variant]=trial
                print('[093] %s | diagnosis %.3fs | weighted %.3fs | individual graphs %d | rejected %d'%(variant,stats['diagnose_seconds'],stats['weighted_seconds'],stats['graph_calls']['individual'],len(stats['rejected'])),flush=True)
            except Exception:
                errors[variant]=traceback.format_exc(); logpath.open('a',encoding='utf8').write('\n'+errors[variant]); print(errors[variant],flush=True)
    if signature(mod)!=initial_signature: errors['input']='Director snapshot changed during experiment'
    report={'experiment':93,'mod':os.environ.get('THICC_EXPERIMENT_SOURCE_MOD',str(mod)),'errors':errors,'status':'INCONCLUSIVE'}
    if len(trials)==2:
        A,B=(trials[k] for k in ('A_current','B_precheck')); rejected=B['metrics']['rejected']; unsafe=[]
        for n in rejected:
            record=A['snapshot']['weighted'].get(n,{})
            if record.get('stickman_complete') is not False or record.get('normalized_evidence',{}).get('stickman')!=0.: unsafe.append(n)
        a,b=normalize_pair(A['snapshot'],B['snapshot'],rejected); diff=differences(a,b)
        ready=bool(a['analysis'].get('ready') and b['analysis'].get('ready') and a['has_proposal'] and b['has_proposal'] and a['cacheable'] and b['cacheable'])
        status='FAIL' if unsafe or diff or errors else 'PASS' if ready else 'INCONCLUSIVE'
        a_time=A['metrics']['diagnose_seconds']; b_time=B['metrics']['diagnose_seconds']
        reduction=(a_time-b_time)/a_time*100 if a_time else None
        report['performance']={'diagnose_reduction_pct':reduction,'single_pair':True,'classification':('FASTER' if reduction>5 else 'SLOWER' if reduction< -5 else 'SIMILAR') if reduction is not None else 'UNAVAILABLE'}
        report.update(status=status,unsafe_rejections=unsafe,differences=diff,rejected=rejected,ready_and_cacheable=ready,metrics={k:v['metrics'] for k,v in trials.items()})
        with (output/f'{stem}_timings.csv').open('w',encoding='utf-8-sig',newline='') as fp:
            w=csv.writer(fp); w.writerow(['metric','current','precheck','reduction_pct'])
            rows=[(k,A['metrics'][k],B['metrics'][k]) for k in ('diagnose_seconds','weighted_seconds','precheck_seconds','centroid_reuses','individual_entered')]
            rows += [(f'{key}_{scope}',A['metrics'][key][scope],B['metrics'][key][scope]) for key in ('graph_calls','graph_seconds') for scope in ('global','individual','other')]
            for k,x,y in rows: w.writerow([k,x,y,(x-y)/x*100 if x else ''])
        with (output/f'{stem}_parts.csv').open('w',encoding='utf-8-sig',newline='') as fp:
            w=csv.writer(fp); w.writerow(['draw','current_vote','precheck_vote','reason','current_role','precheck_role','current_graph_seconds','precheck_graph_seconds'])
            for n,x in A['snapshot']['weighted'].items():
                y=B['snapshot']['weighted'].get(n,{})
                w.writerow([n,x.get('stickman_complete'),y.get('stickman_complete'),rejected.get(n,''),x.get('role'),y.get('role'),A['metrics']['individual_graph_seconds'].get(n),B['metrics']['individual_graph_seconds'].get(n)])
    save(output/f'{stem}_comparison.json',report)
    print('===== EXPERIMENT 93 - PROGRESSIVE STICKMAN PRECHECK | %s | %.3fs ====='%(report['status'],time.perf_counter()-start),flush=True)
    if report['status']!='PASS': raise SystemExit(1)

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 93 - PROGRESSIVE STICKMAN PRECHECK | ERROR =====',flush=True)
        raise
