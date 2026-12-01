"""82G: compare production with skeletal midline references (posterior-only)."""
EXPERIMENT_INFO = {
    'description':'82G - Skeletal Midline Reference',
    'objective':'Keep production regularizer intact and replace only the midline reference using bone-derived trunk points; posterior-only comparison.',
    'visual':'Rear and rear lumbar PNGs; JSON/CSV/timing',
    'batch':True,
    'writes':False,
    'parameter_source':'current',
    'parameters':'Current morphology and saved anatomy; Lynae and Hiyuki excluded. Production shape preserved; only the midline reference changes.'
}
import os, time, json, csv, copy
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.ndimage import gaussian_filter


def quintic(t):
    t=np.clip(t,0.,1.)
    return t**3*(10+t*(-15+6*t))


def edges(t):
    return np.unique(np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),axis=1),axis=0)


def normals(p,t):
    return np.cross(p[t[:,1]]-p[t[:,0]],p[t[:,2]]-p[t[:,0]])


def model_name(src,out):
    for path in (out/'run.json',out.parent/'run.json'):
        try:
            value=json.loads(path.read_text(encoding='utf8')).get('mod')
            if isinstance(value,str) and value:
                return value.replace('\\','/').rstrip('/').split('/')[-1]
        except Exception:
            pass
    return src.name if src.name.casefold()!='model' else out.name


def csv_save(path,rows):
    if not rows:
        return
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)


def upstream(root,cfg,times):
    import thicc_edit as te
    import final_regularization as fr
    from anatomical_transition import blend_at_arm_boundary
    from morphology.belly import parameters,apply_belly
    cfg=copy.deepcopy(cfg); cfg.setdefault('final_regularization',{})['enabled']=True
    cap={}; context={}; original=fr.regularize; start=time.perf_counter()
    def replacement(p,new,faces,allow,guard,*args,**kwargs):
        if cap:
            raise RuntimeError('Regularizer called more than once')
        times['upstream']=time.perf_counter()-start
        cap.update(p=p.copy(),before=new.copy(),faces=faces.copy(),allow=allow.copy(),guard=guard.copy(),args=args,kwargs=kwargs)
        t=time.perf_counter(); q=original(p,new,faces,allow,guard,*args,**kwargs)
        times['production_regularizer']=time.perf_counter()-t
        cap['native']=q.copy(); return q
    def observer(stage,d):
        if stage=='before_belly':
            context.update(
                arm=d['arm_influence'].copy(), allow=d['allow'].copy(), guard=d['guard'].copy(),
                H=d['H'], L=copy.deepcopy(d['L']), skin=list(d['SKIN']), garments=list(d['GARMENTS']),
                active=list(d['reference']['active']), belly_cfg=copy.deepcopy(d['belly_cfg']),
                faces={n:d['tris'](n).copy() for n in d['DRAWS']}
            )
            # Capture any likely skeletal/stickman data if available.
            for key in ('stickman','skeleton','bone_positions','bone_centers','bone_points','skeleton_points','spine_points','reference'):
                if key in d:
                    context[key]=d[key]
    with patch.object(fr,'regularize',replacement):
        result=te.run(str(root),'dry',config_override=cfg,positions_only=True,observer=observer)
    times['engine_total']=time.perf_counter()-start
    if not cap or not context or 'preview_positions' not in result:
        raise RuntimeError('Required production stages not reached')
    p=cap['p']
    def downstream(q):
        q=blend_at_arm_boundary(p,q.copy(),context['arm'],context['allow'],context['H'])
        locked=context['arm']>=.01; q[locked]=p[locked]
        if parameters(context['belly_cfg'])['depth']>0:
            data={k:context[k] for k in ('L','skin','garments','active','allow','guard','arm','H')}
            q,_=apply_belly(p,q.astype(np.float32).astype(float),context['faces'],data,context['belly_cfg'])
        return q.astype(np.float32)
    t=time.perf_counter(); native=downstream(cap['native']); times['production_tail_check']=time.perf_counter()-t
    if not np.array_equal(native,result['preview_positions']):
        raise RuntimeError('Production tail replay mismatch')
    return cap,context,downstream,native


