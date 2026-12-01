"""82F: isolated repairs of the original longitudinal/angular regularizer."""
EXPERIMENT_INFO = {'description':'82F - Production Regularizer Repair','objective':'Preserve production shape; isolate midline, eligibility, upper boundary and safety changes.','visual':'Four orthographic PNGs, lumbar and side closeups; CSV/JSON/timing','batch':True,'writes':False,'parameter_source':'current','parameters':'Current morphology and saved anatomy; Lynae and Hiyuki excluded. No production changes.'}
import os, time, json, csv, copy
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter

def quintic(t):
    t=np.clip(t,0.,1.)
    return t**3*(10+t*(-15+6*t))


def edges(t):
    return np.unique(np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),axis=1),axis=0)


def upstream(root,cfg,times):
    """Run actual engine once; intercept only the existing regularizer."""
    import thicc_edit as te
    import final_regularization as fr
    from anatomical_transition import blend_at_arm_boundary
    from morphology.belly import parameters,apply_belly
    cfg=copy.deepcopy(cfg);cfg.setdefault('final_regularization',{})['enabled']=True
    cap={};context={};original=fr.regularize;start=time.perf_counter()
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
    with patch.object(fr,'regularize',replacement):
        result=te.run(str(root),'dry',config_override=cfg,positions_only=True,observer=observer)
    times['engine_total']=time.perf_counter()-start
    if not cap or not context or 'preview_positions' not in result:raise RuntimeError('Required production stages not reached')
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
    print('[82F] Production tail replay: BIT-EXACT',flush=True)
    return cap,context,downstream,native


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
    def save(name,view,direction,up,groups,cases,focus=None):
        t=time.perf_counter();width=420*len(cases);height=630*len(groups)
        plot=pv.Plotter(shape=(len(groups),len(cases)),off_screen=True,window_size=(width,height),title='82F '+name)
        try:
            for row,(group,tri) in enumerate(groups):
                if not len(tri):continue
                ids=np.unique(tri);cells=np.column_stack([np.full(len(tri),3),np.searchsorted(ids,tri)]).ravel()
                lo=np.min([q[ids].min(0) for _,q in cases],axis=0);hi=np.max([q[ids].max(0) for _,q in cases],axis=0);center=(lo+hi)/2
                if focus is not None:
                    lo,hi=focus
                    center=(lo+hi)/2
                direction=np.asarray(direction,float);up=np.asarray(up,float);right=np.cross(direction,up);span=hi-lo
                half=max(float(abs(up)@span)/2,float(abs(right)@span)/2/(420/630),1e-4)*1.12;dist=max(np.linalg.norm(span)*3,1.)
                for col,(label,q) in enumerate(cases):
                    plot.subplot(row,col);plot.set_background('#202531');plot.add_mesh(pv.PolyData(q[ids],cells),color='#e5a29a',show_edges=False)
                    plot.add_text(f'{label} | {group}',font_size=10,color='white');plot.camera_position=[tuple(center+direction*dist),tuple(center),tuple(up)];plot.enable_parallel_projection();plot.camera.parallel_scale=half;plot.renderer.reset_camera_clipping_range()
            path=out/f'{stem}_{name}.png';plot.render();plot.screenshot(str(path))
            if not path.is_file():raise RuntimeError('Missing screenshot '+str(path))
            print('[82F] Screenshot:',path,flush=True)
        finally:plot.close()
        times['render_'+name]=time.perf_counter()-t
    maincases=cases
    for view,(direction,up) in views.items():save(view,view,direction,up,groups,maincases)
    # Camera crops on intact geometry (no artificial cut edges).
    ids=np.unique(full); xyz=p[ids]; span=L['waist']-L['crotch']; half=L['hip_half']
    xmid=float(np.median(xyz[:,0])); cy=L['cy']
    for name,view,zlo,zhi in (
        ('rear_lumbar_closeup','rear',L['apex']-.10*span,L['waist']+.15*span),
        ('side_glute_closeup','side',L['crotch']-.45*span,L['waist']+.12*span),
        ('front_inguinal_closeup','front',L['crotch']-.25*span,L['waist']+.04*span)):
        lo=np.array([xmid-half*1.35,cy-half*1.45,zlo]); hi=np.array([xmid+half*1.35,cy+half*1.15,zhi])
        save(name,view,*views[view],[('Intact active skin',full)],cases,focus=(lo,hi))


