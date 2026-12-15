"""A/B production morphology with an independent Blend.buf sagittal reference."""
EXPERIMENT_INFO = {'description':'83 - Blend Centroid Midline','objective':'Compare unchanged production deformation against a centroid-derived vertical symmetry plane, including local numeric skeletons.','visual':'JSON, centroid CSV and original/baseline/experimental NPZ geometry','batch':True,'writes':False,'parameter_source':'saved','parameters':'Identical saved roles, landmarks, engine and morphology controls in both runs.'}
import copy
import csv
import inspect
import json
import os
import time
from pathlib import Path
import numpy as np
from scipy.spatial.distance import cdist


def blend_centroids(P, mesh, groups, skin_ids):
    """Local IDs are never combined across components. Weight by Blend.buf."""
    P = np.asarray(P, dtype=float)
    raw = np.fromfile(Path(mesh)/'Blend.buf', dtype=np.uint8)
    if not len(P) or raw.size % (2*len(P)) or not raw.size:
        raise ValueError('Blend.buf does not match Position.buf')
    raw = raw.reshape(len(P), -1)
    k = raw.shape[1]//2
    ids, weights = raw[:,:k], raw[:,k:].astype(float)/255.
    skin_ids = np.unique(skin_ids)
    q = P[skin_ids]
    if not len(q): raise ValueError('No skin core for centroid reference')
    # A geometric seed only identifies candidate mirrored bones. The final
    # plane is calculated exclusively from weighted bone centroids.
    lo, hi = np.quantile(q[:,2], [.05,.95])
    height = float(np.ptp(q[:,2]))
    if height <= 0: raise ValueError('Degenerate skin height')
    mids = []
    for a,b in zip(np.linspace(lo,hi,25)[:-1],np.linspace(lo,hi,25)[1:]):
        x=q[(q[:,2]>=a)&(q[:,2]<b),0]
        if len(x)>=20:
            l,r=np.quantile(x,[.02,.98]); mids.append((l+r)/2)
    if not mids: raise ValueError('No usable bilateral skin sections')
    seed=float(np.median(mids))
    records=[]; pairs=[]
    for comp, vertices in sorted(groups.items()):
        if int(comp)<3: continue
        v=np.intersect1d(skin_ids,vertices)
        if not len(v): continue
        idx=ids[v].ravel(); w=weights[v].ravel()
        mass=np.bincount(idx,weights=w,minlength=256)
        C=np.column_stack([np.bincount(idx,weights=(weights[v]*P[v,j,None]).ravel(),minlength=256) for j in range(3)])
        valid=np.flatnonzero(mass>0)
        C[valid]/=mass[valid,None]
        for i in valid:
            records.append(dict(component=int(comp),bone=int(i),mass=float(mass[i]),x=float(C[i,0]),y=float(C[i,1]),z=float(C[i,2])))
        # Mutual nearest mirrored centroid, separately per local namespace.
        delta=C[:,0]-seed
        left=valid[(delta[valid]<-.015*height)&(mass[valid]>=1)]
        right=valid[(delta[valid]>.015*height)&(mass[valid]>=1)]
        if not len(left) or not len(right): continue
        reflected=C[left].copy(); reflected[:,0]=2*seed-reflected[:,0]
        D=cdist(reflected,C[right]); lr=D.argmin(1); rl=D.argmin(0)
        for a,b in enumerate(lr):
            if rl[b]!=a or D[a,b]>.035*height: continue
            i,j=left[a],right[b]
            pairs.append(dict(component=int(comp),left=int(i),right=int(j),midpoint=float((C[i,0]+C[j,0])/2),residual=float(D[a,b])))
    if not pairs:
        raise ValueError('No mutually mirrored bone centroids; no experimental plane inferred')
    center=float(np.median([r['midpoint'] for r in pairs]))
    return dict(center_x=center, seed_x=seed, influences=k, centroids=records, pairs=pairs)


def analyze_context(d):
    context=d['context']; groups={}
    # Physical draws preserve local numbering, even if virtual subparts exist.
    for name,tri in d['physical_faces'].items():
        comp=int(d['draw_meta'][name]['component'])
        groups.setdefault(comp,[]).append(np.asarray(tri).ravel())
    groups={c:np.unique(np.concatenate(v)) for c,v in groups.items()}
    data=blend_centroids(d['P0'],d['M'],groups,d['skin_core'])
    context.blend_centroids=data['centroids']
    context.blend_centroid_pairs=data['pairs']
    context.blend_midline_x=data['center_x']
    context.blend_centroid_analysis=data
    return data


