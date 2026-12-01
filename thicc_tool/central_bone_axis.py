"""053: production anatomical central reference, extracted from Experiment 84."""
import os
from pathlib import Path
from collections import defaultdict
from itertools import combinations
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra, connected_components


def raw_blend(mesh, n):
    a=np.fromfile(Path(mesh)/'Blend.buf',np.uint8)
    if not n or not a.size or a.size%(2*n): raise ValueError('Invalid Blend.buf layout')
    a=a.reshape(n,-1); k=a.shape[1]//2
    return a[:,:k].astype(np.int64), a[:,k:].astype(float)/255


def build(P, groups, bi, bw, global_ids=False):
    """Local namespaces are explicit; cross-component links require surface evidence."""
    records=[]; edges={}; maps={}; boundary={}; vertex_groups={}; H=float(np.ptp(P[np.unique(np.concatenate([t.ravel() for t in groups.values()])) ,2])); eps=max(H*.0015,1e-7)
    def edge(a,b,w,kind):
        if a==b:return
        key=tuple(sorted((int(a),int(b))))
        if key not in edges: edges[key]=dict(a=key[0],b=key[1],support=0.,kinds=[])
        edges[key]['support']+=float(w)
        if kind not in edges[key]['kinds']:edges[key]['kinds'].append(kind)
    # Collect influences per physical component; a common global ID is only used if known.
    for comp,t in sorted(groups.items()):
        v,inv=np.unique(t,return_inverse=True); local=inv.reshape(-1,3); vertex_groups[comp]=v
        ids=bi[v]; weights=bw[v]; keys=ids.ravel(); w=weights.ravel(); nb=int(keys.max())+1
        mass=np.bincount(keys,weights=w,minlength=nb)
        C=np.column_stack([np.bincount(keys,weights=(weights*P[v,j,None]).ravel(),minlength=nb) for j in range(3)])
        m={}
        for i in np.flatnonzero(mass>.5):
            m[int(i)]=len(records);records.append(dict(component=int(comp),bone=int(i),mass=float(mass[i]),xyz=(C[i]/mass[i]).tolist()))
        maps[comp]=m
        def add_pairs(a,b,wa,wb,kind):
            ok=(wa>.05)&(wb>.05)&(a!=b)
            if not ok.any():return
            aa,bb=a[ok],b[ok]; k=np.minimum(aa,bb)*nb+np.maximum(aa,bb)
            u,iv=np.unique(k,return_inverse=True); ss=np.bincount(iv,weights=np.minimum(wa[ok],wb[ok]))
            for z,s in zip(u,ss):
                x,y=divmod(int(z),nb)
                if s>.5 and x in m and y in m:edge(m[x],m[y],s,kind)
        for a,b in combinations(range(ids.shape[1]),2):add_pairs(ids[:,a],ids[:,b],weights[:,a],weights[:,b],'co_influence')
        # Geometrically weld for boundary detection; use original vertex IDs for weights.
        _, weld=np.unique(np.round(P[v]/max(H*1e-6,1e-8)).astype(np.int64),axis=0,return_inverse=True)
        e=np.concatenate([local[:,[0,1]],local[:,[1,2]],local[:,[2,0]]]); e=e[weld[e[:,0]]!=weld[e[:,1]]]
        ek=np.sort(weld[e],axis=1); _,ix,counts=np.unique(ek,axis=0,return_inverse=True,return_counts=True)
        boundary[comp]=v[np.unique(e[counts[ix]==1])]
        # Neighbor influence edges, using dominant and secondary weights to avoid a quadratic sweep.
        eu=np.unique(np.sort(e,axis=1),axis=0); a,b=eu.T
        order=np.argsort(-weights,axis=1)[:,:2]
        for i in range(order.shape[1]):
            for j in range(order.shape[1]):
                ai, bj=order[a,i],order[b,j];add_pairs(ids[a,ai],ids[b,bj],weights[a,ai],weights[b,bj],'surface_neighbor')
    if not records:raise ValueError('No weighted bone centroids')
    # Union only reciprocal, high-support influence correspondences across a seam.
    parent=list(range(len(records)))
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    def union(a,b):
        a,b=root(a),root(b)
        if a!=b:parent[b]=a
    seams=[]
    for a,b in combinations(sorted(groups),2):
        va,vb=boundary[a],boundary[b]
        # Exact surface coincidences also recover closed or differently tessellated seams.
        def match(va,vb,tol):
            if not len(va) or not len(vb):return np.empty(0,int),np.empty(0,int)
            da,ib=cKDTree(P[vb]).query(P[va]); db,ia=cKDTree(P[va]).query(P[vb]); good=(da<=tol)&(ia[ib]==np.arange(len(va)))
            return va[good],vb[ib[good]]
        xa,xb=match(va,vb,eps)
        ea,eb=match(vertex_groups[a],vertex_groups[b],max(H*1e-5,1e-8))
        pairs=np.unique(np.column_stack([np.r_[xa,ea],np.r_[xb,eb]]),axis=0)
        xa,xb=pairs.T
        if not len(xa):continue
        scores=defaultdict(float); hits=defaultdict(int); ma=defaultdict(float);mb=defaultdict(float)
        for u,v in zip(xa,xb):
            aa=[(maps[a][int(i)],float(w)) for i,w in zip(bi[u],bw[u]) if w>.05 and int(i) in maps[a]]
            bb=[(maps[b][int(i)],float(w)) for i,w in zip(bi[v],bw[v]) if w>.05 and int(i) in maps[b]]
            for i,w in aa:ma[i]+=w
            for j,w in bb:mb[j]+=w
            for i,w in aa:
                for j,z in bb:scores[i,j]+=min(w,z);hits[i,j]+=1
        best_a={};best_b={}
        for (i,j),s in scores.items():
            if s>best_a.get(i,(-1,-1))[0]:best_a[i]=(s,j)
            if s>best_b.get(j,(-1,-1))[0]:best_b[j]=(s,i)
        links=[]
        for (i,j),s in sorted(scores.items(),key=lambda x:-x[1]):
            if hits[i,j]<3 or s<1.5:continue
            ratio=s/max(ma[i],mb[j],1e-12); reciprocal=best_a[i][1]==j and best_b[j][1]==i
            # A seam may connect two different bones. Do not merge solely on proximity.
            same=global_ids and records[i]['bone']==records[j]['bone']
            close=np.linalg.norm(np.array(records[i]['xyz'])-records[j]['xyz'])<=.035*H
            merge=bool(same or (not global_ids and reciprocal and ratio>=.75 and close))
            if merge:union(i,j)
            elif reciprocal and ratio>=.20:edge(i,j,s,'seam_bridge')
            else:continue
            links.append(dict(a=i,b=j,support=s,hits=hits[i,j],ratio=ratio,merged=merge))
        seams.append(dict(components=[a,b],matched_vertices=int(len(xa)),tolerance=eps,links=links))
    if global_ids:
        seen={}
        for i,r in enumerate(records):
            if r['bone'] in seen:union(seen[r['bone']],i)
            else:seen[r['bone']]=i
    sets=defaultdict(list)
    for i in range(len(records)):sets[root(i)].append(i)
    nodes=[]; remap={}
    for members in sets.values():
        i=len(nodes); mass=np.array([records[j]['mass'] for j in members]); C=np.array([records[j]['xyz'] for j in members]);nodes.append(dict(id=i,mass=float(mass.sum()),xyz=np.average(C,axis=0,weights=mass).tolist(),members=[records[j] for j in members]))
        for j in members:remap[j]=i
    merged={}
    for e in edges.values():
        a,b=sorted((remap[e['a']],remap[e['b']]))
        if a==b:continue
        k=(a,b); item=merged.setdefault(k,dict(a=a,b=b,support=0.,kinds=[]));item['support']+=e['support'];item['kinds']=sorted(set(item['kinds']+e['kinds']))
    return dict(nodes=nodes,edges=list(merged.values()),seams=seams,local_centroids=records,height=H,global_ids=global_ids)