def model_name(src,out):
    # Batch director archives original name in per-mod run.json. The worker's
    # snapshot itself may be called simply 'model'. Never infer anatomy by name.
    for path in (out/'run.json',out.parent/'run.json'):
        try:
            value=json.loads(path.read_text(encoding='utf8')).get('mod')
            if isinstance(value,str) and value:return value.replace('\\','/').rstrip('/').split('/')[-1]
        except (OSError,ValueError,TypeError):pass
    return src.name if src.name.casefold()!='model' else out.name




def production_field(p,new,faces,allow,guard,L,strength=.35,tolerance=.20,iterations=8,*,midline=False,eligibility=False,boundary=False):
    """Original 96x64 fit, original samples and sigma. Changes only evaluation
    at the named boundaries. The neutral path mirrors the native arithmetic."""
    p=np.asarray(p,dtype=np.float64);new=np.asarray(new,dtype=np.float64)
    n=len(p);strength=float(np.clip(strength,0,1));tolerance=float(np.clip(tolerance,0,1))
    d=new-p; magnitude=np.linalg.norm(d,axis=1)
    mobility=np.clip(np.asarray(allow,dtype=float).reshape(-1),0,1)*np.clip(np.asarray(guard,dtype=float).reshape(-1),0,1)
    active=(mobility>.02)&(magnitude>1e-5)
    dz=np.zeros_like(d);coverage=np.zeros(n,bool)
    if strength<=0 or n==0 or active.sum()<80:return dz,coverage,dict(mid=0.,half=0.)
    z=p[:,2];mid=float(np.median(p[active,0]));x=p[:,0]-mid
    half=max(.06*float(L['hip_half']),1e-6)
    # Both side fields are fitted as before. Crossfade only on the central
    # connected pelvic band; never blend the separate distal leg fields.
    pelvic=quintic((z-(L['crotch']-.12*(L['crotch']-L['knee'])))/max(.12*(L['crotch']-L['knee']),1e-6))
    blend=quintic((x+half)/(2*half));overlap=(abs(x)<half)&(pelvic>0)
    evalmask=(mobility>0)&(magnitude>0) if eligibility else active
    for side in (-1,1):
        ids=np.flatnonzero(active&(x*side>0))
        if len(ids)<60:continue
        zs=z[ids];lo,hi=np.percentile(zs,[1,99]);span=max(float(hi-lo),1e-4)
        bins_z=96;bins_a=64;zz=np.linspace(lo,hi,bins_z)
        iz=np.clip(np.rint((zs-lo)/span*(bins_z-1)).astype(int),0,bins_z-1)
        xc=np.bincount(iz,weights=p[ids,0],minlength=bins_z);yc=np.bincount(iz,weights=p[ids,1],minlength=bins_z)
        counts=np.bincount(iz,minlength=bins_z).astype(float)
        sx=gaussian_filter(xc,5,mode='nearest')/np.maximum(gaussian_filter(counts,5,mode='nearest'),1e-8)
        sy=gaussian_filter(yc,5,mode='nearest')/np.maximum(gaussian_filter(counts,5,mode='nearest'),1e-8)
        def angles(j):
            return np.mod(np.arctan2(p[j,1]-np.interp(z[j],zz,sy),p[j,0]-np.interp(z[j],zz,sx)),2*np.pi)
        ia=np.mod(np.floor(angles(ids)/(2*np.pi)*bins_a).astype(int),bins_a)
        weights=np.maximum(mobility[ids],.05);grid_w=np.zeros((bins_z,bins_a));np.add.at(grid_w,(iz,ia),weights)
        sigma_z=5.0+5.0*strength;sigma_a=2.0+2.5*strength
        smooth_w=gaussian_filter(grid_w,(sigma_z,sigma_a),mode=('nearest','wrap'))
        grids=[]
        for axis in range(3):
            grid=np.zeros_like(grid_w);np.add.at(grid,(iz,ia),weights*d[ids,axis]);grids.append(gaussian_filter(grid,(sigma_z,sigma_a),mode=('nearest','wrap'))/np.maximum(smooth_w,1e-8))
        def predict(j):
            zf=np.clip((z[j]-lo)/span*(bins_z-1),0,bins_z-1.000001);af=angles(j)/(2*np.pi)*bins_a
            z0=np.floor(zf).astype(int);z1=np.minimum(z0+1,bins_z-1);a0=np.floor(af).astype(int)%bins_a;a1=(a0+1)%bins_a
            tz=zf-z0;ta=af-np.floor(af);predicted=np.zeros((len(j),3))
            for axis,smooth in enumerate(grids):
                predicted[:,axis]=((1-tz)*((1-ta)*smooth[z0,a0]+ta*smooth[z0,a1])+tz*((1-ta)*smooth[z1,a0]+ta*smooth[z1,a1]))
            return predicted
        residual=predict(ids)-d[ids];rms=np.sqrt(np.mean(np.sum(residual*residual,axis=1)));threshold=tolerance*rms
        j=np.flatnonzero(evalmask&((x*side>0)|(overlap if midline else False)))
        if not len(j):continue
        residual=predict(j)-d[j];amplitude=np.linalg.norm(residual,axis=1);gate=np.maximum(amplitude-threshold,0)/np.maximum(amplitude,1e-12)
        correction=residual*(strength*mobility[j]*gate)[:,None]
        if eligibility:
            # Continuous gate at zero mobility/magnitude, equal to native
            # above the narrow transition; fitting population is unchanged.
            correction*= (quintic(mobility[j]/.04)*quintic(magnitude[j]/2e-5))[:,None]
        if boundary:
            # Compact correction basis confined to the upper pelvis. No new
            # filter or change to production fit. Preserve all original locks.
            spanw=max(float(L['waist']-L['crotch']),1e-6)
            correction*=quintic((L['waist']-z[j])/(.30*spanw))[:,None]
        if midline:
            own=(x[j]*side>0).astype(float);w=blend[j] if side==1 else 1-blend[j]
            factor=(1-pelvic[j])*own+pelvic[j]*w
            correction*=factor[:,None]
        dz[j]+=correction;coverage[j]=True
    return dz,coverage,dict(mid=mid,half=half)


