"""02L-A: in-memory, read-only physical inventory for progressive Wardrobe.

No INI, bone, accepted context, GUI, persistent cache or writable destination.
Hypotheses describe whole streams, never a confirmed game assembly or roles.
"""
from copy import deepcopy
from pathlib import Path
from dataclasses import dataclass

import numpy as np

from physical_buffer_discovery import open_checked
from physical_mesh_association import scan, read_array, topology, BudgetError

# Retention budget for island maps only, not a process RSS guarantee.
MAPPING_BUDGET = 128 * 1024**2


@dataclass(frozen=True)
class PhysicalMesh:
    positions: np.ndarray
    triangles: np.ndarray
    vertex_indices: np.ndarray
    triangle_indices: np.ndarray


class PhysicalInventory:
    """One Current snapshot for a selected source, no implicit persistence.

    The snapshot rejects stale source reads. Missing/ambiguous associations
    remain evidence, never an automatically chosen body or mesh assignment.
    """
    def __init__(self, root):
        self._root = Path(root).resolve(strict=True)
        maps = {}
        retained = 0

        def store(rid, number, pair):
            nonlocal retained
            size = sum(a.nbytes for a in pair)
            if retained + size <= MAPPING_BUDGET:
                for a in pair:
                    a.flags.writeable = False
                maps[rid] = pair
                retained += size
            # Map ID is physical hypothesis ID, not a file or accepted identity.
            # Maps beyond the retention limit can be recomputed on demand.
            return rid, size

        summary, resources, positions, groups, records, entries = scan(self._root, store)
        if not summary['verification']['passed']:
            raise ValueError('Physical inventory incomplete or source changed: '+str(summary['verification']['errors'][:3]))
        summary['mapping_storage'] = 'memory_or_recomputed_on_demand'
        summary['retained_mapping_bytes'] = retained
        summary['retained_mappings'] = len(maps)
        summary['mapping_count'] = summary.pop('mapping_files')
        self._summary = summary
        self._resources = {r['path']:r for r in resources}
        self._positions = {p['path']:p for p in positions}
        self._groups = groups
        self._records = {r['id']:r for r in records}
        self._entries = entries
        self._maps = maps

    @property
    def source(self): return str(self._root)

    @property
    def summary(self): return deepcopy(self._summary)

    @property
    def resources(self): return deepcopy(list(self._resources.values()))

    @property
    def positions(self): return deepcopy(list(self._positions.values()))

    @property
    def groups(self): return deepcopy(self._groups)

    @property
    def records(self): return deepcopy(list(self._records.values()))

    def local_manifest(self):
        """Copy of the already scanned manifest; no second directory walk."""
        return deepcopy(self._entries)

    def range_island_links(self, hypothesis, spans):
        """Map many aligned base-zero authored ranges in one membership read."""
        r = self._record(hypothesis)
        _, t = self._membership(r)
        links = []
        for start, count in spans:
            if start < 0 or count <= 0 or start + count > len(t):
                raise ValueError('Authored range outside physical membership')
            subset = t[start:start+count]
            ids, counts = np.unique(subset[subset>=0], return_counts=True)
            links.append({'hypothesis':hypothesis, 'islands':[{'id':int(i),'triangles_in_draw':int(n)} for i,n in zip(ids,counts)],
                          'unmapped_triangles':int(np.count_nonzero(subset<0)), 'physical_triangle_start':start,'physical_triangle_count':count})
        return links

    def _record(self, hypothesis):
        r = self._records.get(hypothesis)
        if r is None or r['result'] != 'viable_hypothesis' or not r['mapping']:
            raise ValueError('Not a viable physical hypothesis')
        for rel in (r['position'],r['index']):
            with open_checked(self._root,rel,self._entries[rel]['stamp']):
                pass
        return r

    def _array(self, rel, dtype):
        return read_array(self._root,self._resources[rel],self._entries,dtype)

    def _streams(self, r):
        p = self._array(r['position'],'<f4').reshape(-1,3)
        i = self._array(r['index'],'<u2' if r['index_width_bytes']==2 else '<u4')
        return p,i

    def _membership(self, r, streams=None):
        pair = self._maps.get(r['id'])
        if pair is None:
            p,i = self._streams(r) if streams is None else streams
            status,metrics,pair = topology(p,i)
            if status != 'viable_hypothesis' or pair is None or metrics != r['metrics']:
                raise ValueError('Physical membership no longer matches inventory')
        v,t = pair
        if v.shape != (r['metrics']['vertices'],) or t.shape != (r['metrics']['triangles'],):
            raise ValueError('Invalid physical membership shape')
        return v,t

    def islands(self, hypothesis):
        r = self._record(hypothesis)
        v,t = self._membership(r)
        ids,counts = np.unique(v[v>=0],return_counts=True)
        fs,fc = np.unique(t[t>=0],return_counts=True)
        if not np.array_equal(ids,fs):
            raise ValueError('Invalid physical membership')
        return [(int(i),int(n),int(c)) for i,n,c in zip(ids,counts,fc)]

    def mesh(self, hypothesis, islands=None):
        """Compact nondegenerate faces, preserving physical vertex/face indices.

        Explicit hypothesis selection is inspection only; no confirmation or
        assignment to a role is required. No arbitrary alternative is chosen.
        """
        r = self._record(hypothesis)
        p,i = self._streams(r)
        v,t = self._membership(r,(p,i))
        subset = None if islands is None else set(islands)
        if subset is not None and (not subset or any(type(x) is not int for x in subset)):
            raise ValueError('Invalid island selection')
        mask = t>=0 if subset is None else np.isin(t,list(subset))
        if not mask.any() or (subset is not None and set(np.unique(t[mask])) != subset):
            raise ValueError('Unknown/empty island selection')
        faces = i.reshape(-1,3)[mask]
        ids,inv = np.unique(faces,return_inverse=True)
        inv = inv.reshape(-1,3).astype(np.int32)
        if ids.max()>=len(p) or not np.isfinite(p[ids]).all() or not np.array_equal(ids[inv],faces):
            raise ValueError('Invalid compact physical mapping')
        if not np.all(v[faces]==t[mask,None]):
            raise ValueError('Membership inconsistent with physical indices')
        # Recheck both files after reading, before returning a scene payload.
        self._record(hypothesis)
        data = (p[ids],inv,ids,np.flatnonzero(mask))
        for a in data: a.flags.writeable = False
        return PhysicalMesh(*data)

    def cloud(self, path):
        """Unpaired XYZ evidence, explicitly not a confirmed mesh."""
        if not self._positions.get(path,{}).get('point_cloud_candidate_only'):
            raise ValueError('Not an unpaired XYZ candidate')
        p = self._array(path,'<f4').reshape(-1,3)
        if not np.isfinite(p).all():
            raise ValueError('Nonfinite XYZ candidate')
        return p


def load_physical_inventory(root):
    """Entry point for Detection's physical inspection stage (before INI)."""
    return PhysicalInventory(root)
