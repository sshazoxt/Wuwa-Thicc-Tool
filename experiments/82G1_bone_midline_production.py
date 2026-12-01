"""82G1: Production vs Production bone-midline only.
Generates exactly four rear PNGs: Original, OFF, Production, Production Bone Midline.
"""
EXPERIMENT_INFO={
    'description':'82G1 - Production Bone Midline',
    'objective':'Use central skeletal references to build the production midline and compare only Original, OFF, Production, and Production Bone Midline.',
    'visual':'Exactly four rear PNGs and one JSON report.',
    'batch':True,
    'writes':False,
    'parameter_source':'current',
    'parameters':'Current morphology and saved anatomy. No fallback geometric midline. No extra variants.'
}
import os, time, json, copy, re, tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.ndimage import gaussian_filter


def normals(p,t):
    return np.cross(p[t[:,1]]-p[t[:,0]], p[t[:,2]]-p[t[:,0]])


def model_name(src,out):
    for path in (out/'run.json', out.parent/'run.json'):
        try:
            value=json.loads(path.read_text(encoding='utf8')).get('mod')
            if isinstance(value,str) and value:
                return value.replace('\\','/').rstrip('/').split('/')[-1]
        except Exception:
            pass
    return src.name if src.name.casefold()!='model' else out.name


def upstream(root,cfg,times):
    import thicc_edit as te
    import final_regularization as fr
    from anatomical_transition import blend_at_arm_boundary
    from morphology.belly import parameters, apply_belly
    cfg=copy.deepcopy(cfg)
    cfg.setdefault('final_regularization',{})['enabled']=True
    cap={}; context={}; original=fr.regularize; start=time.perf_counter()
    def replacement(p,new,faces,allow,guard,*args,**kwargs):
        if cap:
            raise RuntimeError('Regularizer called more than once')
        times['upstream_before_regularizer']=time.perf_counter()-start
        cap.update(p=p.copy(), before=new.copy(), faces=faces.copy(), allow=allow.copy(), guard=guard.copy(), args=args, kwargs=kwargs)
        t=time.perf_counter(); q=original(p,new,faces,allow,guard,*args,**kwargs)
        times['production_regularizer']=time.perf_counter()-t
        cap['native']=q.copy()
        return q
    def observer(stage,d):
        if stage=='before_belly':
            context.update(
                arm=d['arm_influence'].copy(), allow=d['allow'].copy(), guard=d['guard'].copy(),
                H=d['H'], L=copy.deepcopy(d['L']), skin=list(d['SKIN']), garments=list(d['GARMENTS']),
                active=list(d['reference']['active']), belly_cfg=copy.deepcopy(d['belly_cfg']),
                faces={n:d['tris'](n).copy() for n in d['DRAWS']}
            )
    with patch.object(fr,'regularize',replacement):
        result=te.run(str(root),'dry',config_override=cfg,positions_only=True,observer=observer)
    times['engine_total']=time.perf_counter()-start
    if not cap or not context or 'preview_positions' not in result:
        raise RuntimeError('Required production stages not reached')
    p=cap['p']
    def downstream(q):
        q=blend_at_arm_boundary(p,q.copy(),context['arm'],context['allow'],context['H'])
        locked=context['arm']>=.01
        q[locked]=p[locked]
        if parameters(context['belly_cfg'])['depth']>0:
            data={k:context[k] for k in ('L','skin','garments','active','allow','guard','arm','H')}
            q,_=apply_belly(p,q.astype(np.float32).astype(float),context['faces'],data,context['belly_cfg'])
        return q.astype(np.float32)
    t=time.perf_counter(); native=downstream(cap['native']); times['production_tail_replay']=time.perf_counter()-t
    if not np.array_equal(native, result['preview_positions']):
        raise RuntimeError('Production tail replay mismatch')
    return cap, context, downstream, native


def run_diagnose(root, cfg, times):
    import thicc_edit as te
    t=time.perf_counter()
    out=te.run(str(root),'diagnose',config_override=cfg)
    times['diagnose']=time.perf_counter()-t
    if isinstance(out, bytes):
        out=out.decode('utf-8','replace')
    if not isinstance(out,str):
        out=str(out)
    return out


def _parse_vec(text):
    vals=[float(x) for x in re.findall(r'[-+]?\d*\.?\d+(?:e[-+]?\d+)?', text, flags=re.I)]
    if len(vals) < 3:
        raise ValueError('Expected XYZ vector in '+text)
    return np.array(vals[:3], float)