def accept_field(p,new,f,dz,coverage,*,continuous=False,stretch=False,half=0.):
    """Native safety or spatially continuous constraint backtracking, no
    extra smoothing of positions. Stretch constraint optional for combined."""
    p=np.asarray(p,float);new=np.asarray(new,float);f=np.asarray(f,np.int64).reshape(-1,3)
    f=f[(f>=0).all(1)&(f<len(p)).all(1)]
    n0=normals(p,f);baseline=np.einsum('ij,ij->i',n0,normals(new,f))<0
    scale=np.ones(len(p));active=np.flatnonzero(np.linalg.norm(dz,axis=1)>1e-12)
    if stretch:
        e=edges(f);a,b=e.T;l0=np.linalg.norm(p[a]-p[b],axis=1);lb=np.linalg.norm(new[a]-new[b],axis=1);limit=np.maximum(5*l0,lb)+1e-6
    def bad(q):
        extra=(np.einsum('ij,ij->i',n0,normals(q,f))<0)&~baseline
        blocked=f[extra].ravel()
        if stretch:blocked=np.concatenate((blocked,e[(l0>1e-6)&(np.linalg.norm(q[a]-q[b],axis=1)>limit)].ravel()))
        return np.unique(blocked)
    def result(q,scale,steps,method):
        mag=np.linalg.norm(dz,axis=1);return q,dict(method=method,iterations=steps,retained_weighted=float(np.dot(mag,scale)/mag.sum()) if mag.sum()>0 else 1.,max_correction=float(np.linalg.norm(q-new,axis=1).max(initial=0)),limited=int(np.count_nonzero(scale[coverage]<.999)))
    for i in range(15):
        q=new+scale[:,None]*dz;blocked=bad(q)
        if np.isfinite(q).all() and not len(blocked):return result(q,scale,i+1,'continuous' if continuous else 'native')
        if not len(blocked):break
        if continuous:
            dist=cKDTree(p[blocked]).query(p[active])[0];scale[active]*=.5+.5*quintic(dist/max(half*.5,1e-6))
        else:scale[blocked]*=.5
    for k in range(13):
        sc=.5**k*scale;q=new+sc[:,None]*dz
        if np.isfinite(q).all() and not len(bad(q)):return result(q,sc,15+k,'fallback')
    return result(new.copy(),np.zeros(len(p)),28,'rejected')


