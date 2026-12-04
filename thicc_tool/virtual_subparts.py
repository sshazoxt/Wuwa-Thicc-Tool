"""Virtual subpart extraction and calibrated 81A candidate recognition."""
import re
import hashlib
import contextlib
import io
import time
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def islands(P, t, eps):
    if not len(t): return []
    ids, inv = np.unique(t, return_inverse=True)
    q, w = np.unique(P[ids], axis=0, return_inverse=True)
    local = w[inv].reshape(-1,3)
    edges = np.concatenate([local[:,[0,1]],local[:,[1,2]],local[:,[2,0]],cKDTree(q).query_pairs(eps,output_type='ndarray')])
    g = coo_matrix((np.ones(len(edges),bool),(edges[:,0],edges[:,1])),shape=(len(q),len(q))).tocsr()
    _, lab = connected_components(g,directed=False)
    face_labels = lab[local[:,0]]
    assert np.all(lab[local]==face_labels[:,None])
    # Group faces once instead of scanning the entire draw for every island.
    order = np.argsort(face_labels, kind='stable')
    cuts = np.flatnonzero(np.diff(face_labels[order])) + 1
    groups = [t[rows] for rows in np.split(order, cuts)]
    return sorted(groups,key=lambda x:(-len(np.unique(x)),int(x.min())))


def central_islands(P, groups, roles, active):
    """One dominant bilateral island per already trusted, active Skin draw."""
    chosen = []
    for n, gs in groups.items():
        if n not in active or roles.get(n) != 'skin':
            continue
        central = [(i, t) for i,t in enumerate(gs, 1)
                   if P[np.unique(t),0].min() < 0 < P[np.unique(t),0].max()]
        if central:
            i,t = max(central, key=lambda pair:len(np.unique(pair[1])))
            chosen.append((n,i,t))
    return chosen


def complementary_core(P, groups, roles, active, H, central):
    """Extend trusted bilateral core downwards through paired Skin islands.

    Require matching left/right pieces in the same active draw, close seam
    contact and actual downward coverage. Never admit garments or accessories
    solely to fill an empty slice; no parent role changes. Existing successful
    single-anchor recognition continues to use its original reference.
    """
    chosen = list(central)
    if not chosen:
        return chosen
    remaining = []
    for n,gs in groups.items():
        if n not in active or roles.get(n) != 'skin':
            continue
        selected = {i for name,i,_ in chosen if name==n}
        for i,t in enumerate(gs,1):
            if i in selected: continue
            ids=np.unique(t); q=P[ids]
            if len(ids)<20: continue
            side=1 if q[:,0].mean()>0 else -1
            if np.mean(q[:,0]*side>0)<=.97: continue
            remaining.append((n,i,t,q,side))
    # A pair must attach to the current lower edge on both sides; a single
    # distance to a torso or an unrelated accessory cannot establish coverage.
    while remaining:
        core_points=P[np.unique(np.concatenate([t for _,_,t in chosen]))]
        floor=float(core_points[:,2].min())
        trees={side:cKDTree(core_points[(core_points[:,0]*side>=0)&(core_points[:,2]<=floor+.06*H)])
               for side in (-1,1)}
        viable=[]
        for n,i,t,q,side in remaining:
            lo,hi=float(q[:,2].min()),float(q[:,2].max())
            if lo>=floor-.005*H or hi<floor-.003*H or hi>floor+.10*H: continue
            top=q[q[:,2]>=hi-.06*H]
            if not trees[side].n or not len(top): continue
            d=trees[side].query(top)[0]
            if float(d.min())>.003*H: continue
            viable.append((n,i,t,q,side))
        pairs=[]
        for a in viable:
            if a[4]!=1: continue
            for b in viable:
                if b[4]!=-1 or a[0]!=b[0]: continue
                qa,qb=a[3],b[3]; center=qa.mean(0);center[0]*=-1
                if np.linalg.norm(center-qb.mean(0))>.035*H:continue
                if min(len(qa),len(qb))/max(len(qa),len(qb))<.65:continue
                if abs(qa[:,2].min()-qb[:,2].min())>.025*H:continue
                if abs(qa[:,2].max()-qb[:,2].max())>.025*H:continue
                pairs.append((a,b))
        if not pairs: break
        a,b=max(pairs,key=lambda pair:min(len(pair[0][3]),len(pair[1][3])))
        chosen.extend((x[0],x[1],x[2]) for x in (a,b))
        used={(a[0],a[1]),(b[0],b[1])}
        remaining=[r for r in remaining if (r[0],r[1]) not in used]
    return chosen


def section_coverage(P, triangles, L, H):
    from morphology.geometry import contour
    tri=P[triangles]
    for z in np.linspace(L['knee']+.001*H,L['waist']-.001*H,61):
        c=contour(tri,z)
        if len(c)<8 or not np.isfinite(c).all() or c[:,0].min()>=0 or c[:,0].max()<=0:
            return False
    return True


