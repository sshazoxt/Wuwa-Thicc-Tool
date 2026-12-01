"""82A: adaptive continuous midline regularization, timed single upstream run and multiview capture."""
EXPERIMENT_INFO = {'description':'82A - Adaptive Continuous Midline Regularization', 'objective':'Compare production, 82 global and 82A spatially limited correction on identical upstream geometry; measure edge quality and retained correction.', 'visual':'Automatic front, side, rear and top PNG comparisons; CSV and JSON timings and geometry metrics', 'batch':True, 'writes':False, 'parameter_source':'current', 'parameters':'Current morphology controls and saved anatomy; only experimental regularization is overridden.'}
import os, time, json, csv, copy
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter


def quintic(t):
    t=np.clip(t,0.,1.)
    return t**3*(10+t*(-15+6*t))


def continuous_regularize(p,new,faces,allow,guard,strength=.35,tolerance=.20,iterations=8, *, safety="local", stats=None):
    """Retain production longitudinal/angular model, but evaluate both fields
    across an overlap. Quintic partition of unity removes the hard side split.
    Preserve original mobility and production face safety constraints.
    """
    p=np.asarray(p,dtype=float); new=np.asarray(new,dtype=float)
    f=np.asarray(faces,dtype=np.int64).reshape(-1,3); n=len(p)
    strength=float(np.clip(strength,0,1)); tolerance=float(np.clip(tolerance,0,1))
    f=f[(f>=0).all(1)&(f<n).all(1)]
    if not len(f) or not n or strength<=0: return new.copy()
    d=new-p; mobility=np.clip(np.asarray(allow).reshape(-1),0,1)*np.clip(np.asarray(guard).reshape(-1),0,1)
    mag=np.linalg.norm(d,axis=1); active=(mobility>.02)&(mag>1e-5)
    if active.sum()<80:return new.copy()
    mid=float(np.median(p[active,0])); x=p[:,0]-mid
    # Dimensionless overlap derived from original active lateral extent.
    half=max(.08*float(np.percentile(abs(x[active]),90)),1e-6)
    w=quintic((x+half)/(2*half)); corr=np.zeros_like(d); total=np.zeros(n)
    for side,blend in ((-1,1-w),(1,w)):
        ids=np.flatnonzero(active&(x*side>0))
        if len(ids)<60:continue
        qids=np.flatnonzero((mobility>0)&(blend>0))
        zs=p[ids,2]; lo,hi=np.percentile(zs,[1,99]); span=max(float(hi-lo),1e-4)
        zz=np.linspace(lo,hi,96); iz=np.clip(np.rint((zs-lo)/span*95).astype(int),0,95)
        counts=np.bincount(iz,minlength=96).astype(float)
        denom=np.maximum(gaussian_filter(counts,5,mode='nearest'),1e-8)
        centers=[gaussian_filter(np.bincount(iz,weights=p[ids,k],minlength=96),5,mode='nearest')/denom for k in (0,1)]
        def angles(j):
            z=p[j,2]; cx,cy=[np.interp(z,zz,a) for a in centers]
            return np.mod(np.arctan2(p[j,1]-cy,p[j,0]-cx),2*np.pi)
        ia=np.floor(angles(ids)/(2*np.pi)*64).astype(int)%64
        weights=np.maximum(mobility[ids],.05); gw=np.zeros((96,64)); np.add.at(gw,(iz,ia),weights)
        sigma=(5+5*strength,2+2.5*strength)
        sw=gaussian_filter(gw,sigma,mode=('nearest','wrap'))
        def evaluate(j):
            zf=np.clip((p[j,2]-lo)/span*95,0,95); af=angles(j)/(2*np.pi)*64
            z0=np.floor(zf).astype(int); z1=np.minimum(z0+1,95); a0=np.floor(af).astype(int)%64; a1=(a0+1)%64
            tz=zf-z0; ta=af-np.floor(af)
            result=np.empty((len(j),3))
            for k in range(3):
                g=np.zeros_like(gw); np.add.at(g,(iz,ia),weights*d[ids,k]); g=gaussian_filter(g,sigma,mode=('nearest','wrap'))/np.maximum(sw,1e-8)
                result[:,k]=(1-tz)*((1-ta)*g[z0,a0]+ta*g[z0,a1])+tz*((1-ta)*g[z1,a0]+ta*g[z1,a1])
            return result
        # Retain the original per-side tolerance. Only blend the corrections.
        rms=np.sqrt(np.mean(np.sum((evaluate(ids)-d[ids])**2,axis=1)))
        residual=evaluate(qids)-d[qids]; amp=np.linalg.norm(residual,axis=1)
        gate=np.maximum(amp-tolerance*rms,0)/np.maximum(amp,1e-12)
        # Fade the original hard active eligibility threshold continuously.
        eligible=quintic((mobility[qids]-.02)/.02)*quintic(mag[qids]/1e-5)
        corr[qids]+=residual*(strength*mobility[qids]*gate*eligible*blend[qids])[:,None]
        total[qids]+=blend[qids]
    # A missing fit contributes zero correction, not an extrapolated other side.
    corr[mobility<=0]=0
    def normals(q):return np.cross(q[f[:,1]]-q[f[:,0]],q[f[:,2]]-q[f[:,0]])
    n0=normals(p); baseline=np.sum(n0*normals(new),axis=1)<0
    # Compare the same proposed field under 82 global and 82A local safety.
    if safety == 'global':
        for k in range(16):
            scale=.5**k; candidate=new+scale*corr
            if np.isfinite(candidate).all() and not ((np.sum(n0*normals(candidate),axis=1)<0)&~baseline).any():
                record(stats,corr, np.full(n,scale), 'global', k+1, half, mid)
                return candidate
        record(stats,corr,np.zeros(n),'global_rejected',16,half,mid)
        return new.copy()
    return local_safety(p,new,f,corr,n0,baseline,half,mid,stats)