def extract_central_bone_refs(diag_text):
    # Collect bone coordinates from all lines that expose XYZ.
    coords={}
    for m in re.finditer(r'bone=\s*(\d+)\s+XYZ=\[([^\]]+)\]', diag_text):
        coords[int(m.group(1))]=_parse_vec(m.group(2))
    for m in re.finditer(r'(?:common|right start|left start)\s+(\d+):\s+XYZ=\[([^\]]+)\]', diag_text):
        coords[int(m.group(1))]=_parse_vec(m.group(2))
    # Optional anatomy rows: id X Y Z Z/H ...
    for line in diag_text.splitlines():
        m=re.match(r'\s*(\d+)\s+([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+[-+]?\d*\.?\d+\s+\w+', line)
        if m:
            coords[int(m.group(1))]=np.array([float(m.group(2)),float(m.group(3)),float(m.group(4))],float)

    m=re.search(r'Selected pelvis:\s*(\d+)', diag_text)
    if not m:
        raise RuntimeError('Could not find Selected pelvis in diagnose output')
    pelvis_id=int(m.group(1))

    m=re.search(r'Head/arm overlap:\s*\[([^\]]+)\]', diag_text)
    if not m:
        raise RuntimeError('Could not find Head/arm overlap in diagnose output')
    overlap_ids=[int(x) for x in re.findall(r'\d+', m.group(1))]
    if not overlap_ids:
        raise RuntimeError('Head/arm overlap is empty')

    m=re.search(r'Shared head path:\s*\[([^\]]+)\]', diag_text)
    if m:
        shared_ids=[int(x) for x in re.findall(r'\d+', m.group(1))]
    else:
        shared_ids=[]

    m=re.search(r'Exclusive head branch:\s*\[([^\]]+)\]', diag_text)
    if m:
        head_ids=[int(x) for x in re.findall(r'\d+', m.group(1))]
    else:
        head_ids=[]

    candidates=[]
    # Prefer pelvis + shared trunk line + a head-central reference if available.
    for bid in [pelvis_id] + overlap_ids + shared_ids + head_ids:
        if bid in coords and bid not in [b for b,_ in candidates]:
            candidates.append((bid, coords[bid]))

    # If overlap entries do not all have coords, keep only available ones. We require at least 2.
    if len(candidates) < 2:
        missing=[bid for bid in [pelvis_id]+overlap_ids+shared_ids+head_ids if bid not in coords]
        raise RuntimeError('Insufficient central bone references; missing coordinates for ids '+', '.join(map(str, missing[:12])))

    # Sort from lower trunk upward.
    candidates=sorted(candidates, key=lambda item: item[1][2])
    ids=[bid for bid,_ in candidates]
    pts=np.vstack([xyz for _,xyz in candidates])
    # Collapse repeated z values keeping their average x to maintain monotonic interpolation.
    zvals=[]; xvals=[]; yvals=[]
    for z in np.unique(np.round(pts[:,2], 6)):
        mask=np.isclose(pts[:,2], z, atol=1e-6)
        zvals.append(float(np.mean(pts[mask,2])))
        xvals.append(float(np.mean(pts[mask,0])))
        yvals.append(float(np.mean(pts[mask,1])))
    zvals=np.asarray(zvals,float); xvals=np.asarray(xvals,float); yvals=np.asarray(yvals,float)
    if len(zvals) < 2:
        raise RuntimeError('Central bone line collapsed to fewer than 2 usable points')
    return dict(ids=ids, points=[{'id':int(bid), 'xyz':[float(v) for v in xyz]} for bid,xyz in candidates], z=zvals, x=xvals, y=yvals)


