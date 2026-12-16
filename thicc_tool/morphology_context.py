"""049D/059: persistent numerical anatomy, not a cache of deformed positions.

Only trusted local, versioned NPZ data (no pickle). The JSON manifest is the
commit record. A missing, corrupt or incompatible sidecar is a cache MISS.
Private experiments never publish to the production cache.
059 stores only the regional weights and validated axis used by production.
"""
import hashlib
import re
import copy
import json
from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import tempfile
import time
import zipfile
import numpy as np
import cache_storage as storage

SCHEMA = 3
FIELD = 'morphology_context'
# These are the exact configuration inputs consumed before field calibration
# in 049C run() and virtual_subparts.plan(). Unknown future dependencies must
# be added here when the anatomical preparation pipeline changes.
from context_config import ANATOMICAL_SETTINGS
REGIONS = ('head', 'torso', 'arm_l', 'arm_r', 'leg_l', 'leg_r')
PRODUCTION_REGIONS = ('torso', 'leg_l', 'leg_r')

# A trusted canonical adapter may borrow the production owner's existing
# context contract. Arbitrary private snapshots and experiments may not.
_CANONICAL_INPUT = ContextVar('thicc_canonical_context_input', default=None)
_VIRTUAL_INPUT = ContextVar('thicc_virtual_morphology_input', default=None)


@contextmanager
def virtual_input(model, context):
    """Trusted in-memory accepted context for one disposable engine call."""
    model = Path(model).resolve()
    if not storage.is_private(model):
        raise ValueError('Virtual morphology requires a private input')
    token = _VIRTUAL_INPUT.set((model, context))
    try:
        yield
    finally:
        _VIRTUAL_INPUT.reset(token)



def _canonical_binding(mod):
    binding = _CANONICAL_INPUT.get()
    return binding if binding is not None and Path(mod).resolve() == binding[0] else None


def production_owner(mod):
    binding = _canonical_binding(mod)
    return binding[1] if binding is not None else mod


@contextmanager
def canonical_input(snapshot, owner, ini, cfg):
    from analysis_context import AnalysisOptions
    from experiment_cache import active
    options = AnalysisOptions()
    if (owner is None or storage.is_private(owner) or active(owner)
            or options.analysis_profile != 'production'):
        yield
        return
    owner = Path(owner).resolve()
    expected = normalized_key(owner, ini, cfg, options)
    token = _CANONICAL_INPUT.set((Path(snapshot).resolve(), owner, expected))
    try:
        yield
    finally:
        _CANONICAL_INPUT.reset(token)


