"""82E: unified pelvic and bilateral leg charts; read-only production A/B."""
EXPERIMENT_INFO = {'description':'82E - Parameterized Glute Shape','objective':'Refactor 82C into a parameterized regional target; verify neutral identity and isolate longitudinal glute height.','visual':'Four orthographic PNGs and three closeups, profiles, CSV, JSON, timing','batch':True,'writes':False,'parameter_source':'current','parameters':'Current morphology; all candidates use identical upstream geometry; Glute height only varies. Lynae and Hiyuki excluded.'}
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
    print('[82E] Safety:',json.dumps(r),flush=True)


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




# Legacy reference profile: exact landmarks of morphology/glutes.py.
# Width and depth are independent displacement amplitudes, height is the
# longitudinal support scale, drop is a normalized downward shift. No Z motion.
GLUTE_PROFILE = dict(lower=75., plateau_lower=85., plateau_upper=93., upper=103.)
NEUTRAL_GLUTE = dict(width=1.,height=1.,depth=1.,drop=0.)
HEIGHT_TESTS = (1.15,1.30,1.50,1.75)


def glute_target(accumulate, sc, px, py, pz, step, cyb, radial, ux, uy, butt_amt, shape):
    """Evaluate only the existing isolated Legacy Glutes field. The four
    normalized parameters are independent; do not move the original vertices.
    Drop > 0 shifts the profile downward (initial sag proxy, not tissue physics).
    The neutral path calls the production formula with identical arguments.
    """
    v={**NEUTRAL_GLUTE,**shape}
    if set(v)!=set(NEUTRAL_GLUTE) or not np.isfinite(list(v.values())).all():raise ValueError('Invalid glute shape')
    w,h,dep,drop=(float(v[k]) for k in ('width','height','depth','drop'))
    if not(0<=w<=3 and .5<=h<=2.5 and 0<=dep<=3 and -.5<=drop<=.5):raise ValueError('Glute shape outside experimental bounds')
    center=.5*(GLUTE_PROFILE['plateau_lower']+GLUTE_PROFILE['plateau_upper'])
    radius=.5*(GLUTE_PROFILE['upper']-GLUTE_PROFILE['lower'])
    sample_z=pz if h==1. and drop==0. else center+(pz-center+drop*radius)/h
    dx=np.zeros(len(px));dy=np.zeros(len(px))
    accumulate(sc,px,py,sample_z,dx,dy,step,cyb,radial,ux,uy,butt_amt)
    if w!=1.:dx*=w
    if dep!=1.:dy*=dep
    return np.column_stack([dx,dy,np.zeros(len(dx))])*float(sc.s)


def shape_label(height):return '82E_height_'+str(round(height*100))


