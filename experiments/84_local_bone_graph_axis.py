"""Read-only bone graph reconstruction and posterior anatomical axis diagnostic."""
EXPERIMENT_INFO = {'description':'84 - Local Bone Graph / Central Axis','objective':'Reconstruct cross-component bone connectivity and extract the head-to-pelvis central chain independently of complete Stickman.','visual':'Posterior PNG: mesh, bone graph, central chain; JSON and CSV','batch':True,'writes':False,'parameter_source':'saved','parameters':'Saved Anatomy and Skin; no morphology or buffer writes.'}
import os, csv, json, time, re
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
        from unittest.mock import patch
        G={i:[] for i in range(len(C))}
        for e in data['edges']:
            a,b=e['a'],e['b']; d=float(np.linalg.norm(C[a]-C[b]))+.5;G[a].append((b,d));G[b].append((a,d))
        with patch.object(skeleton,'bone_graph',return_value=(W,C,np.ones(len(C),bool),G)):
            region,info=skeleton.label_bones(C,np.arange(len(C))[:,None],np.ones((len(C),1)),float(z1))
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


def posterior(P,T,data,path):
    try:
        import matplotlib
    except ImportError:
        return posterior_pyvista(P,T,data,path)
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection,LineCollection
    C=np.array([n['xyz'] for n in data['nodes']]); q=P[T]; order=np.argsort(q[:,:,1].mean(1))[::-1]
    # WWMI posterior is negative Y; camera looks toward +Y with +Z up.
    xy=q[order][:,:,[0,2]].copy()
    fig,axs=plt.subplots(1,2,figsize=(12,9),dpi=150,sharey=True)
    for ax in axs:
        ax.add_collection(PolyCollection(xy,facecolor='#b9c3ce',edgecolor='none',alpha=1));ax.autoscale();ax.set_aspect('equal');ax.set_xlabel('Posterior horizontal (X), cm');ax.grid(alpha=.15);ax.axvline(0,color='#666666',ls='--',lw=.9)
    seg=[np.array([C[e['a']],C[e['b']]])[:,[0,2]] for e in data['edges']]
    if seg:axs[0].add_collection(LineCollection(seg,colors='#547ba7',linewidths=.6,alpha=.5))
    axs[0].scatter(C[:,0],C[:,2],s=9,c='#214e85',zorder=3);axs[0].set_title('Reconstructed graph / weighted centroids')
    a=data['axis_anchors'];axs[1].set_title('Central chain | '+('candidate' if data['central_axis_available'] else 'unavailable'))
    if a:
        A=np.array([x['xyz'] for x in a]);axs[1].plot(A[:,0],A[:,2],'-o',color='#07834e',lw=2.5,ms=4,zorder=4)
        for x in a:
            if x['kind']!='trunk':axs[1].annotate(x['kind'],(x['xyz'][0],x['xyz'][2]),xytext=(8,0),textcoords='offset points',fontsize=8)
    axs[0].set_ylabel('Z, cm');fig.suptitle('Experiment 84 | Posterior (-Y) | Original anatomy, no deformation');fig.tight_layout();fig.savefig(path,bbox_inches='tight');plt.close(fig)


def posterior_pyvista(P,T,data,path):
    import pyvista as pv
    C=np.array([n['xyz'] for n in data['nodes']]);ids=np.unique(T); q=P[ids];local=np.searchsorted(ids,T)
    mesh=pv.PolyData(q,np.column_stack([np.full(len(local),3),local]).ravel())
    lo,hi=q.min(0),q.max(0);center=(lo+hi)/2;H=max(hi[2]-lo[2],1.);front=lo[1]-.05*H
    plot=pv.Plotter(shape=(1,2),off_screen=True,window_size=(1600,1200))
    try:
        for i in range(2):
            plot.subplot(0,i);plot.set_background('white');plot.add_mesh(mesh,color='#bac5d0',smooth_shading=True)
            plot.camera_position=[(center[0],front-3*H,center[2]),(center[0],center[1],center[2]),(0,0,1)]
            plot.enable_parallel_projection();plot.camera.parallel_scale=.55*H
            plot.add_text('Reconstructed graph' if i==0 else 'Central axis candidate',font_size=12,color='black')
            plot.add_lines(np.array([[0,front,lo[2]],[0,front,hi[2]]]),color='gray',width=1)
            if i==0:
                points=C.copy();points[:,1]=front
                lines=np.array([[points[e['a']],points[e['b']]] for e in data['edges']]).reshape(-1,3)
                if len(lines):plot.add_lines(lines,color='#547ba7',width=1)
                plot.add_points(points,color='#214e85',point_size=5,render_points_as_spheres=True)
            elif data['axis_anchors']:
                a=np.array([x['xyz'] for x in data['axis_anchors']]);a[:,1]=front-.001*H
                if len(a)>1:plot.add_lines(np.stack([a[:-1],a[1:]],axis=1).reshape(-1,3),color='#07834e',width=4)
                plot.add_points(a,color='#07834e',point_size=9,render_points_as_spheres=True)
        plot.render();plot.screenshot(str(path))
    finally:plot.close()