def key(mod, ini, cfg, options=None, *, geometry_hash=None):
    from context_keys import hashes
    from analysis_context import AnalysisOptions
    options = options or AnalysisOptions()
    binding = _canonical_binding(mod)
    if binding is not None and options.analysis_profile == 'production':
        return copy.deepcopy(binding[2])
    return dict(schema=SCHEMA, **hashes(mod, ini, options, geometry_hash=geometry_hash),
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
    profile=d['options'].analysis_profile
    if profile not in ('production','research'): raise ValueError('Unknown context profile')
    regions=PRODUCTION_REGIONS if profile=='production' else REGIONS
    arrays={f'face_{i}':np.asarray(d['tris'](n), dtype=np.int64) for i,n in enumerate(names)}
    for n in ('skin_v','skin_core','skin_tri','armw'):
        arrays[n]=np.asarray(d[n])
    if d['rw'] is not None:
        arrays.update({f'rw_{n}':np.asarray(d['rw'][n]) for n in regions})
    # The complete graph is still computed and validated by central_bone_axis
    # before this point. Store the resulting anchors, not a second graph.
    arrays['central_axis']=np.asarray(d['central_axis'],dtype=np.float64)
    graph=getattr(d.get('context'),'blend_bone_graph',{})
    meta=dict(names=names, draws={n:list(d['DRAWS'][n]) for n in names},
              child_parent=d['child_parent'], skin=list(d['SKIN']), garments=list(d['GARMENTS']),
              frozen=sorted(d['freeze']), auto_frozen=list(d['auto_frozen']),
              morphology_refs=list(d['morphology_refs']), reference=d['reference'],
              height=float(d['H']), landmarks=d['L'], natural=d['natural'],
              arm_note=d['arm_note'], stickman=d['rw'] is not None,
              anatomy_names=list(d['anatomy_names']),
              effective_anatomy=d['cfg']['anatomy'], virtual_subparts=d['cfg']['virtual_subparts'],
              profile=profile, central_axis_available=bool(len(arrays['central_axis'])),
              central_axis_stickman_complete=bool(graph.get('stickman_complete',False)),
              vertices=int(d['N']))
    if profile=='research': meta['central_bone_graph']=graph
    # Convert NumPy scalar metadata consistently with the existing JSON cache.
    from context_keys import plain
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
    profile=meta['profile']
    if profile not in ('production','research'): raise ValueError('Unknown context profile')
    regions=PRODUCTION_REGIONS if profile=='production' else REGIONS
    if not isinstance(meta['stickman'],bool): raise ValueError('Invalid Stickman state')
    expected_arrays={f'face_{i}' for i in range(len(names))}|{'skin_v','skin_core','skin_tri','armw','central_axis'}
    if meta['stickman']: expected_arrays.update(f'rw_{n}' for n in regions)
    if set(z)!=expected_arrays: raise ValueError('Invalid context array inventory')
    axis=z['central_axis']
    if axis.dtype!=np.dtype(np.float64) or axis.ndim!=2 or axis.shape[1]!=3 or not np.isfinite(axis).all():
        raise ValueError('Invalid central axis layout')
    if len(axis)==1 or (len(axis)>1 and not np.all(np.diff(axis[:,2])>0)):
        raise ValueError('Invalid central axis anchors')
    if not isinstance(meta['central_axis_available'],bool) or meta['central_axis_available']!=bool(len(axis)):
        raise ValueError('Invalid central axis availability')
    if not isinstance(meta['central_axis_stickman_complete'],bool): raise ValueError('Invalid central Stickman state')
    if profile=='research':
        if not isinstance(meta.get('central_bone_graph'),dict): raise ValueError('Missing research bone graph')
        from central_bone_axis import production_axis
        if not np.array_equal(production_axis(meta['central_bone_graph']),axis):
            raise ValueError('Research graph and validated axis disagree')
    elif 'central_bone_graph' in meta:
        raise ValueError('Unexpected research data in production context')
    out=dict(meta,faces=faces,central_axis=axis)
    out.update({n:_indices(z[n],N,3 if n=='skin_tri' else None) for n in ('skin_v','skin_core','skin_tri')})
    out['armw']=_weights(z['armw'],N)
    out['rw']={n:_weights(z[f'rw_{n}'],N) for n in regions} if meta['stickman'] else None
    return out


def restore_axis(context, data):
    """Restore only an already validated axis; never manufacture a bone graph."""
    if data['profile']=='research':
        from central_bone_axis import attach
        return attach(context,data['central_bone_graph'])
    context.central_axis=data['central_axis']
    context.central_axis_available=data['central_axis_available']
    # Explicitly mark the research inventory as absent, rather than faking
    # centroids or a graph that could be mistaken for original evidence.
    context.blend_bone_graph={}
    context.blend_centroids=[]
    print('[059] Central axis restored:', '%d validated anchors'%len(context.central_axis) if context.central_axis_available else 'unavailable; original X=0 retained',flush=True)
    return context.central_axis


def _valid_context_file(name):
    return isinstance(name,str) and (name=='context/anatomy.npz' or
        re.fullmatch(r'context/anatomy-[0-9a-f]{64}\.npz',name) is not None)


def normalized_key(mod, ini, cfg, options, *, geometry_hash=None):
    from context_config import DEFAULT_CFG, normalize_legacy_part_names
    from wwmi_ini import parse_draws
    normalized=copy.deepcopy(DEFAULT_CFG)
    normalized.update(copy.deepcopy(cfg or {}))
    from wwmi_multibuffer import find_multibuffer_ini, analysis_inputs, geometry_signature, legacy_geometry_signature
    from experiment_cache import active
    authored = find_multibuffer_ini(mod, preferred=ini)
    if authored is not None:
        # The source key uses saved authored settings, not temporary draw
        # aliases. The adapter maps them before executing the common engine.
        if geometry_hash is None:
            signature = (lambda data: legacy_geometry_signature(data, experiment=True)) if active(mod) else geometry_signature
            geometry_hash = signature(analysis_inputs(authored))
        return key(mod, authored, normalized, options, geometry_hash=geometry_hash)
    normalize_legacy_part_names(normalized,parse_draws(str(ini),{},{}))
    return key(mod,ini,normalized,options)


def stage_analysis(mod, d):
    """Immutable, unreferenced sidecar. No active manifest or settings changes."""
    owner=production_owner(mod)
    if storage.is_private(owner) or d['options'].analysis_profile!='production': return None
    directory=storage.mod_cache_dir(owner)
    meta,arrays=_pack(d)
    expected=key(mod,d['ini'],d['context_input_cfg'],d['options'])
    from source_versions import assert_unchanged
    version=assert_unchanged()
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=directory/'context',prefix='.stage-',suffix='.tmp',delete=False) as f:
            tmp=Path(f.name); np.savez(f,**arrays); f.flush(); os.fsync(f.fileno())
        # Validate the serialized bytes in the worker before sealing the record.
        with np.load(tmp,allow_pickle=False) as z: _unpack(meta,z,d['N'])
        checksum=storage.sha256(tmp); rel='context/anatomy-'+checksum+'.npz'
        with storage.lock(directory/'.mod.lock'):
            target=directory/rel
            if not target.is_file() or storage.sha256(target)!=checksum:
                os.replace(tmp,target)
            record=dict(schema=SCHEMA,key=expected,source_application_hash=version['application_hash'],file=rel,size=target.stat().st_size,sha256=checksum,created_at=storage.now(),data=meta,validated_arrays=True)
            record['integrity']=_seal(record)
        print('[Context 062] Staged numerical context; active manifest unchanged.',flush=True)
        return record
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)