def anatomical_regularize(p,new,faces,allow,guard,L,strength=.35,tolerance=.20,iterations=8,*,stats=None,shape_delta=None):
    """Three connected volumetric charts. Fit local affine displacement in
    original Cartesian coordinates rather than projecting the pelvis onto two
    angular surfaces. Area-weighted samples, partition of unity and a compact
    waist boundary are part of the field definition, not a second smoothing.
    """
    from scipy.ndimage import map_coordinates
    p=np.asarray(p,float);new=np.asarray(new,float);f=np.asarray(faces,np.int64).reshape(-1,3);n=len(p)
    strength=float(np.clip(strength,0,1));tolerance=float(np.clip(tolerance,0,1))
    if not n or not len(f) or strength<=0:return new.copy()
    knee,crotch,waist,half=[float(L[k]) for k in ('knee','crotch','waist','hip_half')]
    if not np.isfinite([knee,crotch,waist,half]).all() or not knee<crotch<waist or half<=0:raise ValueError('Invalid chart landmarks')
    mobility=np.clip(np.asarray(allow).reshape(-1),0,1)*np.clip(np.asarray(guard).reshape(-1),0,1);d=new-p;z=p[:,2];span=waist-crotch;legspan=crotch-knee
    unique=np.unique(np.sort(f,axis=1),axis=0);area=np.linalg.norm(np.cross(p[unique[:,1]]-p[unique[:,0]],p[unique[:,2]]-p[unique[:,0]]),axis=1)/6
    mass=np.bincount(unique.ravel(),weights=np.repeat(area,3),minlength=n);eligible=(mass>0)&(mobility>0)
    # A regional shape is a prescribed displacement target, not a new filter.
    # At neutral shape use the identical original array (including rounding).
    target=d
    if shape_delta is not None:
        delta=np.asarray(shape_delta,float)
        if delta.shape!=d.shape or not np.isfinite(delta).all():raise ValueError('Invalid regional target delta')
        if np.any(delta):target=d+delta*mobility[:,None]
    if eligible.sum()<80:return new.copy()
    lower=crotch-.20*legspan;upper=crotch+.10*span;pelvic=quintic((z-lower)/(upper-lower));core=eligible&(z>=crotch)&(z<=waist)
    mid=float(np.median(p[core,0])) if core.any() else 0.;width=max(.10*half,1e-8);right=quintic((p[:,0]-mid+width)/(2*width))
    boundary_start=waist-.35*span;boundary=quintic((waist-z)/(waist-boundary_start))
    charts=(('pelvis',pelvic),('left',(1-pelvic)*(1-right)),('right',(1-pelvic)*right));correction=np.zeros_like(d);chart_stats={}
    for label,ownership in charts:
        ids=np.flatnonzero(eligible&(ownership>1e-8)&(z<waist));query=ids
        if len(ids)<60:chart_stats[label]={'samples':int(len(ids)),'status':'insufficient'};continue
        # Physical bandwidth, dimensionless relative to original anatomy.
        bw=half*(.10+.06*strength)
        # Uniform lattice with about two samples per bandwidth. Limit total
        # memory on very long or unusually wide models without per-mod rules.
        step=bw*.65;lo=p[ids].min(0)-3*step;hi=p[ids].max(0)+3*step
        shape=np.ceil((hi-lo)/step).astype(int)+1
        if np.prod(shape,dtype=np.int64)>350000:
            step*=float((np.prod(shape,dtype=np.float64)/350000)**(1/3))*1.05;lo=p[ids].min(0)-3*step;hi=p[ids].max(0)+3*step;shape=np.ceil((hi-lo)/step).astype(int)+1
        shape=tuple(map(int,shape));sigma=bw/step;u=(p[ids]-lo)/bw;grid=(p[ids]-lo)/step;i0=np.floor(grid).astype(int);frac=grid-i0
        w=mass[ids]*mobility[ids]*ownership[ids];splats=[]
        for a in (0,1):
            for b in (0,1):
                for c in (0,1):
                    off=np.array([a,b,c]);ij=np.minimum(i0+off,np.array(shape)-1);ww=w*np.prod(np.where(off,frac,1-frac),axis=1)
                    splats.append((np.ravel_multi_index(ij.T,shape),ww))
        def moment(v):
            g=np.zeros(int(np.prod(shape)))
            for ij,ww in splats:g+=np.bincount(ij,weights=ww*v,minlength=len(g))
            return gaussian_filter(g.reshape(shape),sigma,mode='constant',cval=0.,truncate=3.)
        g0=moment(np.ones(len(ids)));support=g0>max(float(g0.max())*1e-8,1e-15);den=np.maximum(g0,1e-15)
        nodes=np.array(np.nonzero(support)).T;idx=tuple(nodes.T);mu=np.column_stack([(moment(u[:,k])/den)[idx] for k in range(3)])
        cov=np.empty((len(nodes),3,3));
        for a in range(3):
            for b in range(a,3):
                v=(moment(u[:,a]*u[:,b])/den)[idx]-mu[:,a]*mu[:,b];cov[:,a,b]=cov[:,b,a]=v
        cov+=np.eye(3)[None,:,:]*.025
        offset=nodes*step/bw-mu;pred=np.zeros((len(ids),3));
        for k in (0,1,2):
            if not np.any(target[ids,k]):continue
            mean=(moment(target[ids,k])/den)[idx];rhs=np.column_stack([(moment(u[:,a]*target[ids,k])/den)[idx]-mu[:,a]*mean for a in range(3)])
            slope=np.linalg.solve(cov,rhs[:,:,None])[:,:,0];g=np.zeros(shape);g[idx]=mean+np.sum(slope*offset,axis=1)
            # Interpolate normalized predictions, not zero-filled grid cells.
            v=map_coordinates(g,grid.T,order=1,mode='nearest');conf=map_coordinates(support.astype(float),grid.T,order=1,mode='nearest')
            pred[:,k]=np.divide(v,conf,out=target[ids,k].copy(),where=conf>1e-8)
        res=pred-d[query];amp=np.linalg.norm(res,axis=1);rms=np.sqrt(np.average(amp**2,weights=mass[query]*ownership[query]));shrink=np.maximum(amp-tolerance*rms,0)/np.maximum(amp,1e-12)
        correction[query]+=res*(strength*mobility[query]*ownership[query]*boundary[query]*shrink)[:,None]
        chart_stats[label]={'samples':int(len(ids)),'grid':list(shape),'bandwidth_cm':float(bw),'rms':float(rms)}
    correction[mobility<=0]=0;correction[z>=waist]=0
    if stats is not None:stats.update(charts=chart_stats,transition=[lower,upper],waist_basis_start=boundary_start)
    n0=normals(p,f);baseline=np.sum(n0*normals(new,f),axis=1)<0
    return local_safety(p,new,f,correction,n0,baseline,width,mid,stats)