def production_field_with_bone_midline(p,new,faces,allow,guard,L, bone_line, *, strength=.35, tolerance=.20):
    p=np.asarray(p,dtype=np.float64); new=np.asarray(new,dtype=np.float64)
    d=new-p; magnitude=np.linalg.norm(d,axis=1)
    mobility=np.clip(np.asarray(allow,dtype=float).reshape(-1),0,1)*np.clip(np.asarray(guard,dtype=float).reshape(-1),0,1)
    active=(mobility>.02)&(magnitude>1e-5)
    dz=np.zeros_like(d); coverage=np.zeros(len(p),bool)
    if strength<=0 or len(p)==0 or active.sum()<80:
        return dz, coverage
    z=p[:,2]
    mid_values=np.interp(z, bone_line['z'], bone_line['x'], left=bone_line['x'][0], right=bone_line['x'][-1])
    x_rel=p[:,0]-mid_values
    for side in (-1,1):
        ids=np.flatnonzero(active & (x_rel*side>0))
        if len(ids)<60:
            continue
        zs=z[ids]
        lo,hi=np.percentile(zs,[1,99]); span=max(float(hi-lo),1e-4)
        bins_z=96; bins_a=64; zz=np.linspace(lo,hi,bins_z)
        iz=np.clip(np.rint((zs-lo)/span*(bins_z-1)).astype(int),0,bins_z-1)
        xc=np.bincount(iz,weights=p[ids,0],minlength=bins_z)
        yc=np.bincount(iz,weights=p[ids,1],minlength=bins_z)
        counts=np.bincount(iz,minlength=bins_z).astype(float)
        sx=gaussian_filter(xc,5,mode='nearest')/np.maximum(gaussian_filter(counts,5,mode='nearest'),1e-8)
        sy=gaussian_filter(yc,5,mode='nearest')/np.maximum(gaussian_filter(counts,5,mode='nearest'),1e-8)
        def angles(j):
            return np.mod(np.arctan2(p[j,1]-np.interp(z[j],zz,sy), p[j,0]-np.interp(z[j],zz,sx)), 2*np.pi)
        ia=np.mod(np.floor(angles(ids)/(2*np.pi)*bins_a).astype(int), bins_a)
        weights=np.maximum(mobility[ids], .05)
        grid_w=np.zeros((bins_z,bins_a), float)
        np.add.at(grid_w,(iz,ia),weights)
        sigma_z=5.0+5.0*strength
        sigma_a=2.0+2.5*strength
        smooth_w=gaussian_filter(grid_w,(sigma_z,sigma_a),mode=('nearest','wrap'))
        grids=[]
        for axis in range(3):
            grid=np.zeros_like(grid_w)
            np.add.at(grid,(iz,ia),weights*d[ids,axis])
            grids.append(gaussian_filter(grid,(sigma_z,sigma_a),mode=('nearest','wrap'))/np.maximum(smooth_w,1e-8))
        def predict(j):
            zf=np.clip((z[j]-lo)/span*(bins_z-1),0,bins_z-1.000001)
            af=angles(j)/(2*np.pi)*bins_a
            z0=np.floor(zf).astype(int); z1=np.minimum(z0+1,bins_z-1)
            a0=np.floor(af).astype(int)%bins_a; a1=(a0+1)%bins_a
            tz=zf-z0; ta=af-np.floor(af)
            pred=np.zeros((len(j),3), float)
            for axis,smooth in enumerate(grids):
                pred[:,axis]=((1-tz)*((1-ta)*smooth[z0,a0]+ta*smooth[z0,a1]) + tz*((1-ta)*smooth[z1,a0]+ta*smooth[z1,a1]))
            return pred
        residual=predict(ids)-d[ids]
        rms=np.sqrt(np.mean(np.sum(residual*residual,axis=1)))
        threshold=float(np.clip(tolerance,0,1))*rms
        j=np.flatnonzero(active & (x_rel*side>0))
        if not len(j):
            continue
        residual=predict(j)-d[j]
        amplitude=np.linalg.norm(residual,axis=1)
        gate=np.maximum(amplitude-threshold,0)/np.maximum(amplitude,1e-12)
        correction=residual*(strength*mobility[j]*gate)[:,None]
        dz[j]+=correction
        coverage[j]=True
    return dz, coverage


def apply_production_safety(p, base, faces, dz, coverage):
    # Reproduce the same simple vertex halving loop used in prior experiments.
    p=np.asarray(p,float); base=np.asarray(base,float); f=np.asarray(faces,np.int64).reshape(-1,3)
    f=f[(f>=0).all(1) & (f<len(p)).all(1)]
    n0=normals(p,f)
    baseline=np.einsum('ij,ij->i', n0, normals(base,f)) < 0
    scale=np.ones(len(p), float)
    def bad_vertices(q):
        extra=(np.einsum('ij,ij->i', n0, normals(q,f)) < 0) & ~baseline
        return np.unique(f[extra].ravel())
    for _ in range(8):
        q=base+scale[:,None]*dz
        bad=bad_vertices(q)
        if np.isfinite(q).all() and not len(bad):
            retained=float(np.dot(np.linalg.norm(dz,axis=1), scale)/max(np.linalg.norm(dz,axis=1).sum(), 1e-12))
            return q, dict(retained=retained, limited=int(np.count_nonzero(scale[coverage]<.999)))
        if not len(bad):
            break
        scale[bad]*=.5
    retained=float(np.dot(np.linalg.norm(dz,axis=1), scale)/max(np.linalg.norm(dz,axis=1).sum(), 1e-12)) if np.any(dz) else 1.0
    return base+scale[:,None]*dz, dict(retained=retained, limited=int(np.count_nonzero(scale[coverage]<.999)))


