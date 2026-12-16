"""064C: shared, manually selectable morphology library; legacy data is retained."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import numpy as np
import cache_storage as storage
import generated_buffers as buffers

FILES = ('Position.buf', 'Vector.buf')
UNKNOWN = 'Unknown'

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()

def record(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Missing or unsafe buffer: '+str(path))
    return {'size':path.stat().st_size,'sha256':storage.sha256(path)}

def locations(mod):
    if storage.is_private(mod): raise ValueError('Private snapshots have no library.')
    from wwmi_body_resources import scope_for_model
    if scope_for_model(mod) is not None:
        raise ValueError('Body morphology library requires the coordinated output stage.')
    instance = storage.existing_cache_dir(mod)
    universal = storage._universal_directory(instance)
    if universal is None: raise ValueError('64B universal storage required.')
    root = universal/'morphology_library'
    if root.is_symlink(): raise ValueError('Unsafe library directory.')
    root.mkdir(exist_ok=True)
    return instance, universal, root

def index(root, uid):
    data=storage.read_json(root/'library.json', {'schema':1,'universal_mod_id':uid,'entries':{},'deleted':[],'legacy_settings':{}})
    if data.get('schema')!=1 or data.get('universal_mod_id')!=uid or not isinstance(data.get('entries'),dict) or not isinstance(data.get('deleted'),list) or not isinstance(data.get('legacy_settings'),dict):
        raise ValueError('Invalid library index; existing data preserved.')
    return data

def geometry(mod):
    mesh=Path(mod)/'Meshes'
    original={n:record(mesh/(n+'.orig')) for n in FILES}
    p,v=(original[n]['size'] for n in FILES)
    if not p or p%12 or v!=p//12*8: raise ValueError('Invalid original layout.')
    structure={n:record(mesh/n) if (mesh/n).is_file() else None for n in buffers.STRUCTURE}
    return {'original':original,'structure':structure}

def _legacy_compatible(gen, geom):
    source=gen.get('source',{})
    return source.get('original')==geom['original'] and source.get('structure')==geom['structure']

def _folder(root, result_hash):
    if not isinstance(result_hash,str) or not re.fullmatch('[0-9a-f]{64}',result_hash): raise ValueError('Invalid result hash.')
    parent=root/'buffers'; folder=parent/result_hash
    if parent.is_symlink() or folder.is_symlink(): raise ValueError('Unsafe library payload path.')
    return folder

def _pair(entry, root):
    records=entry['buffers']
    if set(records)!=set(FILES) or digest(records)!=entry['result_hash']: raise ValueError('Invalid buffer manifest.')
    folder=_folder(root,entry['result_hash']); data={}
    for n in FILES:
        path=folder/n
        if path.is_symlink() or not path.is_file(): raise ValueError('Missing library payload: '+n)
        data[n]=path.read_bytes()
        if {'size':len(data[n]),'sha256':hashlib.sha256(data[n]).hexdigest()}!=records[n]: raise ValueError('Corrupt library payload: '+n)
    p=len(data[FILES[0]])
    if not p or p%12 or len(data[FILES[1]])!=p//12*8: raise ValueError('Invalid library layout.')
    positions=np.frombuffer(data[FILES[0]],dtype='<f4').reshape(-1,3).copy()
    if not np.isfinite(positions).all(): raise ValueError('Non-finite cached positions.')
    return data,positions

def _sources(instance, universal):
    yield instance
    for parent in ('instances','legacy'):
        base=universal/parent
        if base.is_symlink(): continue
        for path in sorted(base.glob('*/cache.json')):
            if path.parent!=instance and not path.parent.is_symlink() and not path.is_symlink(): yield path.parent

def migrate(mod):
    instance,universal,root=locations(mod)
    try: geom=geometry(mod)
    except (OSError,ValueError): geom=None
    # Read peer indexes under their own locks; no library lock held while waiting.
    snapshots=[]
    for src in _sources(instance,universal):
        try:
            with storage.lock(src/'.mod.lock'):
                meta=storage.read_json(src/'cache.json',{})
                if src.parent.name=='instances' and meta.get('universal_mod_id')!=universal.name: continue
                if src.parent.name=='legacy' and not (src/'migration.json').is_file(): continue
                snapshots.append((src,meta.get('morphology_history',[])))
        except (OSError,ValueError,TypeError) as exc: print('[Library 064C] Source retained:',src,exc,flush=True)
    added=legacy=0
    with storage.lock(root/'.library.lock'):
        idx=index(root,universal.name)
        for src,rows in snapshots:
            if not isinstance(rows,list): continue
            for row in rows:
                if not isinstance(row,dict): continue
                params=row.get('parameters')
                if not isinstance(params,dict) or not params: params=None
                gens=row.get('generations',[])
                if not isinstance(gens,list): continue
                if not gens and params is not None:
                    key=digest([row.get('uid'),params,row.get('name',''),row.get('created_at')])
                    if key not in idx['legacy_settings']:
                        idx['legacy_settings'][key]={'name':row.get('name',''),'created_at':row.get('created_at',UNKNOWN),'parameters':deepcopy(params),'legacy_row':deepcopy(row)}; legacy+=1
                for gen in gens:
                    if not isinstance(gen,dict) or geom is None or not _legacy_compatible(gen,geom): continue
                    try:
                        records=gen['buffers']; result_hash=digest(records)
                        # Same generation replicated by 64A/64B appears once. Distinct
                        # generations retain their metadata, even for identical bytes.
                        key=digest([gen.get('uid'),result_hash,params])
                        if key in idx['entries'] or key in idx['deleted']: continue
                        payload=buffers._read_verified(src,gen)
                        if payload is None: continue
                        folder=_folder(root,result_hash)
                        for n in FILES:
                            storage._copy_verified(src/'buffers'/gen['uid']/n,folder/n,records[n]['sha256'])
                        entry={'uid':key,'universal_mod_id':universal.name,'name':row.get('name',''),
                               'created_at':gen.get('created_at',UNKNOWN),'tool_version':gen.get('tool_version') or UNKNOWN,
                               'engine':gen.get('engine') or UNKNOWN,'engine_hash':gen.get('identity',{}).get('engine_hash') or UNKNOWN,
                               'parameters':deepcopy(params),'settings_hash':gen.get('settings_hash') or UNKNOWN,
                               'settings_verified':bool(params),'settings_provenance':'Verified generation' if params else UNKNOWN,
                               'result_hash':result_hash,'buffers':deepcopy(records),'geometry':deepcopy(geom),
                               'legacy_generation':deepcopy(gen),'legacy_row':deepcopy({k:v for k,v in row.items() if k!='generations'})}
                        _pair(entry,root)
                        idx['entries'][key]=entry; added+=1
                    except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc: print('[Library 064C] Generation retained at source:',str(exc),flush=True)
        recovered=_promote_065_proofs(idx,root,geom,universal.name) if geom is not None else 0
        if recovered and (geometry(mod)!=geom or storage.mod_identity(mod)['uid']!=universal.name):
            raise ValueError('Geometry changed during metadata recovery.')
        if added or legacy or recovered or not (root/'library.json').exists(): storage.atomic_json(root/'library.json',idx)
        if recovered: print('[Library 066] Recovered existing verified metadata:',recovered,flush=True)
    print('[Library 064C] Generations imported:',added,'| Legacy settings:',legacy,flush=True)
    print('[Patch 064C] Unified Morphology Library completed.',flush=True)
    return instance,universal,root

def listing(mod):
    _,universal,root=migrate(mod)
    with storage.lock(root/'.library.lock'):
        idx=index(root,universal.name)
        return sorted(deepcopy(list(idx['entries'].values())),key=lambda e:str(e.get('created_at','')),reverse=True),deepcopy(list(idx['legacy_settings'].values()))

def edit(mod, uid, *, name=None, delete=False):
    _,universal,root=locations(mod)
    with storage.lock(root/'.library.lock'):
        idx=index(root,universal.name)
        if uid not in idx['entries']: raise ValueError('Library entry no longer exists.')
        if delete:
            idx['entries'].pop(uid); idx['deleted'].append(uid)
            # Retain payload and legacy records for recovery and 64D/64E transition.
        else: idx['entries'][uid]['name']=str(name or '').strip()
        storage.atomic_json(root/'library.json',idx)

def use(mod, uid, operation, *, smart_expected=None, smart_cfg=None, validate=None):
    if operation not in ('preview','apply'): raise ValueError('Invalid operation.')
    instance,universal,root=locations(mod)
    expected=geometry(mod)
    if storage.mod_identity(mod)['uid']!=universal.name: raise ValueError('Mod identity changed.')
    if operation=='apply': storage.backup_originals(mod,required=True)
    with storage.lock(instance/'.mod.lock'):
        with storage.lock(root/'.library.lock'):
            entry=index(root,universal.name)['entries'].get(uid)
            if not entry or entry.get('universal_mod_id')!=universal.name or entry.get('geometry')!=expected: raise ValueError('Missing or incompatible geometry.')
            if smart_expected is not None:
                entry=_matched_view(entry,smart_expected,tool_version(),expected)
                if entry is None: raise ValueError('Saved generation no longer matches current inputs.')
            data,positions=_pair(entry,root)
            mesh=Path(mod)/'Meshes'
            if any(record(mesh/n)['size']!=entry['buffers'][n]['size'] for n in FILES): raise ValueError('Installed buffer layout differs.')
            def valid():
                if geometry(mod)!=expected or storage.mod_identity(mod)['uid']!=universal.name: return False
                if smart_expected is not None:
                    if storage.read_json(instance/'cache.json',{}).get('settings',{})!=smart_cfg: return False
                    if validate is None or not validate(): return False
                return True
            if not valid(): raise ValueError('Original geometry, settings or engine dependencies changed.')
            installed=buffers._install_pair(mesh,data,entry['buffers'],valid) if operation=='apply' else False
    # Direct library use is already persisted; do not offer an older session result.
    _SESSION_RESULTS.pop(_session_key(instance),None)
    warning=None
    if operation=='apply':
        try: remember_applied(mod,entry)
        except (OSError,ValueError,RuntimeError) as exc: warning='Applied; metadata not saved: '+str(exc)
    return {'entry':entry,'preview_positions':positions,'installed':installed,'warning':warning}


# 064D — manual saving. Installed state is determined by the exact two buffer
# hashes, never by the displayed sliders or a previous Preview.
_SESSION_RESULTS = {}  # one latest complete result per physical instance


def tool_version():
    try:
        value=(Path(__file__).resolve().parent.parent/'VERSION').read_text(encoding='utf-8-sig').strip()
        return value if re.fullmatch(r'[0-9]+(?:\.[0-9]+)+(?:[-+][A-Za-z0-9.\-]+)?',value) else UNKNOWN
    except OSError:
        return UNKNOWN


def _bytes_records(data):
    if set(data)!=set(FILES): raise ValueError('Both generated buffers are required.')
    records={n:{'size':len(data[n]),'sha256':hashlib.sha256(data[n]).hexdigest()} for n in FILES}
    p,v=(records[n]['size'] for n in FILES)
    if not p or p%12 or v!=p//12*8: raise ValueError('Invalid Position/Vector layout.')
    if not np.isfinite(np.frombuffer(data[FILES[0]],dtype='<f4')).all(): raise ValueError('Non-finite positions.')
    return records


def _installed_data(mod):
    mesh=Path(mod)/'Meshes'
    data={}
    for n in FILES:
        p=mesh/n
        before=record(p)
        data[n]=p.read_bytes()
        if {'size':len(data[n]),'sha256':hashlib.sha256(data[n]).hexdigest()}!=before:
            raise ValueError('Installed buffer changed while reading: '+n)
    records=_bytes_records(data)
    if any(record(mesh/n)!=records[n] for n in FILES): raise ValueError('Installed buffers changed during capture.')
    return data,records


def _session_key(instance):
    return str(instance.resolve())


def _entry_from_generation(row,gen,geom,universal,records):
    params=row.get('parameters')
    params=deepcopy(params) if isinstance(params,dict) and params else None
    identity=gen.get('identity') or {}
    return {'uid':digest([gen.get('uid'),digest(records),params]),'universal_mod_id':universal.name,
            'name':str(row.get('name') or ''),'created_at':gen.get('created_at') or storage.now(),
            'tool_version':gen.get('tool_version') or UNKNOWN,'engine':gen.get('engine') or UNKNOWN,
            'engine_hash':identity.get('engine_hash') or UNKNOWN,'parameters':params,
            'settings_hash':gen.get('settings_hash') or UNKNOWN,
            'settings_provenance':'Verified generation' if params else UNKNOWN,
            'settings_verified':bool(params), 'result_hash':digest(records),'buffers':deepcopy(records),
            'geometry':deepcopy(geom),'legacy_generation':deepcopy(gen),
            'legacy_row':deepcopy({k:v for k,v in row.items() if k!='generations'})}


def capture_generated(mod,row,gen,data):
    """Capture only complete, verified worker/reused buffers. No library write."""
    instance,universal,root=locations(mod)
    geom=geometry(mod); records=_bytes_records(data)
    if gen.get('buffers')!=records or not _legacy_compatible(gen,geom):
        raise ValueError('Generated result no longer matches original geometry.')
    if any(records[n]['size']!=geom['original'][n]['size'] for n in FILES):
        raise ValueError('Generated result layout differs from original geometry.')
    entry=_entry_from_generation(row,gen,geom,universal,records)
    if entry['name']=='Session only (not saved)':entry['name']=''
    capture_session(mod, row, gen, data, entry=entry)
    return deepcopy(entry)


def capture_session(mod, row, gen, data, *, entry=None, retain_models=None):
    """Retain verified outputs for the active group, otherwise one result."""
    if _bytes_records(data) != gen['buffers']:
        raise ValueError('Generated session bytes do not match their manifest.')
    instance = storage.existing_cache_dir(mod)
    if retain_models is None:
        _SESSION_RESULTS.clear()
    else:
        keep=set()
        for model in retain_models:
            # A prepared but unapproved sibling must not acquire a cache as
            # a side effect of retaining a completed morphology result.
            try: directory=storage.existing_cache_dir(model)
            except (OSError, ValueError): continue
            keep.add(_session_key(directory))
        for key in list(_SESSION_RESULTS):
            if key not in keep: _SESSION_RESULTS.pop(key,None)
    _SESSION_RESULTS[_session_key(instance)] = {
        'entry': entry, 'row': deepcopy(row), 'generation': deepcopy(gen),
        'data': {name: bytes(data[name]) for name in FILES},
    }


def temporary_result(mod,expected):
    """Use a session result only with all original computational dependencies."""
    instance=storage.existing_cache_dir(mod)
    item=_SESSION_RESULTS.get(_session_key(instance))
    if not item:return None
    gen=item['generation']
    if (gen.get('identity')!=expected.get('identity') or gen.get('key')!=expected.get('key')):return None
    try:
        if (buffers.source_geometry_hash(gen['source']) != gen['identity']['source_geometry_hash']
                or buffers.source_geometry_hash(expected['source']) != gen['identity']['source_geometry_hash']):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    if item['entry'] is not None and item['entry']['geometry']!=geometry(mod):return None
    if _bytes_records(item['data'])!=gen['buffers']:return None
    return deepcopy(item['row']),deepcopy(gen),dict(item['data'])


def remember_applied(mod,entry):
    """Persist provenance only, not buffer bytes. Valid only for the installed pair."""
    instance,universal,root=locations(mod)
    mesh=Path(mod)/'Meshes'
    with storage.lock(instance/'.mod.lock'):
        current={n:record(mesh/n) for n in FILES}
        if current!=entry.get('buffers') or entry.get('geometry')!=geometry(mod) or entry.get('universal_mod_id')!=universal.name:
            raise ValueError('Installed result changed before metadata recording.')
        path=instance/'cache.json'; meta=storage.read_json(path,{})
        info={k:deepcopy(entry.get(k)) for k in ('uid','universal_mod_id','name','created_at','tool_version','engine','engine_hash','parameters','settings_hash','settings_provenance','settings_verified','result_hash','buffers','geometry','legacy_generation','legacy_row')}
        if info.get('settings_verified') is None and isinstance(entry.get('legacy_generation'),dict) and entry.get('parameters'):
            info['settings_verified']=True; info['settings_provenance']='Verified generation'
        info.update(instance_id=instance.name,canonical_path=storage.canonical_path(mod),applied_at=storage.now())
        meta['last_applied_result']=info
        storage.atomic_json(path,meta)
    return info


def _last_applied(mod,instance,universal,geom,records):
    with storage.lock(instance/'.mod.lock'):
        meta=storage.read_json(instance/'cache.json',{})
        old=meta.get('last_applied_result')
        if (isinstance(old,dict) and old.get('instance_id')==instance.name and
            old.get('canonical_path')==storage.canonical_path(mod) and old.get('universal_mod_id')==universal.name and
            old.get('geometry')==geom and old.get('buffers')==records and old.get('result_hash')==digest(records)):
            return deepcopy(old)
    return None


def _matching_entries(rows,root,geom,records):
    result=[]
    for r in rows:
        if r.get('geometry')!=geom or r.get('buffers')!=records or r.get('result_hash')!=digest(records): continue
        try:_pair(r,root)
        except (OSError,ValueError,TypeError,KeyError):continue
        result.append(r)
    return result


def _recover_current_metadata(mod,instance,universal,geom,records,defaults=None,presets=None):
    # A previous verified hash-pair is stronger than the latest UI settings.
    old=_last_applied(mod,instance,universal,geom,records)
    if old and old.get('settings_verified'):return old
    temp=_SESSION_RESULTS.get(_session_key(instance))
    if temp and temp['entry'] and temp['entry'].get('geometry')==geom and temp['entry'].get('buffers')==records:
        if temp['entry'].get('settings_verified'): return deepcopy(temp['entry'])
    for src in _sources(instance,universal):
        try:
            with storage.lock(src/'.mod.lock'):
                meta=storage.read_json(src/'cache.json',{})
                if src.parent.name=='instances' and meta.get('universal_mod_id')!=universal.name:continue
                if src.parent.name=='legacy' and not (src/'migration.json').is_file():continue
                for row in meta.get('morphology_history',[]):
                    if not isinstance(row,dict):continue
                    for gen in row.get('generations',[]):
                        if (not isinstance(gen,dict) or gen.get('buffers')!=records or not _legacy_compatible(gen,geom) or
                            gen.get('key')!=digest(gen.get('identity')) or gen.get('identity',{}).get('source_geometry_hash')!=buffers.source_geometry_hash(gen['source']) or
                            gen.get('configuration_uid')!=row.get('uid')):continue
                        return _entry_from_generation(row,gen,geom,universal,records)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
    if old and isinstance(old.get('parameters'),dict) and old['parameters']:return old
    with storage.lock(instance/'.mod.lock'):
        meta=storage.read_json(instance/'cache.json',{})
        cfg=meta.get('settings')
        # Do not fabricate old parameters by filling defaults. The available
        # saved values are explicitly unverified, not eligible for smart reuse.
        from morphology_history import EXCLUDED
        params={k:deepcopy(v) for k,v in cfg.items() if k not in EXCLUDED} if isinstance(cfg,dict) else {}
        known_fields={'amounts','preset','morphology_engine','inner_fill','bounce','advanced','hips','butt','thighs','calves'}
        if not any(k in params for k in known_fields):params={}
        engine=params.get('morphology_engine',UNKNOWN)
        if engine=='ADS':engine='Direct Section'
        if engine not in ('Legacy','Direct Section'):engine=UNKNOWN
    return {'tool_version':UNKNOWN,'engine':engine,'engine_hash':UNKNOWN,'parameters':params or None,
            'settings_hash':UNKNOWN,'settings_verified':False,
            'settings_provenance':'Recovered from cache (unverified)' if params else UNKNOWN}


def status(mod,rows=None,*,engine=None,cfg=None):
    """Return UI status; mark at most one verified matching entry In Use."""
    instance,universal,root=locations(mod)
    if rows is None:
        with storage.lock(root/'.library.lock'):rows=list(index(root,universal.name)['entries'].values())
    for r in rows:r['in_use']=False
    current={'enabled':False,'message':'','in_use_uid':None,'diagnostic':[]}
    generated={'enabled':False,'message':'No complete Preview/Apply result in this session.'}
    try:
        geom=geometry(mod)
        mesh=Path(mod)/'Meshes'; records={n:record(mesh/n) for n in FILES}
        if any(records[n]['size']!=geom['original'][n]['size'] for n in FILES):raise ValueError('Installed buffer layout differs from originals.')
        matches=_matching_entries(rows,root,geom,records)
        current['diagnostic']=['[Library 065] Installed Position SHA256: '+records[FILES[0]]['sha256'], '[Library 065] Installed Vector SHA256: '+records[FILES[1]]['sha256']]
        if matches:
            old=_last_applied(mod,instance,universal,geom,records)
            match=next((r for r in matches if old and r['uid']==old.get('uid')),None)
            if match is None: match=sorted(matches,key=lambda r:(str(r.get('created_at','')),r['uid']),reverse=True)[0]
            current['diagnostic'].append('[Library 065] In Use: '+repr(match.get('name') or 'Unnamed')+' | '+match['uid']+' | Position MATCH | Vector MATCH')
            match['in_use']=True; current.update(in_use_uid=match['uid'],message='Current buffers are already saved in the library.')
        elif records==geom['original']:
            current['diagnostic'].append('[Library 065] In Use: none (original buffers)')
            current['message']='Original buffers are installed; no modified buffers to save.'
        else:
            current['diagnostic'].append('[Library 065] In Use: none (no identical saved pair)')
            current.update(enabled=True,message='Current modified buffers are not saved in the library.')
        item=_SESSION_RESULTS.get(_session_key(instance))
        if item and item['entry']:
            e=item['entry']
            if e.get('geometry')!=geom:generated['message']='Original geometry changed; generate again.'
            elif _matching_entries(rows,root,geom,e['buffers']):generated['message']='The generated buffers are already in the library.'
            else:generated.update(enabled=True,message='Complete session result available. Settings are from generation time.')
    except (OSError,ValueError,KeyError,TypeError) as exc:
        current['message']='Cannot save current buffers: '+str(exc)
        generated['message']='Cannot save generated buffers: '+str(exc)
    return current,generated


def _commit_manual(mod,instance,universal,root,geom,data,records,metadata,name,source,check_installed=False):
    from uuid import uuid4
    if _bytes_records(data)!=records:raise ValueError('Buffer data changed before save.')
    if any(records[n]['size']!=geom['original'][n]['size'] for n in FILES):raise ValueError('Buffer layout differs from original geometry.')
    if geometry(mod)!=geom or storage.mod_identity(mod)['uid']!=universal.name:raise ValueError('Original geometry changed before save.')
    if check_installed and any(record(Path(mod)/'Meshes'/n)!=records[n] for n in FILES):raise ValueError('Installed buffers changed before save.')
    result_hash=digest(records)
    with storage.lock(root/'.library.lock'):
        idx=index(root,universal.name)
        matches=_matching_entries(list(idx['entries'].values()),root,geom,records)
        if matches: return deepcopy(matches[0]),False
        folder=_folder(root,result_hash); folder.mkdir(parents=True,exist_ok=True)
        # Each content-addressed file is published atomically; incomplete pairs
        # stay unreferenced if interrupted and are completed on the next save.
        import os,tempfile
        for n in FILES:
            path=folder/n
            if path.exists() or path.is_symlink():
                if record(path)!=records[n]:raise ValueError('Conflicting cached payload retained: '+str(path))
                continue
            fd, tmp=tempfile.mkstemp(prefix='.064d-',suffix='.tmp',dir=folder)
            try:
                with os.fdopen(fd,'wb') as out:out.write(data[n]);out.flush();os.fsync(out.fileno())
                if record(tmp)!=records[n]:raise IOError('Staged buffer verification failed.')
                os.replace(tmp,path)
            finally:Path(tmp).unlink(missing_ok=True)
        entry={k:deepcopy(metadata.get(k)) for k in ('tool_version','engine','engine_hash','parameters','settings_hash','settings_verified','settings_provenance','legacy_generation','legacy_row')}
        entry.update(uid=digest(['064D',uuid4().hex,result_hash]),universal_mod_id=universal.name,name=str(name or '').strip(),
                     created_at=storage.now(),source=source,result_hash=result_hash,buffers=deepcopy(records),geometry=deepcopy(geom))
        for k in ('tool_version','engine','engine_hash','settings_hash','settings_provenance'):
            if not entry.get(k):entry[k]=UNKNOWN
        _pair(entry,root)
        if geometry(mod)!=geom or storage.mod_identity(mod)['uid']!=universal.name:raise ValueError('Original geometry changed during save.')
        if check_installed and any(record(Path(mod)/'Meshes'/n)!=records[n] for n in FILES):raise ValueError('Installed buffers changed during save.')
        idx['entries'][entry['uid']]=entry
        storage.atomic_json(root/'library.json',idx)
    print('[Library 064D] Manual save:',source,'|',entry['uid'],'|',entry['settings_provenance'],flush=True)
    return deepcopy(entry),True


def save_current(mod,name='',*,defaults=None,presets=None):
    instance,universal,root=migrate(mod)
    geom=geometry(mod); data,records=_installed_data(mod)
    if records==geom['original']:raise ValueError('Current buffers are original; nothing to save.')
    metadata=_recover_current_metadata(mod,instance,universal,geom,records,defaults,presets)
    entry,created=_commit_manual(mod,instance,universal,root,geom,data,records,metadata,name,'installed',True)
    # Saving is not an Apply; do not invent an applied_at timestamp.
    return entry,created


def save_generated(mod,name=''):
    instance,universal,root=migrate(mod)
    item=_SESSION_RESULTS.get(_session_key(instance))
    if not item or item['entry'] is None:raise ValueError('No session result compatible with the saved-buffer library.')
    geom=geometry(mod); e=item['entry']
    if e['geometry']!=geom:raise ValueError('Original geometry changed; generate again.')
    return _commit_manual(mod,instance,universal,root,geom,item['data'],e['buffers'],e,name,'generated')


# 064E — a manually selected entry may have unknown metadata; an automatic
# match must prove every dependency. Old or unverified results remain usable
# from Morphology Library, but never silently substitute a current generation.
def _original_smart_match(entry, expected, version, geom):
    try:
        origin=entry.get('tool_version')
        if not origin or origin==UNKNOWN: return False
        # Older tuples lack numerical proof. Preserve the historical policy
        # for those tuples; new ones match on effective computational identity.
        if not expected['identity'].get('anatomy_content_hash') and origin!=version: return False
        if entry.get('settings_verified') is not True or entry.get('geometry')!=geom:
            return False
        if entry.get('settings_provenance')!='Verified generation': return False
        gen=entry.get('legacy_generation'); row=entry.get('legacy_row')
        if not isinstance(gen,dict) or not isinstance(row,dict): return False
        identity=expected['identity']
        if not identity.get('engine_hash') or identity.get('engine_hash')==UNKNOWN: return False
        if entry.get('engine')!=identity.get('engine') or entry.get('engine_hash')!=identity['engine_hash']: return False
        if gen.get('tool_version')!=origin or gen.get('identity')!=identity or gen.get('key')!=expected.get('key'):
            return False
        if gen.get('key')!=digest(identity) or not buffers.same_source(gen.get('source'),expected.get('source')):
            return False
        if identity.get('source_geometry_hash')!=buffers.source_geometry_hash(gen['source']): return False
        if gen.get('configuration_uid')!=row.get('uid') or gen.get('engine')!=identity.get('engine'):
            return False
        if gen.get('buffers')!=entry.get('buffers') or digest(entry['buffers'])!=entry.get('result_hash'):
            return False
        if not entry.get('settings_hash') or entry.get('settings_hash')==UNKNOWN or gen.get('settings_hash')!=entry['settings_hash']:
            return False
        from morphology_history import configuration_hash
        params=entry.get('parameters')
        if not isinstance(params,dict) or not params or row.get('parameters')!=params: return False
        return row.get('configuration_hash')==identity.get('configuration_hash')==configuration_hash(params)
    except (KeyError,TypeError,ValueError,AttributeError): return False


def _validated_views(entry):
    """Creation provenance remains immutable; each validation is a separate proof."""
    yield entry
    for proof in entry.get('validations', []) or []:
        if not isinstance(proof, dict): continue
        if proof.get('result_hash') != entry.get('result_hash'): continue
        yield {**entry, **{k:deepcopy(proof.get(k)) for k in VALIDATION_FIELDS}}


VALIDATION_FIELDS = ('tool_version','engine','engine_hash','parameters','settings_hash',
                     'settings_verified','settings_provenance','legacy_generation','legacy_row')


def _matched_view(entry, expected, version, geom):
    return next((view for view in _validated_views(entry)
                 if _original_smart_match(view,expected,version,geom)),None)


def _smart_match(entry, expected, version, geom):
    return _matched_view(entry,expected,version,geom) is not None


def _metadata_complete(entry, geom):
    """Completeness is independent of the *current* engine/version.

    An older but fully documented generation is complete, not a recovery target.
    Missing/Unknown, unverified parameters or missing proof are incomplete.
    """
    gen=entry.get('legacy_generation')
    if not isinstance(gen,dict): return False
    expected={k:gen.get(k) for k in ('identity','key','source')}
    return _original_smart_match(entry,expected,entry.get('tool_version'),geom)


def _recover_metadata(entry, view, geom, origin):
    """Promote one internally consistent reproduction tuple, only if incomplete.

    A new engine hash must not be combined with an old source/INI or old
    configuration identity. Preserve the historical tuple separately, then
    replace only the active validation metadata; name/date/UID/bytes stay put.
    """
    if _metadata_complete(entry,geom) or not _metadata_complete(view,geom): return []
    if any(entry.get(k)!=view.get(k) for k in ('universal_mod_id','geometry','result_hash','buffers')):
        return []
    replacement={k:deepcopy(view[k]) for k in VALIDATION_FIELDS}
    replacement['legacy_generation'].pop('console',None)
    old={k:deepcopy(entry.get(k)) for k in VALIDATION_FIELDS}
    changed=[k for k in VALIDATION_FIELDS if entry.get(k)!=replacement[k]]
    if not changed: return []
    entry.setdefault('metadata_before_066',old)
    entry.update(replacement)
    entry['metadata_recovery_066']={'recovered_at':storage.now(),'source':origin,
        'result_hash':entry['result_hash'],'fields':changed}
    return changed


def _promote_065_proofs(idx,root,geom,universal_id):
    """Reuse persisted evidence from 065; never regenerate just to backfill it.

    Existing proofs were recorded only after a real generation with exact
    Position/Vector hashes. Recheck the complete tuple and payload first.
    """
    count=0; version=tool_version()
    if version==UNKNOWN: return 0
    for entry in idx['entries'].values():
        if not isinstance(entry,dict) or entry.get('universal_mod_id')!=universal_id or entry.get('geometry')!=geom or _metadata_complete(entry,geom): continue
        proofs=list(_validated_views(entry))[1:]
        for view in reversed(proofs):
            if view.get('tool_version')!=version or not _metadata_complete(view,geom): continue
            try: _pair(entry,root)
            except (OSError,ValueError,TypeError,KeyError): break
            if _recover_metadata(entry,view,geom,'065 verified reproduction'): count+=1
            break
    return count


def revalidate_generated(mod, row, gen, data):
    """Only called after a verified real worker result. Never creates an entry."""
    instance,universal,root=migrate(mod)
    geom=geometry(mod); records=_bytes_records(data)
    if gen.get('buffers')!=records or not _legacy_compatible(gen,geom):
        raise ValueError('Generated buffers or geometry changed before revalidation.')
    if gen.get('last_operation')=='apply' and any(record(Path(mod)/'Meshes'/n)!=records[n] for n in FILES):
        raise ValueError('Installed buffers differ from generated output.')
    view=_entry_from_generation(row,gen,geom,universal,records)
    expected={k:gen[k] for k in ('identity','key','source')}
    version=tool_version()
    if not _original_smart_match(view,expected,version,geom):
        return ['[Library 065] Revalidation skipped: incomplete generation proof.']
    messages=['[Library 065] REAL GENERATION | Position SHA256: '+records[FILES[0]]['sha256'],
              '[Library 065] Vector SHA256: '+records[FILES[1]]['sha256']]
    if gen.get('last_operation')=='apply': messages.append('[Library 065] Installed Position and Vector: MATCH')
    with storage.lock(root/'.library.lock'):
        idx=index(root,universal.name); entries=list(idx['entries'].values())
        matches=_matching_entries(entries,root,geom,records)
        if not matches:
            messages.append('[Library 065] No identical saved pair; result remains session-only.')
            return messages
        changed=0
        for entry in matches:
            messages.append('[Library 065] Candidate '+repr(entry.get('name') or 'Unnamed')+' | '+entry['uid']+' | Position MATCH | Vector MATCH')
            if _metadata_complete(entry,geom):
                messages.append('[Library 066] Metadata already complete; unchanged.')
                continue
            fields=_recover_metadata(entry,view,geom,'real '+str(gen.get('last_operation','generation')))
            if fields:
                changed+=1
                messages.append('[Library 066] Metadata recovered: '+', '.join(fields))
            else:
                messages.append('[Library 066] Metadata recovery skipped: incomplete or conflicting proof.')
        if changed:
            if geometry(mod)!=geom or storage.mod_identity(mod)['uid']!=universal.name:
                raise ValueError('Geometry changed during revalidation.')
            if gen.get('last_operation')=='apply' and any(record(Path(mod)/'Meshes'/n)!=records[n] for n in FILES):
                raise ValueError('Installed pair changed during revalidation.')
            storage.atomic_json(root/'library.json',idx)
            messages.append('[Library 066] Metadata updated: '+str(changed)+' | version '+version+' | engine '+view['engine_hash'])
        messages.append('[Library 066] Name, creation date and buffer bytes unchanged; no duplicate buffers created.')
    return messages


def _diagnostic(entry, expected, version, geom, uid):
    def compare(a,b):
        if a is None or a==UNKNOWN or a=='':return 'UNKNOWN'
        return 'MATCH' if a==b else 'MISMATCH'
    out=[]
    for i,view in enumerate(_validated_views(entry)):
        gen=view.get('legacy_generation') or {}; ident=gen.get('identity') or {}; want=expected['identity']
        fields={'Universal Mod ID':compare(view.get('universal_mod_id'),uid),
                'Tool version (provenance)':str(view.get('tool_version') or UNKNOWN),
                'Engine':compare(view.get('engine'),want.get('engine')),
                'Engine hash':compare(view.get('engine_hash'),want.get('engine_hash')),
                'Settings':compare(ident.get('configuration_hash'),want.get('configuration_hash')),
                'Original geometry':compare(view.get('geometry'),geom),
                'Anatomy settings':compare(ident.get('anatomy_settings_hash'),want.get('anatomy_settings_hash')),
                'Anatomy content':compare(ident.get('anatomy_content_hash'),want.get('anatomy_content_hash')),
                'Source/INI':'MATCH' if buffers.same_source(gen.get('source'),expected.get('source')) else 'MISMATCH',
                'Verified settings':'MATCH' if view.get('settings_verified') is True else 'UNKNOWN'}
        out.append('[Library 065] Candidate '+repr(entry.get('name') or 'Unnamed')+' | '+entry['uid'][:12]+' | '+('creation' if i==0 else 'validation '+str(i))+' | '+' | '.join(k+': '+v for k,v in fields.items()))
    return out


def smart_candidates(mod, expected, report=None):
    version=tool_version()
    if version==UNKNOWN or storage.is_private(mod): return []
    try: geom=geometry(mod)
    except (OSError,ValueError): return []
    _,universal,root=migrate(mod)
    with storage.lock(root/'.library.lock'):
        entries=index(root,universal.name)['entries'].values()
        result=[]
        for e in entries:
            if not isinstance(e,dict): continue
            if report: 
                for line in _diagnostic(e,expected,version,geom,universal.name): report(line+'\n')
            if e.get('universal_mod_id')!=universal.name: continue
            view=_matched_view(e,expected,version,geom)
            if view is None: continue
            try: _pair(e,root)
            except (OSError,ValueError,TypeError,KeyError):
                if report: report('[Library 065] Candidate rejected: invalid payload.\n')
                continue
            result.append(deepcopy(view))
        if report: report('[Library 065] '+('LIBRARY MATCH: '+str(len(result)) if result else 'LIBRARY MISS: no fully verified candidate')+'\n')
    return sorted(result,key=lambda e:(str(e.get('created_at','')),e['uid']),reverse=True)


def smart_use(mod,uid,operation,ini,cfg,defaults,presets,expected):
    def valid(): return buffers.dependencies(mod,ini,cfg,defaults,presets)==expected
    result=use(mod,uid,operation,smart_expected=expected,smart_cfg=cfg,validate=valid)
    e=result['entry']
    # Adapt to the existing GUI launch/presentation contract. No settings
    # are loaded or overwritten by a cache hit.
    gen=deepcopy(e['legacy_generation']); gen['uid']=e['uid']; gen['engine']=e['engine']
    return dict(row=deepcopy(e['legacy_row']),generation=gen,
                preview_positions=result['preview_positions'],installed=result['installed'],warning=result['warning'])
