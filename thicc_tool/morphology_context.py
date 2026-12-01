"""049D: persistent numerical anatomy, not a cache of deformed positions.

Only trusted local, versioned NPZ data (no pickle). The JSON manifest is the
commit record. A missing, corrupt or incompatible sidecar is a cache MISS.
Private experiments never publish to the production cache.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import zipfile
import numpy as np
import cache_storage as storage

SCHEMA = 2
FIELD = 'morphology_context'
# These are the exact configuration inputs consumed before field calibration
# in 049C run() and virtual_subparts.plan(). Unknown future dependencies must
# be added here when the anatomical preparation pipeline changes.
ANATOMICAL_SETTINGS = ('skin', 'freeze', 'move', 'anatomy', 'virtual_subparts', 'landmarks')
REGIONS = ('head', 'torso', 'arm_l', 'arm_r', 'leg_l', 'leg_r')


def key(mod, ini, cfg, options=None):
    from detection_cache import hashes
    return dict(schema=SCHEMA, **hashes(mod, ini, options),
                settings_hash=hashlib.sha256(json.dumps(
                    {k:cfg.get(k, {} if k in ('virtual_subparts','landmarks') else []) for k in ANATOMICAL_SETTINGS},
                    sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest())


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _seal(meta):
    return hashlib.sha256(_canonical({k:v for k,v in meta.items() if k!='integrity'})).hexdigest()


def _pack(d):
    # Fixed explicit inventory. Never serialize arbitrary objects/locals.
    names=list(d['DRAWS'])
    arrays={f'face_{i}':np.asarray(d['tris'](n), dtype=np.int64) for i,n in enumerate(names)}
    for n in ('skin_v','skin_core','skin_tri','armw'):
        arrays[n]=np.asarray(d[n])
    if d['rw'] is not None:
        arrays.update({f'rw_{n}':np.asarray(d['rw'][n]) for n in REGIONS})
    meta=dict(names=names, draws={n:list(d['DRAWS'][n]) for n in names},
              child_parent=d['child_parent'], skin=list(d['SKIN']), garments=list(d['GARMENTS']),
              frozen=sorted(d['freeze']), auto_frozen=list(d['auto_frozen']),
              morphology_refs=list(d['morphology_refs']), reference=d['reference'],
              height=float(d['H']), landmarks=d['L'], natural=d['natural'],
              arm_note=d['arm_note'], stickman=d['rw'] is not None,
              anatomy_names=list(d['anatomy_names']),
              effective_anatomy=d['cfg']['anatomy'], virtual_subparts=d['cfg']['virtual_subparts'],
              central_bone_graph=getattr(d.get('context'), 'blend_bone_graph', {}),
              vertices=int(d['N']))
    # Convert NumPy scalar metadata consistently with the existing JSON cache.
    from detection_cache import plain
    return plain(meta), arrays


def _indices(a, N, width=None):
    if a.dtype.kind not in 'iu' or (a.ndim!=1 if width is None else a.ndim!=2 or a.shape[1]!=width):
        raise ValueError('Invalid context index layout')
    if a.size and (a.min()<0 or a.max()>=N):
        raise ValueError('Context index out of bounds')
    return a


def _weights(a,N):
    if a.shape!=(N,) or a.dtype.kind!='f' or not np.isfinite(a).all():
        raise ValueError('Invalid context weights')
    return a


def _unpack(meta, z, N):
    if meta['vertices']!=N or not isinstance(meta['names'],list) or len(set(meta['names']))!=len(meta['names']):
        raise ValueError('Invalid context inventory')
    names=meta['names']; known=set(names)
    if set(meta['draws'])!=known or set(meta['child_parent'])!=known:
        raise ValueError('Context draws do not match')
    for group in ('skin','garments','frozen','auto_frozen','morphology_refs','anatomy_names'):
        if not set(meta[group])<=known: raise ValueError('Unknown context part: '+group)
    if set(meta['skin'])|set(meta['garments'])|set(meta['frozen'])!=known or sum(len(set(meta[g])) for g in ('skin','garments','frozen'))!=len(known):
        raise ValueError('Invalid context roles')
    for group in ('active','uncertain'):
        if not set(meta['reference'].get(group,[]))<=known: raise ValueError('Invalid active reference')
    for label in ('landmarks','natural'):
        if not all(np.isfinite(float(v)) for v in meta[label].values()): raise ValueError('Invalid landmarks')
    if not np.isfinite(meta['height']) or meta['height']<=0: raise ValueError('Invalid height')
    faces={n:_indices(z[f'face_{i}'],N,3) for i,n in enumerate(names)}
    if not isinstance(meta.get('central_bone_graph'),dict): raise ValueError('Missing central bone graph')
    out=dict(meta,faces=faces)
    out.update({n:_indices(z[n],N,3 if n=='skin_tri' else None) for n in ('skin_v','skin_core','skin_tri')})
    out['armw']=_weights(z['armw'],N)
    out['rw']={n:_weights(z[f'rw_{n}'],N) for n in REGIONS} if meta['stickman'] else None
    return out


def _manifest(directory):
    meta=storage.read_json(directory/'cache.json',{}).get(FIELD)
    if not isinstance(meta,dict) or meta.get('schema')!=SCHEMA or meta.get('integrity')!=_seal(meta): return None
    if meta.get('file')!='context/anatomy.npz': return None
    return meta


def load(owner, expected, N):
    if storage.is_private(owner): return None
    started=time.perf_counter()
    directory=storage.mod_cache_dir(owner)
    try:
        with storage.lock(directory/'.mod.lock'):
            meta=_manifest(directory)
            if meta is None or meta.get('key')!=expected:
                print('[Context 049D] MISS: missing or changed anatomy/geometry/version',flush=True); return None
            path=directory/meta['file']
            if not path.is_file() or path.stat().st_size!=meta['size'] or storage.sha256(path)!=meta['sha256']:
                raise ValueError('Context sidecar checksum mismatch')
            with np.load(path,allow_pickle=False) as z:
                data=_unpack(meta['data'],z,N)
        print('[Context 049D] HIT: anatomy, Stickman and measurements restored | %.3fs'%(time.perf_counter()-started),flush=True)
        return data
    except (OSError, ValueError, TypeError, KeyError, EOFError, RuntimeError, zipfile.BadZipFile) as exc:
        print('[Context 049D] MISS: '+str(exc),flush=True); return None


def save(mod, expected, d):
    if storage.is_private(mod): return False
    started=time.perf_counter(); directory=storage.mod_cache_dir(mod)
    tmp=None
    try:
        meta, arrays=_pack(d)
        # Verify before publication, including valid index ranges and finite weights.
        _unpack(meta,arrays,d['N'])
        from source_versions import assert_unchanged
        version=assert_unchanged()
        # Use the pre-analysis normalized config, not the mutated effective one.
        if key(mod,d['ini'],d['context_input_cfg'],d['options'])!=expected:
            print('[Context 049D] Inputs changed; context not saved.',flush=True); return False
        with storage.lock(directory/'.mod.lock'):
            path=directory/'context'/'anatomy.npz'
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.anatomy-',suffix='.tmp',delete=False) as f:
                tmp=Path(f.name); np.savez(f,**arrays); f.flush(); os.fsync(f.fileno())
            record=dict(schema=SCHEMA,key=expected,source_application_hash=version['application_hash'],file='context/anatomy.npz',size=tmp.stat().st_size,
                        sha256=storage.sha256(tmp),created_at=storage.now(),data=meta)
            record['integrity']=_seal(record)
            index=storage.read_json(directory/'cache.json',{}); index[FIELD]=record
            # A newly published anatomy invalidates any derived leg-frame cache.
            index.pop('morphology_frame',None)
            os.replace(tmp,path)
            storage.atomic_json(directory/'cache.json',index)
        print('[Context 049D] Saved anatomical context | %.3fs | %.2f MB'%(time.perf_counter()-started,record['size']/1e6),flush=True)
        return True
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, zipfile.BadZipFile) as exc:
        print('[Context 049D] Not saved: '+str(exc),flush=True); return False
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)


def invalidate(mod):
    """Remove only derived context, not settings, original backups or history."""
    if storage.is_private(mod): return
    directory=storage.mod_cache_dir(mod)
    with storage.lock(directory/'.mod.lock'):
        path=directory/'cache.json'; index=storage.read_json(path,{})
        if FIELD in index or 'morphology_frame' in index:
            index.pop(FIELD,None); index.pop('morphology_frame',None); storage.atomic_json(path,index)
        for filename in ('anatomy.npz','frame.npz'):
            (directory/'context'/filename).unlink(missing_ok=True)
    print('[Context 049D] Invalidated by accepted Force Analyze.',flush=True)


def viewer_faces(mod, ini, names, N):
    """Reuse only cached leaf memberships whose geometry/version still match.
    A missing leaf is intentionally left for the viewer's exact welded fallback.
    """
    if storage.is_private(mod) or not names: return {}
    from detection_cache import hashes
    expected=hashes(mod,ini)
    directory=storage.mod_cache_dir(mod)
    try:
        with storage.lock(directory/'.mod.lock'):
            meta=_manifest(directory)
            if meta is None or any(meta['key'].get(k)!=expected[k] for k in ('mesh_hash','analysis_hash')): return {}
            data=meta['data']
            if data['vertices']!=N: return {}
            path=directory/meta['file']
            if path.stat().st_size!=meta['size'] or storage.sha256(path)!=meta['sha256']: return {}
            positions={n:i for i,n in enumerate(data['names'])}
            with np.load(path,allow_pickle=False) as z:
                return {n:_indices(z[f'face_{positions[n]}'],N,3) for n in names if n in positions}
    except (OSError, ValueError, TypeError, KeyError, EOFError, RuntimeError, zipfile.BadZipFile): return {}


def _frame_arrays(axis, roots, virtual):
    arrays={}; groups={}
    for label, value, width in (('axis',axis,3),('roots',roots,2),('virtual',virtual,2)):
        if value is None:
            groups[label]=None; continue
        groups[label]=list(value)
        for sign, parts in value.items():
            if sign not in (-1,1) or len(parts)!=width: raise ValueError('Invalid frame group')
            for i,part in enumerate(parts): arrays[f'{label}_{sign}_{i}']=np.asarray(part)
    return groups, arrays


def _read_frame(groups, z):
    out={}
    for label,width in (('axis',3),('roots',2),('virtual',2)):
        signs=groups[label]
        if signs is None:
            if label=='axis': raise ValueError('Missing leg axes')
            out[label]=None; continue
        if len(signs)!=len(set(signs)) or not set(signs)<={-1,1} or (label=='axis' and set(signs)!={-1,1}):
            raise ValueError('Invalid frame sides')
        out[label]={}
        for sign in signs:
            parts=tuple(z[f'{label}_{sign}_{i}'] for i in range(width))
            if any(a.ndim!=1 or a.dtype.kind!='f' or not len(a) or not np.isfinite(a).all() or len(a)!=len(parts[0]) for a in parts):
                raise ValueError('Invalid frame arrays')
            if not np.all(np.diff(parts[0])>0): raise ValueError('Invalid frame coordinates')
            out[label][sign]=parts
    return out


def _frame_parent(directory, expected):
    parent=_manifest(directory)
    return parent if parent is not None and parent.get('key')==expected else None


def load_frame(owner, expected):
    if storage.is_private(owner): return None
    directory=storage.mod_cache_dir(owner)
    started=time.perf_counter()
    try:
        with storage.lock(directory/'.mod.lock'):
            parent=_frame_parent(directory,expected)
            if parent is None: return None
            m=storage.read_json(directory/'cache.json',{}).get('morphology_frame')
            if not isinstance(m,dict) or m.get('integrity')!=_seal(m) or m.get('key')!=expected or m.get('parent_sha256')!=parent['sha256'] or m.get('file')!='context/frame.npz': return None
            path=directory/m['file']
            if path.stat().st_size!=m['size'] or storage.sha256(path)!=m['sha256']: raise ValueError('Frame checksum mismatch')
            with np.load(path,allow_pickle=False) as z: result=_read_frame(m['groups'],z)
        print('[Context 049D] Frame HIT: leg axes and angular roots | %.3fs'%(time.perf_counter()-started),flush=True)
        return result
    except (OSError,ValueError,TypeError,KeyError,EOFError,RuntimeError,zipfile.BadZipFile) as exc:
        print('[Context 049D] Frame MISS:',exc,flush=True); return None


def save_frame(mod, expected, axis, roots, virtual):
    if storage.is_private(mod): return False
    directory=storage.mod_cache_dir(mod); tmp=None
    try:
        groups,arrays=_frame_arrays(axis,roots,virtual)
        _read_frame(groups,arrays)
        from source_versions import assert_unchanged
        version=assert_unchanged()
        with storage.lock(directory/'.mod.lock'):
            parent=_frame_parent(directory,expected)
            if parent is None: return False
            path=directory/'context'/'frame.npz'
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.frame-',suffix='.tmp',delete=False) as f:
                tmp=Path(f.name); np.savez(f,**arrays); f.flush(); os.fsync(f.fileno())
            record=dict(schema=SCHEMA,key=expected,source_application_hash=version['application_hash'],parent_sha256=parent['sha256'],file='context/frame.npz',
                        groups=groups,sha256=storage.sha256(tmp),size=tmp.stat().st_size,created_at=storage.now())
            record['integrity']=_seal(record)
            index=storage.read_json(directory/'cache.json',{}); index['morphology_frame']=record
            os.replace(tmp,path); storage.atomic_json(directory/'cache.json',index)
        print('[Context 049D] Saved leg axes and angular roots.',flush=True); return True
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,zipfile.BadZipFile) as exc:
        print('[Context 049D] Frame not saved:',exc,flush=True); return False
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)