def main():
    import thicc_edit as te
    from cache_storage import is_private
    mod=Path(os.environ['THICC_MOD_DIR']).resolve();out=Path(os.environ['THICC_EXPERIMENT_OUTPUT']);out.mkdir(parents=True,exist_ok=True);stem=os.environ.get('THICC_EXPERIMENT_STEM','84_local_bone_graph_axis');start=time.perf_counter();report={}
    try:
        if not is_private(mod):raise RuntimeError('Run through Experiment Director private snapshot')
        import inspect
        captured={}
        def capture(d):
            captured.update(P=d['P0'],context=d['context'],names=list(d['anatomy_names']),child_parent=dict(d['child_parent']),draw_meta=d['draw_meta'])
        import detection_pipeline as producer
        from unittest.mock import patch
        original=producer.build_anatomy
        source=inspect.getsource(original)
        anchor="    if mode == 'diagnose':\n        roles = {n:"
        if source.count(anchor)!=1:raise RuntimeError('Production diagnostic anchor changed')
        source=source.replace(anchor,"    if mode == 'diagnose':\n        _exp84_capture(locals())\n        roles = {n:",1)
        ns=dict(original.__globals__);ns['_exp84_capture']=capture
        exec(compile(source,inspect.getsourcefile(original) or '<experiment84>','exec'),ns)
        with patch.object(producer,'build_anatomy',ns['build_anatomy']):
            diag=producer.run_detection(str(mod),'diagnose')
        if not captured:raise RuntimeError('Production diagnosis did not reach effective Anatomy')
        P=captured['P'];context=captured['context'];names=captured['names'];groups={}
        for n in names:
            parent=captured['child_parent'].get(n,n)
            comp=int(captured['draw_meta'][parent]['component'])
            t=context.triangles(n)
            if len(t):groups.setdefault(comp,[]).append(t)
        groups={k:np.concatenate(v) for k,v in groups.items() if v}
        if not groups:raise ValueError('No saved/effective physical Anatomy selection')
        T=np.concatenate(list(groups.values()));bi,bw=raw_blend(mod/'Meshes',len(P));vg=mod/'Meshes'/'BlendRemapVertexVG.buf';unified=False
        if vg.is_file() and vg.stat().st_size==bi.size*2:bi=np.fromfile(vg,np.uint16).reshape(bi.shape).astype(np.int64);unified=True
        elif 'vg_offset' in Path(diag['ini']).read_text(encoding='utf8',errors='replace'):bi,bw=te.load_bones(str(mod/'Meshes'),len(P));unified=True
        report=axis_from_graph(build(P,groups,bi,bw,unified),P,T,diag.get('landmarks'));report.update(experiment=84,mod=mod.name,anatomy=sorted(names),elapsed=time.perf_counter()-start,status='COMPLETED' if report['central_axis_available'] else 'AXIS_UNAVAILABLE')
        context.blend_centroids=report['local_centroids'];context.blend_bone_graph=report;context.central_axis=report['axis_anchors'];context.central_axis_available=report['central_axis_available'];diag['central_axis_analysis']=report
        posterior(P,T,report,out/f'{stem}_posterior.png')
        with (out/f'{stem}_axis.csv').open('w',newline='',encoding='utf-8-sig') as f:
            writer=csv.writer(f);writer.writerow(['node','kind','x','y','z']);writer.writerows([a['node'],a['kind'],*a['xyz']] for a in report['axis_anchors'])
        print('[84] Namespace:', 'global' if unified else 'local','| nodes:',len(report['nodes']),'| seams:',[(s['components'],s['matched_vertices'],len(s['links'])) for s in report['seams']],flush=True)
        print('[84] Axis:',report['axis_method'],report['axis_anchors'],flush=True)
    except Exception as e:
        report.update(status='ERROR',error=repr(e));raise
    finally:
        (out/f'{stem}_graph.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8');print('===== EXPERIMENT 84 - LOCAL BONE GRAPH / CENTRAL AXIS | '+report.get('status','ERROR')+' =====',flush=True)

if __name__=='__main__':main()
