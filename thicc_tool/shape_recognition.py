"""Experimental read-only shape inventory. No sculpt or INI writes."""
import argparse, hashlib, json, time
from pathlib import Path
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from cache_storage import read_section, write_section
VERSION=3

def section_signature(tt, zz, h):
    # Intersect triangles with a plane; preserve separate contours and open curves.
    pts=np.zeros((len(tt),3,2)); counts=np.zeros(len(tt),int)
    for u,v in ((0,1),(1,2),(2,0)):
        aa,bb=tt[:,u],tt[:,v]; ix=np.flatnonzero((aa[:,2]<zz)!=(bb[:,2]<zz))
        a,b=aa[ix],bb[ix]; pts[ix,counts[ix]]=a[:,:2]+((zz-a[:,2])/(b[:,2]-a[:,2]))[:,None]*(b[:,:2]-a[:,:2]); counts[ix]+=1
    seg=pts[counts==2,:2]; length=np.linalg.norm(seg[:,1]-seg[:,0],axis=1); seg=seg[length>h*1e-8]; length=length[length>h*1e-8]
    if not len(seg): return None
    xy=seg.reshape(-1,2); _,inv=np.unique(np.round(xy/h,5),axis=0,return_inverse=True); edges=inv.reshape(-1,2)
    n=int(inv.max())+1; k,labels=connected_components(coo_matrix((np.ones(len(edges)),(edges[:,0],edges[:,1])),shape=(n,n)).tocsr(),directed=False)
    degree=np.bincount(inv,minlength=n); contours=[]
    for j in range(k):
        sel=labels[edges[:,0]]==j; v=seg[sel]; w=length[sel]; center=np.average(v.mean(1),axis=0,weights=w); widths=np.ptp(v.reshape(-1,2),axis=0)
        closed=bool(np.all(degree[labels==j]==2)); contours.append(dict(center=(center/h).tolist(),width=(widths/h).tolist(),length=float(w.sum()/h),closed=closed))
    contours.sort(key=lambda c:c['length'],reverse=True)
    center=np.average(seg.mean(1),axis=0,weights=length)
    return dict(z=float(zz/h),center=(center/h).tolist(),width=(np.ptp(xy,axis=0)/h).tolist(),length=float(length.sum()/h),contours=contours[:8],count=k)

def describe(p,t,h):
    ids, inv=np.unique(t,return_inverse=True); q=p[ids]; inv=inv.reshape(-1,3)
    # Weld duplicate seam positions for analysis only, never edit the source.
    _, w=np.unique(np.round(q/max(h,1e-9),5),axis=0,return_inverse=True)
    a=w[inv]; x=a.ravel(); y=a[:,[1,2,0]].ravel()
    k,l=connected_components(coo_matrix((np.ones(len(x),dtype=np.uint8),(x,y)),shape=(int(w.max())+1,)*2).tocsr(),directed=False)
    tri=q[inv]; area=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)/2
    areas=np.bincount(l[a[:,0]],weights=area,minlength=k); total=max(float(areas.sum()),1e-12)
    islands=[]
    for j in np.argsort(areas)[::-1][:12]:
        mask=l[w]==j; r=q[mask]; z=r[:,2]; ext=np.ptp(r,axis=0); frac=float(areas[j]/total)
        # Area-weighted faces give a less tessellation-dependent PCA.
        f=l[a[:,0]]==j; centers=tri[f].mean(1); weights=area[f]; mu=np.average(centers,axis=0,weights=weights) if weights.sum()>0 else centers.mean(0)
        d=centers-mu; cov=(d*weights[:,None]).T@d/max(float(weights.sum()),1e-12); eig=np.maximum(np.linalg.eigvalsh(cov)[::-1],0)
        # Occupied cross section proxy from actual triangle/plane intersections.
        sections=[]; tt=tri[f]; low=tt[:,:,2].min(1); high=tt[:,:,2].max(1)
        signatures=[]
        for zz in np.linspace(float(z.min()),float(z.max()),18)[1:-1]:
            sig=section_signature(tt[(low<zz)&(high>=zz)],zz,h)
            if sig is None: continue
            signatures.append(sig); sections.append([sig['z'],*sig['width'],*sig['center']])
        widths=np.array([v['width'] for v in signatures]); centers=np.array([v['center'] for v in signatures]); zs=np.array([v['z'] for v in signatures]); span=max(ext[2]/h,1e-9)
        morph=dict(samples=len(signatures),drift=float(np.linalg.norm(np.diff(centers,axis=0),axis=1).sum()/span) if len(centers)>1 else None, width_ratio=float(np.median(widths[:,0])/max(np.median(widths[:,1]),1e-9)) if len(widths) else None, bilateral=float(np.mean([any(c['center'][0]<-.01 for c in v['contours']) and any(c['center'][0]>.01 for c in v['contours']) for v in signatures])) if signatures else None)
        islands.append(dict(area_fraction=frac,extent=(ext/h).tolist(),low=(r.min(0)/h).tolist(),high=(r.max(0)/h).tolist(),pca=(eig/max(float(eig.sum()),1e-12)).tolist(),sections=sections,signatures=signatures,morph=morph))
    # Conservative shape candidates, not semantic skin classification.
    lower=[i for i in islands if i['extent'][2]>.25 and i['low'][2]<.36 and i['high'][2]>.35 and i['area_fraction']>.12 and .035<i['extent'][0]<.60 and .025<i['extent'][1]<.45 and abs((i['low'][1]+i['high'][1])/2)<.18]
    if lower: label='candidato volumen inferior'
    elif islands[0]['area_fraction']<.25 and k>12: label='fragmentado: revisar accesorios'
    else: label='indeterminado'
    return dict(vertices=len(ids),islands=int(k),surface=float(total),dominant=float(areas.max()/total),label=label,profiles=islands)