def record(stats,corr,scale,method,steps,half,mid):
    mag=np.linalg.norm(corr,axis=1); active=mag>1e-12
    retained=float(np.dot(mag,scale)/mag.sum()) if active.any() else 1.
    r=dict(method=method,iterations=steps,midline=mid,half_width=half,
           retained_weighted=retained, full_fraction=float(np.mean(scale[active]>=.999)) if active.any() else 1.,
           max_proposed=float(mag.max(initial=0)), max_accepted=float((mag*scale).max(initial=0)))
    if stats is not None: stats.update(r)
    print('[82A] Safety:',json.dumps(r),flush=True)


def local_safety(p,new,f,corr,n0,baseline,half,mid,stats):
    # A smooth scalar attenuation field in original XYZ. All coincident
    # vertices receive the same attenuation; there is no per-index halving.
    e=edges(f); a,b=e.T
    l0=np.linalg.norm(p[a]-p[b],axis=1); valid=l0>1e-6
    lbase=np.linalg.norm(new[a]-new[b],axis=1)
    limit=np.maximum(5*l0,lbase)+1e-6
    active=np.flatnonzero(np.linalg.norm(corr,axis=1)>1e-12)
    scales=np.ones(len(p)); radius=max(half*.5,6*float(np.median(l0[valid])) if valid.any() else half,1e-6)
    def bad(q):
        normals=np.cross(q[f[:,1]]-q[f[:,0]],q[f[:,2]]-q[f[:,0]])
        flip=(np.sum(n0*normals,axis=1)<0)&~baseline
        stretch=valid&(np.linalg.norm(q[a]-q[b],axis=1)>limit)
        return np.unique(np.concatenate((f[flip].ravel(),e[stretch].ravel())))
    if not np.isfinite(corr).all(): raise ValueError('Nonfinite correction')
    for k in range(24):
        candidate=new+scales[:,None]*corr
        blocked=bad(candidate)
        if not len(blocked):
            record(stats,corr,scales,'local',k+1,half,mid)
            if stats is not None: stats['radius']=radius
            return candidate
        # Nearest-distance envelope is continuous, with zero slope at the
        # blocked set and at the support boundary. It is not globally C2 at
        # Voronoi boundaries. Reevaluate all constraints after every update.
        dist=cKDTree(p[blocked]).query(p[active])[0]
        scales[active]*=.5+.5*quintic(dist/radius)
    # Global fallback ONLY after the spatial limiter, explicitly reported.
    for k in range(1,17):
        final_scale=scales*.5**k; candidate=new+final_scale[:,None]*corr
        if not len(bad(candidate)):
            record(stats,corr,final_scale,'local_then_global',24+k,half,mid)
            if stats is not None:stats['radius']=radius
            return candidate
    record(stats,corr,np.zeros(len(p)),'rejected',40,half,mid)
    return new.copy()