def upstream(root,cfg,times):
    """Run actual engine once; intercept only the existing regularizer."""
    import thicc_edit as te
    import final_regularization as fr
    from morphology import glutes
    from anatomical_transition import blend_at_arm_boundary
    from morphology.belly import parameters,apply_belly
    cfg=copy.deepcopy(cfg);cfg.setdefault('final_regularization',{})['enabled']=True
    cap={};context={};glute_deltas={};original=fr.regularize;start=time.perf_counter()
    def replacement(p,new,faces,allow,guard,*args,**kwargs):
        if cap:raise RuntimeError('Regularizer called more than once')
        times['upstream']=time.perf_counter()-start
        cap.update(p=p.copy(),before=new.copy(),faces=faces.copy(),allow=allow.copy(),guard=guard.copy(),args=args,kwargs=kwargs)
        t=time.perf_counter();q=original(p,new,faces,allow,guard,*args,**kwargs)
        times['production_regularizer']=time.perf_counter()-t
        cap['native']=q.copy();return q
    def observer(stage,d):
        if stage=='before_belly':
            context.update(arm=d['arm_influence'].copy(),allow=d['allow'].copy(),guard=d['guard'].copy(),H=d['H'],L=copy.deepcopy(d['L']),skin=list(d['SKIN']),garments=list(d['GARMENTS']),active=list(d['reference']['active']),belly_cfg=copy.deepcopy(d['belly_cfg']),faces={n:d['tris'](n).copy() for n in d['DRAWS']})
    def field_observer(stage,local):
        if stage!='butt':return
        if glute_deltas:raise RuntimeError('Repeated physical glute field')
        t=time.perf_counter()
        args=(glutes.accumulate,local['self'],local['px'],local['py'],local['pz'],local['step'],local['cyb'],local['_'],local['ux'],local['uy'],te.BUTT_AMT)
        neutral=glute_target(*args,NEUTRAL_GLUTE)
        actual=np.column_stack([local['dx'],local['dy'],np.zeros(len(local['dx']))])*float(local['self'].s)
        if not np.array_equal(neutral,actual):raise RuntimeError('Neutral glute source does not reproduce production')
        glute_deltas['neutral']=np.zeros_like(neutral)
        for h in HEIGHT_TESTS:glute_deltas[shape_label(h)]=glute_target(*args,{**NEUTRAL_GLUTE,'height':h})-neutral
        times['glute_target_capture']=time.perf_counter()-t
        print('[82E] Neutral isolated Glutes: BIT-EXACT',flush=True)
    with patch.object(fr,'regularize',replacement):
        result=te.run(str(root),'dry',config_override=cfg,positions_only=True,observer=observer,field_observer=field_observer)
    times['engine_total']=time.perf_counter()-start
    if not cap or not context or not glute_deltas or 'preview_positions' not in result:raise RuntimeError('Required production stages not reached')
    p=cap['p']
    def downstream(q):
        q=blend_at_arm_boundary(p,q.copy(),context['arm'],context['allow'],context['H'])
        locked=context['arm']>=.01;q[locked]=p[locked]
        if parameters(context['belly_cfg'])['depth']>0:
            data={k:context[k] for k in ('L','skin','garments','active','allow','guard','arm','H')}
            q,_=apply_belly(p,q.astype(np.float32).astype(float),context['faces'],data,context['belly_cfg'])
        return q.astype(np.float32)
    t=time.perf_counter();native=downstream(cap['native']);times['production_tail_check']=time.perf_counter()-t
    if not np.array_equal(native,result['preview_positions']):raise RuntimeError('Production tail replay mismatch')
    print('[82E] Production tail replay: BIT-EXACT',flush=True)
    return cap,context,downstream,native,glute_deltas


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
        plot=pv.Plotter(shape=(len(groups),len(cases)),off_screen=True,window_size=(width,height),title='82E '+name)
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
            print('[82E] Screenshot:',path,flush=True)
        finally:plot.close()
        times['render_'+name]=time.perf_counter()-t
    maincases=cases
    for view,(direction,up) in views.items():save(view,view,direction,up,groups,maincases)
    # Additional anatomical closeups using the same reference and same cameras.
    center=p[full].mean(1);span=L['waist']-L['crotch']
    front=full[(center[:,2]>=L['crotch']-.12*span)&(center[:,2]<=L['waist']+.04*span)&(center[:,1]>=L['cy']-.15*L['hip_half'])]
    rear=full[(center[:,2]>=L['apex']-.1*span)&(center[:,2]<=L['waist']+.12*span)&(center[:,1]<=L['cy']+.12*L['hip_half'])]
    controls=cases
    if len(front):save('front_inguinal_closeup','front',*views['front'],[('Anterior pelvis',front)],controls)
    if len(rear):save('rear_lumbar_closeup','rear',*views['rear'],[('Lumbar region',rear)],controls)
    posterior=full[(center[:,2]>=L['crotch']-.40*(L['crotch']-L['knee']))&(center[:,2]<=L['waist'])&(center[:,1]<=L['cy'])]
    if len(posterior):save('side_glute_closeup','side',*views['side'],[('Posterior profile',posterior)],controls)