def detect(P, faces, roles, active, L, H, coverage_gate=None, groups=None, composite=None):
    from morphology.geometry import contour
    eps=max(H*1e-5,1e-7)
    groups=({n:islands(P,t,eps) for n,t in faces.items() if len(t) and n in active and roles.get(n)!='frozen' and not re.match(r'^Component\s+[012](?!\d)',n,re.I)} if groups is None else {n:g for n,g in groups.items() if n in active and roles.get(n)!='frozen'})
    # Strong central continuous skin anchor, not a whole mixed draw.
    candidates=[]
    for n,gs in groups.items():
        if roles.get(n)!='skin':continue
        for t in gs:
            q=P[np.unique(t)]; lo,hi=q[:,2].min(),q[:,2].max()
            if lo<=L['knee'] and hi>=L['waist'] and q[:,0].min()<0<q[:,0].max():
                candidates.append((len(np.unique(t)),n,t))
    anchor = None
    core_ids = set()
    if candidates:
        _,anchor,at=max(candidates,key=lambda x:x[0])
        if section_coverage(P,at,L,H):
            core_ids={(anchor,i) for i,t in enumerate(groups[anchor],1) if t is at}
    if not core_ids:
        # The existing single-island path remains authoritative when valid.
        # Fragmented models may instead supply a seam-connected bilateral core.
        if not composite:
            return groups,[],{},anchor,('Anchor lacks bilateral section coverage' if candidates else 'No continuous central skin anchor')
        at=np.concatenate([t for _,_,t in composite])
        if not section_coverage(P,at,L,H):
            return groups,[],{},anchor,'Composite anchor lacks bilateral section coverage'
        core_ids={(n,i) for n,i,_ in composite}
        anchor=composite[0][0]
        print('[048A] Composite anchor:',[(n,i) for n,i,_ in composite],flush=True)
    ap=P[np.unique(at)]; tree=cKDTree(ap)
    rows=[]; changes={}
    floor=float(ap[:,2].min())
    stats=dict(parents=0, skipped=0, islands=0, proximity=0)
    for n,gs in groups.items():
        if len(gs)<2:continue
        stats['parents']+=1
        # Cheap necessary bounds: if no possible arm or foot exists in the
        # entire parent, no expensive spatial queries can produce a candidate.
        # Its welded partition remains available for Wardrobe manual editing.
        qparent=P[np.unique(faces[n])]; pl,ph=qparent.min(0),qparent.max(0)
        possible_arm=(pl[2]<L['waist']<ph[2] and max(abs(pl[0]),abs(ph[0]))>.10*H)
        possible_foot=(pl[2]<floor-.025*H<=ph[2])
        if not (possible_arm or possible_foot):
            stats['skipped']+=1
            continue
        records=[]
        for i,t in enumerate(gs):
            stats['islands']+=1
            ids=np.unique(t); q=P[ids]; lo,hi=q.min(0),q.max(0); mid=q.mean(0)
            side=1 if mid[0]>0 else -1
            # Candidate appendage: unilateral, physically close to body, and
            # reaches a missing distal region; no naming or full-body score.
            unilateral=bool(np.mean(q[:,0]*side>0)>.97)
            foot=bool(hi[2]<L['knee'] and lo[2]<floor-.025*H and hi[2]>=floor-.025*H)
            arm=bool(lo[2]>L['knee'] and hi[2]>L['waist'] and abs(mid[0])>.10*H and lo[2]<L['waist'])
            # Evaluate expensive proximity only when every cheap necessary
            # condition passes. None denotes unevaluated, not zero distance.
            kind='unknown'; dmin=dp10=None
            if unilateral and (foot or arm) and (n,i+1) not in core_ids:
                stats['proximity']+=1
                d=tree.query(q)[0]; dmin=float(d.min()); dp10=float(np.quantile(d,.1))
                if dmin<=.003*H: kind='foot' if foot else 'arm'
            records.append(dict(parent=n,island=i+1,vertices=len(ids),triangles=len(t),minimum=lo.tolist(),maximum=hi.tolist(),centroid=mid.tolist(),distance_min=dmin,distance_p10=dp10,side=side,candidate=kind,classification='body_anchor' if (n,i+1) in core_ids else 'unknown'))
        # Bilateral confirmation, mirror centroid and size consistency.
        possible=[r for r in records if r['candidate']!='unknown' and r['classification']!='body_anchor']
        for r in possible:
            for s in possible:
                if s['candidate']!=r['candidate'] or s['side']==r['side']:continue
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
            # Pair recognition occurred BEFORE the gate. A covered partner
            # is positive confirmation, not a reason to reject a missing limb.
            verified=[r for r in verified if r['classification'].endswith('_candidate')]
        for r in records:
            r.setdefault('complementarity','not_evaluated')
        # Keep a conservative veto on unverified coverage. A verified pair
        # with one covered side may recover only its missing counterpart.
        # Do not convert a pure pair with both sides missing into a mixed draw.
        uncertain=any(r['classification']=='rejected_coverage_unverified' for r in records)
        covered=any(r['classification']=='rejected_already_covered' for r in records)
        mixed=len(verified)+len(core)<len(records)
        # Do not newly demote already-trusted Skin on the basis of a covered
        # partner; retain the previous conservative policy for that case.
        if verified and not uncertain and mixed and roles.get(n) in ('skin','garment','unresolved','ambiguous','clothing') and (len(verified)>=2 or covered) and not (covered and roles.get(n)=='skin'):
            # Keep foot candidates in reference; arms and unknown islands are
            # excluded from the knee-to-waist ADS measurement only.
            changes[n]=dict(keep=core+[r['island'] for r in verified if r['candidate']=='foot'],anatomy_candidates=core+[r['island'] for r in verified],excluded=[r['island'] for r in records if r['island'] not in core and r['island'] not in [v['island'] for v in verified if v['candidate']=='foot'] ])
        rows.extend(records)
    print('[048B] Selective recognition:',stats,flush=True)
    return groups,rows,changes,anchor,'OK'


