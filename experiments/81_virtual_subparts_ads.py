"""Virtual welded subparts + controlled production ADS A/B; read-only."""
EXPERIMENT_INFO = {'description':'81A - Virtual Subparts and ADS (Complementarity Gate)','objective':'Detect independent anatomical extremities in mixed draws and compare production ADS against filtered ADS using identical controls.','visual':'Per-mod island CSV, JSON, OBJ groups and front outline SVG','batch':True,'writes':False,'parameter_source':'saved','parameters':'Saved roles and morphology; experimental ADS only; no changes to INI or buffers.'}
import csv, json, os, time, copy, re
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def islands(P, t, eps):
    ids, inv = np.unique(t, return_inverse=True)
    q, w = np.unique(P[ids], axis=0, return_inverse=True)
    local = w[inv].reshape(-1,3)
    edges = np.concatenate([local[:,[0,1]],local[:,[1,2]],local[:,[2,0]],cKDTree(q).query_pairs(eps,output_type='ndarray')])
    g = coo_matrix((np.ones(len(edges),bool),(edges[:,0],edges[:,1])),shape=(len(q),len(q))).tocsr()
    _, lab = connected_components(g,directed=False)
    face_labels = lab[local[:,0]]
    assert np.all(lab[local]==face_labels[:,None])
    groups = [t[face_labels==k] for k in np.unique(face_labels)]
    return sorted(groups,key=lambda x:(-len(np.unique(x)),int(x.min())))


def detect(P, faces, roles, active, L, H, coverage_gate=None):
    from morphology.geometry import contour
    eps=max(H*1e-5,1e-7)
    groups={n:islands(P,t,eps) for n,t in faces.items() if len(t) and n in active and roles.get(n)!='frozen' and not re.match(r'^Component\s+[012](?!\d)',n,re.I)}
    # Strong central continuous skin anchor, not a whole mixed draw.
    candidates=[]
    for n,gs in groups.items():
        if roles.get(n)!='skin':continue
        for t in gs:
            q=P[np.unique(t)]; lo,hi=q[:,2].min(),q[:,2].max()
            if lo<=L['knee'] and hi>=L['waist'] and q[:,0].min()<0<q[:,0].max():
                candidates.append((len(np.unique(t)),n,t))
    if not candidates:return groups,[],{},None,'No continuous central skin anchor'
    _,anchor,at=max(candidates,key=lambda x:x[0]); ap=P[np.unique(at)]; tree=cKDTree(ap)
    zgrid=np.linspace(L['knee']+.001*H,L['waist']-.001*H,61)
    bounds=[]
    for z in zgrid:
        c=contour(P[at],z)
        if len(c)<8 or c[:,0].min()>=0 or c[:,0].max()<=0:return groups,[],{},anchor,'Anchor lacks bilateral section coverage'
        bounds.append(np.max(np.abs(c[:,0])))
    rows=[]; changes={}
    for n,gs in groups.items():
        if len(gs)<2:continue
        records=[]
        for i,t in enumerate(gs):
            ids=np.unique(t); q=P[ids]; lo,hi=q.min(0),q.max(0); mid=q.mean(0)
            d=tree.query(q)[0]; side=1 if mid[0]>0 else -1
            # Candidate appendage: unilateral, physically close to body, and
            # reaches a missing distal region; no naming or full-body score.
            unilateral=bool(np.mean(q[:,0]*side>0)>.97)
            near=float(d.min())<=.003*H
            foot=bool(hi[2]<L['knee'] and lo[2]<ap[:,2].min()-.025*H and hi[2]>=ap[:,2].min()-.025*H)
            arm=bool(lo[2]>L['knee'] and hi[2]>L['waist'] and abs(mid[0])>.10*H and lo[2]<L['waist'])
            kind=('foot' if foot else 'arm' if arm else 'unknown') if unilateral and near else 'unknown'
            records.append(dict(parent=n,island=i+1,vertices=len(ids),triangles=len(t),minimum=lo.tolist(),maximum=hi.tolist(),centroid=mid.tolist(),distance_min=float(d.min()),distance_p10=float(np.quantile(d,.1)),side=side,candidate=kind,classification='body_anchor' if n==anchor and t is at else 'unknown'))
        # Bilateral confirmation, mirror centroid and size consistency.
        for r in records:
            if r['candidate']=='unknown' or r['classification']=='body_anchor':continue
            for s in records:
                if s['candidate']!=r['candidate'] or s['side']==r['side'] or s['classification']=='body_anchor':continue
                a=np.array(r['centroid']); a[0]*=-1
                if np.linalg.norm(a-np.array(s['centroid']))<=.035*H and min(r['vertices'],s['vertices'])/max(r['vertices'],s['vertices'])>=.65:
                    r['classification']=r['candidate']+'_candidate';break
        verified=[r for r in records if r['classification'] in ('arm_candidate','foot_candidate')]
        core=[r['island'] for r in records if r['classification']=='body_anchor']
        if verified and coverage_gate is not None:
            decisions=coverage_gate(n, records, gs, core)
            for r in verified:
                decision=decisions.get(r['island'],'coverage_unverified')
                r['complementarity']=decision
                if decision!='missing_region':
                    r['classification']='rejected_'+decision
            # Preserve bilateral confirmation after the coverage gate.
            verified=[r for r in verified if r['classification'].endswith('_candidate')]
            for r in verified[:]:
                if not any(s['candidate']==r['candidate'] and s['side']!=r['side'] for s in verified):
                    r['classification']='rejected_unpaired_after_gate'
            verified=[r for r in verified if r['classification'].endswith('_candidate')]
        for r in records:
            r.setdefault('complementarity','not_evaluated')
        # Restrict experimental intervention to genuinely mixed parents with
        # a bilateral appendage pair and unrelated islands. Do not delete geometry.
        if len(verified)>=2 and not any(r['classification'].startswith('rejected_') for r in records) and len(verified)+len(core)<len(records) and roles.get(n) in ('skin','garment','unresolved','ambiguous','clothing'):
            # Keep foot candidates in reference; arms and unknown islands are
            # excluded from the knee-to-waist ADS measurement only.
            changes[n]=dict(keep=core+[r['island'] for r in verified if r['candidate']=='foot'],anatomy_candidates=core+[r['island'] for r in verified],excluded=[r['island'] for r in records if r['island'] not in core and r['island'] not in [v['island'] for v in verified if v['candidate']=='foot'] and not r['classification'].startswith('rejected_')])
        rows.extend(records)
    return groups,rows,changes,anchor,'OK'