def posterior_profiles(p,faces,active,stages,L):
    from morphology.geometry import contour
    tri=np.concatenate([faces[n] for n in active if n in faces and len(faces[n])])
    span=float(L['waist']-L['crotch']); leg=float(L['crotch']-L['knee'])
    z=np.linspace(L['knee'],L['waist']+.10*span,181)
    def profile(q):
        t=q[tri]; lo=t[:,:,2].min(1); hi=t[:,:,2].max(1); result=[]
        for h in z:
            pts=contour(t[(lo<h)&(hi>h)],h)
            pts=np.asarray(pts).reshape(-1,2)
            pts=pts[np.abs(pts[:,0])<=2.5*L['hip_half']]
            result.append(float(pts[:,1].min()) if len(pts) else np.nan)
        return np.asarray(result)
    base=profile(p); rows=[]; summary={}
    for label,q in stages.items():
        y=profile(q); gain=base-y; valid=np.isfinite(gain)
        for h,o,v,g in zip(z,base,y,gain):
            rows.append(dict(stage=label,z_cm=float(h),original_rear_y=float(o) if np.isfinite(o) else None,rear_y=float(v) if np.isfinite(v) else None,posterior_gain_cm=float(g) if np.isfinite(g) else None))
        if not valid.any():continue
        band=valid&(z>=L['crotch']-.25*leg)&(z<=L['waist']);
        if not band.any():continue
        peak=int(np.nanargmax(np.where(band,gain,np.nan))); threshold=.5*gain[peak]; above=valid&(gain>=threshold); a=b=peak
        while a>0 and above[a-1]:a-=1
        while b+1<len(z) and above[b+1]:b+=1
        def crossing(i,j):
            if not(valid[i] and valid[j]) or gain[i]==gain[j]:return float(z[j])
            return float(z[i]+(threshold-gain[i])*(z[j]-z[i])/(gain[j]-gain[i]))
        bottom=crossing(a-1,a) if a>0 else float(z[a]);top=crossing(b+1,b) if b+1<len(z) else float(z[b])
        summary[label]=dict(peak_gain_cm=float(gain[peak]),peak_z_cm=float(z[peak]),half_gain_height_cm=top-bottom if gain[peak]>0 else None,half_gain_bottom_cm=bottom,half_gain_top_cm=top,half_gain_clipped=bool(a==0 or b==len(z)-1 or (a>0 and not valid[a-1]) or (b+1<len(z) and not valid[b+1])),valid_samples=int(valid.sum()))
    # Report actual shape difference against 82A, not just relative half-height.
    ref=np.array([r['rear_y'] if r['rear_y'] is not None else np.nan for r in rows if r['stage']=='82A_local'],float);roi=(z>=L['crotch']-.25*leg)&(z<=L['waist'])
    for label,q in stages.items():
        y=np.array([r['rear_y'] if r['rear_y'] is not None else np.nan for r in rows if r['stage']==label],float)
        ok=roi&np.isfinite(y)&np.isfinite(ref)
        if label in summary and ok.any():
            summary[label]['posterior_rmse_vs_82A_cm']=float(np.sqrt(np.mean((y[ok]-ref[ok])**2)))
            gain=base-y;ref_gain=base-ref;ok=ok&np.isfinite(base)
            if ok.any() and np.max(gain[ok])>1e-8 and np.max(ref_gain[ok])>1e-8:
                summary[label]['normalized_gain_rmse_vs_82A']=float(np.sqrt(np.mean((gain[ok]/np.max(gain[ok])-ref_gain[ok]/np.max(ref_gain[ok]))**2)))
    return rows,summary