def axis_from_graph(data,P,tri,L=None):
    C=np.array([r['xyz'] for r in data['nodes']]); W=np.array([r['mass'] for r in data['nodes']]); H=data['height']; q=P[np.unique(tri)]; z0,z1=q[:,2].min(),q[:,2].max()
    # Mesh seed is only a search prior, never an output anchor.
    bands=[]
    for lo,hi in zip(np.linspace(z0,z1,21)[:-1],np.linspace(z0,z1,21)[1:]):
        x=q[(q[:,2]>=lo)&(q[:,2]<hi),0]
        if len(x)>10:bands.append(np.mean(np.quantile(x,[.05,.95])))
    seed=float(np.median(bands)) if bands else float(np.median(q[:,0]))
    r=[];c=[];w=[]
    for e in data['edges']:
        a,b=e['a'],e['b']; length=np.linalg.norm(C[a]-C[b])+.002*H
        # Penalize off-axis detours, but do not force the output onto X=0.
        cost=length*(1+3*abs((C[a,0]+C[b,0])/2-seed)/H)
        r.extend([a,b]);c.extend([b,a]);w.extend([cost,cost])
    graph=coo_matrix((w,(r,c)),shape=(len(C),len(C))).tocsr(); ncomp,labels=connected_components(graph,directed=False)
    data['connected_components']=[dict(id=i,nodes=int((labels==i).sum()),z_min=float(C[labels==i,2].min()),z_max=float(C[labels==i,2].max())) for i in range(ncomp)]
    # Use the existing Stickman engine's labeling on the reconstructed graph.
    # Its graph input is supplied directly; no changes to source or buffer IDs.
    paths={};seeds={};stick_error=None; complete=False
    try:
        import skeleton
        G={i:[] for i in range(len(C))}
        for e in data['edges']:
            a,b=e['a'],e['b']; d=float(np.linalg.norm(C[a]-C[b]))+.5;G[a].append((b,d));G[b].append((a,d))
        region,info=skeleton.label_bones(C,np.arange(len(C))[:,None],np.ones((len(C),1)),float(z1), reconstructed_graph=(W,C,np.ones(len(C),bool),G))
        paths={k:[int(x) for x in v] for k,v in info['paths'].items() if v is not None};seeds={k:int(v) if v is not None else None for k,v in info['seeds'].items()}
        required=('head','foot_r','foot_l','hand_r','hand_l')
        complete=all(seeds.get(k) is not None and len(paths.get(k,[]))>1 for k in required)
        if complete:
            complete=bool(C[seeds['foot_r'],2]<.2*z1 and C[seeds['foot_l'],2]<.2*z1 and C[seeds['head'],2]>.75*z1 and min(abs(C[seeds['hand_r'],0]-seed),abs(C[seeds['hand_l'],0]-seed))>.08*z1 and all(sum(W[i] for i,label in region.items() if label==r)>100 for r in ('leg_r','leg_l','arm_r','arm_l')))
    except Exception as e:stick_error=repr(e)
    def common(a,b):
        out=[]
        for i,j in zip(a,b):
            if i!=j:break
            out.append(i)
        return out
    legs=common(paths.get('foot_r',[]),paths.get('foot_l',[]));arms=common(paths.get('hand_r',[]),paths.get('hand_l',[]));head=paths.get('head',[])
    # Independent central path when full Stickman is unavailable. Require a real connected path.
    method='stickman_head_path'; chain=head
    if legs and legs[-1] in chain:chain=chain[chain.index(legs[-1]):]
    if len(chain)<2 or C[chain[-1],2]-C[chain[0],2]<.25*H:
        method='connected_central_path'; pelvis_z=float((L or {}).get('crotch',z0+.5*H))+.04*H
        pc=np.flatnonzero((abs(C[:,2]-pelvis_z)<.15*H)&(abs(C[:,0]-seed)<.12*H)); hc=np.flatnonzero((C[:,2]>z0+.8*H)&(abs(C[:,0]-seed)<.12*H))
        best=None
        for p in pc:
            dist,pred=dijkstra(graph,directed=False,indices=int(p),return_predecessors=True)
            for h in hc:
                if not np.isfinite(dist[h]):continue
                score=dist[h]+4*abs(C[p,2]-pelvis_z)+5*abs(C[p,0]-seed)+5*abs(C[h,0]-seed)+3*(z1-C[h,2])
                if best is None or score<best[0]:
                    chain=[int(h)]
                    while chain[-1]!=p:
                        prev=int(pred[chain[-1]])
                        if prev<0:break
                        chain.append(prev)
                    best=(score,chain[::-1])
        chain=best[1] if best else []
    anchors=[dict(node=int(i),xyz=C[i].tolist(),kind='pelvis' if i==chain[0] else 'head' if i==chain[-1] else 'arm_branch' if arms and i==arms[-1] else 'trunk') for i in chain] if chain else []
    available=bool(len(chain)>=2 and C[chain[-1],2]-C[chain[0],2]>=.25*H)
    # Extend from pelvis to measured groin without pretending it is a bone centroid.
    if available and L and 'crotch' in L and L['crotch']<anchors[0]['xyz'][2]:
        x,y,_=anchors[0]['xyz'];anchors.insert(0,dict(node=None,xyz=[x,y,float(L['crotch'])],kind='groin_extension'))
    data.update(stickman_seeds=seeds,stickman_paths=paths,stickman_error=stick_error,stickman_complete=complete,central_axis_available=available,axis_method=method,axis_anchors=anchors,leg_branch=legs[-1] if legs else None,arm_branch=arms[-1] if arms else None,search_seed_x=seed)
    return data



