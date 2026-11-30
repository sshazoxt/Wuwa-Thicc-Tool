"""049F/G: immutable complete generations and verified direct reuse."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
from uuid import uuid4

import numpy as np
import cache_storage as storage
import morphology_history as history

SCHEMA = 1
FILES = ('Position.buf', 'Vector.buf')
STRUCTURE = ('Index.buf', 'Blend.buf', 'BlendRemapVertexVG.buf')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
        ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def file_record(path):
    path = Path(path)
    return {'size': path.stat().st_size, 'sha256': storage.sha256(path)}


def _source_records(mod, ini):
    """One content-hashed snapshot; never substitute timestamps for hashes."""
    mesh = Path(mod)/'Meshes'
    originals = [mesh/(n+'.orig') for n in FILES]
    exists = [p.is_file() for p in originals]
    if any(exists) and not all(exists):
        raise ValueError('Incomplete original buffer pair')
    sources = originals if all(exists) else [mesh/n for n in FILES]
    original = {n:file_record(p) for n,p in zip(FILES,sources)}
    structure = {n:file_record(mesh/n) if (mesh/n).is_file() else None for n in STRUCTURE}
    if original[FILES[0]]['size'] <= 0 or original[FILES[0]]['size']%12 or original[FILES[1]]['size'] != original[FILES[0]]['size']//12*8:
        raise ValueError('Invalid original buffer layout')
    return {'original':original,'structure':structure,'ini':{'name':Path(ini).name,**file_record(ini)}}


def _dependencies(cfg, defaults, presets, source, version, engine_hashes):
    from source_versions import morphology_key
    params = history.parameters(cfg, defaults, presets)
    effective = deepcopy(defaults); effective.update(deepcopy(cfg))
    anatomical = {k:effective.get(k,{} if k in ('virtual_subparts','landmarks') else [])
                  for k in ('skin','freeze','move','anatomy','virtual_subparts','landmarks')}
    engine=params['morphology_engine']
    if engine not in engine_hashes:
        engine_hashes[engine]=morphology_key(engine)
    identity = {'schema':SCHEMA,'source_geometry_hash':digest(source),
                'configuration_hash':history.configuration_hash(params),
                'anatomy_settings_hash':digest(anatomical),
                'engine':engine,
                'engine_hash':engine_hashes[engine]}
    return {'identity':identity,'key':digest(identity),'source':source,
            'settings_hash':digest(cfg),'application_hash':version['application_hash'],
            'versions':{k:v for k,v in version.items() if k.endswith('_hash')}}


def dependencies(mod, ini, cfg, defaults, presets):
    """Stable across Apply and initial creation of identical .orig files."""
    from source_versions import assert_unchanged
    version = assert_unchanged()
    return _dependencies(cfg, defaults, presets, _source_records(mod,ini), version, {})


def _valid_uid(uid):
    return isinstance(uid,str) and len(uid)==32 and all(c in '0123456789abcdef' for c in uid)


def _generation_folder(directory, generation):
    """Validate metadata and path before any buffer I/O."""
    if not isinstance(generation,dict): return None
    uid=generation.get('uid')
    if not _valid_uid(uid) or generation.get('schema')!=SCHEMA or generation.get('status')!='complete':
        return None
    try:
        if generation['key']!=digest(generation['identity']): return None
        if generation['identity']['source_geometry_hash']!=digest(generation['source']): return None
        if set(generation['buffers'])!=set(FILES): return None
        pos_size=generation['buffers'][FILES[0]]['size']
        vec_size=generation['buffers'][FILES[1]]['size']
        if type(pos_size) is not int or type(vec_size) is not int or pos_size<=0 or pos_size%12 or vec_size!=pos_size//12*8:
            return None
        parent=Path(directory)/'buffers'; folder=parent/uid
        if parent.is_symlink() or folder.is_symlink() or not folder.is_dir(): return None
        for n in FILES:
            p=folder/n
            if p.is_symlink() or not p.is_file() or p.stat().st_size!=generation['buffers'][n]['size']: return None
            if generation['buffers'][n]['size']!=generation['source']['original'][n]['size']: return None
        return folder
    except (OSError,ValueError,TypeError,KeyError,AttributeError): return None


def verify(directory, generation):
    """Check a complete pair using streaming SHA-256 (inventory/save path)."""
    folder=_generation_folder(directory,generation)
    if folder is None: return False
    try:
        return all(file_record(folder/n)==generation['buffers'][n] for n in FILES)
    except (OSError,ValueError,TypeError,KeyError): return False


def _read_verified(directory,generation):
    """Read once and verify the exact payload that will be rendered/installed."""
    folder=_generation_folder(directory,generation)
    if folder is None: return None
    try:
        data={n:(folder/n).read_bytes() for n in FILES}
        if any({'size':len(b),'sha256':hashlib.sha256(b).hexdigest()}!=generation['buffers'][n] for n,b in data.items()):
            return None
        return data
    except (OSError,ValueError,TypeError,KeyError): return None


def _output(result, expected):
    if not isinstance(result,dict): raise ValueError('Missing complete morphology result')
    p=np.asarray(result.get('preview_positions')); v=np.asarray(result.get('generated_vectors'))
    n=expected['source']['original'][FILES[0]]['size']//12
    if p.dtype!=np.dtype('<f4') or p.shape!=(n,3) or not np.isfinite(p).all():
        raise ValueError('Invalid generated Position buffer')
    if v.dtype!=np.dtype('int8') or v.shape!=(n,8):
        raise ValueError('Invalid generated Vector buffer')
    return {FILES[0]:p.tobytes(order='C'),FILES[1]:v.tobytes(order='C')}


def save(mod, ini, cfg, defaults, presets, expected, result, console, operation):
    """Commit files and history together. Identical valid generations are reused."""
    if operation not in ('preview','apply') or storage.is_private(mod):
        raise ValueError('Invalid persistent generation operation')
    if dependencies(mod,ini,cfg,defaults,presets)!=expected:
        raise ValueError('Source or code changed during morphology; generation not recorded')
    data=_output(result,expected)
    records={n:{'size':len(b),'sha256':hashlib.sha256(b).hexdigest()} for n,b in data.items()}
    directory=storage.mod_cache_dir(mod)
    params=history.parameters(cfg,defaults,presets)
    with storage.lock(directory/'.mod.lock'):
        path=directory/'cache.json'; meta=storage.read_json(path,{})
        if meta.get('settings',{})!=cfg:
            raise ValueError('Settings changed during morphology; generation not recorded')
        if operation=='apply':
            for n in FILES:
                if file_record(Path(mod)/'Meshes'/n)!=records[n]:
                    raise ValueError('Applied buffer differs from generated output: '+n)
        if (directory/'buffers').is_symlink() or (directory/'temp').is_symlink():
            raise ValueError('Unexpected generation repository symlink; save blocked')
        rows=history._history(meta)
        row=history._upsert(rows,params,operation)
        existing=next((g for g in row['generations'] if g.get('key')==expected['key'] and
                       g.get('identity')==expected['identity'] and g.get('source')==expected['source'] and
                       g.get('configuration_uid')==row['uid'] and g.get('engine')==params['morphology_engine'] and
                       g.get('buffers')==records and verify(directory,g)),None)
        if existing is not None:
            existing['last_used']=storage.now(); existing['last_operation']=operation
            storage.atomic_json(path,meta)
            return deepcopy(row),deepcopy(existing),False
        uid=uuid4().hex; folder=directory/'buffers'/uid
        staging=directory/'temp'/('generation-'+uid)
        staging.mkdir()
        published=False
        try:
            for n,b in data.items():
                target=staging/n
                with target.open('xb') as stream:
                    stream.write(b); stream.flush(); os.fsync(stream.fileno())
                if file_record(target)!=records[n]: raise IOError('Generation verification failed: '+n)
            # Check again before publication. Original files and INI are external.
            if dependencies(mod,ini,cfg,defaults,presets)!=expected:
                raise ValueError('Source changed before generation publication')
            if folder.exists(): raise FileExistsError(str(folder))
            staging.rename(folder); published=True
            stamp=storage.now()
            gen={'schema':SCHEMA,'uid':uid,'created_at':stamp,'last_used':stamp,
                 'last_operation':operation,'status':'complete','favorite':False,
                 'configuration_uid':row['uid'],'engine':params['morphology_engine'],
                 'identity':expected['identity'],'key':expected['key'],
                 'source':expected['source'],'application_hash':expected['application_hash'],
                 'versions':expected['versions'],'settings_hash':expected['settings_hash'],
                 'buffers':records,'console':str(console)}
            if not verify(directory,gen): raise IOError('Published generation failed verification')
            row['generations'].append(gen)
            storage.atomic_json(path,meta)
            return deepcopy(row),deepcopy(gen),True
        except BaseException:
            # Never delete an already committed generation on ambiguous failures.
            # Unreferenced directories are safe and can be inspected by 049I.
            if not published: shutil.rmtree(staging,ignore_errors=True)
            raise


def _historical_match(row, gen, expected):
    """Allow only an explicitly selected older engine version; all inputs match."""
    identity = gen.get('identity')
    if not isinstance(identity,dict): return False
    current = expected['identity']
    if set(identity)!=set(current) or not identity.get('engine_hash'): return False
    return (identity['engine_hash']!=current['engine_hash'] and
            all(identity[k]==current[k] for k in current if k!='engine_hash') and
            row.get('configuration_hash')==current['configuration_hash'] and
            gen.get('configuration_uid')==row.get('uid') and
            gen.get('engine')==current['engine'] and gen.get('source')==expected['source'])


def historical_candidates(mod, ini, cfg, defaults, presets, expected):
    if storage.is_private(mod) or cfg.get('_direct_section_045') or cfg.get('bounce',defaults.get('bounce','normal'))!='normal':
        return []
    if not all((Path(mod)/'Meshes'/(n+'.orig')).is_file() for n in FILES): return []
    directory=storage.mod_cache_dir(mod)
    with storage.lock(directory/'.mod.lock'):
        meta=storage.read_json(directory/'cache.json',{})
        if meta.get('settings',{})!=cfg or dependencies(mod,ini,cfg,defaults,presets)!=expected:
            raise ValueError('Source or settings changed before historical selection')
        results=[]
        for row in history._history(meta):
            for gen in row.get('generations',[]):
                if _historical_match(row,gen,expected) and verify(directory,gen):
                    results.append({**deepcopy(gen),'configuration_name':row.get('name',''),
                                    'configuration_favorite':bool(row.get('favorite'))})
        return sorted(results,key=lambda g:g.get('created_at',''),reverse=True)


def delete_historical(mod, ini, cfg, defaults, presets, expected, uid):
    """Explicit deletion affects only the selected cache generation, not installed buffers."""
    if not _valid_uid(uid) or storage.is_private(mod): raise ValueError('Invalid generation UID')
    directory=storage.mod_cache_dir(mod)
    with storage.lock(directory/'.mod.lock'):
        path=directory/'cache.json'; meta=storage.read_json(path,{})
        if meta.get('settings',{})!=cfg or dependencies(mod,ini,cfg,defaults,presets)!=expected:
            raise ValueError('Source or settings changed before deletion')
        for row in history._history(meta):
            for gen in row.get('generations',[]):
                if gen.get('uid')!=uid: continue
                if not _historical_match(row,gen,expected) or not verify(directory,gen):
                    raise ValueError('Generation is no longer a verified historical candidate')
                folder=directory/'buffers'/uid
                if (directory/'buffers').is_symlink() or folder.is_symlink():
                    raise ValueError('Unexpected cache symlink; deletion blocked')
                row['generations'].remove(gen)
                storage.atomic_json(path,meta)
                # Metadata first: failure leaves an unreferenced folder, never a broken reference.
                try: shutil.rmtree(folder)
                except OSError as exc: return 'History entry deleted; orphan folder retained: '+str(exc)
                return None
        raise ValueError('Generation no longer exists')


def reuse(mod, ini, cfg, defaults, presets, expected, operation, *, historical_uid=None, selected_uid=None):
    """049G: use a compatible complete generation without starting a worker.

    None means a genuine cache miss; an I/O or validation failure during an
    attempted Apply is an error, never a reason to silently run the engine.
    The application hash may differ for GUI-only changes; the engine key must
    match all computational dependencies from 049B exactly.
    """
    if operation not in ('preview','apply') or storage.is_private(mod):
        return None
    # This historical experiment intentionally differs between dry and write.
    if cfg.get('_direct_section_045') or cfg.get('bounce',defaults.get('bounce','normal'))!='normal':
        return None
    mesh=Path(mod)/'Meshes'
    if not all((mesh/(n+'.orig')).is_file() for n in FILES):
        return None  # normal engine creates/checks the original pair
    directory=storage.mod_cache_dir(mod)
    # Verify protected originals before any installation (no recovery here).
    if operation=='apply': storage.backup_originals(mod,required=True)
    with storage.lock(directory/'.mod.lock'):
        path=directory/'cache.json'; meta=storage.read_json(path,{})
        if meta.get('settings',{})!=cfg or dependencies(mod,ini,cfg,defaults,presets)!=expected:
            raise ValueError('Source or settings changed before cached morphology')
        candidates=[]
        for row in history._history(meta):
            if row.get('configuration_hash')!=expected['identity']['configuration_hash']: continue
            for gen in row.get('generations',[]):
                if selected_uid is not None:
                    if gen.get('uid')==selected_uid and _selected_match(row,gen,expected):
                        candidates.append((row,gen))
                elif historical_uid is not None:
                    if gen.get('uid')==historical_uid and _historical_match(row,gen,expected):
                        candidates.append((row,gen))
                elif (gen.get('configuration_uid')==row.get('uid') and
                    gen.get('key')==expected['key'] and gen.get('identity')==expected['identity'] and
                    gen.get('source')==expected['source'] and gen.get('engine')==expected['identity']['engine']):
                    candidates.append((row,gen))
        candidates.sort(key=lambda item:item[1].get('last_used',''),reverse=True)
        for row,gen in candidates:
            # No preliminary streaming read: validate the exact bytes used below.
            data=_read_verified(directory,gen)
            if data is None: continue
            p=np.frombuffer(data[FILES[0]],dtype='<f4').reshape(-1,3).copy()
            if not np.isfinite(p).all(): continue
            if any((mesh/n).is_symlink() or (mesh/n).stat().st_size!=gen['buffers'][n]['size'] for n in FILES):
                raise ValueError('Current buffer layout differs; cached Apply/Preview blocked')
            if dependencies(mod,ini,cfg,defaults,presets)!=expected:
                raise ValueError('Source changed before cached morphology')
            installed=False
            if operation=='apply':
                installed=_install_pair(mesh,data,gen['buffers'],lambda:dependencies(mod,ini,cfg,defaults,presets)==expected)
            stamp=storage.now(); row['last_used']=stamp; row['last_operation']=operation
            row['uses']=row.get('uses',0)+1; gen['last_used']=stamp; gen['last_operation']=operation
            warning=None
            try: storage.atomic_json(path,meta)
            except OSError as exc: warning='Result completed; history timestamp update failed: '+str(exc)
            return {'row':deepcopy(row),'generation':deepcopy(gen),'preview_positions':p,
                    'installed':installed,'warning':warning}
    return None


def _install_pair(mesh,data,records,source_valid):
    """Stage both outputs and rollback copies on the same filesystem.

    A pair cannot be replaced atomically by the OS; recover from a failed
    second replacement, retaining rollback files if recovery itself fails.
    Never alter .orig or the protected central backup.
    """
    before={n:file_record(mesh/n) for n in FILES}
    if before==records: return False
    uid=uuid4().hex; staged={}; rollback={}; replaced=[]; preserve=False
    def stage(n,kind,payload):
        path=mesh/('.thicc-049g-'+uid+'-'+kind+'-'+n+'.tmp')
        created=False
        try:
            with path.open('xb') as f:
                created=True; f.write(payload); f.flush(); os.fsync(f.fileno())
            return path
        except BaseException:
            if created: path.unlink(missing_ok=True)
            raise
    try:
        for n in FILES:
            old=(mesh/n).read_bytes()
            if {'size':len(old),'sha256':hashlib.sha256(old).hexdigest()}!=before[n]:
                raise ValueError('Current buffer changed while staging: '+n)
            rollback[n]=stage(n,'rollback',old)
            staged[n]=stage(n,'new',data[n])
            if file_record(staged[n])!=records[n]: raise IOError('Staged buffer failed verification: '+n)
        if not source_valid() or any(file_record(mesh/n)!=before[n] for n in FILES):
            raise ValueError('Mod changed while preparing cached Apply')
        for n in FILES:
            if before[n]!=records[n]:
                os.replace(staged[n],mesh/n); replaced.append(n)
        if any(file_record(mesh/n)!=records[n] for n in FILES):
            raise IOError('Installed buffers failed verification')
        if not source_valid(): raise ValueError('Source changed during cached Apply')
        return bool(replaced)
    except BaseException:
        errors=[]
        for n in reversed(replaced):
            try: os.replace(rollback[n],mesh/n)
            except OSError as exc: errors.append(str(exc))
        if errors:
            preserve=True
            raise RuntimeError('Cached Apply rollback failed. Recovery files retained: '+str(rollback)+'; '+'; '.join(errors))
        raise
    finally:
        for p in list(staged.values())+([] if preserve else list(rollback.values())):
            p.unlink(missing_ok=True)


# 049I: explicit selection never falls back to another generation or the engine.
def _selected_match(row, gen, expected):
    current=expected['identity']
    return (_historical_match(row,gen,expected) or
            (gen.get('identity')==current and gen.get('key')==expected['key'] and
             gen.get('source')==expected['source'] and
             gen.get('engine')==current['engine'] and
             row.get('configuration_hash')==current['configuration_hash'] and
             gen.get('configuration_uid')==row.get('uid')))


def history_config(cfg, row):
    result={k:deepcopy(v) for k,v in cfg.items() if k in history.EXCLUDED}
    result.update(deepcopy(row['parameters']))
    return result


def inventory(mod, ini, cfg, defaults, presets, configuration_uid=None):
    """List all generations, including invalid ones, without changing settings.

    Source files are content-hashed once per listing, rather than once per
    configuration. Recheck the shared snapshot before returning. Apply/Preview
    still independently verify every dependency and the selected payload.
    """
    if storage.is_private(mod): return []
    from source_versions import assert_unchanged
    directory=storage.mod_cache_dir(mod); mesh=Path(mod)/'Meshes'
    with storage.lock(directory/'.mod.lock'):
        meta=storage.read_json(directory/'cache.json',{})
        rows=[r for r in history._history(meta) if r.get('generations') and
              (configuration_uid is None or r.get('uid')==configuration_uid)]
        if not rows: return []
        try: installed={n:file_record(mesh/n) for n in FILES}
        except OSError: installed=None
        version=assert_unchanged(); engine_hashes={}
        try: source=_source_records(mod,ini)
        except (OSError,ValueError,KeyError): source=None
        originals_present=all((mesh/(n+'.orig')).is_file() for n in FILES)
        results=[]
        for row in rows:
            candidate=history_config(cfg,row)
            try: expected=_dependencies(candidate,defaults,presets,source,version,engine_hashes) if source is not None else None
            except (OSError,ValueError,KeyError): expected=None
            allowed=(expected is not None and originals_present and
                     not candidate.get('_direct_section_045') and candidate.get('bounce',defaults.get('bounce','normal'))=='normal')
            # Do not copy all sibling generations and their long console logs
            # for every table row. The UI consumes only configuration metadata.
            row_view=deepcopy({k:v for k,v in row.items() if k!='generations'})
            for gen in row.get('generations',[]):
                if not isinstance(gen,dict):
                    raise ValueError('Malformed generation metadata; history preserved.')
                valid=verify(directory,gen)
                compatible=valid and allowed and _selected_match(row,gen,expected)
                status=('Current' if gen.get('identity')==expected['identity'] else 'Historical') if compatible else ('Incompatible' if valid else 'Missing / corrupt')
                results.append({'generation':deepcopy(gen),'row':deepcopy(row_view),'compatible':compatible,
                                'status':status,'applied':valid and installed==gen.get('buffers')})
        if source is not None and (_source_records(mod,ini)!=source or
                all((mesh/(n+'.orig')).is_file() for n in FILES)!=originals_present):
            raise ValueError('Mod source changed during generation listing; refresh.')
        assert_unchanged()
        return sorted(results,key=lambda x:x['generation'].get('created_at',''),reverse=True)


def buffer_usage(mod):
    """Read-only accounting of actual generation payloads; never auto-delete.

    Only direct generation folders and the two known buffers are inspected.
    This is not a recursive total of the original/context/settings storage.
    """
    if storage.is_private(mod): raise ValueError('Private snapshot has no persistent buffer repository.')
    directory=storage.mod_cache_dir(mod)
    with storage.lock(directory/'.mod.lock'):
        meta=storage.read_json(directory/'cache.json',{})
        known={g['uid'] for row in history._history(meta) for g in row.get('generations',[])
               if isinstance(g,dict) and _valid_uid(g.get('uid'))}
        parent=directory/'buffers'
        if parent.is_symlink(): raise ValueError('Unexpected buffer repository symlink.')
        result={'generations':len(known),'tracked_bytes':0,'unreferenced_bytes':0,
                'unreferenced_dirs':0,'missing_dirs':0,'unsafe_entries':0}
        seen=set()
        for folder in parent.iterdir():
            if folder.is_symlink():
                result['unsafe_entries']+=1; continue
            if not folder.is_dir(): continue
            tracked=folder.name in known
            if tracked: seen.add(folder.name)
            else: result['unreferenced_dirs']+=1
            for n in FILES:
                path=folder/n
                if path.is_symlink(): result['unsafe_entries']+=1; continue
                if path.is_file():
                    result['tracked_bytes' if tracked else 'unreferenced_bytes']+=path.stat().st_size
        result['missing_dirs']=len(known-seen)
        return result


def delete_generation(mod, uid):
    """Delete cache only; allow removal of corrupt or incompatible entries."""
    if not _valid_uid(uid) or storage.is_private(mod): raise ValueError('Invalid generation UID')
    directory=storage.mod_cache_dir(mod)
    with storage.lock(directory/'.mod.lock'):
        path=directory/'cache.json'; meta=storage.read_json(path,{})
        for row in history._history(meta):
            for gen in row.get('generations',[]):
                if gen.get('uid')!=uid: continue
                folder=directory/'buffers'/uid
                if (directory/'buffers').is_symlink() or folder.is_symlink():
                    raise ValueError('Unexpected cache symlink; deletion blocked')
                row['generations'].remove(gen); storage.atomic_json(path,meta)
                if folder.exists():
                    try: shutil.rmtree(folder)
                    except OSError as exc: return 'Entry deleted; orphan folder retained: '+str(exc)
                return None
        raise ValueError('Generation no longer exists')
