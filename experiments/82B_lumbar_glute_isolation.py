"""82B: isolate glute angular leakage and lumbar correction; read-only production A/B."""
EXPERIMENT_INFO = {'description':'82B - Lumbar Transition and Glute Angular Isolation','objective':'Separate upstream frontal crease from regularization-induced lumbar artifacts; test two corrections independently and combined with unchanged production functions.','visual':'Automatic orthographic PNGs, closeups, stage metrics CSV, timing and JSON','batch':True,'writes':False,'parameter_source':'current','parameters':'Current morphology, saved anatomy; regularization forced on for comparison; only experimental runtime substitutions.'}
import os, time, json, csv, copy
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter


def quintic(t):
    t=np.clip(t,0.,1.)
    return t**3*(10+t*(-15+6*t))


def continuous_regularize(p,new,faces,allow,guard,strength=.35,tolerance=.20,iterations=8, *, safety="local", stats=None, correction_gate=None):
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
    ungated=float(np.linalg.norm(corr,axis=1).sum())
    if correction_gate is not None:
        gate=np.asarray(correction_gate,dtype=float).reshape(-1)
        if gate.shape!=(n,) or not np.isfinite(gate).all() or np.any((gate<0)|(gate>1)):
            raise ValueError("Invalid anatomical correction gate")
        corr*=gate[:,None]
    if stats is not None:
        stats["ungated_correction_sum"]=ungated
        stats["proposed_after_gate_sum"]=float(np.linalg.norm(corr,axis=1).sum())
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




def lumbar_gate(p,L):
    """Anatomical C2 attenuation of the proposed correction, not the morph.
    Preserve hip apex and all lower body; posterior correction fades toward waist.
    Original deformation, existing guard and all mobility restrictions remain.
    """
    apex,waist,half,cy=(float(L[k]) for k in ('apex','waist','hip_half','cy'))
    if not np.isfinite([apex,waist,half,cy]).all() or waist<=apex or half<=0:
        raise ValueError('Invalid lumbar landmarks; no universal fallback')
    vertical=quintic((p[:,2]-apex)/(waist-apex))
    posterior=quintic((cy-p[:,1])/(.25*half))
    return 1-posterior*vertical


def glute_ratio(ux,uy):
    """Same production angular field to 55 degrees; taper to zero at 90.
    Do not change calibration, radial weights, vertical envelope or direction.
    """
    angle=np.degrees(np.arccos(np.clip(-uy/np.maximum(np.hypot(ux,uy),1e-9),-1.,1.)))
    old=1-quintic((angle-55.)/45.)
    target=1-quintic((angle-55.)/35.)
    return np.clip(np.divide(target,old,out=np.zeros_like(old),where=old>1e-12),0.,1.)