def add_named_points(obj, prefix, out, depth=0):
    if obj is None or depth>3:
        return
    if isinstance(obj,np.ndarray):
        if obj.ndim==1 and obj.size>=3:
            out.append((prefix, np.asarray(obj[:3], float)))
        return
    if isinstance(obj,(list,tuple)):
        # common form: list of named dictionaries or plain xyz tuples
        for i,item in enumerate(obj[:64]):
            name=f'{prefix}[{i}]'
            if isinstance(item,dict) and any(k in item for k in ('name','label','bone')) and any(k in item for k in ('pos','position','xyz','point','coord','coords')):
                nm=str(item.get('name') or item.get('label') or item.get('bone'))
                val=item.get('pos', item.get('position', item.get('xyz', item.get('point', item.get('coord', item.get('coords'))))))
                arr=np.asarray(val, float).reshape(-1)
                if arr.size>=3:
                    out.append((nm, arr[:3]))
            else:
                add_named_points(item,name,out,depth+1)
        return
    if isinstance(obj,dict):
        # name -> xyz
        scalar_xyz = None
        if any(k in obj for k in ('x','y','z')):
            try:
                scalar_xyz = np.array([obj['x'],obj['y'],obj['z']], float)
            except Exception:
                scalar_xyz = None
        if scalar_xyz is not None:
            out.append((prefix, scalar_xyz))
            return
        if any(k in obj for k in ('pos','position','xyz','point','coord','coords')):
            val=obj.get('pos', obj.get('position', obj.get('xyz', obj.get('point', obj.get('coord', obj.get('coords'))))))
            try:
                arr=np.asarray(val, float).reshape(-1)
                if arr.size>=3:
                    nm=str(obj.get('name') or obj.get('label') or obj.get('bone') or prefix)
                    out.append((nm, arr[:3]))
                    return
            except Exception:
                pass
        for k,v in list(obj.items())[:96]:
            name=f'{prefix}.{k}' if prefix else str(k)
            if isinstance(v,(list,tuple,np.ndarray,dict)):
                add_named_points(v,name,out,depth+1)
        return


def collect_bone_points(context):
    points=[]
    for key in ('stickman','skeleton','bone_positions','bone_centers','bone_points','skeleton_points','spine_points','reference'):
        if key in context:
            add_named_points(context[key], key, points)
    # de-duplicate roughly by name+coords
    unique=[]; seen=set()
    for name,xyz in points:
        key=(str(name).lower(), tuple(np.round(np.asarray(xyz,float),4)))
        if key not in seen and np.isfinite(xyz).all():
            seen.add(key); unique.append((str(name), np.asarray(xyz,float)))
    return unique


