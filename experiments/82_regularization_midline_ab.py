"""82: isolate the production regularizer and test a continuous midline blend."""
EXPERIMENT_INFO = {'description':'82 - Continuous Midline Regularization A/B', 'objective':'Locate midline edge distortion before and after production regularization; replace only that function with a continuous correction and compare complete dry-run results.', 'visual':'Linked 3D views, per-part CSV, worst-edge CSV and JSON report', 'batch':True, 'writes':False, 'parameter_source':'current', 'parameters':'Current morphology controls with saved anatomical roles; compare disabled, production, and experimental regularizer using identical inputs. Production settings are not saved.'}
import os, time, json, csv, copy
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter


def quintic(t):
    t=np.clip(t,0.,1.)
    return t**3*(10+t*(-15+6*t))


def continuous_regularize(p,new,faces,allow,guard,strength=.35,tolerance=.20,iterations=8):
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
    # Global backtracking preserves the blended field; per-vertex halving can
    # itself recreate jumps. Report any reduction instead of hiding it.
    for k in range(16):
        scale=.5**k; candidate=new+scale*corr
        extra=(np.sum(n0*normals(candidate),axis=1)<0)&~baseline
        if np.isfinite(candidate).all() and not extra.any():
            print(f'[82] Continuous regularizer: mid={mid:.6f}, half-width={half:.6f}, scale={scale:.6f}, max correction={np.linalg.norm(scale*corr,axis=1).max():.6f}, new flips=0',flush=True)
            return candidate
    print('[82] Continuous regularizer rejected by face safety',flush=True)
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


def run_case(root,cfg,kind):
    import thicc_edit as te
    import final_regularization as fr
    original=fr.regularize; cap={}; cfg=copy.deepcopy(cfg)
    # All cases enter the identical production stage, with identical controls.
    cfg.setdefault('final_regularization',{})['enabled']=True
    def replacement(p,new,faces,allow,guard,*args,**kwargs):
        if cap:raise RuntimeError('Regularizer called more than once')
        cap['before']=np.array(new,copy=True); cap['original']=np.array(p,copy=True)
        cap['active']=(np.asarray(allow)*np.asarray(guard)>.02)&(np.linalg.norm(new-p,axis=1)>1e-5)
        cap['mid']=float(np.median(p[cap['active'],0])) if cap['active'].any() else 0.
        fn={'off':lambda p,new,*a,**k:new.copy(),'production':original,'continuous':continuous_regularize}[kind]
        q=fn(p,new,faces,allow,guard,*args,**kwargs);cap['after']=np.array(q,copy=True);return q
    print(f'===== 82 CASE {kind.upper()} =====',flush=True)
    with patch.object(fr,'regularize',replacement):
        result=te.run(str(root),'dry',config_override=cfg,positions_only=True)
    if not cap or not isinstance(result,dict) or 'preview_positions' not in result:raise RuntimeError('Production regularization stage not reached')
    cap['final']=np.asarray(result['preview_positions'],float);return cap


def main():
    from cache_storage import read_section,is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te
    import tempfile
    src=Path(os.environ['THICC_MOD_DIR']).resolve()
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent/'_results'/('82_'+time.strftime('%Y%m%d_%H%M%S')));out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','82_regularization_midline_ab');start=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='thicc82-') as folder:
        root=src if is_private(src) else Path(folder)/'model'
        if root!=src:prepare_snapshot(src,root)
        cfg=read_section(root,'thicc.json',{})
        if not cfg:raise RuntimeError('Save anatomy and morphology before experiment 82')
        ini=Path(te.find_ini(str(root)));p,faces=geometry(root,ini.name)
        print('[82] Input regularizer:',cfg.get('final_regularization'),flush=True)
        cases={k:run_case(root,cfg,k) for k in ('off','production','continuous')}
        before=cases['production']['before'];mid=cases['production']['mid']
        for k,c in cases.items():
            if not np.array_equal(c['original'],p) or not np.allclose(c['before'],before,rtol=0,atol=1e-7):raise RuntimeError('A/B invalid: original or upstream field differs')
        stages={'before_regularization':before,'production_after':cases['production']['after'],'continuous_after':cases['continuous']['after'],**{k+'_final':c['final'] for k,c in cases.items()}}
        rows=[]; worst=[]
        for name,t in faces.items():
            if not len(t):continue
            for label,q in stages.items():
                m,e,l0,l1,r,j=metrics(p,q,t,mid);rows.append(dict(part=name,stage=label,**m))
                if label in ('before_regularization','production_after','continuous_after'):
                    for i in np.argsort(r)[-10:][::-1]:
                        a,b=map(int,e[i]);worst.append(dict(part=name,stage=label,a=a,b=b,original_length=float(l0[i]),modified_length=float(l1[i]),stretch=float(r[i]),jump=float(j[i]),x_a=float(p[a,0]),x_b=float(p[b,0]),z_a=float(p[a,2]),z_b=float(p[b,2])))
        def save_csv(name,data):
            if data:
                with (out/f'{stem}_{name}.csv').open('w',encoding='utf-8-sig',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
        save_csv('parts',rows);save_csv('edges',worst)
        # Automatically select the draw with the largest *introduced* stretch,
        # not a hard-coded name or character-specific coordinate.
        by={(r['part'],r['stage']):r for r in rows}
        ranked=sorted(faces,key=lambda n:by.get((n,'production_after'),{}).get('max_stretch',0)-by.get((n,'before_regularization'),{}).get('max_stretch',0),reverse=True)
        selected=next(n for n in ranked if len(faces[n]));t=faces[selected]
        print('[82] Midline:',mid,'| worst introduced stretch:',selected,flush=True)
        for label in stages:
            print('[82]',label,by[selected,label],flush=True)
        report=dict(experiment=82,mod=src.name,selected=selected,midline=mid,configuration=cfg,parts=rows,seconds=time.perf_counter()-start)
        (out/f'{stem}_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        import pyvista as pv
        ids=np.unique(t);local=np.searchsorted(ids,t);cells=np.column_stack([np.full(len(t),3),local]).ravel()
        plot=pv.Plotter(shape=(1,4),window_size=(1700,650),title='82 - Continuous Midline Regularization A/B')
        for i,(title,q) in enumerate([('Original',p),('Without regularizer',cases['off']['final']),('Production',cases['production']['final']),('Continuous',cases['continuous']['final'])]):
            plot.subplot(0,i);plot.add_mesh(pv.PolyData(q[ids],cells),color='#e5a29a',show_edges=True,edge_color='#704c50');plot.add_text(title,font_size=12);plot.view_xy();plot.enable_parallel_projection()
        plot.link_views();plot.reset_camera();plot.show()
    print(f'===== EXPERIMENT 82 - CONTINUOUS MIDLINE REGULARIZATION A/B | FINISHED | {time.perf_counter()-start:.3f}s =====',flush=True)

if __name__=='__main__':main()