def complementarity_gate(P, faces, roles, active, H, bi=None, bw=None, unified=False, anatomy=()):
    """Test missing regions against trusted geometry excluding the candidate parent.
    Never merge local bone IDs across draws. No material or role promotion.
    """
    def check(parent, records, gs, core):
        trusted=[(n,faces[n]) for n in faces if n!=parent and n in active and roles.get(n)=='skin' and len(faces[n])]
        trusted.extend((parent,gs[i-1]) for i in core)
        decisions={}; candidates=[r for r in records if r['classification'].endswith('_candidate')]
        if not trusted:return {r['island']:'coverage_unverified' for r in candidates}
        t=np.concatenate([f for _,f in trusted]); q=P[np.unique(t)]
        hands=set(); checked=False
        if bi is not None and bw is not None and any(r['candidate']=='arm' for r in candidates):
            import skeleton
            # Local namespaces: no combined graph. Use a single draw at a time.
            batches=[t] if unified else [np.concatenate([f for n,f in trusted if n==name]) for name in dict.fromkeys(n for n,_ in trusted)]
            if unified:
                face=[faces[n] for n in anatomy if n in faces and re.match(r'^Component\s+2(?!\d)',n,re.I)]
                if face:batches=[np.concatenate([t,*face])]
            checked=True
            for tri in batches:
                mask=np.zeros(len(P),bool);mask[np.unique(tri)]=True
                try:
                    region,info=skeleton.label_bones(P,bi,bw,float(P[mask,2].max()),vertex_mask=mask,triangles=tri)
                    paths=info.get('paths',{})
                    for side in ('r','l'):
                        path=paths.get('hand_'+side,[])
                        if path and region.get(path[-1])=='arm_'+side: hands.add(side)
                except Exception as exc:
                    checked=False;print('[81A] Coverage graph unavailable:',repr(exc),flush=True)
        for r in candidates:
            side='r' if r['side']>0 else 'l'
            if r['candidate']=='arm':
                decision='already_covered' if side in hands else 'missing_region' if checked and unified else 'coverage_unverified'
            else:
                same=q[q[:,0]*r['side']>0]
                decision='coverage_unverified' if not len(same) else 'already_covered' if same[:,2].min()<=r['minimum'][2]+.025*H else 'missing_region'
            decisions[r['island']]=decision
            print('[81A] Complementarity:',parent,'island',r['island'],r['candidate'],side,decision,flush=True)
        return decisions
    return check