def publish_analysis(mod, ini, options, old, cfg, wrapper, record, *, accept=False):
    """Commit settings, full analysis and validated NPZ reference in one JSON replacement.

    Immutable staged files allow failure or cancellation to leave the previous
    index and its referenced bytes untouched. No numerical data crosses IPC.
    """
    started=time.perf_counter()
    if storage.is_private(mod): raise ValueError('Production publication requires a production mod')
    from source_versions import assert_unchanged
    version=assert_unchanged()
    directory=storage.mod_cache_dir(mod)
    expected=normalized_key(mod,ini,cfg,options)
    if not isinstance(record,dict) or record.get('schema')!=SCHEMA or record.get('integrity')!=_seal(record):
        raise ValueError('Invalid staged context record')
    if record.get('source_application_hash')!=version['application_hash']:
        raise ValueError('Staged context source changed')
    staged_key=record['key']
    if (not accept and staged_key!=expected) or (accept and {k:v for k,v in staged_key.items() if k!='settings_hash'}!={k:v for k,v in expected.items() if k!='settings_hash'}):
        raise ValueError('Staged context inputs changed')
    rel=record.get('file'); checksum=record.get('sha256')
    if not _valid_context_file(rel) or rel!='context/anatomy-'+str(checksum)+'.npz':
        raise ValueError('Invalid staged sidecar identity')
    data=record['data']
    if data['profile']!='production': raise ValueError('Invalid publication profile')
    result=wrapper['payload']['result']
    if result.get('multibuffer'):
        # The same 067 consumer checks apply to a canonical adapter result.
        storage._validate_analysis_067(result, result['draw_meta'])
        storage._context_agrees_with_analysis(record, result)
    if accept:
        # The accepted parent roles and virtual policies must describe this
        # exact effective anatomy; only the settings identity may be rekeyed.
        result=wrapper['payload']['result']
        if data['effective_anatomy']!=cfg['anatomy'] or data['virtual_subparts']!=cfg['virtual_subparts'] or data['landmarks']!=result['landmarks']:
            raise ValueError('Accepted anatomy does not match staged context')
        role_by_leaf={n:r for r,g in [('skin','skin'),('garment','garments'),('frozen','frozen')] for n in data[g]}
        for row in result['parts']:
            parent,role=row[:2]
            if parent in result.get('split_parents',[]):
                for child in result['subparts'][parent]:
                    if role_by_leaf.get(child['id'])!=child['role']: raise ValueError('Accepted subpart role mismatch')
            elif role_by_leaf.get(parent)!=role: raise ValueError('Accepted parent role mismatch')
    checked=time.perf_counter()
    with storage.lock(directory/'.mod.lock'):
        index_path=directory/'cache.json'; index=storage.read_json(index_path,{})
        current=index.get('settings',{})
        if (current!=old if accept else any(current.get(k,{} if k in ('virtual_subparts','landmarks') else [])!=old.get(k,{} if k in ('virtual_subparts','landmarks') else []) for k in ANATOMICAL_SETTINGS)):
            raise ValueError('Settings changed during context publication')
        path=directory/rel
        if not path.is_file() or path.stat().st_size!=record['size'] or storage.sha256(path)!=checksum:
            raise ValueError('Staged numerical context missing or corrupt')
        verified=time.perf_counter()
        # Same sealed record and exact SHA-256 bytes as the validated stage.
        # Only accepted proposals use this shortcut; old records and normal
        # publication retain the original independent unpack verification.
        reused=accept and record.get('validated_arrays') is True
        if not reused:
            with np.load(path,allow_pickle=False) as z: _unpack(data,z,data['vertices'])
        unpacked=time.perf_counter()
        committed=dict(record,key=expected); committed['integrity']=_seal(committed)
        previous=index.get(FIELD,{})
        if accept: index['settings']=cfg
        index['analysis']=wrapper
        index[FIELD]=committed
        index.pop('morphology_frame',None)
        prepared=time.perf_counter()
        storage.atomic_json(index_path,index)
        written=time.perf_counter()
        # Cleanup only a previously committed sidecar, after publication.
        old_rel=previous.get('file') if isinstance(previous,dict) else None
        if _valid_context_file(old_rel) and old_rel!=rel:
            try: (directory/old_rel).unlink(missing_ok=True)
            except OSError: pass
    print('[Context 071E] keys/roles %.3f s | lock/read/checksum %.3f s | NPZ unpack %.3f s (%s) | manifest %.3f s | atomic JSON %.3f s | total %.3f s' % (checked-started,verified-checked,unpacked-verified,'validated stage reused' if reused else 'full validation',prepared-unpacked,written-prepared,time.perf_counter()-started),flush=True)
    print('[Context 062] Atomic analysis + numerical context published.',flush=True)
    return True


