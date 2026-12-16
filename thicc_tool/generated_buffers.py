"""049F/G / 064D: verified generation reuse and session-only capture."""
from copy import deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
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
_DEFER_NORMAL_REUSE = ContextVar('thicc_064e_gui_selection', default=False)

@contextmanager
def defer_normal_reuse():
    token=_DEFER_NORMAL_REUSE.set(True)
    try: yield
    finally: _DEFER_NORMAL_REUSE.reset(token)



def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
        ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def source_geometry_hash(source):
    """Physical installation addresses are not the identity of canonical bytes."""
    if 'resource_layout' in source:
        return digest({'resource_layout': source['resource_layout'],
                       'vertex_count': source['vertex_count']})
    # Older manifests keep their original key, never silently upgraded.
    ini=source.get('ini',{})
    if 'geometry' in ini:
        return digest({'original':source['original'],'structure':source['structure'],
                       'ini_geometry':ini['geometry']})
    return digest(source)


def same_source(a,b):
    """Compare computational source, not provenance; physical mapping still checked."""
    if not isinstance(a,dict) or not isinstance(b,dict): return False
    try:
        if source_geometry_hash(a)!=source_geometry_hash(b): return False
        if 'resource_layout' in a or 'resource_layout' in b:
            return a==b  # address/mapping checks are deliberately retained
        return True
    except (KeyError,TypeError,ValueError): return False


def file_record(path):
    path = Path(path)
    return {'size': path.stat().st_size, 'sha256': storage.sha256(path)}


def generation_ini(mod, find_ini):
    from wwmi_multibuffer import find_multibuffer_ini

    return find_multibuffer_ini(mod) or find_ini(mod)


def supports_saved_generations(expected):
    return 'resource_layout' not in expected['source']


def _source_records(mod, ini):
    from wwmi_multibuffer import analysis_inputs, find_multibuffer_ini, geometry_signature

    authored_ini = find_multibuffer_ini(mod, preferred=ini)
    if authored_ini is not None:
        from wwmi_multibuffer import resource_report
        from wwmi_geometry import canonical_resource_layout
        report = resource_report(authored_ini)
        layout = canonical_resource_layout(report)
        inputs = analysis_inputs(authored_ini, report=report)
        return {'resource_layout': geometry_signature(inputs),
                'physical_layout': layout, 'vertex_count': sum(row[3] for row in layout),
                'input_files': sorted(str(p) for p in inputs[0] | inputs[1]),
                'ini': str(authored_ini)}
    mesh = Path(mod)/'Meshes'
    originals = [mesh/(n+'.orig') for n in FILES]
    exists = [p.is_file() for p in originals]
    if any(exists) and not all(exists):
        raise ValueError('Incomplete original buffer pair')
    sources = originals if all(exists) else [mesh/n for n in FILES]
    original = {n:storage._identity_record(p) for n,p in zip(FILES,sources)}
    structure = {n:storage._identity_record(mesh/n) if (mesh/n).is_file() else None for n in STRUCTURE}
    if original[FILES[0]]['size'] <= 0 or original[FILES[0]]['size']%12 or original[FILES[1]]['size'] != original[FILES[0]]['size']//12*8:
        raise ValueError('Invalid original buffer layout')
    from context_keys import ini_geometry_signature
    return {'original':original,'structure':structure,'ini':{'name':Path(ini).name,**file_record(ini),
            'geometry':digest(ini_geometry_signature(ini))}}


def _dependencies(cfg, defaults, presets, source, version, engine_hashes, context_hash):
    from source_versions import morphology_key
    params = history.parameters(cfg, defaults, presets)
    effective = deepcopy(defaults); effective.update(deepcopy(cfg))
    anatomical = {k:effective.get(k,{} if k in ('virtual_subparts','landmarks') else [])
                  for k in ('skin','freeze','move','anatomy','virtual_subparts','landmarks')}
    engine=params['morphology_engine']
    if engine not in engine_hashes:
        engine_hashes[engine]=morphology_key(engine)
    identity = {'schema':SCHEMA,'source_geometry_hash':source_geometry_hash(source),
                'configuration_hash':history.configuration_hash(params),
                'anatomy_settings_hash':digest(anatomical),
                'anatomy_content_hash':context_hash,
                'engine':engine,
                'engine_hash':engine_hashes[engine]}
    return {'identity':identity,'key':digest(identity),'source':source,
            'settings_hash':digest(cfg),'application_hash':version['application_hash'],
            'versions':{k:v for k,v in version.items() if k.endswith('_hash')}}


