"""Experiment 80: compare installed Surface Relations against exact-score filtering."""
EXPERIMENT_INFO = {'description': '80 - Surface Relations Legacy vs Anchor Filtering', 'objective': 'Compare Surface scores, weighted detection, effective roles, ARF and landmarks; measure time and calls on library mods.', 'visual': 'Per-mod JSON, CSV and console comparison', 'batch': True, 'writes': False, 'parameter_source': 'protocol', 'parameters': 'Fast mode, automatic proposal, two trials per variant in ABBA order; same original geometry; no debug, no deformation.'}

import contextlib
import csv
import io
import json
import os
import statistics
import time
from pathlib import Path
from unittest.mock import patch
import numpy as np


def optimized_relations(P, draws, L, bi, bw, unified, ini, meta, evidence, context, stats):
    from detection002 import surface_relations as sr, surface_classifier as sc
    from scipy.spatial import cKDTree
    span = float(L['crotch'] - L['ankle'])
    if not np.isfinite(span) or span <= 0:
        return {}, []
    eps, near = max(span * 1e-5, 1e-7), .035 * span
    cond = sr.conditions(ini, meta or {})
    records, top, pairs = [], {}, []
    for name, t, role in draws:
        if not len(t):
            continue
        part = context.part(name)
        r = sr.topology(P, t, eps, debug=False, vertex_ids=part.vertex_ids,
                        local_faces=part.local_triangles, points=part.points)
        if r is None:
            continue
        s, n, h, *_ = r
        top[name] = float(h[3:].sum()) if h.sum() > 0 else None
        records.append((name, s, n, np.min(s, axis=0), np.max(s, axis=0)))
    for name, hard in top.items():
        evidence[name]['hard'] = hard
    # With zero pair contributions, the production skin-candidate predicate
    # is exactly the production anchor predicate. Use copies: classify mutates records.
    base = sc.classify([dict(r) for r in evidence.values()], [])
    anchors = {n for n, (label, _, _) in base.items() if label == 'skin candidate'}
    stats['anchors'] += len(anchors)
    stats['potential_pairs'] += len(records) * (len(records)-1) // 2
    trees = {}
    def tree(name, points):
        if name not in trees:
            trees[name] = cKDTree(points)
            stats['trees'] += 1
        return trees[name]
    for i, (a, x, n, lo, hi) in enumerate(records):
        for b, y, m, l, k in records[i+1:]:
            if a not in anchors and b not in anchors:
                stats['skip_no_anchor'] += 1
                continue
            exclusive = any(i0 == j0 and c != d for i0, _, c in cond.get(a, ()) for j0, _, d in cond.get(b, ()))
            if exclusive:
                stats['skip_exclusive'] += 1
                continue
            if np.any(np.maximum(lo, l) - np.minimum(hi, k) > near):
                stats['skip_bbox'] += 1
                continue
            d, j = tree(b, y).query(x)
            e, v = tree(a, x).query(y)
            stats['queried_pairs'] += 1
            p, q = d < near, e < near
            u, w = float(p.mean()), float(q.mean())
            # Same directional thresholds and same asymmetric normal calculation
            # as production; preserve pair order and first-wins tie behavior.
            if not ((b in anchors and u >= .65 and w <= .35) or
                    (a in anchors and w >= .65 and u <= .35)):
                stats['skip_proximity'] += 1
                continue
            align = np.median(np.abs(np.sum(n[p] * m[j[p]], axis=1))) if p.any() else np.nan
            if not align >= .65:
                stats['skip_alignment'] += 1
                continue
            low, high = np.maximum(lo, l) - near, np.minimum(hi, k) + near
            def regional(name):
                part = context.part(name)
                return part.vertex_ids[((part.points >= low) & (part.points <= high)).all(1)]
            ia, ib = regional(a), regional(b)
            bone_score = None
            if len(ia) and len(ib):
                A, C, W = sr.bone_cloud(P, ia, bi, bw)
                B, D, V = sr.bone_cloud(P, ib, bi, bw)
                if unified:
                    bm = dict(zip(B, V))
                    bone_score = sum(min(w0, bm.get(k0, 0)) for k0, w0 in zip(A, W))
                elif len(A) and len(B):
                    da, ja = cKDTree(D).query(C)
                    db, jb = cKDTree(C).query(D)
                    ok = (jb[ja] == np.arange(len(A))) & (da < near)
                    bone_score = float(np.minimum(W[ok], V[ja[ok]]).sum())
            pairs.append(dict(names=(a,b), near=(u,w), align=align, bone=bone_score, exclusive=False))
    stats['retained_pairs'] += len(pairs)
    return top, pairs