def _manifest(directory):
    meta=storage.read_json(directory/'cache.json',{}).get(FIELD)
    if not isinstance(meta,dict) or meta.get('schema')!=SCHEMA or meta.get('integrity')!=_seal(meta): return None
    if not _valid_context_file(meta.get('file')): return None
    return meta


def _context_directory(owner, expected):
    from experiment_cache import active, context_directory
    if active(owner): return context_directory(owner, expected)
    if storage.is_private(owner): return None
    return storage.mod_cache_dir(owner)


def _read_context_directory(owner, expected):
    """Production reads do not initialize, migrate or publish an instance."""
    from experiment_cache import active, context_directory
    if active(owner): return context_directory(owner, expected)
    if storage.is_private(owner): return None
    try:
        return storage.existing_cache_dir(owner)
    except (OSError, ValueError, TypeError, KeyError):
        return None


def load(owner, expected, N):
    virtual = _VIRTUAL_INPUT.get()
    if virtual is not None and Path(owner).resolve() == virtual[0]:
        if virtual[1]['vertices'] != N:
            raise ValueError('Virtual context vertex count differs')
        print('[02J-C] Accepted unified context (no Detection).', flush=True)
        return virtual[1]
    started=time.perf_counter()
    directory=_read_context_directory(owner,expected)
    if directory is None: return None
    try:
        with storage.lock(directory/'.mod.lock'):
            meta=_manifest(directory)
            if meta is None:
                print('[Context 049D] MISS: missing anatomy',flush=True); return None
            path=directory/meta['file']
            index=storage.read_json(directory/'cache.json',{})
            cutoff=index.get('shared_cache_invalidated',{}).get('morphology_context',0)
            if cutoff and storage._record_stamp('morphology_context',meta)<=cutoff:
                return None
            if meta.get('key')!=expected:
                # The 067 contract already permits production reuse across code
                # provenance changes. Consume the sealed data without rebinding
                # or publishing any anatomical metadata. Research remains exact.
                from analysis_context import AnalysisOptions
                if (AnalysisOptions().analysis_profile != 'production' or storage.is_private(owner)
                        or not storage._compatible_record('morphology_context',meta,expected)):
                    print('[Context 049D] MISS: changed anatomy/geometry',flush=True); return None
                storage._validate_context_067(meta,path,N)
                print('[Context 067] Read-only contract HIT; original provenance retained.',flush=True)
            if not path.is_file() or path.stat().st_size!=meta['size'] or storage.sha256(path)!=meta['sha256']:
                raise ValueError('Context sidecar checksum mismatch')
            with np.load(path,allow_pickle=False) as z:
                data=_unpack(meta['data'],z,N)
        print('[Context 059] HIT: %s anatomy and measurements restored | %.3fs'%(data['profile'],time.perf_counter()-started),flush=True)
        return data
    except (OSError, ValueError, TypeError, KeyError, EOFError, RuntimeError, zipfile.BadZipFile) as exc:
        print('[Context 049D] MISS: '+str(exc),flush=True); return None