def edges(t):
    return np.unique(np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),axis=1),axis=0)


def metrics(p,q,t,mid=0.):
    e=edges(t); a,b=e.T
    l0=np.linalg.norm(p[a]-p[b],axis=1); l1=np.linalg.norm(q[a]-q[b],axis=1)
    valid=l0>1e-6; ratio=np.divide(l1,l0,out=np.zeros_like(l0),where=valid)
    cross=(p[a,0]-mid)*(p[b,0]-mid)<=0
    n0=np.cross(p[t[:,1]]-p[t[:,0]],p[t[:,2]]-p[t[:,0]])
    n1=np.cross(q[t[:,1]]-q[t[:,0]],q[t[:,2]]-q[t[:,0]])
    disp=q-p; jump=np.linalg.norm(disp[a]-disp[b],axis=1)
    m=dict(vertices=int(len(np.unique(t))),edges=int(len(e)),max_stretch=float(ratio.max(initial=0)),max_edge_displacement_jump=float(jump.max(initial=0)),flips=int((np.sum(n0*n1,axis=1)<0).sum()))
    for v in (2,5,10,20):
        m[f'over_{v}']=int((ratio>v).sum());m[f'cross_over_{v}']=int(((ratio>v)&cross).sum())
    return m,e,l0,l1,ratio,jump