def complementarity_gate(P, faces, roles, active, H, bi=None, bw=None, unified=False, anatomy=()):
    """Test missing regions against trusted geometry excluding the candidate parent.
    Never merge local bone IDs across draws. No material or role promotion.
    """
    def check(parent, records, gs, core):
        trusted=[(n,faces[n]) for n in faces if n!=parent and n in active and (roles.get(n)=='skin' or n in anatomy) and not re.match(r'^Component\s+[01](?!\d)',n,re.I) and len(faces[n])]
        trusted.extend((parent,gs[i-1]) for i in core)
        decisions={}; candidates=[r for r in records if r['classification'].endswith('_candidate')]
        if not trusted:return {r['island']:'coverage_unverified' for r in candidates}
        t=np.concatenate([f for _,f in trusted]); q=P[np.unique(t)]
        hands=set(); checked=False
        if bi is not None and bw is not None and any(r['candidate']=='arm' for r in candidates):
            import skeleton
            # Local namespaces: no combined graph. Use a single draw at a time.
            batches=[t] if unified else [np.concatenate([f for n,f in trusted if n==name]) for name in dict.fromkeys(n for n,_ in trusted) if not re.match(r'^Component\s+2(?!\d)',name,re.I)]
            if unified:
                face=[faces[n] for n in anatomy if n in faces and n!=parent and n not in {name for name,_ in trusted} and re.match(r'^Component\s+2(?!\d)',n,re.I)]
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
                    checked=False;print('[048] Coverage graph unavailable:',repr(exc),flush=True)
        for r in candidates:
            side='r' if r['side']>0 else 'l'
            if r['candidate']=='arm':
                decision='already_covered' if side in hands else 'missing_region' if checked and unified else 'coverage_unverified'
            else:
                same=q[q[:,0]*r['side']>0]
                decision='coverage_unverified' if not len(same) else 'already_covered' if same[:,2].min()<=r['minimum'][2]+.025*H else 'missing_region'
            decisions[r['island']]=decision
            print('[048] Complementarity:',parent,'island',r['island'],r['candidate'],side,decision,flush=True)
        return decisions
    return check


PREFIX = ' :: Island '


def tolerance(P):
    # Use the same original-buffer scale in engine and viewer.
    return max(float(np.ptp(P[:, 2])) * 1e-5, 1e-7)


def identity(parent, number, P, t):
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(t, dtype='<i8').tobytes())
    h.update(np.ascontiguousarray(P[np.unique(t)], dtype='<f4').tobytes())
    return f'{parent}{PREFIX}{number:03d} [{h.hexdigest()[:16]}]'


def partition(P, faces, comp):
    eps = tolerance(P)
    return {n: islands(P, t, eps) for n,t in faces.items() if comp[n]>=3 and len(t)}


