"""113 experimental data model. No INI, analysis, production drafts or cache.
Only Current whole-stream hypotheses from 112; confirmation means inspection
selection, NOT accepted anatomy or a verified export mapping.
"""
from collections import OrderedDict
import json
from pathlib import Path
import threading
import time
import numpy as np
from _physical_mesh_association import inspect, read_array, BudgetError
from _physical_buffer_discovery import enumerate_tree, open_checked, full_digest

ROLES = ('unassigned', 'skin', 'garment', 'frozen')
CACHE_BYTES = 96 * 1024**2
DISPLAY_BYTES = 128 * 1024**2

class Cancelled(Exception):
    pass

def check(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled('Obsolete request')

class Session:
    def __init__(self, root, output):
        self.root=Path(root).resolve(strict=True); self.output=Path(output).resolve()
        self.initial, errors=enumerate_tree(self.root)
        if errors: raise OSError(str(errors))
        self.summary, rows, positions, self.groups, records=inspect(self.root,self.output)
        if not self.summary['verification']['passed']:
            raise ValueError('112 source verification failed')
        self.rows={r['path']:r for r in rows}; self.positions={p['path']:p for p in positions}
        self.records={r['id']:r for r in records}; self.viable={k:r for k,r in self.records.items() if r['mapping']}
        self.confirmed={}; self.assignments={}; self.cache=OrderedDict(); self.cache_bytes=0
        self.cache_hits=0; self.compactions=0; self.lock=threading.RLock()
        self.point_paths={p['path'] for p in positions if p['point_cloud_candidate_only']}
        self._write('113_inventory.json',{'summary':self.summary,'groups':self.groups,'positions':positions,'records':records})
    def _write(self,name,data):
        (self.output/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    def _array(self,path,dtype):
        return read_array(self.root,self.rows[path],self.initial,dtype)
    def _stamp(self,path):
        with open_checked(self.root,path,self.initial[path]['stamp']): pass
    def _sources(self,h):
        r=self.viable[h]; self._stamp(r['position']); self._stamp(r['index']); return r
    def _maps(self,h):
        r=self.viable[h]
        with np.load(self.output/r['mapping'],allow_pickle=False) as f:
            v=f['vertex_island_id']; t=f['triangle_island_id']
        if v.shape!=(r['metrics']['vertices'],) or t.shape!=(r['metrics']['triangles'],):
            raise ValueError('Invalid island mapping shape')
        return v,t
    def islands(self,h):
        self._sources(h); v,t=self._maps(h)
        ids,counts=np.unique(v[v>=0],return_counts=True)
        fs,fc=np.unique(t[t>=0],return_counts=True)
        if not np.array_equal(ids,fs): raise ValueError('Island mapping mismatch')
        return [(int(i),int(n),int(c)) for i,n,c in zip(ids,counts,fc)]
    def confirm(self,h):
        r=self._sources(h); index=r['index']
        with self.lock:
            old=self.confirmed.get(index)
            if old and old!=h and any(k[0]==old for k in self.assignments):
                raise ValueError('Clear old assignments explicitly before switching hypothesis')
            self.confirmed[index]=h
    def clear(self,h):
        with self.lock:
            self.assignments={k:v for k,v in self.assignments.items() if k[0]!=h}
    def assign(self,h,islands,role=None,anatomy=None):
        r=self._sources(h)
        if self.confirmed.get(r['index'])!=h: raise ValueError('Explicitly confirm inspection hypothesis first')
        if role is not None and role not in ROLES: raise ValueError('Unknown role')
        if anatomy is not None and type(anatomy) is not bool: raise ValueError('Invalid Anatomy value')
        # None denotes the whole hypothesis; expand only on an explicit assignment.
        all_ids={i for i,_,_ in self.islands(h)}; ids=all_ids if islands is None else set(islands)
        if not ids or not ids<=all_ids: raise ValueError('Unknown/empty island selection')
        with self.lock:
            for i in ids:
                key=(h,i); a=self.assignments.get(key,('unassigned',False))
                val=(a[0] if role is None else role,a[1] if anatomy is None else anatomy)
                if val==('unassigned',False): self.assignments.pop(key,None)
                else: self.assignments[key]=val
    def _cache_get(self,key):
        with self.lock:
            if key not in self.cache:return None
            self.cache_hits+=1; self.cache.move_to_end(key); return self.cache[key][0]
    def _cache_put(self,key,data):
        n=sum(a.nbytes for a in data if isinstance(a,np.ndarray))
        with self.lock:
            self.compactions+=1
            if n<=CACHE_BYTES:
                if key in self.cache: self.cache_bytes-=self.cache.pop(key)[1]
                while self.cache and self.cache_bytes+n>CACHE_BYTES:
                    self.cache_bytes-=self.cache.popitem(last=False)[1][1]
                self.cache[key]=(data,n); self.cache_bytes+=n
        return data
    def mesh(self,h,islands=None,cancel=None):
        check(cancel); r=self._sources(h)
        subset=None if islands is None else tuple(sorted(set(islands)))
        key=(h,subset); cached=self._cache_get(key)
        if cached is not None: check(cancel); return cached
        vmap,fmap=self._maps(h); check(cancel)
        mask=fmap>=0 if subset is None else np.isin(fmap,subset)
        if not mask.any() or (subset is not None and set(np.unique(fmap[mask]))!=set(subset)):
            raise ValueError('Unknown/empty island selection')
        p=self._array(r['position'],'<f4').reshape(-1,3)
        t=self._array(r['index'],'<u2' if r['index_width_bytes']==2 else '<u4').reshape(-1,3)
        check(cancel); faces=t[mask]; ids,inv=np.unique(faces,return_inverse=True)
        inv=inv.reshape(-1,3).astype(np.int32)
        if ids.max()>=len(p) or not np.isfinite(p[ids]).all() or not np.array_equal(ids[inv],faces):
            raise ValueError('Invalid physical mapping')
        if not np.all(vmap[faces]==fmap[mask,None]): raise ValueError('Island mapping inconsistent with source')
        data=(p[ids],inv,ids,np.flatnonzero(mask))
        for a in data:a.flags.writeable=False
        check(cancel); return self._cache_put(key,data)
    def cloud(self,path,cancel=None):
        if path not in self.point_paths: raise ValueError('Not an XYZ cloud candidate')
        check(cancel); self._stamp(path); key=('cloud',path); old=self._cache_get(key)
        if old is not None:return old
        p=self._array(path,'<f4').reshape(-1,3)
        if not np.isfinite(p).all():raise ValueError('Non-finite points')
        check(cancel); return self._cache_put(key,(p,))
    def render_data(self,requests,cancel=None):
        result=[]; total=0
        for kind,key,subset in requests:
            check(cancel)
            d=self.mesh(key,subset,cancel) if kind=='mesh' else self.cloud(key,cancel)
            total+=sum(a.nbytes for a in d)
            if total>DISPLAY_BYTES: raise BudgetError('Display array budget; select fewer meshes/islands')
            result.append((kind,key,d))
        check(cancel); return result
    def conflicts(self):
        # Physical vertex overlap, never inferred from equal XYZ or content hash.
        # A draft with conflicts is inspectable but explicitly not transferable.
        masks={}; conflicts=[]
        with self.lock: assignments=dict(self.assignments)
        for h in sorted({k[0] for k in assignments}):
            r=self._sources(h); v,_=self._maps(h); path=r['position']
            # code per role and Anatomy, zero means no assignment.
            # Group per decision and use vectorized masks, not per-island scans.
            a=masks.setdefault(path,np.zeros(len(v),dtype=np.uint8))
            if len(a)!=len(v): raise ValueError('Conflicting physical vertex space')
            choices={}
            for (key,i),value in assignments.items():
                if key==h: choices.setdefault(value,[]).append(i)
            for value,islands in choices.items():
                selected=np.isin(v,islands); code=1+2*ROLES.index(value[0])+int(value[1])
                bad=selected&(a!=0)&(a!=code)
                if bad.any(): conflicts.append({'position':path,'hypothesis':h,'conflicting_vertices':int(bad.sum())})
                a[selected&(a==0)]=code
        return conflicts
    def verify(self):
        after,errors=enumerate_tree(self.root)
        changed={p for p in self.initial.keys()|after.keys() if self.initial.get(p)!=after.get(p)}; count=0
        for path,row in self.rows.items():
            if not row['sha256']:continue
            try:
                with open_checked(self.root,path,self.initial[path]['stamp']) as f:digest,_=full_digest(f,self.initial[path]['stamp'])
                if digest!=row['sha256']:changed.add(path)
                else:count+=1
            except (OSError,KeyError) as e:changed.add(path); errors.append({'path':path,'error':str(e)})
        return {'passed':not changed and not errors,'hash_verified_files':count,'changed_paths':sorted(changed),'errors':errors}
    def save(self):
        verification=self.verify(); conflicts=self.conflicts() if verification['passed'] else []
        with self.lock:
            draft={'source':str(self.root),'source_state':'Current','inspection_only':True,'anatomy_published':False,
                   'transferable_to_production':False,'verification':verification,'conflicts':conflicts,
                   'confirmed':[self.viable[h] for h in self.confirmed.values()],
                   'assignments':[{'hypothesis':h,'island_id':i,'role':v[0],'anatomy':v[1]} for (h,i),v in sorted(self.assignments.items())]}
        self._write('113_manual_draft.json',draft); return draft

    def restore(self,path):
        # Exact experimental identity only. No migration, production role writes,
        # or automatic rebinding by name. Validate everything before replacing.
        draft=json.loads(Path(path).read_text(encoding='utf-8'))
        if not draft.get('inspection_only') or draft.get('anatomy_published') or not draft.get('verification',{}).get('passed'):
            raise ValueError('Not a verified experimental draft')
        if Path(draft['source']).resolve()!=self.root or draft.get('source_state')!='Current':
            raise ValueError('Draft belongs to a different source/state')
        if not self.verify()['passed']:raise ValueError('Source changed')
        confirmed={}; assignments={}; valid={}
        for old in draft['confirmed']:
            h=old['id']; r=self._sources(h)
            for k in ('position','index','position_sha256','index_sha256','index_width_bytes','position_stride_bytes','position_offset_bytes','index_offset_bytes','base_vertex'):
                if old[k]!=r[k]:raise ValueError('Draft physical identity mismatch')
            if r['index'] in confirmed:raise ValueError('Multiple choices for one index')
            confirmed[r['index']]=h;valid[h]={i for i,_,_ in self.islands(h)}
        for a in draft['assignments']:
            h=a['hypothesis'];i=a['island_id'];role=a['role'];anatomy=a['anatomy']
            if h not in valid or type(i) is not int or i not in valid[h] or role not in ROLES or type(anatomy) is not bool or (h,i) in assignments:
                raise ValueError('Invalid or duplicate draft assignment')
            assignments[h,i]=(role,anatomy)
        with self.lock:self.confirmed=confirmed;self.assignments=assignments
        return len(assignments)
