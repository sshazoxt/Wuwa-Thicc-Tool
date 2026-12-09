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
from analysis_context import AnalysisOptions, AnalysisPolicy, analysis_options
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


def hashes(mod, ini, options=None, *, geometry_hash=None):
    options = options or AnalysisOptions()
    mode = options.effective_detection_mode

    mod = Path(mod)
    mesh = mod / 'Meshes'
    pos = mesh / 'Position.buf.orig'

    if not pos.is_file():
        pos = mesh / 'Position.buf'

    from source_versions import detection_keys

    keys = detection_keys(mode, options.debug)
    if options.analysis_profile == 'research':
        from cache_storage import is_private
        if not is_private(mod):
            raise ValueError('Research analysis requires a private experiment snapshot')
        for field in ('detectors_hash', 'analysis_hash'):
            keys[field] = digest([(field, keys[field]), ('profile', 'research')])

    keys['mesh_hash'] = geometry_hash if geometry_hash is not None else digest([
        ('geometry', ini_geometry_signature(ini)),
        ('position', pos),
        ('Index.buf', mesh / 'Index.buf'),
        ('Blend.buf', mesh / 'Blend.buf'),
        ('BlendRemapVertexVG.buf',
         mesh / 'BlendRemapVertexVG.buf')
    ])

    # Canonical body activation changes ARF/default-reference inputs even
    # when all geometry bytes and DrawIndexed ranges are identical. Keep the
    # historical key for unaffected bodies and conventional mods.
    from wwmi_body_analysis import scope_for_model
    scope = scope_for_model(mod)
    if scope is not None and scope['body'].get('virtual_activation'):
        keys['mesh_hash'] = digest([
            ('geometry', keys['mesh_hash']),
            ('body_default_states', scope['body']['default_states']),
        ])

    from experiment_cache import active
    if active(mod):
        # Branch conditions may change without changing DrawIndexed ranges.
        keys['experiment_ini_hash'] = digest([('ini',Path(ini))])
    return keys


def miss_reason(old, keys, fields):
    if not old: return 'missing, invalid or old schema'
    changed=[k for k in fields if old.get(k)!=keys.get(k)]
    return 'changed: '+', '.join(changed) if changed else 'invalid payload or part inventory'


def read(mod, name, expected=None, *, local=False):
    try:
        import experiment_cache as ec
        data=ec.read(mod,name,expected) if expected is not None and ec.active(mod) else read_section(mod, name, {}, shared=not local)
        if data['schema']==SCHEMA and isinstance(data['payload'],dict) and data['integrity']==digest([('payload',data['payload'])]): return data['payload']
    except (OSError,ValueError,TypeError,KeyError,AttributeError): pass
    return {}


def wrap(payload):
    from source_versions import assert_unchanged
    source=assert_unchanged()
    result=payload.get('result')
    if isinstance(result,dict) and result.get('multibuffer'):
        from wwmi_multibuffer import pack_viewer_layout
        payload=dict(payload,result=dict(result,viewer_layout=pack_viewer_layout(result['viewer_layout'])))
    payload=plain(dict(payload,source_application_hash=source['application_hash']))
    return dict(schema=SCHEMA,integrity=digest([('payload',payload)]),payload=payload)


def write(mod,name,payload,expected=None):
    wrapper=wrap(payload)
    try:
        import experiment_cache as ec
        if expected is not None and ec.active(mod): ec.write(mod,name,expected,wrapper)
        else: write_section(mod,name,wrapper)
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
    keys=hashes(mod,ini,options); old=read(mod,name,keys) if not FORCE else {}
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
            old.update(keys,parts=parts,console=report,raw_console=raw); write(mod,name,old,keys)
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
        write(mod,name,dict(**keys,parts=parts,console=console,seconds=seconds,created_at=time.time(),detection_version=VERSION),keys)
    else:
        CACHEABLE=False
        print('[Cache] Inputs changed during detection; snapshot not saved.')
    return attach_arf_evidence(parts,P,context,deferred_error) if mode=='fast' else parts


