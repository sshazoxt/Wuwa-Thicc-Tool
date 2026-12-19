"""Geometry-only Wardrobe session. Never an accepted analysis or engine input."""
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np

from wwmi_ini import FULL_BODY

ROLES = frozenset(('skin', 'garment', 'frozen'))


class GeometryWardrobe:
    def __init__(self, inventory):
        self.inventory = inventory
        self.records = {}
        self.stats = {}
        self.roles = {}
        self.anatomy = set()
        self.hidden = set()
        self.labels = {}
        self.notice = ''
        for i, record in enumerate(inventory.records):
            name = record['name'] or '@unreachable:'+str(i)
            self.records[name] = record
            if name in inventory.faces:
                start, count = inventory.draws[name]
                key = (start, count)
                if key not in self.stats:
                    ids = np.unique(inventory.indices[start:start+count])
                    z = inventory.positions[ids,2]
                    self.stats[key] = (float(z.min()),float(z.max()),len(ids))
        # A separate draft identity tied to the exact displayed geometry and
        # source draw inventory, not a cache schema or accepted anatomy key.
        h = hashlib.sha256()
        h.update(json.dumps(inventory.records, sort_keys=True, ensure_ascii=False).encode('utf-8'))
        h.update(memoryview(np.ascontiguousarray(inventory.positions).reshape(-1)).cast('B'))
        h.update(memoryview(np.ascontiguousarray(inventory.indices)).cast('B'))
        self.fingerprint = h.hexdigest()

    @property
    def counts(self):
        return Counter(r['geometry_status'] for r in self.records.values())

    def editable(self, name):
        return name in self.inventory.faces

    def assign(self, names, role):
        if role not in ROLES: raise ValueError('Unknown manual role')
        for name in names:
            if self.editable(name): self.roles[name] = role

    def include(self, names, enabled):
        for name in names:
            if self.editable(name):
                if enabled: self.anatomy.add(name)
                else: self.anatomy.discard(name)

    def toggle(self, names):
        names = [n for n in names if self.editable(n)]
        if any(n not in self.hidden for n in names): self.hidden.update(names)
        else: self.hidden.difference_update(names)

    def clear(self):
        self.roles.clear(); self.anatomy.clear(); self.labels.clear(); self.hidden.clear()

    def draft(self):
        return {'version':1, 'body_key':self.inventory.body_key, 'fingerprint':self.fingerprint,
                'roles':dict(self.roles), 'anatomy':sorted(self.anatomy), 'labels':dict(self.labels)}

    def restore(self, data):
        if not isinstance(data,dict) or any(data.get(k)!=v for k,v in
            [('version',1),('body_key',self.inventory.body_key),('fingerprint',self.fingerprint)]):
            raise ValueError('Draft does not match the inspected geometry')
        roles, anatomy, labels = data.get('roles'),data.get('anatomy'),data.get('labels')
        if (not isinstance(roles,dict) or not isinstance(anatomy,list) or not isinstance(labels,dict)
                or not all(self.editable(n) and isinstance(r,str) and r in ROLES for n,r in roles.items())
                or not all(isinstance(n,str) and self.editable(n) for n in anatomy)
                or not all(self.editable(n) and isinstance(v,str) for n,v in labels.items())):
            raise ValueError('Invalid geometry draft')
        self.roles=dict(roles); self.anatomy=set(anatomy); self.labels=dict(labels)

    def draft_path(self, cache_root):
        root = str(Path(self.inventory.source).resolve())
        key = hashlib.sha256(root.encode('utf-8')).hexdigest()
        body = hashlib.sha256(self.inventory.body_key.encode('utf-8')).hexdigest()
        return Path(cache_root)/'geometry_drafts'/key/body/'draft.json'

    def save(self, cache_root):
        from cache_storage import atomic_json
        path=self.draft_path(cache_root)
        atomic_json(path,self.draft())
        return path

    def load(self, cache_root):
        path=self.draft_path(cache_root)
        if not path.exists(): return False
        self.restore(json.loads(path.read_text(encoding='utf-8')))
        return True

    def meshes(self, names):
        """Compact local triangles, no UV or Blend reads; all-local merges by
        physical block and avoids repeat ranges. Not a default game assembly.
        Explicit selections keep their draw identity for inspection."""
        names=tuple(names)
        full = FULL_BODY in names
        if full: names=tuple(n for n in self.inventory.draws if n not in self.hidden)
        groups={}; seen=set()
        for n in names:
            if not self.editable(n): continue
            start,count=self.inventory.draws[n]
            if (start,count) in seen: continue
            seen.add((start,count))
            if full:
                block=tuple(self.records[n]['physical_block'])
                key='Physical block '+str(block[0])
            else: key=n
            groups.setdefault(key,[]).append(self.inventory.faces[n].ravel())
        result=[]
        for name,chunks in groups.items():
            ids,local=np.unique(np.concatenate(chunks),return_inverse=True)
            result.append((name,self.inventory.positions[ids],local.reshape(-1,3),ids))
        return result


def open_wardrobe(root, key):
    from wwmi_geometry_inventory import load_geometry_inventory
    return GeometryWardrobe(load_geometry_inventory(root,key,original=False))


def populate_solid(plot, data, *, wire=False, part_actors=None, caption='Local geometry only — not validated anatomy', point_clouds=()):
    """Qt-thread rendering of already compacted geometry. No texture/cache IO."""
    import pyvista as pv
    plot.clear(); plot.set_background('#202733')
    colors=('#b7c9dd','#e6af85','#8dcbb5','#c4a7e7')
    for i,(name,p,t,ids) in enumerate(data):
        faces=np.column_stack((np.full(len(t),3),t)).ravel()
        actor=plot.add_mesh(pv.PolyData(p,faces),render=False,reset_camera=False,
                            color=colors[i%len(colors)],style='wireframe' if wire else 'surface')
        if part_actors is not None: part_actors[actor.GetAddressAsString('')]=(actor,name)
    for name,p in point_clouds:
        actor=plot.add_mesh(pv.PolyData(p),render=False,reset_camera=False,color='#b7c9dd',style='points',point_size=3)
        if part_actors is not None: part_actors[actor.GetAddressAsString('')]=(actor,name)
    plot.add_text(caption,font_size=10)
    plot.add_axes(); plot.view_isometric(render=False); plot.reset_camera(render=False)