def dependencies(mod, ini, cfg, defaults, presets, *, group_signature=None):
    """Stable across Apply and initial creation of identical .orig files."""
    from source_versions import assert_unchanged
    version = assert_unchanged()
    from context_fingerprint import accepted_fingerprint
    source = _source_records(mod,ini)
    result = _dependencies(cfg, defaults, presets, source, version, {},
                           accepted_fingerprint(mod, cfg, _expected_vertex_count(source)))
    return group_dependencies(result, group_signature) if group_signature is not None else result


def group_dependencies(expected, group_signature):
    """Group slices must never match a generation made from an isolated state."""
    result = deepcopy(expected)
    result['identity']['unified_group'] = group_signature
    result['key'] = digest(result['identity'])
    return result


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
        if generation['identity']['source_geometry_hash']!=source_geometry_hash(generation['source']): return None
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


def _expected_vertex_count(source):
    # Legacy saved generations keep their original manifest format.
    if 'vertex_count' in source:
        n = source['vertex_count']
    else:
        size = source['original'][FILES[0]]['size']
        if type(size) is not int or size <= 0 or size % 12:
            raise ValueError('Invalid original Position buffer size')
        n = size // 12
    if type(n) is not int or n <= 0:
        raise ValueError('Invalid expected vertex count')
    return n


def _output(result, expected):
    if not isinstance(result,dict): raise ValueError('Missing complete morphology result')
    p=np.asarray(result.get('preview_positions')); v=np.asarray(result.get('generated_vectors'))
    n=_expected_vertex_count(expected['source'])
    if p.dtype!=np.dtype('<f4') or p.shape!=(n,3) or not np.isfinite(p).all():
        raise ValueError('Invalid generated Position buffer')
    if v.dtype!=np.dtype('int8') or v.shape!=(n,8):
        raise ValueError('Invalid generated Vector buffer')
    return {FILES[0]:p.tobytes(order='C'),FILES[1]:v.tobytes(order='C')}