def optimized_calculate(P, draws, L, bi, bw, unified, ini=None, meta=None, independent=False, debug=False, context=None, *, stats):
    from detection002 import surface_profile as sp, surface_classifier as sc
    from analysis_context import AnalysisContext
    if debug:
        raise RuntimeError('Experiment 80 compares non-debug Fast mode only')
    context = context or AnalysisContext(P, {n:t for n,t,_ in draws})
    span = float(L['crotch'] - L['ankle'])
    if not np.isfinite(span) or span <= 0:
        return None
    zt = np.linspace(L['crotch']+.04*span, L['crotch']+.95*span, 61)
    zl = np.linspace(L['ankle']-.08*span, L['crotch']-.06*span, 61)
    grids = [('torso',zt,0),('right',zl,1),('left',zl,-1)]
    evidence = {}
    for name,t,role in draws:
        if not len(t): continue
        ids = context.vertex_ids(name)
        lo,hi = P[ids,2].min(),P[ids,2].max()
        evidence[name] = dict(name=name,role=role,counts=None,waist=False,knees=False,hard=None)
        if hi-lo<.08*span or hi<zl[0] or lo>zt[-1]: continue
        profiles = [sp.profile(P,t,z,span,s) for _,z,s in grids]
        counts = [int(sp.valid(a).sum()) for a in profiles]
        evidence[name].update(counts=counts,waist=bool(sp.minima(profiles[0],zt,span)),knees=any(bool(sp.minima(a,z,span,L['knee'])) for a,z in zip(profiles[1:],[zl,zl])))
    start = time.perf_counter()
    top,pairs = optimized_relations(P,draws,L,bi,bw,unified,ini,meta,evidence,context,stats)
    stats['relations_seconds'] += time.perf_counter()-start
    for name,hard in top.items(): evidence[name]['hard'] = hard
    return sc.report(list(evidence.values()),pairs)


def plain(value):
    if isinstance(value, np.ndarray): return plain(value.tolist())
    if isinstance(value, np.generic): return plain(value.item())
    if isinstance(value, float) and not np.isfinite(value): return str(value)
    if isinstance(value, dict): return {str(k):plain(v) for k,v in value.items()}
    if isinstance(value, (list,tuple)): return [plain(v) for v in value]
    if isinstance(value, set): return sorted(plain(v) for v in value)
    if isinstance(value, Path): return str(value)
    return value


def differences(a,b,path='',out=None):
    if out is None: out=[]
    if isinstance(a,dict) and isinstance(b,dict):
        for k in sorted(set(a)|set(b)):
            p=f'{path}/{k}'
            if k not in a or k not in b: out.append(dict(path=p,legacy=a.get(k),optimized=b.get(k),missing=True))
            else: differences(a[k],b[k],p,out)
    elif a!=b:
        out.append(dict(path=path,legacy=a,optimized=b))
    return out