def build_mid_providers(context, p, L, active):
    pts=collect_bone_points(context)
    meta={'bone_point_count': len(pts), 'source':'fallback'}
    names=np.array([n.lower() for n,_ in pts], dtype=object) if pts else np.array([], dtype=object)
    xyz=np.vstack([v for _,v in pts]) if pts else np.zeros((0,3), float)

    def choose(mask):
        if len(xyz)==0:
            return np.zeros((0,3), float)
        return xyz[mask]

    trunk_kw=('pelvis','spine','waist','torso','trunk','chest','neck','root','hips')
    exclude_kw=('arm','leg','thigh','calf','hand','foot','head')
    if len(names):
        trunk_mask=np.array([any(k in n for k in trunk_kw) and not any(k in n for k in exclude_kw) for n in names], bool)
        trunk=choose(trunk_mask)
    else:
        trunk=np.zeros((0,3), float)

    # Fallbacks if skeletal/stickman points are not available.
    active_xyz=p[active]
    x_med=float(np.median(active_xyz[:,0])) if len(active_xyz) else 0.0
    zmin=float(active_xyz[:,2].min()) if len(active_xyz) else 0.0
    zmax=float(active_xyz[:,2].max()) if len(active_xyz) else 1.0
    span=max(zmax-zmin,1e-6)

    if len(trunk)>=2:
        trunk=trunk[np.argsort(trunk[:,2])]
        meta['source']='bone_points'
        pelvis_pt=trunk[0]
        shoulder_pt=trunk[-1]
        # unique z for interpolation
        zvals, idx = np.unique(trunk[:,2], return_index=True)
        xvals = trunk[idx,0]
        def interp_mid(zquery):
            zquery=np.asarray(zquery,float)
            return np.interp(zquery, zvals, xvals, left=xvals[0], right=xvals[-1])
        providers={
            'pelvis_branch': lambda z: np.full_like(np.asarray(z,float), float(pelvis_pt[0]), dtype=float),
            'shoulder_branch': lambda z: np.full_like(np.asarray(z,float), float(shoulder_pt[0]), dtype=float),
            'full_trunk_line': interp_mid,
        }
        meta.update(
            pelvis_point=pelvis_pt.tolist(),
            shoulder_point=shoulder_pt.tolist(),
            trunk_points=int(len(trunk)),
            trunk_z_min=float(zvals[0]), trunk_z_max=float(zvals[-1])
        )
        return providers, meta

    # Geometric fallback that still mimics the requested anatomical anchors.
    pelvis_x=float(np.median(active_xyz[(active_xyz[:,2]>=L['crotch']-.05*span)&(active_xyz[:,2]<=L['apex']+.10*span),0])) if len(active_xyz) else x_med
    shoulder_band=(active_xyz[:,2]>=L['waist']+.20*span) & (active_xyz[:,2]<=zmax)
    shoulder_x=float(np.median(active_xyz[shoulder_band,0])) if shoulder_band.any() else x_med
    # slice centerline across z using robust medians
    bins=np.linspace(zmin,zmax,12)
    zc=[]; xc=[]
    for lo,hi in zip(bins[:-1], bins[1:]):
        m=(active_xyz[:,2]>=lo)&(active_xyz[:,2]<=hi)
        if np.count_nonzero(m)>=12:
            zc.append((lo+hi)*.5); xc.append(float(np.median(active_xyz[m,0])))
    if len(zc)<2:
        zc=[zmin,zmax]; xc=[x_med,x_med]
    zc=np.asarray(zc,float); xc=np.asarray(xc,float)
    providers={
        'pelvis_branch': lambda z: np.full_like(np.asarray(z,float), pelvis_x, dtype=float),
        'shoulder_branch': lambda z: np.full_like(np.asarray(z,float), shoulder_x, dtype=float),
        'full_trunk_line': lambda z: np.interp(np.asarray(z,float), zc, xc, left=xc[0], right=xc[-1]),
    }
    meta.update(source='geometric_fallback', pelvis_x=pelvis_x, shoulder_x=shoulder_x, trunk_curve_points=len(zc))
    return providers, meta