def render_rear_png(path, points, tris, camera):
    import pyvista as pv
    ids=np.unique(tris)
    cells=np.column_stack([np.full(len(tris),3), np.searchsorted(ids,tris)]).ravel()
    q=points[ids]
    plot=pv.Plotter(off_screen=True, window_size=(820,980), title=path.stem)
    try:
        plot.set_background('#202531')
        plot.add_mesh(pv.PolyData(q,cells), color='#e5a29a', show_edges=False)
        plot.add_text(path.stem, font_size=12, color='white')
        center, direction, up, parallel_scale, dist = camera
        plot.camera_position=[tuple(center+direction*dist), tuple(center), tuple(up)]
        plot.enable_parallel_projection(); plot.camera.parallel_scale=parallel_scale
        plot.renderer.reset_camera_clipping_range(); plot.render(); plot.screenshot(str(path))
    finally:
        plot.close()
    if not path.is_file():
        raise RuntimeError('Screenshot not created: '+str(path))


def main():
    from cache_storage import read_section, is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te

    src=Path(os.environ['THICC_MOD_DIR']).resolve()
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent/'_results'/('82G1_'+time.strftime('%Y%m%d_%H%M%S')))
    out.mkdir(parents=True, exist_ok=True)
    times={}; overall=time.perf_counter(); stem='82G1_bone_midline_production'
    name=model_name(src,out)
    if any(x in (name+' '+out.name+' '+src.name).casefold() for x in ('lynae','linae','hiyuki','린네')):
        print('===== EXPERIMENT 82G1 - PRODUCTION BONE MIDLINE | SKIPPED =====', flush=True)
        return

    with tempfile.TemporaryDirectory(prefix='thicc82g1-') as tmp:
        t=time.perf_counter(); root=src if is_private(src) else Path(tmp)/'model'
        if root!=src:
            prepare_snapshot(src,root)
        cfg=read_section(root,'thicc.json',{})
        if not cfg:
            raise RuntimeError('Save anatomy and morphology before experiment 82G1')
        diag_text=run_diagnose(root,cfg,times)
        bone_line=extract_central_bone_refs(diag_text)
        ini=Path(te.find_ini(str(root)))
        p,_faces_from_geom=geometry(root,ini.name)
        times['snapshot_diagnose_geometry']=time.perf_counter()-t

        cap, context, downstream, production=upstream(root,cfg,times)
        if not np.array_equal(p, cap['p']):
            raise RuntimeError('Original geometry mismatch')
        base=cap['before']; faces=cap['faces']; L=context['L']
        t=time.perf_counter(); dz,coverage=production_field_with_bone_midline(p, base, cap['faces'], cap['allow'], cap['guard'], L, bone_line, *cap['args'], **cap['kwargs'])
        field_q,safety=apply_production_safety(p, base, cap['faces'], dz, coverage)
        bone_midline=downstream(field_q)
        times['bone_midline_total']=time.perf_counter()-t

        active=[n for n in context['active'] if n in context['skin'] and n in faces and len(faces[n])]
        if not active:
            active=[n for n in context['skin'] if n in faces and len(faces[n])]
        if not active:
            raise RuntimeError('No effective Skin available for screenshots')
        tri=np.concatenate([faces[n] for n in active if n in faces and len(faces[n])], axis=0)
        ids=np.unique(tri)
        lo=np.min([arr[ids].min(0) for arr in (p, downstream(base), production, bone_midline)],axis=0)
        hi=np.max([arr[ids].max(0) for arr in (p, downstream(base), production, bone_midline)],axis=0)
        center=(lo+hi)/2
        direction=np.array([0.,-1.,0.]); up=np.array([0.,0.,1.]); right=np.cross(direction,up)
        span=hi-lo; parallel_scale=max(float(abs(up)@span)/2, float(abs(right)@span)/2/(820/980), 1e-4)*1.12; dist=max(np.linalg.norm(span)*3,1.)
        camera=(center,direction,up,parallel_scale,dist)

        t=time.perf_counter()
        render_rear_png(out/'01_original.png', p, tri, camera)
        render_rear_png(out/'02_off.png', downstream(base), tri, camera)
        render_rear_png(out/'03_production.png', production, tri, camera)
        render_rear_png(out/'04_production_bone_midline.png', bone_midline, tri, camera)
        times['render_rear_four_pngs']=time.perf_counter()-t

        report={
            'experiment':'82G1',
            'mod':name,
            'status':'finished',
            'times':times,
            'bone_midline':{
                'bone_ids':bone_line['ids'],
                'points':bone_line['points'],
                'z':bone_line['z'].tolist(),
                'x':bone_line['x'].tolist(),
                'y':bone_line['y'].tolist(),
            },
            'safety':safety,
            'note':'Exactly four rear images generated: Original, OFF, Production, Production Bone Midline. No fallback geometric midline.',
        }
        times['total']=time.perf_counter()-overall
        (out/f'{stem}_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2), encoding='utf8')
    print(f'===== EXPERIMENT 82G1 - PRODUCTION BONE MIDLINE | FINISHED | {time.perf_counter()-overall:.3f}s =====', flush=True)

if __name__=='__main__':
    main()