def upstream(root,cfg,angular,times):
    """Use actual production engine. Intercept only the final physical glute
    field AFTER calibration; all downstream upstream operations remain real.
    No tracing by source line number; use existing engine observers.
    """
    import thicc_edit as te
    import final_regularization as fr
    from morphology import glutes
    from anatomical_transition import blend_at_arm_boundary
    from morphology.belly import parameters,apply_belly
    key='angular' if angular else 'baseline'
    cfg=copy.deepcopy(cfg);cfg.setdefault('final_regularization',{})['enabled']=True
    cap={}; context={}; field={}; state={'physical':False,'glute_calls':0}
    original=fr.regularize; original_glute=glutes.accumulate
    start=time.perf_counter()
    def glute_wrapper(self,px,py,pz,dx,dy,step,cyb,radial,ux,uy,BUTT_AMT):
        if not state['physical'] or not angular:
            return original_glute(self,px,py,pz,dx,dy,step,cyb,radial,ux,uy,BUTT_AMT)
        state['glute_calls']+=1
        oldx=dx.copy();oldy=dy.copy()
        result=original_glute(self,px,py,pz,dx,dy,step,cyb,radial,ux,uy,BUTT_AMT)
        # Legacy smoothstep and Continuous quintic are distinct. Preserve the
        # exact active step function, rather than imposing a new interpolation.
        a=np.degrees(np.arccos(np.clip(-uy/np.maximum(np.hypot(ux,uy),1e-9),-1.,1.)))
        old=1-step(55.,100.,a);new=1-step(55.,90.,a)
        ratio=np.clip(np.divide(new,old,out=np.zeros_like(old),where=old>1e-12),0.,1.)
        dx[:]=oldx+(dx-oldx)*ratio;dy[:]=oldy+(dy-oldy)*ratio
        return result
    def replacement(p,new,faces,allow,guard,*args,**kwargs):
        if cap:raise RuntimeError('Regularizer called more than once')
        times[key+'_upstream']=time.perf_counter()-start
        cap.update(p=p.copy(),before=new.copy(),faces=faces.copy(),allow=allow.copy(),guard=guard.copy(),args=args,kwargs=kwargs)
        t=time.perf_counter()
        # For the angular variant the engine's actual tail follows OFF.
        # We separately replay 82A and 82B on the same captured input.
        q=new.copy() if angular else original(p,new,faces,allow,guard,*args,**kwargs)
        times[key+'_native_regularizer']=time.perf_counter()-t
        cap['native']=q.copy();return q
    def observer(stage,d):
        if stage=='before_field':
            state['physical']=True
            field['scale']=float(d['sc'].s)
            field['original']=d['P0'].copy()
        elif stage=='after_field':
            state['physical']=False
            field['raw']=np.column_stack([d['fdx'],d['fdy'],np.zeros(len(d['P0']))])
        elif stage in ('before_waist','after_waist'):
            field[stage]=d['new'].copy()
        elif stage=='before_belly':
            context.update(arm=d['arm_influence'].copy(),allow=d['allow'].copy(),guard=d['guard'].copy(),H=d['H'],L=copy.deepcopy(d['L']),skin=list(d['SKIN']),garments=list(d['GARMENTS']),active=list(d['reference']['active']),belly_cfg=copy.deepcopy(d['belly_cfg']),faces={n:d['tris'](n).copy() for n in d['DRAWS']})
    def field_observer(stage,d):
        if state['physical']:
            if stage in field:raise RuntimeError('Duplicate physical field stage: '+stage)
            field[stage]=np.column_stack([d['dx'],d['dy'],np.zeros(len(d['dx']))])*field['scale']
    with patch.object(fr,'regularize',replacement),patch.object(glutes,'accumulate',glute_wrapper):
        result=te.run(str(root),'dry',config_override=cfg,positions_only=True,observer=observer,field_observer=field_observer)
    times[key+'_engine_total']=time.perf_counter()-start
    if not cap or not context or 'preview_positions' not in result:raise RuntimeError('Required production stages not reached')
    if angular and state['glute_calls']!=1:raise RuntimeError(f'Expected one physical Glutes call, got {state["glute_calls"]}')
    p=cap['p']
    def downstream(q):
        q=blend_at_arm_boundary(p,q.copy(),context['arm'],context['allow'],context['H'])
        locked=context['arm']>=.01;q[locked]=p[locked]
        if parameters(context['belly_cfg'])['depth']>0:
            data={k:context[k] for k in ('L','skin','garments','active','allow','guard','arm','H')}
            q,_=apply_belly(p,q.astype(np.float32).astype(float),context['faces'],data,context['belly_cfg'])
        return q.astype(np.float32)
    native=downstream(cap['native'])
    if not np.array_equal(native,result['preview_positions']):raise RuntimeError(key+' production tail replay mismatch')
    print('[82B]',key,'tail replay: BIT-EXACT',flush=True)
    return cap,context,field,downstream,native


def regularized(cap,context,safety,name,times,*,gate=False,global_mode=False):
    t=time.perf_counter();stats={};safety[name]=stats
    g=lumbar_gate(cap['p'],context['L']) if gate else None
    q=continuous_regularize(cap['p'],cap['before'],cap['faces'],cap['allow'],cap['guard'],*cap['args'],**cap['kwargs'],safety='global' if global_mode else 'local',stats=stats,correction_gate=g)
    denom=stats.get('ungated_correction_sum',0.)
    stats['retained_vs_ungated']=float(np.linalg.norm(q-cap['before'],axis=1).sum()/denom) if denom else 1.
    times[name+'_regularizer']=time.perf_counter()-t
    print('[82B]',name,'retention vs original ungated field:',stats['retained_vs_ungated'],flush=True)
    return q


