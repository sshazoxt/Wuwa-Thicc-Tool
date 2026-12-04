"""Patch 068: progressive Individual Stickman precheck (experiment 93)."""
import types
import numpy as np
from . import skeleton

def mass_centroids(P, bi, bw, min_w=.5):
    # Exactly the original slot order, dtype and arithmetic.
    nb=int(bi.max())+1; W=np.zeros(nb); C=np.zeros((nb,3))
    for k in range(bi.shape[1]):
        np.add.at(W,bi[:,k],bw[:,k])
        np.add.at(C,bi[:,k],bw[:,k,None]*P)
    ok=W>min_w; C[ok]/=W[ok,None]
    return W,C,ok


def precheck(P,bi,bw,H):
    """Return (reason, prepared). None reason means run the original graph.
    Fail open on malformed inputs or borderline numerical conditions.
    """
    if not len(P) or H<=0 or not np.isfinite(H): return None,None
    if not (np.isfinite(P).all() and np.isfinite(bw).all() and (bw>=0).all() and (bi>=0).all()): return None,None
    # A graph with zero active bones would raise in the original: do not turn
    # that into a negative vote. At least one weight > .5 guarantees activity.
    # For other cases verify activity with the cheap exact mass accumulation.
    eps=1e-7*max(1.,abs(H),float(np.max(np.abs(P))))
    x,z=P[:,0],P[:,2]; side=max(1.,.10*H)
    reasons=[]
    if z.max()<.80*H-eps: reasons.append('head_zmax')
    if z.min()>.20*H+eps: reasons.append('feet_zmin')
    if x.max()<side-eps: reasons.append('right_xmax')
    if x.min()>-side+eps: reasons.append('left_xmin')
    if bw.sum()<400.-1e-7*max(400.,float(bw.sum())): reasons.append('total_mass')
    if reasons and np.any(bw>.5): return 'geometry:'+','.join(reasons),None
    W,C,ok=mass_centroids(P,bi,bw)
    prepared=(W,C,ok)
    if not ok.any(): return None,prepared
    if reasons: return 'geometry:'+','.join(reasons),prepared
    c=C[ok]; x,z=c[:,0],c[:,2]
    tests={'head':z>=.80*H-eps,
           'foot_r':(x>=1.-eps)&(z<=.20*H+eps),
           'foot_l':(x<=-1.+eps)&(z<=.20*H+eps),
           'hand_r':(x>=side-eps)&(z>=.30*H-eps)&(z<=.80*H+eps),
           'hand_l':(x<=-side+eps)&(z>=.30*H-eps)&(z<=.80*H+eps)}
    missing=[name for name,mask in tests.items() if not mask.any()]
    return ('centroid:'+','.join(missing) if missing else None),prepared



def label_prepared(P, bi, bw, H, vertex_mask, triangles, prepared):
    """Reuse exact mass/centroids in the original graph, with isolated globals.

    No mutation of skeleton module or persistent cache. The original graph's
    accumulation is bypassed only for the exact prepared scope.
    """
    # The graph's first two zeros allocations are the original W/C buffers.
    # Instead of intercepting NumPy, use an explicit graph implementation
    # with identical connectivity arithmetic and insertion order.
    def graph(q, b, w, min_w=0.5, triangles=None):
        if min_w != .5 or not (np.array_equal(q,P[vertex_mask]) and np.array_equal(b,bi[vertex_mask]) and np.array_equal(w,bw[vertex_mask])):
            return skeleton.bone_graph(q,b,w,min_w,triangles)
        return graph_from_centroids(b,w,prepared,triangles)
    original=skeleton.label_bones
    env=dict(original.__globals__,bone_graph=graph)
    local=types.FunctionType(original.__code__,env,original.__name__,original.__defaults__,original.__closure__)
    return local(P,bi,bw,H,vertex_mask=vertex_mask,triangles=triangles,face_mask=None)


def graph_from_centroids(bi,bw,prepared,triangles=None):
    W,C,ok=prepared
    nb=int(bi.max())+1
    adj={}
    K=bi.shape[1]
    for k1 in range(K):
        for k2 in range(k1+1,K):
            m=(bw[:,k1]>.05)&(bw[:,k2]>.05)&(bi[:,k1]!=bi[:,k2])
            if not m.any(): continue
            a=np.minimum(bi[m,k1],bi[m,k2]); b=np.maximum(bi[m,k1],bi[m,k2]); w=np.minimum(bw[m,k1],bw[m,k2])
            key=a*nb+b; u,inv=np.unique(key,return_inverse=True); s=np.bincount(inv,weights=w)
            for kk,ss in zip(u,s): adj[int(kk)]=adj.get(int(kk),0.)+float(ss)
    if triangles is not None and len(triangles):
        tri=np.asarray(triangles,dtype=np.int64)
        edge_a=np.concatenate([tri[:,0],tri[:,1],tri[:,2],tri[:,1],tri[:,2],tri[:,0]])
        edge_b=np.concatenate([tri[:,1],tri[:,2],tri[:,0],tri[:,0],tri[:,1],tri[:,2]])
        for k1 in range(K):
            ba=bi[edge_a,k1]; wa=bw[edge_a,k1]
            for k2 in range(K):
                bb=bi[edge_b,k2]; wb=bw[edge_b,k2]
                m=(wa>.05)&(wb>.05)&(ba!=bb)
                if not m.any(): continue
                a=np.minimum(ba[m],bb[m]); b=np.maximum(ba[m],bb[m]); w=np.minimum(wa[m],wb[m])
                key=a*nb+b; u,inv=np.unique(key,return_inverse=True); s=np.bincount(inv,weights=w)
                for kk,ss in zip(u,s): adj[int(kk)]=adj.get(int(kk),0.)+float(ss)
    G={int(b):[] for b in np.nonzero(ok)[0]}
    for kk,s in adj.items():
        a,b=divmod(kk,nb)
        if s>.5 and a in G and b in G:
            d=float(np.linalg.norm(C[a]-C[b]))+.5
            G[a].append((b,d)); G[b].append((a,d))
    return W,C,ok,G