def plan(P, faces, comp, roles, anatomy, active, cfg, bi, bw, unified, measure):
    """Return immutable physical-to-virtual partition and proposed leaf policies.

    No parent promotion. Unselected parents retain their exact original geometry.
    All islands are exposed for manual inspection; only accepted or edited groups
    are expanded in the engine. Explicit overrides are keyed by geometry identity.
    """
    started=time.perf_counter()
    groups = partition(P, faces, comp)
    print('[048B] Welded partition: %d parents / %d islands | %.3fs' % (len(groups),sum(map(len,groups.values())),time.perf_counter()-started),flush=True)
    active = set(active)
    anatomical = set(anatomy)
    changes = {}; rows = []
    central=central_islands(P,groups,roles,active)
    if central and anatomical:
        H = float(P[np.unique(np.concatenate([faces[n] for n in anatomical if n in faces])),2].max())
        def landmarks(core):
            t=np.concatenate([tri for _,_,tri in core])
            with contextlib.redirect_stdout(io.StringIO()):
                L=measure(P,np.unique(t),H,t)
            L.update(cfg.get('landmarks',{}))
            if not all(np.isfinite(L[k]) for k in ('knee','crotch','waist')) or not L['knee']<L['crotch']<L['waist']:
                raise ValueError('Invalid bootstrap landmarks')
            return L
        try:
            composite=None
            try:
                L=landmarks(central)
            except (ValueError,IndexError,FloatingPointError) as exc:
                composite=complementary_core(P,groups,roles,active,H,central)
                if len(composite)==len(central):
                    raise ValueError('Bootstrap lacks valid sections; no verified lower complement') from exc
                L=landmarks(composite)
                print('[048A] Bootstrap recovered with paired lower islands:',[(n,i) for n,i,_ in composite],flush=True)
            gate=complementarity_gate(P,faces,roles,active,H,bi,bw,unified,anatomy)
            _,rows,changes,_,reason=detect(P,faces,roles,active,L,H,gate,groups=groups,composite=composite)
            print('[048] Subpart recognition:',reason,'| mixed parents:',list(changes))
        except (ValueError, IndexError, FloatingPointError) as exc:
            print('[048A] Automatic subpart recognition unavailable:',str(exc))
    print('[048B] Recognition time: %.3fs' % (time.perf_counter()-started),flush=True)
    evidence = {(r['parent'],r['island']):r for r in rows}
    saved = cfg.get('virtual_subparts',{})
    if not isinstance(saved,dict): saved={}
    policies={}; children={}; leaf_faces={}; leaf_parent={}; leaf_roles={}; leaf_anatomy=[]; reference=[]; arms=[]
    for n,t in faces.items():
        gs=groups.get(n,[])
        specs=[]
        change=changes.get(n)
        overrides=saved.get(n,{})
        if not isinstance(overrides,dict): overrides={}
        valid={}
        if len(gs)>1:
            for i,tri in enumerate(gs,1):
                key=identity(n,i,P,tri); ids=np.unique(tri); q=P[ids]
                ev=evidence.get((n,i),{}); kind=ev.get('classification','unknown')
                role=roles[n]; anat=n in anatomical
                if change:
                    anat=i in change['anatomy_candidates']
                    # Geometry is not material evidence. Preserve Skin only
                    # for selected islands of a Skin parent; otherwise Clothing.
                    role=roles[n] if anat else ('frozen' if roles[n]=='frozen' else 'garment')
                # Explicit per-island settings override the proposal.
                old=overrides.get(key)
                if isinstance(old,dict) and old.get('role') in ('skin','garment','frozen') and isinstance(old.get('anatomy'),bool):
                    role=old['role']; anat=old['anatomy']; valid[key]=old
                specs.append(dict(id=key,number=i,role=role,anatomy=anat,classification=kind,
                                  zmin=float(q[:,2].min()),zmax=float(q[:,2].max()),vertices=int(len(ids))))
            children[n]=specs
        split=bool(specs and (change or valid))
        if overrides and not valid:
            print('[048] Stale subpart overrides ignored:',n)
        if not split:
            leaf_faces[n]=t;leaf_parent[n]=n;leaf_roles[n]=roles[n]
            if n in anatomical:leaf_anatomy.append(n)
            if roles[n]=='skin':reference.append(n)
            continue
        policies[n]={s['id']:dict(role=s['role'],anatomy=s['anatomy']) for s in specs}
        for spec,tri in zip(specs,gs):
            k=spec['id']; role=spec['role']; anat=spec['anatomy']; kind=spec['classification']
            leaf_faces[k]=tri;leaf_parent[k]=n;leaf_roles[k]=role
            if anat:leaf_anatomy.append(k)
            if role=='skin' or (anat and role!='frozen' and kind=='foot_candidate'):
                if not (anat and kind=='arm_candidate'):reference.append(k)
            if anat and kind=='arm_candidate':arms.append(k)
    result = dict(children=children,policies=policies,faces=leaf_faces,parent=leaf_parent,
                  roles=leaf_roles,anatomy=leaf_anatomy,reference=reference,arms=arms)
    # 070: only after the original 048B recognition and saved overrides.
    # The fallback borrows this exact partition, never re-welds the model.
    from island_recovery import recover
    return recover(P, faces, comp, roles, active, cfg, bi, bw, unified, measure, groups, result)