def save(mod, expected, d):
    from experiment_cache import active
    if d['options'].analysis_profile!='production' and not active(mod): return False
    started=time.perf_counter(); directory=_context_directory(mod,expected)
    if directory is None: return False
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
        print('[Context 059] Saved %s context | %.3fs | %.2f MB'%(meta['profile'],time.perf_counter()-started,record['size']/1e6),flush=True)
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
    from context_keys import hashes
    expected=hashes(mod,ini)
    directory=_read_context_directory(mod,expected)
    if directory is None: return {}
    try:
        with storage.lock(directory/'.mod.lock'):
            meta=_manifest(directory)
            if meta is None or meta['key'].get('mesh_hash')!=expected['mesh_hash']: return {}
            index=storage.read_json(directory/'cache.json',{})
            cutoff=index.get('shared_cache_invalidated',{}).get(FIELD,0)
            if cutoff and storage._record_stamp(FIELD,meta)<=cutoff: return {}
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
    if parent is None: return None
    cutoff=storage.read_json(directory/'cache.json',{}).get('shared_cache_invalidated',{}).get(FIELD,0)
    if cutoff and storage._record_stamp(FIELD,parent)<=cutoff: return None
    if parent.get('key')==expected or storage._compatible_record(FIELD,parent,expected):
        return parent
    return None


def _frame_data_hash(parent):
    # Numerical metadata (landmarks, role sets etc.) lives outside the NPZ.
    # The existing parent SHA checks arrays; this binds the other input data.
    return hashlib.sha256(_canonical(parent['data'])).hexdigest()


def load_frame(owner, expected):
    directory=_read_context_directory(owner,expected)
    if directory is None: return None
    started=time.perf_counter()
    try:
        with storage.lock(directory/'.mod.lock'):
            parent=_frame_parent(directory,expected)
            if parent is None: return None
            index=storage.read_json(directory/'cache.json',{})
            m=index.get('morphology_frame')
            if not isinstance(m,dict) or m.get('integrity')!=_seal(m) or m.get('parent_sha256')!=parent['sha256'] or m.get('file')!='context/frame.npz': return None
            from source_versions import assert_unchanged
            if m.get('frame_code_hash')!=assert_unchanged()['frame_hash'] or m.get('parent_data_hash')!=_frame_data_hash(parent): return None
            cutoff=index.get('shared_cache_invalidated',{}).get('morphology_frame',0)
            if cutoff and storage._record_stamp('morphology_frame',m)<=cutoff: return None
            if m.get('key')!=expected and not storage._compatible_record('morphology_frame',m,expected): return None
            path=directory/m['file']
            if path.stat().st_size!=m['size'] or storage.sha256(path)!=m['sha256']: raise ValueError('Frame checksum mismatch')
            with np.load(path,allow_pickle=False) as z: result=_read_frame(m['groups'],z)
        print('[Context 049D] Frame HIT: leg axes and angular roots | %.3fs'%(time.perf_counter()-started),flush=True)
        return result
    except (OSError,ValueError,TypeError,KeyError,EOFError,RuntimeError,zipfile.BadZipFile) as exc:
        print('[Context 049D] Frame MISS:',exc,flush=True); return None


def save_frame(mod, expected, axis, roots, virtual):
    directory=_read_context_directory(mod,expected); tmp=None
    if directory is None: return False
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
                        groups=groups,sha256=storage.sha256(tmp),size=tmp.stat().st_size,created_at=storage.now(),
                        frame_code_hash=version['frame_hash'],parent_data_hash=_frame_data_hash(parent))
            record['integrity']=_seal(record)
            index=storage.read_json(directory/'cache.json',{}); index['morphology_frame']=record
            os.replace(tmp,path); storage.atomic_json(directory/'cache.json',index)
        print('[Context 049D] Saved leg axes and angular roots.',flush=True); return True
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,zipfile.BadZipFile) as exc:
        print('[Context 049D] Frame not saved:',exc,flush=True); return False
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)
