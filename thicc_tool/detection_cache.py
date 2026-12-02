"""004: content addressed detection and complete diagnostic snapshots (JSON only)."""
import contextlib
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import numpy as np
from analysis_context import AnalysisOptions
from cache_storage import read_section, write_section, write_sections, backup_originals

ROOT = Path(__file__).resolve().parent
SCHEMA = 3
VERSION = '1.4.0'
FORCE = False
LAST_SOURCE = 'real'
CACHEABLE = True


def plain(x):
    if isinstance(x, np.ndarray): return plain(x.tolist())
    if isinstance(x, np.generic): return plain(x.item())
    if isinstance(x, float) and not math.isfinite(x): return None
    if isinstance(x, dict): return {str(k): plain(v) for k,v in x.items()}
    if isinstance(x, (list,tuple)): return [plain(v) for v in x]
    return x


def canonical(x):
    return json.dumps(plain(x), sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(items):
    h=hashlib.sha256()
    for name,value in items:
        h.update(canonical(name)); h.update(b'\0')
        if isinstance(value,Path):
            if value.is_file():
                h.update(b'file\0')
                with value.open('rb') as f:
                    for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
            else: h.update(b'missing\0')
        else: h.update(canonical(value))
        h.update(b'\0')
    return h.hexdigest()

def ini_geometry_signature(ini):
    from thicc_edit import parse_draws

    comps = {}
    metadata = {}
    draws = parse_draws(str(ini), comps, metadata)

    return [
        (
            name,
            comps[name],
            first_index,
            index_count,
            int(metadata[name]['draw'].split(',')[2].strip())
            if len(metadata[name]['draw'].split(',')) > 2
            else 0
        )
        for name, (first_index, index_count) in draws.items()
    ]


def hashes(mod, ini, options=None):
    options = options or AnalysisOptions()
    mode = options.effective_detection_mode

    mod = Path(mod)
    mesh = mod / 'Meshes'
    pos = mesh / 'Position.buf.orig'

    if not pos.is_file():
        pos = mesh / 'Position.buf'

    from source_versions import detection_keys

    keys = detection_keys(mode, options.debug)

    keys['mesh_hash'] = digest([
        ('geometry', ini_geometry_signature(ini)),
        ('position', pos),
        ('Index.buf', mesh / 'Index.buf'),
        ('Blend.buf', mesh / 'Blend.buf'),
        ('BlendRemapVertexVG.buf',
         mesh / 'BlendRemapVertexVG.buf')
    ])

    return keys


def miss_reason(old, keys, fields):
    if not old: return 'missing, invalid or old schema'
    changed=[k for k in fields if old.get(k)!=keys.get(k)]
    return 'changed: '+', '.join(changed) if changed else 'invalid payload or part inventory' 


def read(mod, name):
    try:
        data=read_section(mod, name, {})
        if data['schema']==SCHEMA and isinstance(data['payload'],dict) and data['integrity']==digest([('payload',data['payload'])]): return data['payload']
    except (OSError,ValueError,TypeError,KeyError,AttributeError): pass
    return {}


def wrap(payload):
    from source_versions import assert_unchanged
    source=assert_unchanged()
    payload=plain(dict(payload,source_application_hash=source['application_hash']))
    return dict(schema=SCHEMA,integrity=digest([('payload',payload)]),payload=payload)


def write(mod,name,payload):
    wrapper=wrap(payload)
    try:
        write_section(mod,name,wrapper)
        return True
    except (OSError,ValueError,TypeError) as e:
        print('[Cache] Cannot save:',e); return False


class Tee:
    def __init__(self,stream): self.stream=stream; self.buffer=io.StringIO()
    def write(self,s): self.buffer.write(s); return self.stream.write(s)
    def flush(self): self.stream.flush()
    def __getattr__(self,k): return getattr(self.stream,k)


def detection(P,faces,comp,ini,meta,bones_path,load_bones,context=None):
    global LAST_SOURCE,CACHEABLE
    from detection002.fusion import evaluate,classify_part,attach_arf_evidence
    from analysis_context import AnalysisContext
    context=context or AnalysisContext(P,faces)
    def deferred_error(name,ex):
        global CACHEABLE
        CACHEABLE=False
        print('[ARF] Deferred veto error:',name,repr(ex),flush=True)
    options=context.options if context is not None else AnalysisOptions()
    mode=options.effective_detection_mode
    mod=Path(ini).parent; name='thicc_detection_cache.json'; start=time.perf_counter()
    keys=hashes(mod,ini,options); old=read(mod,name) if not FORCE else {}
    valid=all(old.get(k)==keys[k] for k in ('detectors_hash','mesh_hash')) and set(old.get('parts',{}))==set(faces)
    if mode=='fast' and old.get('classifier_hash')!=keys['classifier_hash']: valid=False
    if valid:
        parts=old['parts']; same=old.get('classifier_hash')==keys['classifier_hash']
        if not same:
            for n,part in parts.items():
                part.update(classify_part(comp[n],part.get('normalized_evidence',{})))
            print('[Cache] Detector evidence HIT; classifier changed. Recomputed weights.')
            buf=io.StringIO()
            buf.write('===== UPDATED WEIGHTED CLASSIFICATION =====\n')
            for n,p in parts.items(): print(n,p['role'],p['score'],p['contributions'],file=buf)
            raw=old.get('raw_console',old.get('console',''))
            report='[Cache] Original detector report (historical weighted scores below; see updated classification at end).\n'+raw+buf.getvalue()
            print(report,end='')
            old.update(keys,parts=parts,console=report,raw_console=raw); write(mod,name,old)
            LAST_SOURCE='reclassified'
        else:
            print('[Cache] Detection HIT — use Analyze > Force analyze to rebuild.')
            print(old.get('console',''),end=''); LAST_SOURCE='detection_cache'
        print('[Cache] Detection load %.3fs; original %.3fs'%(time.perf_counter()-start,old.get('seconds',0)))
        return attach_arf_evidence(parts,P,context,deferred_error) if mode=='fast' else parts
    print('[Cache] Detection MISS:', 'forced' if FORCE else miss_reason(old,keys,('detectors_hash','classifier_hash','mesh_hash')))
    tee=Tee(sys.stdout)
    with contextlib.redirect_stdout(tee): parts=evaluate(P,faces,comp,ini,meta,bones_path,load_bones,context=context)
    console=tee.buffer.getvalue(); seconds=time.perf_counter()-start
    LAST_SOURCE='real'
    unexpected=any(line.startswith(('[Detection] indexed ', '[Detection] welded ', '[Detection] shape ', '[Detection] individual Stickman ')) for line in console.splitlines())
    CACHEABLE=not unexpected
    if unexpected:
        print('[Cache] Detector errors reported; incomplete evidence will not be saved as a reusable snapshot.')
    elif hashes(mod,ini,options)==keys:
        write(mod,name,dict(**keys,parts=parts,console=console,seconds=seconds,created_at=time.time(),detection_version=VERSION))
    else:
        CACHEABLE=False
        print('[Cache] Inputs changed during detection; snapshot not saved.')
    return attach_arf_evidence(parts,P,context,deferred_error) if mode=='fast' else parts


def anatomy_settings(cfg):
    from morphology_context import ANATOMICAL_SETTINGS
    return {k: cfg.get(k, {} if k in ('virtual_subparts', 'landmarks') else [])
            for k in ANATOMICAL_SETTINGS}


def analysis_key(mod, find_ini, cfg):
    h = hashes(mod, find_ini(str(mod)))
    h['config_hash'] = digest([('anatomy', anatomy_settings(cfg))])
    h['mod_path'] = str(mod)
    return h


def refresh_cached_config(result, current):
    # Keep analyzed roles/policies (including normalized legacy names), but
    # never restore obsolete sliders, engine profiles, labels or other UI settings.
    import copy
    from thicc_edit import DEFAULT_CFG, normalize_legacy_part_names
    from morphology_context import ANATOMICAL_SETTINGS
    cfg = copy.deepcopy(DEFAULT_CFG)
    cfg.update(copy.deepcopy(current))
    normalize_legacy_part_names(cfg, {row[0] for row in result['parts']})
    for k in ANATOMICAL_SETTINGS:
        if k in result['cfg']:
            cfg[k] = copy.deepcopy(result['cfg'][k])
    result['cfg'] = cfg
    return result


def diagnose(mod,run,find_ini,force=False):
    global FORCE,LAST_SOURCE,CACHEABLE
    from source_versions import session, assert_unchanged
    from cache_storage import is_private
    session(publish=not is_private(mod))
    FORCE=force; LAST_SOURCE='real'; CACHEABLE=True; start=time.perf_counter(); mod=Path(mod).resolve(); ini=find_ini(str(mod)); name='thicc_analysis_cache.json'
    backup_originals(mod)
    def key():
        return analysis_key(mod, find_ini, read_section(mod,'thicc.json',{}))
    keys=key(); old=read(mod,name) if not force else {}
    result=old.get('result')
    if old.get('keys')==keys and isinstance(result,dict) and all(k in result for k in ('parts','cfg','landmarks','natural','draw_meta','role_evidence','ready','subparts','split_parents','full_body','ini','warnings')) and isinstance(old.get('console'),str):
        assert_unchanged()
        print('[Cache] FULL HIT — complete analysis loaded. Use Analyze > Force analyze to rebuild.',flush=True)
        current = read_section(mod, 'thicc.json', {})
        if analysis_key(mod, find_ini, current) != keys:
            raise ValueError('Anatomical inputs changed while loading analysis. Analyze again.')
        refresh_cached_config(result, current)
        print('[Cache] Historical analysis report (not recalculated):', flush=True)
        print(old['console'],end='')
        result['_cache']=dict(source='full_cache',seconds=time.perf_counter()-start,original_seconds=old.get('seconds',0))
        print('[Cache 055] Full analysis restored %.3fs; current morphology preserved.' % result['_cache']['seconds'], flush=True)
        return result
    print('[Cache] Full analysis MISS:', 'forced' if force else miss_reason(old.get('keys',{}),keys,tuple(keys)),flush=True)
    tee=Tee(sys.stdout)
    with contextlib.redirect_stdout(tee), contextlib.redirect_stderr(tee): result=run(str(mod),'diagnose',automatic_proposal=True) if force else run(str(mod),'diagnose')
    seconds=time.perf_counter()-start
    assert_unchanged()
    if isinstance(result,dict):
        # ARF has finished. Export passive evidence only; the per-run resolver
        # captures geometry and cannot cross the worker/GUI pickle boundary.
        from detection002.fusion import DeferredARFEvidence
        evidence = result.get('role_evidence')
        if isinstance(evidence, dict):
            result['role_evidence'] = {
                name: dict(record.items()) if isinstance(record, DeferredARFEvidence) else record
                for name, record in evidence.items()
            }
        if force:
            result['_proposal'] = dict(keys=keys, console=tee.buffer.getvalue(), seconds=seconds, cacheable=CACHEABLE and key()==keys)
            print('[Cache] Automatic proposal: effective snapshot not replaced.')
        elif not CACHEABLE:
            print('[Cache] Full snapshot not saved because detector errors were reported.')
        elif key()==keys:
            write(mod,name,dict(keys=keys,result=result,console=tee.buffer.getvalue(),seconds=seconds,created_at=time.time(),detection_version=VERSION))
        else: print('[Cache] Inputs changed during analysis; full snapshot not saved.')
        result['_cache']=dict(source=LAST_SOURCE,seconds=seconds,original_seconds=seconds)
    return result


def accept_proposal(mod,result,find_ini):
    """Commit only classification fields, after validating analyzed inputs."""
    mod=Path(mod).resolve(); proposal=result.get('_proposal')
    if not proposal: raise ValueError('No automatic proposal to accept.')
    old=read_section(mod,'thicc.json',{})
    keys=analysis_key(mod,find_ini,old)
    if keys!=proposal['keys']: raise ValueError('Mod or configuration changed during analysis. Run Force analyze again.')
    cfg=dict(old); roles={row[0]:row[1] for row in result['parts']}
    for key,role in [('skin','skin'),('freeze','frozen'),('move','garment')]: cfg[key]=[n for n,r in roles.items() if r==role]
    cfg['anatomy']=list(result['cfg']['anatomy'])
    cfg['virtual_subparts']=result['cfg'].get('virtual_subparts',{})
    # Commit accepted settings and the matching snapshot together. A rejected
    # proposal never reaches this function. Uncacheable analysis is removed.
    import copy
    accepted=copy.deepcopy(result)
    accepted['cfg'].update(cfg); accepted.pop('_proposal',None)
    keys=analysis_key(mod,find_ini,cfg)
    snapshot=wrap(dict(keys=keys,result=accepted,console=proposal['console'],seconds=proposal['seconds'],created_at=time.time(),detection_version=VERSION)) if proposal['cacheable'] else None
    write_sections(mod,{'thicc.json':cfg,'thicc_analysis_cache.json':snapshot},expected_settings=old,check_settings=True,invalidate_morphology_context=True)
    result.clear(); result.update(accepted)
    return result