def main():
    import thicc_edit as te
    import detection_cache as cache
    from detection002 import fusion as f, surface_evidence as se, surface_relations as sr
    from collections import defaultdict
    mod = Path(os.environ['THICC_MOD_DIR']).resolve()
    output = Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or (Path(os.environ.get('THICC_EXPERIMENT_DIR',str(Path(__file__).parent))).parent/'experiment_results'/('80_'+time.strftime('%Y%m%d_%H%M%S'))))
    output.mkdir(parents=True,exist_ok=True)
    stem = os.environ.get('THICC_EXPERIMENT_STEM','80_surface_relations_ab')
    original_calculate, original_report, original_cloud, original_topology = se.calculate, sr.report, sr.bone_cloud, sr.topology
    trials=[]
    started=time.perf_counter()
    def run_trial(variant, number):
        stats=defaultdict(float); passes=[]; failures=[]; detector_snapshot={}; log=io.StringIO()
        for key in ('bone_cloud_calls','topology_calls','retained_pairs','relations_seconds','surface_seconds','surface_calls','weighted_seconds','diagnose_seconds'):
            stats[key]=0.0
        def cloud(*args,**kwargs):
            stats['bone_cloud_calls']+=1
            return original_cloud(*args,**kwargs)
        def topology(*args,**kwargs):
            stats['topology_calls']+=1
            return original_topology(*args,**kwargs)
        def legacy_report(*args,**kwargs):
            start=time.perf_counter()
            try:
                top,pairs=original_report(*args,**kwargs)
                stats['retained_pairs']+=len(pairs)
                return top,pairs
            finally: stats['relations_seconds']+=time.perf_counter()-start
        def calculate(*args,**kwargs):
            start=time.perf_counter(); stats['surface_calls']+=1
            try:
                result=(original_calculate(*args,**kwargs) if variant=='legacy' else optimized_calculate(*args,**kwargs,stats=stats))
                passes.append(plain(result))
                return result
            except Exception as exc:
                failures.append(repr(exc)); raise
            finally: stats['surface_seconds']+=time.perf_counter()-start
        def detect(P,faces,comp,ini,meta,bones_path,load_bones,context=None):
            if context is None or context.options.debug or context.options.effective_detection_mode!='fast':
                raise RuntimeError('Experiment 80 requires 047A+ Fast mode, Debug off')
            start=time.perf_counter()
            result=f.evaluate(P,faces,comp,ini,meta,bones_path,load_bones,context=context)
            stats['weighted_seconds']+=time.perf_counter()-start
            detector_snapshot.update(plain(result))
            def on_error(n,exc): failures.append('ARF deferred veto '+n+': '+repr(exc))
            return f.attach_arf_evidence(result,P,context,on_error)
        start=time.perf_counter()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), patch.object(cache,'detection',detect), patch.object(se,'calculate',calculate), patch.object(sr,'report',legacy_report), patch.object(sr,'bone_cloud',cloud), patch.object(sr,'topology',topology):
            result=te.run(str(mod),'diagnose',automatic_proposal=True)
        stats['diagnose_seconds']=time.perf_counter()-start
        if not detector_snapshot or not isinstance(result,dict): raise RuntimeError('Production diagnosis did not return detector evidence')
        cfg=result.get('cfg',{})
        snapshot=plain(dict(surface_passes=passes,weighted=detector_snapshot, effective_parts=result.get('parts'), anatomy=cfg.get('anatomy'), landmarks=result.get('landmarks'), natural=result.get('natural'), full_body=result.get('full_body'), arf_recovered=result.get('arf_recovered'), warnings=result.get('warnings'), ready=result.get('ready'), height=result.get('height'), stickman=result.get('stickman'), skeleton_status=result.get('skeleton_status'), final_evidence=result.get('role_evidence')))
        # Preserve outer preparation failures (e.g. ALL-NaN before calculate).
        errors=[line for line in log.getvalue().splitlines() if line.startswith(('[Detection] Surface ', '[ARF] Recovery unavailable','[Detection] indexed ','[Detection] welded ','[Detection] shape ','[Detection] individual Stickman ')) and ('unavailable:' in line or not line.startswith('[Detection] Surface '))]
        snapshot['reported_errors']=errors
        snapshot['calculate_errors']=failures
        (output/f'{stem}_{number:02d}_{variant}.txt').write_text(log.getvalue(),encoding='utf-8')
        print(f'[80] {number} {variant}: relations={stats["relations_seconds"]:.3f}s surface={stats["surface_seconds"]:.3f}s weighted={stats["weighted_seconds"]:.3f}s diagnose={stats["diagnose_seconds"]:.3f}s bone_cloud={int(stats["bone_cloud_calls"])} pairs={int(stats["retained_pairs"])}',flush=True)
        return dict(variant=variant,trial=number,metrics=dict(stats),snapshot=snapshot)
    for i,variant in enumerate(('legacy','optimized','optimized','legacy'),1):
        trials.append(run_trial(variant,i))
    base=trials[0]['snapshot']; comparisons=[]
    for t in trials[1:]:
        diff=differences(base,t['snapshot'])
        comparisons.append(dict(trial=t['trial'],variant=t['variant'],equal=not diff,differences=diff))
    valid_surface=any(bool(p) for p in base['surface_passes']) and all(any(bool(p) for p in t['snapshot']['surface_passes']) for t in trials)
    equal=all(c['equal'] for c in comparisons)
    keys=sorted(set().union(*(t['metrics'].keys() for t in trials)))
    metrics={}
    for k in keys:
        vals={v:[t['metrics'][k] for t in trials if t['variant']==v and k in t['metrics']] for v in ('legacy','optimized')}
        a,b=(statistics.median(vals[v]) if vals[v] else None for v in ('legacy','optimized'))
        metrics[k]=dict(legacy=a,optimized=b,delta=b-a if a is not None and b is not None else None,reduction_pct=(a-b)/a*100 if a and b is not None else None)
    status='PASS' if equal and valid_surface else 'FAIL' if not equal else 'INCONCLUSIVE'
    faster=all(metrics[k]['delta'] is not None and metrics[k]['delta']<0 for k in ('relations_seconds','surface_seconds','weighted_seconds'))
    report=dict(experiment=80,mod=mod.name,status=status,equal=equal,valid_surface=valid_surface,performance_improved=faster,metrics=metrics,comparisons=comparisons,trials=trials)
    (output/f'{stem}_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    with (output/f'{stem}_timings.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        writer=csv.writer(fp); writer.writerow(['metric','legacy','optimized','delta','reduction_pct'])
        for k,r in metrics.items():writer.writerow([k,r['legacy'],r['optimized'],r['delta'],r['reduction_pct']])
    print('\n===== EXPERIMENT 80 | LEGACY VS OPTIMIZED =====')
    print('Exact functional equivalence:',equal,'| Valid Surface evidence:',valid_surface,'| Status:',status)
    print('Relations, Surface and Weighted Detection all faster:',faster)
    for k,r in metrics.items(): print(k, r)
    for c in comparisons:
        if not c['equal']: print('DIFFERENCES:',json.dumps(c,ensure_ascii=False))
    print('Reports:',output)
    print(f'===== EXPERIMENT 80 - SURFACE RELATIONS AB | {status} | {time.perf_counter()-started:.3f}s =====',flush=True)
    if status!='PASS': raise SystemExit(1)

if __name__=='__main__':main()