def save(mod, ini, cfg, defaults, presets, expected, result, console, operation, *, settings_valid=None, session_only=False, retain_models=None, group_signature=None):
    """064D: retain worker output in memory, never auto-save a library entry."""
    if operation not in ('preview','apply') or storage.is_private(mod):
        raise ValueError('Invalid generation operation')
    if (dependencies(mod,ini,cfg,defaults,presets,group_signature=group_signature) if group_signature is not None else dependencies(mod,ini,cfg,defaults,presets))!=expected:
        raise ValueError('Source or code changed during morphology; result not recorded')
    data=_output(result,expected)
    records={n:{'size':len(b),'sha256':hashlib.sha256(b).hexdigest()} for n,b in data.items()}
    directory=storage.existing_cache_dir(mod)
    params=history.parameters(cfg,defaults,presets)
    saved_library = supports_saved_generations(expected) and not session_only
    from morphology_library import capture_generated, capture_session, remember_applied, tool_version, revalidate_generated
    with storage.lock(directory/'.mod.lock'):
        meta=storage.read_json(directory/'cache.json',{})
        if settings_valid is None and meta.get('settings',{})!=cfg:
            raise ValueError('Settings changed during morphology; result not recorded')
        if operation=='apply' and saved_library and any(file_record(Path(mod)/'Meshes'/n)!=records[n] for n in FILES):
            raise ValueError('Applied buffer differs from generated output')
    if settings_valid is not None and not settings_valid():
        raise ValueError('Settings changed during morphology; result not recorded')
    stamp=storage.now(); uid=uuid4().hex
    row={'uid':uid,'name':'Session only (not saved)','engine':params['morphology_engine'],
         'configuration_hash':history.configuration_hash(params),'parameters':params}
    gen={'schema':SCHEMA,'uid':uid,'created_at':stamp,'last_used':stamp,
         'last_operation':operation,'status':'complete','configuration_uid':uid,
         'engine':params['morphology_engine'],'identity':expected['identity'],
         'key':expected['key'],'source':expected['source'],'application_hash':expected['application_hash'],
         'versions':expected['versions'],'settings_hash':expected['settings_hash'],
         'tool_version':tool_version(),'buffers':records,'console':str(console)}
    if not saved_library:
        capture_session(mod, row, gen, data, retain_models=retain_models)
        print('[Buffers 064D] Canonical session result captured.', flush=True)
        return deepcopy(row), deepcopy(gen), False
    captured=capture_generated(mod,row,gen,data)
    if operation=='apply': remember_applied(mod,captured)
    try: gen['_065_diagnostics']=revalidate_generated(mod,row,gen,data)
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
        gen['_065_diagnostics']=['[Library 065] Revalidation unavailable; result retained: '+str(exc)]
    # The old GUI consumes the returned UID in its completion log. Queue the
    # diagnostics for the GUI adapter without changing the worker contract.
    from morphology_reuse_ui import queue_diagnostics
    queue_diagnostics(gen['uid'],gen['_065_diagnostics'])
    print('[Buffers 064D] Session result captured; use Save Generated Buffers or Save Current Mod to persist.',flush=True)
    # The unchanged 049F GUI expects this return shape. No legacy generation or
    # library record has been saved; mark the returned display label explicitly.
    return deepcopy(row),deepcopy(gen),False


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
            gen.get('engine')==current['engine'] and same_source(gen.get('source'),expected['source']))


def historical_candidates(mod, ini, cfg, defaults, presets, expected):
    if not supports_saved_generations(expected):
        return []
    if storage.is_private(mod) or cfg.get('_direct_section_045') or cfg.get('bounce',defaults.get('bounce','normal'))!='normal':
        return []
    if not all((Path(mod)/'Meshes'/(n+'.orig')).is_file() for n in FILES): return []
    directory=storage.existing_cache_dir(mod)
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
    directory=storage.existing_cache_dir(mod)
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