def adjacency(t):
    """Cache indexed edge inventory and adjacent face pairs; do not weld.
    Duplicate index faces are reported independently; non-manifold skipped.
    """
    e=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),axis=1)
    fi=np.tile(np.arange(len(t)),3);ix=np.lexsort((e[:,1],e[:,0]));e=e[ix];fi=fi[ix]
    starts=np.r_[0,np.flatnonzero(np.any(e[1:]!=e[:-1],axis=1))+1]
    counts=np.diff(np.r_[starts,len(e)]);ii=starts[counts==2]
    return e[starts],e[ii],fi[ii],fi[ii+1]


def normals(p,t):
    return np.cross(p[t[:,1]]-p[t[:,0]],p[t[:,2]]-p[t[:,0]])


def dihedral(n,a,b):
    den=np.linalg.norm(n[a],axis=1)*np.linalg.norm(n[b],axis=1)
    ok=den>1e-12
    cos=np.divide(np.sum(n[a]*n[b],axis=1),den,out=np.ones(len(a)),where=ok)
    return np.degrees(np.arccos(np.clip(cos,-1,1))),ok


def region_masks(p,edge,L):
    m=(p[edge[:,0]]+p[edge[:,1]])*.5;x,y,z=m.T
    span=max(L['waist']-L['crotch'],1e-8)
    return {'front_lateral':(z>=L['crotch']+.10*span)&(z<=L['waist']-.15*span)&(y>L['cy'])&(np.abs(x)>.45*L['hip_half']),
            'lumbar_rear':(z>=L['apex'])&(z<=L['waist']+.05*max(L['waist']-L['apex'],0))&(y<L['cy'])}


def part_statistics(p,faces,stages,L,skin):
    rows=[]; regional=[]
    for name,t in faces.items():
        if not len(t):continue
        e,adj,fa,fb=adjacency(t);a,b=e.T
        l0=np.linalg.norm(p[a]-p[b],axis=1);valid=l0>1e-6
        n0=normals(p,t);ang0,angvalid=dihedral(n0,fa,fb)
        mask=region_masks(p,adj,L);l_adj=np.linalg.norm(p[adj[:,0]]-p[adj[:,1]],axis=1)
        # Original-scale relative tolerance, excludes only very tiny edges.
        valid_adj=l_adj>max(L['hip_half']*1e-3,1e-6)
        baseflip=None;basestretch=None
        for label,q in stages.items():
            n1=normals(q,t);flip=np.sum(n0*n1,axis=1)<0
            l1=np.linalg.norm(q[a]-q[b],axis=1);r=np.divide(l1,l0,out=np.zeros_like(l0),where=valid)
            if label=='off':baseflip=flip.copy();basestretch=r.copy()
            row=dict(part=name,stage=label,max_stretch=float(r.max(initial=0)),flips=int(flip.sum()),edges=len(e))
            for k in (2,5,10,20):row['over_'+str(k)]=int((r>k).sum())
            if baseflip is not None:
                row['new_flips_vs_off']=int((flip&~baseflip).sum());row['new_over5_vs_off']=int(((r>5)&(basestretch<=5)).sum())
            else:row.update(new_flips_vs_off=None,new_over5_vs_off=None)
            rows.append(row)
            if name not in skin:continue
            ang1,ok=dihedral(n1,fa,fb);delta=ang1-ang0
            for region,m in mask.items():
                m=m&ok&angvalid&valid_adj
                if not m.any():continue
                d=delta[m];regional.append(dict(part=name,stage=label,region=region,edges=int(m.sum()),original_angle_p95=float(np.quantile(ang0[m],.95)),angle_p95=float(np.quantile(ang1[m],.95)),angle_change_abs_p95=float(np.quantile(abs(d),.95)),angle_change_positive_p95=float(np.quantile(d,.95)),angle_change_rms=float(np.sqrt(np.mean(d*d)))))
    return rows,regional