def model_name(src,out):
    # Batch director archives original name in per-mod run.json. The worker's
    # snapshot itself may be called simply 'model'. Never infer anatomy by name.
    for path in (out/'run.json',out.parent/'run.json'):
        try:
            value=json.loads(path.read_text(encoding='utf8')).get('mod')
            if isinstance(value,str) and value:return value.replace('\\','/').rstrip('/').split('/')[-1]
        except (OSError,ValueError,TypeError):pass
    return src.name if src.name.casefold()!='model' else out.name


def main():
    from cache_storage import read_section,is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te
    import tempfile
    src=Path(os.environ['THICC_MOD_DIR']).resolve()
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent/'_results'/('82E_'+time.strftime('%Y%m%d_%H%M%S')));out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','82E_parameterized_glute_shape');start=time.perf_counter();times={};safety={}
    name=model_name(src,out)
    if any(x in (name+' '+out.name+' '+src.name).casefold() for x in ('lynae','linae','hiyuki','린네')):
        (out/f'{stem}_report.json').write_text(json.dumps(dict(experiment='82E',mod=name,status='excluded_by_protocol'),ensure_ascii=False,indent=2),encoding='utf8')
        print(f'===== EXPERIMENT 82E - PARAMETERIZED GLUTE SHAPE | SKIPPED (excluded model: {name}) =====',flush=True);return
    with tempfile.TemporaryDirectory(prefix='thicc82e-') as folder:
        t=time.perf_counter();root=src if is_private(src) else Path(folder)/'model'
        if root!=src:prepare_snapshot(src,root)
        cfg=read_section(root,'thicc.json',{})
        if not cfg:raise RuntimeError('Save anatomy and morphology before experiment 82E')
        ini=Path(te.find_ini(str(root)));p,faces=geometry(root,ini.name);times['snapshot_and_geometry']=time.perf_counter()-t
        cap,c,tail,prod,glute_deltas=upstream(root,cfg,times)
        if not np.array_equal(p,cap['p']):raise RuntimeError('Original geometry mismatch')
        # Exact baseline production geometry, including all protection masks.
        # 82E replaces ONLY the regularizer's short waist window with its own
        # boundary basis; it retains all other original mobility and arm locks.
        base_allow=c['allow'].copy();base_allow[c['arm']>=.001]=0.
        if np.any(cap['allow']>base_allow+1e-10):raise RuntimeError('Unexpected regularizer mobility contract')
        if not np.array_equal(cap['guard'],c['guard']):raise RuntimeError('Guard changed after regularization')
        candidates={}
        for label,mode in (('82_global','global'),('82A_local','local')):
            t=time.perf_counter();st={};safety[label]=st
            candidates[label]=continuous_regularize(p,cap['before'],cap['faces'],cap['allow'],cap['guard'],*cap['args'],**cap['kwargs'],safety=mode,stats=st)
            times[label+'_regularizer']=time.perf_counter()-t
        t=time.perf_counter();st={};safety['82C_anatomical']=st
        candidates['82C_anatomical']=anatomical_regularize(p,cap['before'],cap['faces'],base_allow,cap['guard'],c['L'],*cap['args'],**cap['kwargs'],stats=st)
        times['82C_reference_regularizer']=time.perf_counter()-t
        t=time.perf_counter();neutral_stats={}
        neutral=anatomical_regularize(p,cap['before'],cap['faces'],base_allow,cap['guard'],c['L'],*cap['args'],**cap['kwargs'],stats=neutral_stats,shape_delta=glute_deltas['neutral'])
        if not np.array_equal(neutral,candidates['82C_anatomical']):raise RuntimeError('Neutral 82E differs from 82C')
        times['neutral_equivalence']=time.perf_counter()-t
        print('[82E] Neutral parameterized regularizer: BIT-EXACT',flush=True)
        for h in HEIGHT_TESTS:
            label=shape_label(h);t=time.perf_counter();st={};safety[label]=st
            candidates[label]=anatomical_regularize(p,cap['before'],cap['faces'],base_allow,cap['guard'],c['L'],*cap['args'],**cap['kwargs'],stats=st,shape_delta=glute_deltas[label])
            times[label+'_regularizer']=time.perf_counter()-t
        # Validate accepted proposal before the remaining production stages.
        f=cap['faces'];n0=normals(p,f);nb=normals(cap['before'],f)
        e=edges(f);a,b=e.T;l0=np.linalg.norm(p[a]-p[b],axis=1);lb=np.linalg.norm(cap['before'][a]-cap['before'][b],axis=1)
        locked=(base_allow*cap['guard']<=0)|(p[:,2]>=c['L']['waist'])
        for label in ('82C_anatomical',*(shape_label(h) for h in HEIGHT_TESTS)):
            q=candidates[label];na=normals(q,f);la=np.linalg.norm(q[a]-q[b],axis=1)
            flips=(np.sum(n0*na,axis=1)<0)&~(np.sum(n0*nb,axis=1)<0)
            extreme=(l0>1e-6)&(la>np.maximum(5*l0,lb)+1e-6)
            if flips.any() or extreme.any() or not np.isfinite(q).all() or not np.array_equal(q[locked],cap['before'][locked]):raise RuntimeError(label+' safety invariant violated')
            print('[82E] Safety verified:',label,flush=True)
        finals={'production':prod};t=time.perf_counter();finals['off']=tail(cap['before']);times['off_tail']=time.perf_counter()-t
        for label,q in candidates.items():
            t=time.perf_counter();finals[label]=tail(q);times[label+'_tail']=time.perf_counter()-t
        stages={'off':finals['off'],'production':prod,**{k:finals[k] for k in candidates}}
        t=time.perf_counter();rows,regions=part_statistics(p,faces,stages,c['L'],set(c['skin']))
        csv_save(out/f'{stem}_parts.csv',rows);csv_save(out/f'{stem}_regions.csv',regions)
        by={(r['part'],r['stage']):r for r in rows};selected=max((n for n,t in faces.items() if len(t)),key=lambda n:by[n,'production']['max_stretch']-by[n,'off']['max_stretch'])
        for label in stages:print('[82E] selected',selected,label,by[selected,label],flush=True)
        totals={}
        for label in stages:
            rr=[r for r in rows if r['stage']==label];totals[label]={'max_stretch':max(r['max_stretch'] for r in rr),'flips':sum(r['flips'] for r in rr),'over_5':sum(r['over_5'] for r in rr),'over_2':sum(r['over_2'] for r in rr)}
            print('[82E] all draws',label,totals[label],flush=True)
        for r in regions:
            if r['edges']>=50:print('[82E] region',r,flush=True)
        times['statistics']=time.perf_counter()-t
        report=dict(experiment='82E',mod=name,configuration=cfg,landmarks=c['L'],selected=selected,production_tail_bit_exact=True,safety=safety,times=times,parts=rows,regions=regions,totals=totals,neutral_glute_bit_exact=True,neutral_regularizer_bit_exact=True,shape_parameters={shape_label(h):{**NEUTRAL_GLUTE,'height':h} for h in HEIGHT_TESTS},neutral_shape=NEUTRAL_GLUTE,note='82C chart reconstruction with a parameterized isolated Glutes displacement target. Glute delta is masked and fitted inside the regularizer; nonlinear upstream postprocessing is held fixed, not rerun. Height modifies longitudinal support, not vertex Z. Width/depth/drop neutral in sweep. Indexed dihedral differences and reference-normal flips are proxies, not proof of self-intersection. Totals by draw can repeat shared geometry.')
        path=out/f'{stem}_report.json'
        def save():path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        save()
        cases=[('Original',p),('OFF',finals['off']),('Production',prod),('82A local',finals['82A_local']),('82C neutral',finals['82C_anatomical'])]+[(f'82E height {h:.2f}',finals[shape_label(h)]) for h in HEIGHT_TESTS]
        active=[n for n in c['active'] if n in c['skin'] and n in faces and len(faces[n])]
        if not active:
            active=[n for n in c['skin'] if n in faces and len(faces[n])];report['viewer_fallback']='all effective Skin (visibility unresolved)'
            print('[82E] No visible Skin; using all effective Skin for screenshots',flush=True)
        try:
            if not active:raise RuntimeError('No effective Skin available for screenshots')
            t=time.perf_counter();profiles,summary=posterior_profiles(p,faces,active,stages,c['L']);csv_save(out/f'{stem}_posterior_profile.csv',profiles);report['posterior_profile']=summary;times['posterior_profile']=time.perf_counter()-t
            for label,value in summary.items():print('[82E] Posterior profile',label,value,flush=True)
            render_views(out,stem,p,cases,faces,selected,active,c['L'],times);report['status']='finished'
        except Exception:
            report['status']='render_error';raise
        finally:
            times['total']=time.perf_counter()-start;save()
            print('===== EXPERIMENT 82E PERFORMANCE (seconds) =====',flush=True)
            for label,v in times.items():print(f'{label}: {v:.3f}',flush=True)
    print(f'===== EXPERIMENT 82E - PARAMETERIZED GLUTE SHAPE | FINISHED | {time.perf_counter()-start:.3f}s =====',flush=True)

if __name__=='__main__':main()