def production_field_with_mid(p,new,faces,allow,guard,L,*,mid_fn=None,strength=.35,tolerance=.20,iterations=8):
    """Same production field fit, changing only the midline reference used to
    split left/right and to evaluate the central x coordinate."""
    p=np.asarray(p,dtype=np.float64); new=np.asarray(new,dtype=np.float64)
    n=len(p); strength=float(np.clip(strength,0,1)); tolerance=float(np.clip(tolerance,0,1))
    d=new-p; magnitude=np.linalg.norm(d,axis=1)
    mobility=np.clip(np.asarray(allow,dtype=float).reshape(-1),0,1)*np.clip(np.asarray(guard,dtype=float).reshape(-1),0,1)
    active=(mobility>.02)&(magnitude>1e-5)
    dz=np.zeros_like(d); coverage=np.zeros(n,bool)
    if strength<=0 or n==0 or active.sum()<80:
        return dz,coverage,dict()
    z=p[:,2]
    if mid_fn is None:
        mid_values=np.full(n, float(np.median(p[active,0])), dtype=float)
    else:
        mid_values=np.asarray(mid_fn(z), float).reshape(-1)
        if len(mid_values)!=n:
            raise RuntimeError('Midline provider returned wrong length')
    x=p[:,0]-mid_values
    for side in (-1,1):
        ids=np.flatnonzero(active&(x*side>0))
        if len(ids)<60:
            continue
        zs=z[ids]; lo,hi=np.percentile(zs,[1,99]); span=max(float(hi-lo),1e-4)
        bins_z=96; bins_a=64; zz=np.linspace(lo,hi,bins_z)
        iz=np.clip(np.rint((zs-lo)/span*(bins_z-1)).astype(int),0,bins_z-1)
        xc=np.bincount(iz,weights=p[ids,0],minlength=bins_z); yc=np.bincount(iz,weights=p[ids,1],minlength=bins_z)
        counts=np.bincount(iz,minlength=bins_z).astype(float)
        sx=gaussian_filter(xc,5,mode='nearest')/np.maximum(gaussian_filter(counts,5,mode='nearest'),1e-8)
        sy=gaussian_filter(yc,5,mode='nearest')/np.maximum(gaussian_filter(counts,5,mode='nearest'),1e-8)
        def angles(j):
            return np.mod(np.arctan2(p[j,1]-np.interp(z[j],zz,sy), p[j,0]-np.interp(z[j],zz,sx)), 2*np.pi)
        ia=np.mod(np.floor(angles(ids)/(2*np.pi)*bins_a).astype(int),bins_a)
        weights=np.maximum(mobility[ids],.05); grid_w=np.zeros((bins_z,bins_a)); np.add.at(grid_w,(iz,ia),weights)
        sigma_z=5.0+5.0*strength; sigma_a=2.0+2.5*strength
        smooth_w=gaussian_filter(grid_w,(sigma_z,sigma_a),mode=('nearest','wrap'))
        grids=[]
        for axis in range(3):
            grid=np.zeros_like(grid_w); np.add.at(grid,(iz,ia),weights*d[ids,axis])
            grids.append(gaussian_filter(grid,(sigma_z,sigma_a),mode=('nearest','wrap'))/np.maximum(smooth_w,1e-8))
        def predict(j):
            zf=np.clip((z[j]-lo)/span*(bins_z-1),0,bins_z-1.000001); af=angles(j)/(2*np.pi)*bins_a
            z0=np.floor(zf).astype(int); z1=np.minimum(z0+1,bins_z-1); a0=np.floor(af).astype(int)%bins_a; a1=(a0+1)%bins_a
            tz=zf-z0; ta=af-np.floor(af); predicted=np.zeros((len(j),3))
            for axis,smooth in enumerate(grids):
                predicted[:,axis]=((1-tz)*((1-ta)*smooth[z0,a0]+ta*smooth[z0,a1])+tz*((1-ta)*smooth[z1,a0]+ta*smooth[z1,a1]))
            return predicted
        residual=predict(ids)-d[ids]; rms=np.sqrt(np.mean(np.sum(residual*residual,axis=1))); threshold=tolerance*rms
        j=np.flatnonzero(active&(x*side>0))
        if not len(j):
            continue
        residual=predict(j)-d[j]; amplitude=np.linalg.norm(residual,axis=1); gate=np.maximum(amplitude-threshold,0)/np.maximum(amplitude,1e-12)
        correction=residual*(strength*mobility[j]*gate)[:,None]
        dz[j]+=correction; coverage[j]=True
    return dz,coverage,dict(mid_mode='custom')


def accept_field(p,new,f,dz,coverage):
    p=np.asarray(p,float); new=np.asarray(new,float); f=np.asarray(f,np.int64).reshape(-1,3)
    f=f[(f>=0).all(1)&(f<len(p)).all(1)]
    n0=normals(p,f); baseline=np.einsum('ij,ij->i',n0,normals(new,f))<0
    scale=np.ones(len(p))
    def bad(q):
        extra=(np.einsum('ij,ij->i',n0,normals(q,f))<0)&~baseline
        return np.unique(f[extra].ravel())
    for _ in range(8):
        q=new+scale[:,None]*dz; blocked=bad(q)
        if np.isfinite(q).all() and not len(blocked):
            return q, dict(retained=float(np.dot(np.linalg.norm(dz,axis=1),scale)/max(np.linalg.norm(dz,axis=1).sum(),1e-12)), limited=int(np.count_nonzero(scale[coverage]<.999)))
        if not len(blocked):
            break
        scale[blocked]*=.5
    return new.copy(), dict(retained=0.0, limited=int(np.count_nonzero(coverage)))


def adjacency(t):
    e=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),axis=1)
    fi=np.tile(np.arange(len(t)),3); ix=np.lexsort((e[:,1],e[:,0])); e=e[ix]; fi=fi[ix]
    starts=np.r_[0,np.flatnonzero(np.any(e[1:]!=e[:-1],axis=1))+1]
    counts=np.diff(np.r_[starts,len(e)]); ii=starts[counts==2]
    return e[ii],fi[ii],fi[ii+1]