def csv_save(path,rows):
    if not rows:return
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def render_views(out,stem,p,cases,faces,selected,active,L,times):
    import pyvista as pv
    full=np.concatenate([faces[n] for n in active if n in faces and len(faces[n])])
    groups=[('Affected draw',faces[selected]),('Active skin',full)]
    views={'front':((0,1,0),(0,0,1)),'side':((1,0,0),(0,0,1)),'rear':((0,-1,0),(0,0,1)),'top':((0,0,1),(0,1,0))}
    def save(name,view,direction,up,groups,cases):
        t=time.perf_counter();width=420*len(cases);height=630*len(groups)
        plot=pv.Plotter(shape=(len(groups),len(cases)),off_screen=True,window_size=(width,height),title='82B '+name)
        try:
            for row,(group,tri) in enumerate(groups):
                if not len(tri):continue
                ids=np.unique(tri);cells=np.column_stack([np.full(len(tri),3),np.searchsorted(ids,tri)]).ravel()
                lo=np.min([q[ids].min(0) for _,q in cases],axis=0);hi=np.max([q[ids].max(0) for _,q in cases],axis=0);center=(lo+hi)/2
                direction=np.asarray(direction,float);up=np.asarray(up,float);right=np.cross(direction,up);span=hi-lo
                half=max(float(abs(up)@span)/2,float(abs(right)@span)/2/(420/630),1e-4)*1.12;dist=max(np.linalg.norm(span)*3,1.)
                for col,(label,q) in enumerate(cases):
                    plot.subplot(row,col);plot.set_background('#202531');plot.add_mesh(pv.PolyData(q[ids],cells),color='#e5a29a',show_edges=False)
                    plot.add_text(f'{label} | {group}',font_size=10,color='white');plot.camera_position=[tuple(center+direction*dist),tuple(center),tuple(up)];plot.enable_parallel_projection();plot.camera.parallel_scale=half;plot.renderer.reset_camera_clipping_range()
            path=out/f'{stem}_{name}.png';plot.render();plot.screenshot(str(path))
            if not path.is_file():raise RuntimeError('Missing screenshot '+str(path))
            print('[82B] Screenshot:',path,flush=True)
        finally:plot.close()
        times['render_'+name]=time.perf_counter()-t
    # Six principal final comparisons; the angular OFF control is in closeups.
    maincases=[(n,q) for n,q in cases if n!='Angular OFF']
    for view,(direction,up) in views.items():save(view,view,direction,up,groups,maincases)
    # Additional anatomical closeups using the same reference and same cameras.
    center=p[full].mean(1);span=L['waist']-L['crotch']
    front=full[(center[:,2]>=L['crotch']-.12*span)&(center[:,2]<=L['waist']+.04*span)&(center[:,1]>=L['cy']-.15*L['hip_half'])]
    rear=full[(center[:,2]>=L['apex']-.1*span)&(center[:,2]<=L['waist']+.12*span)&(center[:,1]<=L['cy']+.12*L['hip_half'])]
    controls=[(n,q) for n,q in cases if n in ('Original','OFF','82A local','82B lumbar','Angular OFF','82B combined')]
    if len(front):save('front_inguinal_closeup','front',*views['front'],[('Anterior pelvis',front)],controls)
    if len(rear):save('rear_lumbar_closeup','rear',*views['rear'],[('Lumbar region',rear)],controls)