def anatomy_settings(cfg):
    from morphology_context import ANATOMICAL_SETTINGS
    return {k: cfg.get(k, {} if k in ('virtual_subparts', 'landmarks') else [])
            for k in ANATOMICAL_SETTINGS}


def analysis_key(mod, find_ini, cfg, *, authored_ini=None, inputs=None):
    if authored_ini is None:
        h = hashes(mod, find_ini(str(mod)))
    else:
        from wwmi_multibuffer import analysis_inputs, geometry_signature, legacy_geometry_signature
        from experiment_cache import active
        signature = legacy_geometry_signature if active(mod) else geometry_signature
        geometry_hash = signature(analysis_inputs(authored_ini) if inputs is None else inputs)
        h = hashes(mod, authored_ini, geometry_hash=geometry_hash)
    h['config_hash'] = digest([('anatomy', anatomy_settings(cfg))])
    from experiment_cache import identity
    h['mod_path'] = identity(mod)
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


def diagnose(mod,run,find_ini,force=False,*,automatic_proposal=None,options=None):
    """057: Analyze resolves cache validity and Wardrobe policy independently.

    Normal Analyze and Save and Analyze enter this same path after the GUI
    saves its current settings. Explicit Force retains the 056 contract.
    """
    global FORCE,LAST_SOURCE,CACHEABLE
    from cache_storage import is_private
    opts=options or AnalysisOptions()
    requested_proposal=automatic_proposal
    policy=AnalysisPolicy(force=bool(force), automatic_proposal=bool(force) if automatic_proposal is None else bool(automatic_proposal))
    if opts.analysis_profile=='research' and not is_private(mod):
        raise ValueError('Research analysis requires a private experiment snapshot')
    from wwmi_multibuffer import analysis_inputs, diagnose_model, find_multibuffer_ini, unpack_viewer_layout
    authored_ini = find_multibuffer_ini(mod)
    previous_force=FORCE
    force, automatic_proposal = policy.force, policy.automatic_proposal
    try:
        with analysis_options(opts):
            print('[Analysis 056] profile=%s | mode=%s | debug=%s | action=%s | wardrobe=%s' % (opts.analysis_profile,opts.effective_detection_mode,opts.debug,'force' if policy.force else 'analyze','automatic' if policy.automatic_proposal else 'preserve'),flush=True)
            from source_versions import session, assert_unchanged
            from cache_storage import is_private
            session(publish=not is_private(mod))
            FORCE=force; LAST_SOURCE='real'; CACHEABLE=True; start=time.perf_counter()
            mod=Path(mod).resolve(); ini=authored_ini or find_ini(str(mod)); name='thicc_analysis_cache.json'
            if authored_ini is None:
                backup_originals(mod)
            inputs=analysis_inputs(authored_ini) if authored_ini is not None else None
            def key(cfg, *, refresh=False):
                return analysis_key(mod, find_ini, cfg, authored_ini=authored_ini,
                                    inputs=None if refresh else inputs)
            initial_settings=read_section(mod,'thicc.json',{}) or {}
            keys=key(initial_settings)
            old=read(mod,name,keys) if not force else {}
            result=old.get('result')
            if old.get('keys')==keys and isinstance(result,dict) and all(k in result for k in ('parts','cfg','landmarks','natural','draw_meta','role_evidence','ready','subparts','split_parents','full_body','ini','warnings')) and isinstance(old.get('console'),str):
                assert_unchanged()
                print('[Analysis 057] Analyze HIT -> Restore (Wardrobe unchanged)',flush=True)
                print('[Cache] FULL HIT — complete analysis loaded. Use Analyze > Force analyze to rebuild.',flush=True)
                current = read_section(mod, 'thicc.json', {})
                if key(current, refresh=True) != keys:
                    raise ValueError('Anatomical inputs changed while loading analysis. Analyze again.')
                refresh_cached_config(result, current)
                if result.get('multibuffer'):
                    result['viewer_layout']=unpack_viewer_layout(result['viewer_layout'])
                # Cached diagnostics may originate in a previous temporary snapshot.
                from experiment_cache import active
                if active(mod): result['ini']=str(ini)
                print('[Cache] Historical analysis report (not recalculated):', flush=True)
                print(old['console'],end='')
                result['_cache']=dict(source='full_cache',seconds=time.perf_counter()-start,original_seconds=old.get('seconds',0))
                print('[Cache 055] Full analysis restored %.3fs; current morphology preserved.' % result['_cache']['seconds'], flush=True)
                return result
            reason='forced' if force else miss_reason(old.get('keys',{}),keys,tuple(keys))
            # A normal Analyze miss must rebuild from original geometry, not
            # silently reuse detector evidence from an older Wardrobe state.
            # Explicit preserve/automatic callers retain their chosen policy.
            first_automatic=False
            if not force:
                FORCE=True
                force=True
                has_wardrobe=any(initial_settings.get(k) for k in
                                 ('skin','freeze','move','anatomy','virtual_subparts'))
                # Only an unconfigured production mod (or Reset Automatic)
                # gets initial roles published automatically. Private research
                # callers never have their input Wardrobe silently replaced.
                first_automatic=(requested_proposal is None and
                                 opts.analysis_profile=='production' and
                                 not is_private(mod) and not has_wardrobe)
                automatic_proposal=first_automatic
                print('[Analysis 057] Analyze MISS -> Force + %s | %s' %
                      ('Initial Automatic' if first_automatic else 'Preserve',reason),flush=True)
            else:
                print('[Analysis 057] Explicit Force + %s' %
                      ('Automatic Proposal' if automatic_proposal else 'Preserve'),flush=True)
            print('[Cache] Full analysis MISS:',reason,flush=True)
            tee=Tee(sys.stdout)
            with contextlib.redirect_stdout(tee), contextlib.redirect_stderr(tee):
                if authored_ini is not None:
                    result=diagnose_model(authored_ini,run,initial_settings,automatic=automatic_proposal,owner=mod)
                else:
                    result=run(str(mod),'diagnose',automatic_proposal=True) if automatic_proposal else run(str(mod),'diagnose')
            seconds=time.perf_counter()-start
            assert_unchanged()
            if isinstance(result,dict):
                staged=result.pop('_context_stage',None)
                # ARF has finished. Export passive evidence only; the per-run resolver
                # captures geometry and cannot cross the worker/GUI pickle boundary.
                from detection002.fusion import DeferredARFEvidence
                evidence = result.get('role_evidence')
                if isinstance(evidence, dict):
                    result['role_evidence'] = {
                        name: dict(record.items()) if isinstance(record, DeferredARFEvidence) else record
                        for name, record in evidence.items()
                    }
                if automatic_proposal:
                    result['_proposal'] = dict(keys=keys, console=tee.buffer.getvalue(), seconds=seconds, cacheable=CACHEABLE and key(read_section(mod,'thicc.json',{}), refresh=True)==keys, options=dict(debug=opts.debug, detection_mode=opts.detection_mode, analysis_profile=opts.analysis_profile))
                    if staged is not None: result['_proposal']['context_stage']=staged
                    print('[Cache] Automatic proposal: effective snapshot not replaced.')
                    if first_automatic:
                        if result.get('ready') and result['_proposal']['cacheable']:
                            accept_proposal(mod,result,find_ini)
                            print('[Analysis 057] Initial automatic Wardrobe saved; matching analysis cached.',flush=True)
                        else:
                            result.pop('_proposal',None)
                            print('[Analysis 057] Initial analysis incomplete or uncacheable; settings retained.',flush=True)
                elif not CACHEABLE:
                    print('[Cache] Full snapshot not saved because detector errors were reported.')
                elif key(read_section(mod,'thicc.json',{}), refresh=True)==keys:
                    payload=dict(keys=keys,result=result,console=tee.buffer.getvalue(),seconds=seconds,created_at=time.time(),detection_version=VERSION)
                    if staged is not None and not is_private(mod) and result.get('ready'):
                        from morphology_context import publish_analysis
                        publish_analysis(mod,ini,opts,initial_settings,initial_settings,wrap(payload),staged)
                    else:
                        write(mod,name,payload,keys)
                else: print('[Cache] Inputs changed during analysis; full snapshot not saved.')
                result['_cache']=dict(source=LAST_SOURCE,seconds=seconds,original_seconds=seconds)
            return result

    finally:
        FORCE=previous_force