def reuse(mod, ini, cfg, defaults, presets, expected, operation, *, historical_uid=None, selected_uid=None, session_only=False):
    """064E: GUI selection precedes all reusable results; session-only fallback."""
    if _DEFER_NORMAL_REUSE.get() and not session_only and historical_uid is None and selected_uid is None:
        return None
    if operation not in ('preview','apply') or storage.is_private(mod):
        return None
    if cfg.get('_direct_section_045') or cfg.get('bounce',defaults.get('bounce','normal'))!='normal':
        return None
    # Persistent library compatibility is separate from session reuse.
    saved_library = supports_saved_generations(expected)
    if not saved_library and (historical_uid is not None or selected_uid is not None):
        return None
    mesh=Path(mod)/'Meshes'
    if saved_library and not all((mesh/(n+'.orig')).is_file() for n in FILES):
        return None
    directory=storage.existing_cache_dir(mod)
    if operation=='apply' and saved_library: storage.backup_originals(mod,required=True)
    # 064D: the same session lookup, dependency checks and canonical output
    # validation serve every resource layout. Only physical I/O is adapted.
    from morphology_library import temporary_result, capture_generated, remember_applied
    cached=temporary_result(mod,expected) if historical_uid is None and selected_uid is None else None
    if cached is not None:
        row,gen,data=cached
        with storage.lock(directory/'.mod.lock'):
            def current():
                return (storage.read_json(directory/'cache.json',{}).get('settings',{})==cfg
                        and dependencies(mod,ini,cfg,defaults,presets)==expected)
            if not current():
                raise ValueError('Source or settings changed before session reuse')
            p=np.frombuffer(data[FILES[0]],dtype='<f4').reshape(-1,3).copy()
            v=np.frombuffer(data[FILES[1]],dtype='i1').reshape(-1,8)
            n=_expected_vertex_count(expected['source'])
            if p.shape!=(n,3) or v.shape!=(n,8) or not np.isfinite(p).all():
                raise ValueError('Cached result differs from the expected canonical layout')
            from wwmi_buffer_install import validate_generation_layout, install_generation
            if operation!='apply': validate_generation_layout(mod,expected['source'],gen['buffers'])
            installed=install_generation(mod,expected['source'],data,gen['buffers'],current) if operation=='apply' else False
        if operation=='apply' and saved_library: remember_applied(mod,capture_generated(mod,row,gen,data))
        print('[Buffers 064D] SESSION HIT — no library entry created.',flush=True)
        return {'row':row,'generation':gen,'preview_positions':p,'installed':installed,'warning':None}
    # Normal operations must not bypass the unified library or resurrect a
    # deleted entry from a retained legacy backup. Only explicit old API
    # callers can select a legacy generation.
    if session_only or (historical_uid is None and selected_uid is None): return None
    result=None; captured_data=None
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
                    same_source(gen.get('source'),expected['source']) and gen.get('engine')==expected['identity']['engine']):
                    candidates.append((row,gen))
        candidates.sort(key=lambda item:item[1].get('last_used',''),reverse=True)
        for row,gen in candidates:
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
            result={'row':deepcopy(row),'generation':deepcopy(gen),'preview_positions':p,
                    'installed':installed,'warning':warning}
            captured_data=data
            break
    if result is not None:
        # This operation is already complete. Metadata failure must not cause a
        # fallback engine run or report that installed geometry was not applied.
        try:
            entry=capture_generated(mod,result['row'],result['generation'],captured_data)
            if operation=='apply': remember_applied(mod,entry)
        except (OSError,ValueError,TypeError,RuntimeError) as exc:
            result['warning']=(result['warning'] or '')+' 064D metadata capture failed: '+str(exc)
    return result


def _install_pair(mesh,data,records,source_valid):
    """Compatibility entry point for existing library/history callers."""
    from wwmi_buffer_install import install_pair
    return install_pair(mesh,data,records,source_valid)


# 049I: explicit selection never falls back to another generation or the engine.
def _selected_match(row, gen, expected):
    current=expected['identity']
    return (_historical_match(row,gen,expected) or
            (gen.get('identity')==current and gen.get('key')==expected['key'] and
             same_source(gen.get('source'),expected['source']) and
             gen.get('engine')==current['engine'] and
             row.get('configuration_hash')==current['configuration_hash'] and
             gen.get('configuration_uid')==row.get('uid')))


def history_config(cfg, row):
    result={k:deepcopy(v) for k,v in cfg.items() if k in history.EXCLUDED}
    result.update(deepcopy(row['parameters']))
    return result


def inventory(mod, ini, cfg, defaults, presets, configuration_uid=None):
    """List all legacy generations, including invalid ones, without changing settings."""
    if storage.is_private(mod): return []
    from source_versions import assert_unchanged
    directory=storage.existing_cache_dir(mod); mesh=Path(mod)/'Meshes'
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
            try:
                from context_fingerprint import accepted_fingerprint
                expected=_dependencies(candidate,defaults,presets,source,version,engine_hashes,
                                       accepted_fingerprint(mod,candidate,_expected_vertex_count(source))) if source is not None else None
            except (OSError,ValueError,KeyError): expected=None
            allowed=(expected is not None and originals_present and
                     not candidate.get('_direct_section_045') and candidate.get('bounce',defaults.get('bounce','normal'))=='normal')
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
    """Read-only accounting of legacy generation payloads; never auto-delete."""
    if storage.is_private(mod): raise ValueError('Private snapshot has no persistent buffer repository.')
    directory=storage.existing_cache_dir(mod)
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
    directory=storage.existing_cache_dir(mod)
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