def main():
    from cache_storage import read_section,is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te
    import tempfile
    src=Path(os.environ['THICC_MOD_DIR']).resolve();out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent/'_results'/('82B_'+time.strftime('%Y%m%d_%H%M%S')));out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','82B_lumbar_glute_isolation');start=time.perf_counter();times={};safety={}
    with tempfile.TemporaryDirectory(prefix='thicc82b-') as folder:
        t=time.perf_counter();root=src if is_private(src) else Path(folder)/'model'
        if root!=src:prepare_snapshot(src,root)
        cfg=read_section(root,'thicc.json',{})
        if not cfg:raise RuntimeError('Save anatomy and morphology before experiment 82B')
        ini=Path(te.find_ini(str(root)));p,faces=geometry(root,ini.name);times['snapshot_and_geometry']=time.perf_counter()-t
        cap,c,field,tail,prod=upstream(root,cfg,False,times)
        alt,ca,afield,atail,aoff=upstream(root,cfg,True,times)
        if not np.array_equal(p,cap['p']) or not np.array_equal(p,alt['p']):raise RuntimeError('Original geometry mismatch')
        # Identical original reference, masks and anatomy are prerequisites.
        for k in ('allow','guard','faces'):
            if not np.array_equal(cap[k],alt[k]):raise RuntimeError('Upstream A/B differs in '+k)
        for k in ('L','active','skin','garments'):
            if c[k]!=ca[k]:raise RuntimeError('Upstream A/B differs in '+k)
        if not np.array_equal(c['arm'],ca['arm']):raise RuntimeError('Arm mask differs')
        # In exact primary field the angular correction must be the only
        # changed contribution: hips, legs and rounding are additive terms.
        checks={}
        stages=['butt','hips','legs and inner fill','rounding']
        for i,k in enumerate(stages):
            if k not in field or k not in afield:raise RuntimeError('Missing field observer '+k)
            if i:
                a=field[k]-field[stages[i-1]];b=afield[k]-afield[stages[i-1]]
                checks[k]=float(np.max(np.abs(a-b)))
                if not np.allclose(a,b,rtol=1e-8,atol=1e-9):raise RuntimeError('Non-glute regional field changed: '+k)
        if not np.allclose(afield['raw']-field['raw'],afield['butt']-field['butt'],rtol=1e-8,atol=1e-9):raise RuntimeError('Additional raw field changed')
        print('[82B] Primary field isolation verified:',checks,flush=True)
        after={'82_global':regularized(cap,c,safety,'82_global',times,global_mode=True),
               '82A_local':regularized(cap,c,safety,'82A_local',times),
               '82B_lumbar':regularized(cap,c,safety,'82B_lumbar',times,gate=True),
               'angular_82A':regularized(alt,ca,safety,'angular_82A',times),
               '82B_combined':regularized(alt,ca,safety,'82B_combined',times,gate=True)}
        finals={'off':tail(cap['before']),'production':prod,'angular_off':aoff}
        for name,q in after.items():
            t=time.perf_counter();finals[name]=(atail if name in ('angular_82A','82B_combined') else tail)(q);times[name+'_tail']=time.perf_counter()-t
        # Final comparison and raw individual contributions, separately from final variants.
        t=time.perf_counter();stages={'off':finals['off'],**{n:q for n,q in finals.items() if n!='off'},'before_regularizer':cap['before'],'angular_before_regularizer':alt['before']}
        # Actual field observer: values before allow/guard and postprocessing.
        for i,k in enumerate(stages0:= ['butt','hips','legs and inner fill','rounding']):
            stages['raw_cumulative_'+k]=p+field[k]
            stages['raw_individual_'+k]=p+field[k]-(field[stages0[i-1]] if i else 0)
        stages['raw_full']=p+field['raw'];stages['raw_angular']=p+afield['raw']
        rows,regions=part_statistics(p,faces,stages,c['L'],set(c['skin']))
        csv_save(out/f'{stem}_parts.csv',rows);csv_save(out/f'{stem}_regions.csv',regions)
        by={(r['part'],r['stage']):r for r in rows};selected=max((n for n,t in faces.items() if len(t)),key=lambda n:by[n,'production']['max_stretch']-by[n,'off']['max_stretch'])
        for name in finals:print('[82B] selected',selected,name,by[selected,name],flush=True)
        # Print regional summaries for all Skin draws with significant region coverage.
        for r in regions:
            if r['edges']>=50 and r['stage'] in ('off','production','82A_local','82B_lumbar','angular_off','angular_82A','82B_combined','raw_full','raw_angular'):
                print('[82B] region',r,flush=True)
        times['statistics']=time.perf_counter()-t
        report=dict(experiment='82B',mod=src.name,configuration=cfg,landmarks=c['L'],selected=selected,field_isolation_max_abs=checks,production_tail_bit_exact=True,angular_tail_bit_exact=True,safety=safety,times=times,parts=rows,regions=regions,note='Raw individual fields before masks; final region angles are indexed dihedral changes, not a test of self-intersection or visual success. The angular candidate uses fixed baseline calibration; re-calibration not evaluated.')
        path=out/f'{stem}_report.json'
        def save():path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        save()
        cases=[('Original',p),('OFF',finals['off']),('Production',prod),('82 global',finals['82_global']),('82A local',finals['82A_local']),('82B lumbar',finals['82B_lumbar']),('Angular OFF',aoff),('82B combined',finals['82B_combined'])]
        active=[n for n in c['active'] if n in c['skin'] and n in faces and len(faces[n])]
        if not active:raise RuntimeError('No active Skin available for screenshots')
        try:render_views(out,stem,p,cases,faces,selected,active,c['L'],times)
        finally:
            times['total']=time.perf_counter()-start;save()
            print('===== EXPERIMENT 82B PERFORMANCE (seconds) =====',flush=True)
            for name,v in times.items():print(f'{name}: {v:.3f}',flush=True)
    print(f'===== EXPERIMENT 82B - LUMBAR TRANSITION AND GLUTE ANGULAR ISOLATION | FINISHED | {time.perf_counter()-start:.3f}s =====',flush=True)

if __name__=='__main__':main()