def execute(root,cfg,times):
    import thicc_edit as te
    import final_regularization as fr
    from anatomical_transition import blend_at_arm_boundary
    from morphology.belly import parameters,apply_belly
    import cProfile,pstats,io
    cfg=copy.deepcopy(cfg); cfg.setdefault('final_regularization',{})['enabled']=True
    cap={}; context={}; original=fr.regularize; start=time.perf_counter()
    def replacement(p,new,faces,allow,guard,*args,**kwargs):
        if cap:raise RuntimeError('Regularizer called more than once')
        times['upstream_to_regularizer']=time.perf_counter()-start
        cap.update(p=p.copy(),before=new.copy(),faces=faces.copy(),allow=allow.copy(),guard=guard.copy(),args=args,kwargs=kwargs)
        t=time.perf_counter(); q=original(p,new,faces,allow,guard,*args,**kwargs)
        times['production_regularizer']=time.perf_counter()-t;cap['production']=q.copy();return q
    def observer(stage,d):
        if stage=='before_belly':
            context.update(arm=d['arm_influence'].copy(),allow=d['allow'].copy(),guard=d['guard'].copy(),H=d['H'],L=copy.deepcopy(d['L']),skin=list(d['SKIN']),garments=list(d['GARMENTS']),active=list(d['reference']['active']),belly_cfg=copy.deepcopy(d['belly_cfg']),faces={n:d['tris'](n).copy() for n in d['DRAWS']})
    prof=cProfile.Profile(); prof.enable()
    try:
        with patch.object(fr,'regularize',replacement):
            result=te.run(str(root),'dry',config_override=cfg,positions_only=True,observer=observer)
    finally:prof.disable()
    times['production_engine_profiled']=time.perf_counter()-start
    stream=io.StringIO();pstats.Stats(prof,stream=stream).strip_dirs().sort_stats('cumulative').print_stats(35)
    print('[82A] Engine cumulative profiler (nested times are NOT additive):\n'+stream.getvalue(),flush=True)
    if not cap or not context or 'preview_positions' not in result:raise RuntimeError('Required production stages not reached')
    p=cap['p']; before=cap['before']; after={'off':before.copy(),'production':cap['production']}; safety={}
    for name,mode in [('82_global','global'),('82A_local','local')]:
        t=time.perf_counter(); safety[name]={}
        after[name]=continuous_regularize(p,before,cap['faces'],cap['allow'],cap['guard'],*cap['args'],**cap['kwargs'],safety=mode,stats=safety[name])
        times[name+'_regularizer']=time.perf_counter()-t
    def downstream(q):
        # Exact production tail as inspected: call the real functions in the
        # same order, with captured production context and float32 conversion.
        q=blend_at_arm_boundary(p,q.copy(),context['arm'],context['allow'],context['H'])
        locked=context['arm']>=.01;q[locked]=p[locked]
        if parameters(context['belly_cfg'])['depth']>0:
            data={k:context[k] for k in ('L','skin','garments','active','allow','guard','arm','H')}
            q,_=apply_belly(p,q.astype(np.float32).astype(float),context['faces'],data,context['belly_cfg'])
        return q.astype(np.float32)
    finals={}
    for name,q in after.items():
        t=time.perf_counter(); finals[name]=downstream(q);times[name+'_downstream']=time.perf_counter()-t
    if not np.array_equal(finals['production'],result['preview_positions']):
        raise RuntimeError('Production tail replay mismatch; cannot validate isolated variants')
    print('[82A] Production tail replay: BIT-EXACT',flush=True)
    return p,before,after,finals,safety,context,stream.getvalue()


def multiview(out,stem,p,finals,faces,selected,active,times):
    import pyvista as pv
    cases=[('Original',p),('OFF',finals['off']),('Production',finals['production']),('82 global',finals['82_global']),('82A local',finals['82A_local'])]
    full=np.concatenate([faces[n] for n in active if n in faces and len(faces[n])]) if any(n in faces and len(faces[n]) for n in active) else faces[selected]
    groups=[('Affected draw',faces[selected]),('Active skin',full)]
    # WWMI posterior is negative Y in production morphology; front is +Y.
    views={'front':((0,1,0),(0,0,1)),'side':((1,0,0),(0,0,1)), 'rear':((0,-1,0),(0,0,1)), 'top':((0,0,1),(0,1,0))}
    for view,(direction,up) in views.items():
        t0=time.perf_counter(); plot=pv.Plotter(shape=(2,len(cases)),off_screen=True,window_size=(2400,1250),title='82A '+view)
        try:
            for row,(group,tri) in enumerate(groups):
                ids=np.unique(tri);cells=np.column_stack([np.full(len(tri),3),np.searchsorted(ids,tri)]).ravel()
                allq=np.concatenate([q[ids] for _,q in cases]);lo=allq.min(0);hi=allq.max(0);center=(lo+hi)/2
                # Shared scale per row and view, preserving visual comparison.
                direction=np.asarray(direction,float); up=np.asarray(up,float); right=np.cross(direction,up)
                span=hi-lo; half=max(float(np.dot(abs(up),span))/2,float(np.dot(abs(right),span))/2/(2400/len(cases)/(1250/2)),1e-4)*1.12
                distance=max(np.linalg.norm(span)*3,1.)
                for col,(label,q) in enumerate(cases):
                    plot.subplot(row,col);plot.set_background('#202531')
                    plot.add_mesh(pv.PolyData(q[ids],cells),color='#e5a29a',show_edges=False)
                    plot.add_text(f'{label} | {group}',font_size=10,color='white')
                    plot.camera_position=[tuple(center+direction*distance),tuple(center),tuple(up)]
                    plot.enable_parallel_projection();plot.camera.parallel_scale=half;plot.renderer.reset_camera_clipping_range()
            # Explicit screenshot: works in batch AND individual execution;
            # do not call show(), which the director patches to auto-capture.
            path=out/f'{stem}_{view}.png';plot.render();plot.screenshot(str(path))
            if not path.is_file():raise RuntimeError('Missing screenshot '+str(path))
            print('[82A] Screenshot:',path,flush=True)
        finally:plot.close()
        times['render_'+view]=time.perf_counter()-t0