def accept_proposal(mod,result,find_ini):
    """Commit only classification fields, after validating analyzed inputs."""
    mod=Path(mod).resolve(); proposal=result.get('_proposal')
    if not proposal: raise ValueError('No automatic proposal to accept.')
    opts=AnalysisOptions(**proposal['options']) if 'options' in proposal else AnalysisOptions()
    with analysis_options(opts):
        started=time.perf_counter()
        old=read_section(mod,'thicc.json',{})
        authored_ini=None
        if result.get('multibuffer'):
            from wwmi_multibuffer import find_multibuffer_ini
            authored_ini=find_multibuffer_ini(mod)
            if authored_ini is None:
                raise ValueError('Mod structure changed during analysis. Run Force analyze again.')
        keys=analysis_key(mod,find_ini,old,authored_ini=authored_ini)
        checked=time.perf_counter()
        if keys!=proposal['keys']: raise ValueError('Mod or configuration changed during analysis. Run Force analyze again.')
        cfg=dict(old); roles={row[0]:row[1] for row in result['parts']}
        for key,role in [('skin','skin'),('freeze','frozen'),('move','garment')]: cfg[key]=[n for n,r in roles.items() if r==role]
        cfg['anatomy']=list(result['cfg']['anatomy'])
        cfg['virtual_subparts']=result['cfg'].get('virtual_subparts',{})
        # Commit accepted settings and the matching snapshot together. A rejected
        # proposal never reaches this function. Uncacheable analysis is removed.
        # Only cfg and the outer mapping are mutated; wrap() constructs its own
        # plain snapshot recursively. Preserve all other result data without copying.
        accepted=dict(result)
        accepted['cfg']=dict(result['cfg'])
        accepted['cfg'].update(cfg); accepted.pop('_proposal',None)
        # Geometry and detector keys were verified above. Only anatomy settings
        # change here; publication still independently verifies staged inputs.
        keys=dict(keys,config_hash=digest([('anatomy', anatomy_settings(cfg))]))
        prepared=time.perf_counter()
        snapshot=wrap(dict(keys=keys,result=accepted,console=proposal['console'],seconds=proposal['seconds'],created_at=time.time(),detection_version=VERSION)) if proposal['cacheable'] else None
        wrapped=time.perf_counter()
        from experiment_cache import active, write as write_experiment
        if active(mod):
            # An accepted experimental proposal only changes disposable settings.
            write_sections(mod,{'thicc.json':cfg},expected_settings=old,check_settings=True)
            if snapshot is not None: write_experiment(mod,'thicc_analysis_cache.json',keys,snapshot)
        elif not __import__('cache_storage').is_private(mod) and snapshot is not None and proposal.get('context_stage') is not None and result.get('ready'):
            from morphology_context import publish_analysis
            publish_analysis(mod,authored_ini or find_ini(str(mod)),opts,old,cfg,snapshot,proposal['context_stage'],accept=True)
        else:
            write_sections(mod,{'thicc.json':cfg,'thicc_analysis_cache.json':snapshot},expected_settings=old,check_settings=True,invalidate_morphology_context=True)
        result.clear(); result.update(accepted)
        finished=time.perf_counter()
        print('[Proposal 074] validation %.3f s | preparation %.3f s | snapshot %.3f s | publication %.3f s | total %.3f s' % (checked-started,prepared-checked,wrapped-prepared,finished-wrapped,finished-started),flush=True)
        print('[Patch 074] Startup Auto-Analysis & Proposal Optimization completed.',flush=True)
        return result