def dihedral(n,a,b):
    den=np.linalg.norm(n[a],axis=1)*np.linalg.norm(n[b],axis=1)
    ok=den>1e-12
    cos=np.divide(np.sum(n[a]*n[b],axis=1),den,out=np.ones(len(a)),where=ok)
    return np.degrees(np.arccos(np.clip(cos,-1,1))),ok


def region_stats(p, faces, stages, L, skin):
    rows=[]
    for name,t in faces.items():
        if name not in skin or not len(t):
            continue
        e,fa,fb=adjacency(t); a,b=e.T
        mids=(p[a]+p[b])*.5; span=max(L['waist']-L['crotch'],1e-6)
        lumbar=(mids[:,2]>=L['apex'])&(mids[:,2]<=L['waist']+.05*max(L['waist']-L['apex'],0))&(mids[:,1]<L['cy'])
        if not lumbar.any():
            continue
        n0=normals(p,t); ang0,ok0=dihedral(n0,fa,fb)
        valid=lumbar & ok0
        if not valid.any():
            continue
        for label,q in stages.items():
            n1=normals(q,t); ang1,ok1=dihedral(n1,fa,fb)
            mask=valid & ok1
            if not mask.any():
                continue
            delta=ang1-ang0
            rows.append(dict(part=name, stage=label, lumbar_edges=int(mask.sum()), lumbar_angle_change_abs_p95=float(np.quantile(np.abs(delta[mask]), .95))))
    return rows


def render_rear(out, stem, p, cases, faces, selected, active, L, times):
    import pyvista as pv
    full=np.concatenate([faces[n] for n in active if n in faces and len(faces[n])])
    groups=[('Affected draw',faces[selected]),('Active skin',full)]
    views={'rear':((0,-1,0),(0,0,1))}
    def save(name, direction, up, focus=None):
        t=time.perf_counter(); width=420*len(cases); height=630*len(groups)
        plot=pv.Plotter(shape=(len(groups),len(cases)), off_screen=True, window_size=(width,height), title='82G '+name)
        try:
            for row,(group,tri) in enumerate(groups):
                if not len(tri):
                    continue
                ids=np.unique(tri)
                cells=np.column_stack([np.full(len(tri),3),np.searchsorted(ids,tri)]).ravel()
                lo=np.min([q[ids].min(0) for _,q in cases],axis=0); hi=np.max([q[ids].max(0) for _,q in cases],axis=0)
                center=(lo+hi)/2
                if focus is not None:
                    lo,hi=focus; center=(lo+hi)/2
                direction=np.asarray(direction,float); up=np.asarray(up,float); right=np.cross(direction,up); span=hi-lo
                half=max(float(abs(up)@span)/2, float(abs(right)@span)/2/(420/630), 1e-4)*1.12; dist=max(np.linalg.norm(span)*3,1.)
                for col,(label,q) in enumerate(cases):
                    plot.subplot(row,col); plot.set_background('#202531')
                    plot.add_mesh(pv.PolyData(q[ids],cells), color='#e5a29a', show_edges=False)
                    plot.add_text(f'{label} | {group}', font_size=10, color='white')
                    plot.camera_position=[tuple(center+direction*dist), tuple(center), tuple(up)]
                    plot.enable_parallel_projection(); plot.camera.parallel_scale=half; plot.renderer.reset_camera_clipping_range()
            path=out/f'{stem}_{name}.png'; plot.render(); plot.screenshot(str(path))
            if not path.is_file():
                raise RuntimeError('Missing screenshot '+str(path))
        finally:
            plot.close()
        times['render_'+name]=time.perf_counter()-t
    for view,(direction,up) in views.items():
        save(view,direction,up)
    ids=np.unique(full); xyz=p[ids]; span=L['waist']-L['crotch']; half=L['hip_half']; xmid=float(np.median(xyz[:,0])); cy=L['cy']
    lo=np.array([xmid-half*1.35, cy-half*1.45, L['apex']-.10*span]); hi=np.array([xmid+half*1.35, cy+half*1.15, L['waist']+.15*span])
    save('rear_lumbar_closeup', *views['rear'], focus=(lo,hi))