def production_axis(report):
    """Return ascending XYZ anchors only when a connected head/pelvis path is usable."""
    if not report.get('central_axis_available'):
        return np.empty((0,3),float)
    a=np.asarray([r['xyz'] for r in report['axis_anchors']],float)
    if a.ndim!=2 or a.shape[1]!=3 or len(a)<2 or not np.isfinite(a).all() or not np.all(np.diff(a[:,2])>0):
        return np.empty((0,3),float)
    # Reject neck-only paths when a substantially higher central head graph exists.
    H=float(report['height']); C=np.asarray([n['xyz'] for n in report['nodes']],float)
    central=C[np.abs(C[:,0]-report['search_seed_x'])<.08*H]
    if len(central) and central[:,2].max()-a[-1,2]>.05*H:
        return np.empty((0,3),float)
    return a


def analyze(P, context, names, child_parent, draw_meta, mesh, ini, L, loader):
    """Experiment 84, on effective Anatomy; no role or source-buffer changes."""
    groups={}
    for n in names:
        comp=int(draw_meta[child_parent.get(n,n)]['component'])
        tri=context.triangles(n)
        if len(tri): groups.setdefault(comp,[]).append(tri)
    groups={k:np.concatenate(v) for k,v in groups.items()}
    if not groups: raise ValueError('No effective Anatomy triangles')
    bi,bw=raw_blend(mesh,len(P)); vg=Path(mesh)/'BlendRemapVertexVG.buf'
    unified=False
    if vg.is_file() and vg.stat().st_size==bi.size*2:
        bi=np.fromfile(vg,np.uint16).reshape(bi.shape).astype(np.int64); unified=True
    elif 'vg_offset' in Path(ini).read_text(encoding='utf8',errors='replace'):
        bi,bw=context.bones(mesh,len(P),loader); unified=True
    return axis_from_graph(build(P,groups,bi,bw,unified),P,np.concatenate(list(groups.values())),L)


def attach(context, report):
    context.blend_bone_graph=report
    context.blend_centroids=report.get('local_centroids',[])
    context.central_axis=production_axis(report)
    context.central_axis_available=bool(len(context.central_axis))
    print('[053] Central axis:', 'bone graph / %d anchors'%len(context.central_axis) if context.central_axis_available else 'unavailable; original X=0 retained',flush=True)
    return context.central_axis


def center_x(axis,z):
    if not len(axis): return np.zeros_like(z,dtype=float)
    return np.interp(z,axis[:,2],axis[:,0])


def to_local(P,axis):
    if not len(axis): return P
    q=P.copy(); q[:,0]-=center_x(axis,q[:,2]); return q


def to_world(Q,axis,original=None,local_original=None):
    if not len(axis): return Q
    q=np.asarray(Q,dtype=float).copy(); q[:,0]+=center_x(axis,q[:,2])
    if original is not None and local_original is not None:
        # Preserve bit-exact source vertices, including float32 round trips in Belly.
        same=np.all(np.asarray(Q,dtype=np.float32)==np.asarray(local_original,dtype=np.float32),axis=1)
        q[same]=original[same]
    return q