def row_keys(t):
    t=np.ascontiguousarray(t,dtype=np.int64)
    return t.view(np.dtype((np.void,24))).ravel()


def write_obj(path,P,groups,changes):
    with path.open('w',encoding='utf8') as f:
        offset=1
        for n in changes:
            for i,t in enumerate(groups[n],1):
                ids=np.unique(t); q=P[ids]; loc=np.searchsorted(ids,t)+offset
                f.write('g '+n.replace(' ','_')+f'_island_{i:03d}\n')
                np.savetxt(f,q,fmt='v %.7f %.7f %.7f'); np.savetxt(f,loc,fmt='f %d %d %d'); offset+=len(ids)


def widths(P,t,zs):
    from morphology.geometry import contour
    tri=P[t]; lo=tri[:,:,2].min(1); hi=tri[:,:,2].max(1); out=[]
    for z in zs:
        c=contour(tri[(lo<z)&(hi>=z)],z)
        out.append([float(-c[:,0].min()),float(c[:,0].max())] if len(c) else [float('nan')]*2)
    return np.array(out)


def metrics(P,Q,t,z):
    a=P[t]; b=Q[t]; na=np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0]); nb=np.cross(b[:,1]-b[:,0],b[:,2]-b[:,0]); den=np.linalg.norm(na,axis=1)*np.linalg.norm(nb,axis=1); valid=den>1e-12
    dot=np.sum(na*nb,axis=1)[valid]/den[valid]; w=widths(Q,t,z); d=np.gradient(w,z,axis=0); dd=np.gradient(d,z,axis=0)
    return dict(inverted=int((dot<0).sum()),normal_over_60=int((dot<.5).sum()),max_slope=float(np.nanmax(abs(d))),curvature_rms=float(np.sqrt(np.nanmean(dd**2))))