def analyze(mod,refresh=False):
    import thicc_edit as engine
    from source_versions import session, assert_unchanged
    from cache_storage import is_private
    source=session(publish=not is_private(mod))
    mod=Path(mod); m=mod/'Meshes'; pos=m/'Position.buf.orig'; pos=pos if pos.exists() else m/'Position.buf'; ind=m/'Index.buf'; ini=Path(engine.find_ini(str(mod)))
    draws=engine.parse_draws(str(ini)); key=hashlib.sha256((str(VERSION)+source['detection_hash']).encode())
    for file in (pos,ind,ini): key.update(file.read_bytes())
    fingerprint=key.hexdigest(); cache='thicc_shape_cache.json'; start=time.perf_counter()
    if not refresh and not __import__('detection_cache').FORCE:
        try:
            data=read_section(mod,cache,{})
            if data['fingerprint']==fingerprint: return data,True,time.perf_counter()-start
        except (ValueError,OSError,KeyError): pass
    p=np.fromfile(pos,np.float32).reshape(-1,3).astype(float); idx=np.fromfile(ind,np.uint32); h=float(np.ptp(p[:,2])); data=dict(fingerprint=fingerprint,version=VERSION,parts={})
    if not np.isfinite(h) or h<=0: raise ValueError('Altura geometrica invalida')
    for n,(s,c) in draws.items():
        if s+c>len(idx) or c%3 or np.any(idx[s:s+c]>=len(p)): raise ValueError('Indices invalidos: '+n)
        data['parts'][n]=describe(p,idx[s:s+c].reshape(-1,3),h)
    assert_unchanged()
    data['source_application_hash']=source['application_hash']
    write_section(mod,cache,data)
    return data,False,time.perf_counter()-start

def report(mod,refresh=False):
    d,hit,elapsed=analyze(mod,refresh)
    print('\n===== SHAPE RECOGNITION (experimental; no cambia roles) =====')
    print('cache: %s | %.3f s'%('hit' if hit else 'new',elapsed))
    for n,v in d['parts'].items(): print('%s | verts %d | islas %d | dominante %.1f%% | %s'%(n,v['vertices'],v['islands'],100*v['dominant'],v['label']))
    print('--- MORPHOLOGICAL SIGNATURES (diagnostic; normalized by full mesh extent) ---')
    for n,v in d['parts'].items():
        for j,i in enumerate(v['profiles'][:3]):
            m=i['morph']; fmt=lambda x:'n/a' if x is None else '%.2f'%x
            print('%s | island %d | area %.1f%% | height %.3f | sections %d | drift %s | width/depth %s | bilateral %s'%(n,j+1,100*i['area_fraction'],i['extent'][2],m['samples'],fmt(m['drift']),fmt(m['width_ratio']),fmt(m['bilateral'])))
    return d
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('mod'); parser.add_argument('--refresh',action='store_true'); args=parser.parse_args(); report(args.mod,args.refresh)