def main():
    from cache_storage import read_section,is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te
    import tempfile
    src=Path(os.environ['THICC_MOD_DIR']).resolve()
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent/'_results'/('82F_'+time.strftime('%Y%m%d_%H%M%S')));out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','82F_production_regularizer_repair');start=time.perf_counter();times={};safety={}
    name=model_name(src,out)
    if any(x in (name+' '+out.name+' '+src.name).casefold() for x in ('lynae','linae','hiyuki','린네')):
        print('===== EXPERIMENT 82F - PRODUCTION REGULARIZER REPAIR | SKIPPED =====',flush=True);return
    with tempfile.TemporaryDirectory(prefix='thicc82f-') as folder:
        t=time.perf_counter();root=src if is_private(src) else Path(folder)/'model'
        if root!=src:prepare_snapshot(src,root)
        cfg=read_section(root,'thicc.json',{})
        if not cfg:raise RuntimeError('Save anatomy and morphology before experiment 82F')
        ini=Path(te.find_ini(str(root)));p,faces=geometry(root,ini.name);times['snapshot_and_geometry']=time.perf_counter()-t
        cap,c,tail,prod=upstream(root,cfg,times)
        if not np.array_equal(p,cap['p']):raise RuntimeError('Original geometry mismatch')
        base=cap['before'];f=cap['faces'];L=c['L'];args=(p,base,f,cap['allow'],cap['guard'],L,*cap['args']);kwargs=cap['kwargs']
        t=time.perf_counter();dz,covered,meta=production_field(*args,**kwargs)
        native,safety['native_replay']=accept_field(p,base,f,dz,covered)
        if not np.array_equal(native,cap['native']):
            raise RuntimeError('Native regularizer replay differs; max abs error '+str(np.max(abs(native-cap['native']))))
        times['native_field_replay']=time.perf_counter()-t
        print('[82F] Native regularizer replay: BIT-EXACT',flush=True)
        finals={'off':tail(base),'production':prod}; proposals={'production_pre_safety':base+dz};before_safety={};accepted={}
        variants=[('f1_midline',dict(midline=True),False,False),('f2_eligibility',dict(eligibility=True),False,False),('f3_boundary',dict(boundary=True),False,False),('f4_safety',{},True,False),('f5_combined',dict(midline=True,eligibility=True,boundary=True),True,True)]
        for label,opts,continuous,stretch in variants:
            t=time.perf_counter()
            field,coverage,m=production_field(*args,**kwargs,**opts) if opts else (dz,covered,meta)
            proposals[label+'_pre_safety']=base+field
            before_safety[label]=dict(changed_vertices=int(np.count_nonzero(np.any(field!=dz,axis=1))),max_field_difference=float(np.linalg.norm(field-dz,axis=1).max(initial=0)))
            q,st=accept_field(p,base,f,field,coverage,continuous=continuous,stretch=stretch,half=m['half']);safety[label]=st;accepted[label]=q
            if not np.isfinite(q).all() or not np.array_equal(q[(cap['allow']*cap['guard'])<=0],base[(cap['allow']*cap['guard'])<=0]):raise RuntimeError('Protection invariant failed: '+label)
            times[label+'_regularizer']=time.perf_counter()-t;t=time.perf_counter();finals[label]=tail(q);times[label+'_tail']=time.perf_counter()-t
        t=time.perf_counter();rows,regions=part_statistics(p,faces,finals,L,set(c['skin']));csv_save(out/f'{stem}_parts.csv',rows);csv_save(out/f'{stem}_regions.csv',regions)
        by={(r['part'],r['stage']):r for r in rows};selected=max((n for n,t in faces.items() if len(t)),key=lambda n:by[n,'production']['max_stretch']-by[n,'off']['max_stretch'])
        totals={}
        for label in finals:
            rr=[r for r in rows if r['stage']==label];totals[label]={'max_stretch':max(r['max_stretch'] for r in rr),'flips':sum(r['flips'] for r in rr),'over_5':sum(r['over_5'] for r in rr),'over_2':sum(r['over_2'] for r in rr)}
            print('[82F] all draws',label,totals[label],flush=True)
        # Difference from production, per anatomical zone, on unique active skin indices.
        active=[n for n in c['active'] if n in c['skin'] and n in faces and len(faces[n])]
        if not active:active=[n for n in c['skin'] if n in faces and len(faces[n])]
        ids=np.unique(np.concatenate([faces[n].ravel() for n in active])) if active else np.arange(len(p));x,y,z=p[ids].T
        mid=meta['mid'];half=meta['half'];span=L['waist']-L['crotch'];central=(abs(x-mid)<half)&(z>=L['crotch']-.12*(L['crotch']-L['knee']));upper=(z>=L['waist']-.30*span)&(z<=L['waist']);lumbar=upper&(y<L['cy'])
        zones={'all_skin':np.ones(len(ids),bool),'central_pelvis':central,'upper_pelvis':upper,'rear_lumbar':lumbar,'outside_target':~(central|upper),'thighs':(z<L['crotch'])&(z>L['knee'])}
        differences=[]
        for label,q in finals.items():
            delta=np.linalg.norm(q[ids].astype(float)-prod[ids].astype(float),axis=1)
            for zone,mask in zones.items():
                a=delta[mask]
                if len(a):differences.append(dict(stage=label,zone=zone,vertices=len(a),changed=int(np.count_nonzero(a>1e-6)),rms_cm=float(np.sqrt(np.mean(a*a))),p95_cm=float(np.quantile(a,.95)),max_cm=float(a.max())))
        csv_save(out/f'{stem}_production_difference.csv',differences)
        # Evaluate original proposed field before safety, versus accepted field.
        # This isolates whether the artifact already exists in the fitted field.
        diagnostic={'off':base,**proposals,'production_accepted':cap['native'],**{k+'_accepted':v for k,v in accepted.items()}}
        pr,rg=part_statistics(p,faces,diagnostic,L,set(c['skin']));csv_save(out/f'{stem}_before_after_safety_parts.csv',pr);csv_save(out/f'{stem}_before_after_safety_regions.csv',rg)
        times['statistics']=time.perf_counter()-t
        report=dict(experiment='82F',mod=name,configuration=cfg,landmarks=L,selected=selected,production_tail_bit_exact=True,native_regularizer_bit_exact=True,safety=safety,before_safety=before_safety,totals=totals,regions=regions,production_difference=differences,times=times,note='F5 is exploratory combination, not selected winner. Boundary is compact attenuation of the original correction, not a refit. Per-draw totals can repeat shared geometry. Reference-normal flips are proxies.')
        path=out/f'{stem}_report.json'
        def save():path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        save()
        # Main captures emphasize the requested direct comparison, with ablations
        # in an additional separate set, at the same camera scales within each.
        cases=[('Original',p),('OFF',finals['off']),('Production',prod),('F5 combined',finals['f5_combined'])]
        isolated=[('Production',prod)]+[(k,finals[k]) for k,_,_,_ in variants]
        try:
            if not active:raise RuntimeError('No effective Skin available for screenshots')
            render_views(out,stem,p,cases,faces,selected,active,L,times)
            ablation_times={};render_views(out,stem+'_isolation',p,isolated,faces,selected,active,L,ablation_times);times.update({'isolation_'+k:v for k,v in ablation_times.items()});report['status']='finished'
        except Exception:
            report['status']='render_error';raise
        finally:
            times['total']=time.perf_counter()-start;save()
            print('===== EXPERIMENT 82F PERFORMANCE (seconds) =====',flush=True)
            for k,v in times.items():print(f'{k}: {v:.3f}',flush=True)
    print(f'===== EXPERIMENT 82F - PRODUCTION REGULARIZER REPAIR | FINISHED | {time.perf_counter()-start:.3f}s =====',flush=True)

if __name__=='__main__':main()