def main():
    import thicc_edit as te
    from morphology import ads
    mod=Path(os.environ['THICC_MOD_DIR']).resolve(); out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or (Path(os.environ.get('THICC_EXPERIMENT_DIR',str(Path(__file__).parent))).parent/'experiment_results'/('81_'+time.strftime('%Y%m%d_%H%M%S')))); out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','81_virtual_subparts_ads'); start=time.perf_counter()
    diagnosis=te.run(str(mod),'diagnose'); cfg=copy.deepcopy(diagnosis['cfg']); cfg['morphology_engine']='Direct Section'
    ini=diagnosis['ini']; meta={}; draws=te.parse_draws(ini,metadata=meta)
    M=mod/'Meshes'; pos=M/'Position.buf.orig'; pos=pos if pos.exists() else M/'Position.buf'; P=np.fromfile(pos,np.float32).reshape(-1,3).astype(float); idx=np.fromfile(M/'Index.buf',np.uint32)
    faces={n:(idx[s:s+c].astype(np.int64)+int(meta[n]['draw'].split(',')[2]) if len(meta[n]['draw'].split(','))>2 else idx[s:s+c].astype(np.int64)).reshape(-1,3) for n,(s,c) in draws.items()}
    roles={r[0]:r[1] for r in diagnosis['parts']}; active=set(diagnosis['full_body']['active']); L=diagnosis['landmarks']; H=float(diagnosis['height'] or P[:,2].max())
    if not all(k in L for k in ('knee','waist','crotch')):raise RuntimeError('No usable landmarks; save anatomical selection first')
    bi=bw=None; unified=False
    vg=M/'BlendRemapVertexVG.buf'
    try:
        bi,bw=te.load_bones(str(M),len(P))
        unified=vg.is_file() and vg.stat().st_size==bi.size*2
    except Exception as exc:print('[81A] Bone loading unavailable:',repr(exc),flush=True)
    gate=complementarity_gate(P,faces,roles,active,H,bi,bw,unified,cfg.get('anatomy',[]))
    groups,rows,changes,anchor,reason=detect(P,faces,roles,active,L,H,gate)
    detected_changes=copy.deepcopy(changes)
    changes={n:c for n,c in changes.items() if roles.get(n)=='skin'}
    report=dict(experiment=81,revision='A',mod=mod.name,anchor=anchor,reason=reason,changes=changes,detected_changes=detected_changes,islands=rows,counts={n:len(g) for n,g in groups.items()})
    def save(): (out/f'{stem}_comparison.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,default=lambda x:x.item() if isinstance(x,np.generic) else x.tolist() if isinstance(x,np.ndarray) else str(x)),encoding='utf8')
    with (out/f'{stem}_islands.csv').open('w',newline='',encoding='utf-8-sig') as f:
        fields=list(rows[0]) if rows else ['parent','island','classification']; w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    write_obj(out/f'{stem}_islands.obj',P,groups,detected_changes)
    for n,c in changes.items():
        print('[81] Mixed candidate:',n,'| islands:',len(groups[n]),'| anatomy candidates:',c['anatomy_candidates'],'| ADS retained:',c['keep'],flush=True)
        for r in rows:
            if r['parent']==n: print('[81] Island %03d | verts=%d | Z=%.3f..%.3f | distance=%.4f | %s' % (r['island'],r['vertices'],r['minimum'][2],r['maximum'][2],r['distance_min'],r['classification']),flush=True)
    if not changes:
        status='DIAGNOSTIC_ONLY' if detected_changes else 'NO_CANDIDATES'
        report['status']=status;save();print(f'===== EXPERIMENT 81A - VIRTUAL SUBPARTS ADS | {status} =====',flush=True);return
    # Preserve the saved/effective configuration. Never promote a whole parent.
    report['experimental_parent_promotion']=[];report['config']=cfg
    rejected=np.concatenate([groups[n][i-1] for n,c in changes.items() for i in c['excluded']]); keys=row_keys(rejected)
    # A triangle shared with any other active Skin draw cannot be removed
    # safely by identity alone. Preserve it rather than changing a valid body.
    retained=[faces[n] for n in faces if roles.get(n)=='skin' and n in active and n not in changes]
    retained.extend(groups[n][i-1] for n,c in changes.items() for i in c['keep'])
    if retained:keys=keys[~np.isin(keys,row_keys(np.concatenate(retained)))]
    report['excluded_unique_triangles']=int(len(np.unique(keys)))
    original_hip,original_thigh=ads.make_hip,ads.make_thigh; calls=[]
    def filter_tri(t):
        keep=~np.isin(row_keys(t),keys); calls.append([int(len(t)),int(keep.sum())]);return t[keep]
    def hip(p,t,L,**kw):return original_hip(p,filter_tri(t),L,**kw)
    def thigh(p,t,L,hip_reference=None,**kw):return original_thigh(p,filter_tri(t),L,hip_reference=hip_reference,**kw)
    captured={}
    skeleton_snapshot={}
    def observer(stage,d):
        if stage=='calibrated':
            captured.update(L=dict(d['L']),height=float(d['H']),active_tri=len(d.get('active_tri',[])),amounts=dict(d['amounts']))
            sinfo=d.get('sinfo') or {}
            skeleton_snapshot.update(seeds=sinfo.get('seeds'),paths=sinfo.get('paths'),anatomy=list(d.get('anatomy_names',[])))
    try:
        t0=time.perf_counter(); A=te.run(str(mod),'dry',config_override=cfg,observer=observer,positions_only=True)['preview_positions']; report['baseline_seconds']=time.perf_counter()-t0; report['baseline_calibration']=copy.deepcopy(captured)
        t0=time.perf_counter()
        with patch.object(ads,'make_hip',hip),patch.object(ads,'make_thigh',thigh): B=te.run(str(mod),'dry',config_override=cfg,observer=observer,positions_only=True)['preview_positions']
        report['filtered_seconds']=time.perf_counter()-t0;report['filtered_calibration']=captured;report['reference_triangle_counts']=calls
        report['baseline_skeleton']=copy.deepcopy(skeleton_snapshot)
        # Separate diagnostic: test the anatomical graph with selected islands
        # without changing the controlled ADS A/B landmarks or masks.
        if unified:
            try:
                import skeleton
                bi,bw=te.load_bones(str(M),len(P)); anatom=[]
                for name in skeleton_snapshot['anatomy']:
                    if name in changes:
                        anatom.extend(groups[name][i-1] for i in changes[name]['anatomy_candidates'])
                    elif name in faces:anatom.append(faces[name])
                mask=np.zeros(len(P),bool); at=np.concatenate(anatom);mask[np.unique(at)]=True
                region,info=skeleton.label_bones(P,bi,bw,float(P[mask,2].max()),vertex_mask=mask,triangles=at)
                report['virtual_anatomy']={'vertices':int(mask.sum()),'seeds':info['seeds'],'paths':info['paths'],'bone_regions':{k:list(region.values()).count(k) for k in sorted(set(region.values()))}}
            except Exception as exc:report['virtual_anatomy']={'error':repr(exc)}
        else:report['virtual_anatomy']={'status':'SKIPPED_LOCAL_OR_UNKNOWN_NAMESPACE'}
        if not calls:raise RuntimeError('No ADS field constructed; use nonzero Hips or Thighs')
        if not any(a>b for a,b in calls):
            report['status']='NO_REFERENCE_CHANGE';save();print('===== EXPERIMENT 81A - VIRTUAL SUBPARTS ADS | NO_REFERENCE_CHANGE =====',flush=True);return
        if not np.isfinite(A).all() or not np.isfinite(B).all():raise RuntimeError('Nonfinite output')
        if report['baseline_calibration']['L']!=captured['L']:raise RuntimeError('Landmarks changed during controlled comparison')
        t=max((g for g in groups[anchor] if P[np.unique(g),2].min()<=L['knee'] and P[np.unique(g),2].max()>=L['waist'] and P[np.unique(g),0].min()<0<P[np.unique(g),0].max()),key=lambda g:len(np.unique(g))); z=np.linspace(captured['L']['knee']+.002*H,captured['L']['waist']-.002*H,401)
        curves=[widths(Q,t,z) for Q in (P,A,B)]
        with (out/f'{stem}_sections.csv').open('w',newline='') as f:
            w=csv.writer(f);w.writerow(['z','original_left','original_right','baseline_left','baseline_right','filtered_left','filtered_right']);w.writerows(np.column_stack([z,*curves]))
        report['metrics']={'baseline':metrics(P,A,t,z),'filtered':metrics(P,B,t,z)};report['max_ab_difference']=float(np.linalg.norm(A-B,axis=1).max()); report['status']='COMPLETED'; report['elapsed']=time.perf_counter()-start
        np.savez_compressed(out/f'{stem}_geometry.npz',original=P.astype(np.float32),baseline=A,filtered=B,body_triangles=t)
        # Actual measured contours in frontal projection, not a schematic.
        paths=[]; colors=['#8595a6','#c6534f','#238d68']; scale=6; mid=260
        for color,curve in zip(colors,curves):
            for sign,col in [(-1,0),(1,1)]:
                good=np.isfinite(curve[:,col]); pts=' '.join(f'{mid+sign*x*scale:.2f},{40+(z[-1]-h)*scale:.2f}' for x,h in zip(curve[good,col],z[good]));paths.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"/>')
        (out/f'{stem}_outline.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="520" height="'+str(int(80+(z[-1]-z[0])*scale))+'"><rect width="100%" height="100%" fill="white"/><text x="10" y="20" font-size="12">Original (gray) | ADS baseline (red) | filtered (green)</text>'+''.join(paths)+'</svg>',encoding='utf8')
        save();print('[81] Metrics:',report['metrics'],'reference triangles:',calls,flush=True);print(f'===== EXPERIMENT 81A - VIRTUAL SUBPARTS ADS | COMPLETED | {report["elapsed"]:.3f}s =====',flush=True)
    except Exception as exc:
        report.update(status='ERROR',error=repr(exc));save();print('===== EXPERIMENT 81A - VIRTUAL SUBPARTS ADS | ERROR =====',flush=True);raise

if __name__=='__main__':main()