def production_variant(te):
    """Clone the actual production run in memory; no monkeypatch on disk."""
    import detection_pipeline as producer
    from unittest.mock import patch
    def clone(fn, replacements):
        source=inspect.getsource(fn)
        for old,new in replacements:
            if source.count(old)!=1: raise RuntimeError('Production source anchor changed: '+old)
            source=source.replace(old,new,1)
        ns=dict(fn.__globals__); ns['_exp83_analyze']=analyze_context
        exec(compile(source,inspect.getsourcefile(fn) or '<experiment83>','exec'),ns)
        return ns[fn.__name__]
    analyze=clone(producer.build_anatomy,[
        ("    if mode == 'diagnose':\n        roles = {n:",
         "    blend_centroid_analysis = _exp83_analyze(locals())\n    if mode == 'diagnose':\n        roles = {n:"),
        ('return dict(parts=parent_rows, subparts=virtual,',
         'return dict(blend_centroid_analysis=getattr(context, "blend_centroid_analysis", None), parts=parent_rows, subparts=virtual,')])
    import morphology_pipeline as mp
    deform=clone(mp.deform,[
        ('    # ---- frame + calibrations ----------------------------------------------',
         '    # ---- frame + calibrations ----------------------------------------------\n    if cached_context is not None: blend_centroid_analysis = _exp83_analyze(locals())\n    else: blend_centroid_analysis = context.blend_centroid_analysis\n    _exp83_center = context.blend_midline_x\n    if not positions_only or mode != "dry": raise RuntimeError("Experiment 83 requires dry positions_only")\n    P0 = P0.copy()\n    P0[:, 0] -= _exp83_center\n    print("[83] Production frame X center:", _exp83_center, flush=True)'),
        ('return {"preview_positions": to_world(new, central_axis, world_original, P0).astype(np.float32)}',
         'new[:, 0] += _exp83_center\n        return {"preview_positions": to_world(new, central_axis, world_original, P0).astype(np.float32), "blend_centroid_analysis": blend_centroid_analysis}')])
    def run(*args, **kwargs):
        with patch.object(producer,'build_anatomy',analyze), patch.object(mp,'deform',deform):
            return te.run(*args, **kwargs)
    return run


def metrics(P,Q,T,center,L):
    a,b=P[T],Q[T]
    n=np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0]); m=np.cross(b[:,1]-b[:,0],b[:,2]-b[:,0])
    d=Q-P; low=(P[:,2]<L['crotch']-1)&(P[:,2]>L['knee']-10)
    cross=low & ((P[:,0]-center)*(Q[:,0]-center)<0) & (abs(P[:,0]-center)>.02)
    return dict(inverted=int((np.sum(n*m,axis=1)<0).sum()),crossed_midline=int(cross.sum()),max_displacement=float(np.linalg.norm(d,axis=1).max()))


def main():
    import thicc_edit as te
    from morphology.engine import PreparedGeometry
    from cache_storage import is_private, read_section
    mod=Path(os.environ['THICC_MOD_DIR']).resolve()
    if not is_private(mod): raise RuntimeError('Run using Experiment Director private snapshot')
    out=Path(os.environ['THICC_EXPERIMENT_OUTPUT']); out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','83_blend_centroid_midline')
    start=time.perf_counter(); report={'experiment':83,'mod':mod.name}
    def save(): (out/f'{stem}_comparison.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,default=lambda x:x.tolist() if isinstance(x,np.ndarray) else x.item() if isinstance(x,np.generic) else str(x)),encoding='utf8')
    try:
        geometry=PreparedGeometry(mod); P=geometry.positions
        cfg=copy.deepcopy(read_section(mod,'thicc.json',{}) or {})
        run=production_variant(te); captured={}
        def observe(stage,d):
            if stage=='calibrated': captured.update(L=dict(d['L']),amounts=dict(d['amounts']),skin=list(d['SKIN']))
        # The clone calculates and exposes new analysis/context variables;
        # the normal production run remains the untouched A baseline.
        diagnosis=run(str(mod),'diagnose')
        data=diagnosis.get('blend_centroid_analysis')
        if data is None: raise RuntimeError('Analysis did not reach valid skin core')
        report['blend_centroid_analysis']=data
        with (out/f'{stem}_centroids.csv').open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.DictWriter(f,fieldnames=['component','bone','mass','x','y','z']);w.writeheader();w.writerows(data['centroids'])
        A=te.run(str(mod),'dry',config_override=cfg,observer=observe,prepared_geometry=geometry,positions_only=True)['preview_positions']; base=copy.deepcopy(captured)
        result=run(str(mod),'dry',config_override=cfg,observer=observe,prepared_geometry=geometry,positions_only=True); B=result['preview_positions']
        if base!=captured: raise RuntimeError('A/B analysis changed unexpectedly')
        center=result['blend_centroid_analysis']['center_x']
        if not np.isfinite(A).all() or not np.isfinite(B).all(): raise RuntimeError('Nonfinite deformation')
        T=np.concatenate(list(geometry.faces.values()))
        report.update(center_x=center,baseline_center_x=0.,calibration=base,baseline=metrics(P,A,T,center,base['L']),experimental=metrics(P,B,T,center,base['L']),max_ab_difference=float(np.linalg.norm(A-B,axis=1).max()),status='COMPLETED',elapsed=time.perf_counter()-start)
        np.savez_compressed(out/f'{stem}_geometry.npz',original=P.astype(np.float32),baseline=A,experimental=B,triangles=T,center_x=center)
        print('[83] Baseline X=0 | centroid X=%.6f | matched pairs=%d'%(center,len(data['pairs'])),flush=True)
        print('[83] Metrics:',report['baseline'],report['experimental'],flush=True)
        save(); print('===== EXPERIMENT 83 - BLEND CENTROID MIDLINE | COMPLETED =====',flush=True)
    except Exception as exc:
        report.update(status='ERROR',error=repr(exc));save();print('===== EXPERIMENT 83 - BLEND CENTROID MIDLINE | ERROR =====',flush=True);raise

if __name__=='__main__': main()