def main():
    from cache_storage import read_section,is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te
    import tempfile
    src=Path(os.environ['THICC_MOD_DIR']).resolve()
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent/'_results'/('82G_'+time.strftime('%Y%m%d_%H%M%S')))
    out.mkdir(parents=True, exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','82G_skeletal_midline_reference')
    start=time.perf_counter(); times={}
    name=model_name(src,out)
    if any(x in (name+' '+out.name+' '+src.name).casefold() for x in ('lynae','linae','hiyuki','린네')):
        print('===== EXPERIMENT 82G - SKELETAL MIDLINE REFERENCE | SKIPPED =====', flush=True); return
    with tempfile.TemporaryDirectory(prefix='thicc82g-') as folder:
        t=time.perf_counter(); root=src if is_private(src) else Path(folder)/'model'
        if root!=src:
            prepare_snapshot(src,root)
        cfg=read_section(root,'thicc.json',{})
        if not cfg:
            raise RuntimeError('Save anatomy and morphology before experiment 82G')
        ini=Path(te.find_ini(str(root))); p,faces=geometry(root,ini.name); times['snapshot_and_geometry']=time.perf_counter()-t
        cap,c,tail,prod=upstream(root,cfg,times)
        if not np.array_equal(p,cap['p']):
            raise RuntimeError('Original geometry mismatch')
        base=cap['before']; f=cap['faces']; L=c['L']; args=(p,base,f,cap['allow'],cap['guard'],L,*cap['args']); kwargs=cap['kwargs']
        active_mask=((cap['allow']*cap['guard'])>0) & (np.linalg.norm(base-p,axis=1)>1e-8)
        providers, meta = build_mid_providers(c, p, L, active_mask)
        cases={'off':tail(base), 'production':prod}
        safety={}
        variants=[('pelvis_branch','G1 pelvis branch'),('shoulder_branch','G2 shoulder branch'),('full_trunk_line','G3 full trunk line')]
        for key,_title in variants:
            t=time.perf_counter(); dz,coverage,_ = production_field_with_mid(*args, **kwargs, mid_fn=providers[key])
            q,s = accept_field(p,base,f,dz,coverage); safety[key]=s
            cases[key]=tail(q); times[key+'_total']=time.perf_counter()-t
        # pick most affected draw by production stretch vs off
        e=edges(f); a,b=e.T; l0=np.linalg.norm(cases['off'][a]-cases['off'][b],axis=1)
        l1=np.linalg.norm(cases['production'][a]-cases['production'][b],axis=1)
        target=max((n for n,t in faces.items() if len(t)), key=lambda n: len(faces[n]))
        rows=region_stats(p, faces, {'off':base, 'production':cap['native'], **{k:production_field_with_mid(*args, **kwargs, mid_fn=providers[k])[0] + base for k,_ in variants}}, L, set(c['skin']))
        csv_save(out/f'{stem}_lumbar_regions.csv', rows)
        report={
            'experiment':'82G', 'mod':name, 'configuration':cfg, 'landmarks':L,
            'midline_reference':meta, 'safety':safety, 'times':times,
            'note':'Posterior-only comparison. Production is unchanged; only the midline reference used by the production regularizer is replaced.'
        }
        (out/f'{stem}_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
        compare=[('Original',p), ('OFF',cases['off']), ('Production',cases['production']), ('G1 pelvis',cases['pelvis_branch']), ('G2 shoulders',cases['shoulder_branch']), ('G3 trunk line',cases['full_trunk_line'])]
        active=[n for n in c['active'] if n in c['skin'] and n in faces and len(faces[n])]
        if not active:
            active=[n for n in c['skin'] if n in faces and len(faces[n])]
        if not active:
            raise RuntimeError('No effective Skin available for screenshots')
        render_rear(out, stem, p, compare, faces, target, active, L, times)
        report['times']=times; report['status']='finished'
        (out/f'{stem}_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
        times['total']=time.perf_counter()-start
    print(f'===== EXPERIMENT 82G - SKELETAL MIDLINE REFERENCE | FINISHED | {time.perf_counter()-start:.3f}s =====', flush=True)


if __name__=='__main__':
    main()