def main():
    from cache_storage import read_section,is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te
    import tempfile
    src=Path(os.environ['THICC_MOD_DIR']).resolve()
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent/'_results'/('82A_'+time.strftime('%Y%m%d_%H%M%S')));out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','82A_adaptive_continuous_regularization');start=time.perf_counter();times={}
    with tempfile.TemporaryDirectory(prefix='thicc82a-') as folder:
        t=time.perf_counter();root=src if is_private(src) else Path(folder)/'model'
        if root!=src:prepare_snapshot(src,root)
        cfg=read_section(root,'thicc.json',{})
        if not cfg:raise RuntimeError('Save anatomy and morphology before experiment 82A')
        ini=Path(te.find_ini(str(root)));base,faces=geometry(root,ini.name);times['snapshot_and_geometry']=time.perf_counter()-t
        p,before,after,finals,safety,context,profile=execute(root,cfg,times)
        if not np.array_equal(p,base):raise RuntimeError('Original geometry mismatch')
        t=time.perf_counter();mid=safety['82A_local'].get('midline',0.)
        stages={'before_regularization':before,**{k+'_after':q for k,q in after.items()},**{k+'_final':q for k,q in finals.items()}}
        rows=[];worst=[]
        for name,tri in faces.items():
            if not len(tri):continue
            for label,q in stages.items():
                m,e,l0,l1,r,j=metrics(p,q,tri,mid);rows.append(dict(part=name,stage=label,**m))
                if label in ('before_regularization','production_after','82A_local_after'):
                    for i in np.argsort(r)[-10:][::-1]:
                        a,b=map(int,e[i]);worst.append(dict(part=name,stage=label,a=a,b=b,original_length=float(l0[i]),modified_length=float(l1[i]),stretch=float(r[i]),jump=float(j[i])))
        def save_csv(name,data):
            if data:
                with (out/f'{stem}_{name}.csv').open('w',encoding='utf-8-sig',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
        save_csv('parts',rows);save_csv('edges',worst)
        by={(r['part'],r['stage']):r for r in rows}
        selected=max((n for n,t in faces.items() if len(t)),key=lambda n:by[n,'production_after']['max_stretch']-by[n,'before_regularization']['max_stretch'])
        print('[82A] Selected:',selected,flush=True)
        for label in stages:print('[82A]',label,by[selected,label],flush=True)
        times['statistics']=time.perf_counter()-t
        (out/f'{stem}_profile.txt').write_text(profile,encoding='utf8')
        report=dict(experiment='82A',mod=src.name,selected=selected,configuration=cfg,parts=rows,safety=safety,production_tail_bit_exact=True,times=times)
        path=out/f'{stem}_report.json'
        def save():path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        save()
        try:multiview(out,stem,p,finals,faces,selected,[n for n in context['active'] if n in context['skin']],times)
        finally:
            times['total']=time.perf_counter()-start;save()
            print('===== EXPERIMENT 82A PERFORMANCE (seconds) =====',flush=True)
            for name,v in times.items():print(f'{name}: {v:.3f}',flush=True)
    print(f'===== EXPERIMENT 82A - ADAPTIVE CONTINUOUS MIDLINE REGULARIZATION | FINISHED | {time.perf_counter()-start:.3f}s =====',flush=True)

if __name__=='__main__':main()
