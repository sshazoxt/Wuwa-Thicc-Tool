"""Experiment-local producer trial. No changes to production modules or contracts.

Only the proposal/recovery prelude is replaced in a version-checked copy of
build_anatomy. All anatomical construction and existing validation are real.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import inspect
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
import numpy as np

from _progressive_wardrobe import Session
from _independent_geometry import validate_independently
from _ini_enrichment import LocalSource, discover_local

from physical_input_validation import Blocked, validate_input, global_namespace_declared, physical_mapping

ROLE_KEYS = {'skin':'skin', 'garment':'move', 'frozen':'freeze'}



def manual_config(cfg, names):
    """No inferred default role or implicit Anatomy. Every parent is explicit."""
    known = set(names); result = deepcopy(cfg)
    owners = {}
    for role, key in ROLE_KEYS.items():
        values = result.get(key, [])
        if not isinstance(values, list) or len(set(values)) != len(values):
            raise Blocked('Invalid role list: '+key)
        for n in values:
            if n not in known or n in owners:
                raise Blocked('Unknown or conflicting role: '+n)
            owners[n] = role
    missing = known-set(owners)
    if missing: raise Blocked('Missing explicit roles: '+', '.join(sorted(missing)))
    anatomy = result.get('anatomy', [])
    if not isinstance(anatomy,list) or len(set(anatomy))!=len(anatomy) or not anatomy or not set(anatomy)<=known:
        raise Blocked('Missing or invalid explicit Anatomy selection')
    if not result.get('skin'): raise Blocked('No explicit Skin selection')
    return result, owners


def draft_config(rows, report):
    evidence = report['roles']; proposals=evidence['range_role_evidence']
    if evidence['original_draft_conflicts'] or evidence['disputed_hypotheses']:
        raise Blocked('Conflicting or disputed physical draft; no automatic replacement')
    cfg={k:[] for k in ('skin','move','freeze','anatomy')}
    for row in rows:
        name=row['name']; item=proposals.get(row['inspection_range_id'],{})
        if item.get('status')!='uniform_full_draw_coverage' or item.get('role') not in ROLE_KEYS:
            raise Blocked('Incomplete or nonuniform manual coverage: '+name)
        cfg[ROLE_KEYS[item['role']]].append(name)
        if item['anatomy']:cfg['anatomy'].append(name)
    return manual_config(cfg,[r['name'] for r in rows])[0]


def explicit_from_result(result):
    """Control only, never mislabel automatic proposals as user selections."""
    cfg=deepcopy(result['cfg'])
    for role,key in ROLE_KEYS.items():cfg[key]=[r[0] for r in result['parts'] if r[1]==role]
    return manual_config(cfg,[r[0] for r in result['parts']])[0]


def make_producer():
    import detection_pipeline as dp
    source=inspect.getsource(dp.build_anatomy)
    if hashlib.sha256(source.encode()).hexdigest()!='627013032c80ca22b4e1a67ac44e96c2b6d5100f136c1687447a484babd7101b':
        raise RuntimeError('115 requires the 02K-E3 build_anatomy source; review before running on another base')
    begin='    from detection_cache import detection\n'
    end='    def role_for(n):\n'
    start=source.index(begin); stop=source.index(end,start)
    # Exact baseline is intentional: fail rather than apply to unknown code.
    expected='''    from detection_cache import detection
    automatic_evidence = detection(P0, faces, COMP,
                                  ini, draw_meta, M, load_bones, context=context)
'''
    if not source[start:stop].startswith(expected) or 'candidates = arf_diagnose(' not in source[start:stop]:
        raise RuntimeError('Unexpected producer proposal boundary; review experiment against new base')
    prelude='''    cfg, _manual_roles = _manual_config(cfg, DRAWS)
    inputs['cfg'] = cfg
    automatic_evidence = {}  # absent, not fabricated automatic evidence
    suggested = []
    explicit_skin = set(cfg['skin'])
    explicit_roles = set(_manual_roles)
    from anatomical_reconstruction import reconstruct
    reference = reconstruct(ini, draw_meta)
    recovered = []
    arf_ok = True  # no proposal-dependent recovery requested; reconstruction above must succeed
'''
    code=source[:start]+prelude+source[stop:]
    old='''        f = automatic_evidence[child_parent[n]]
        print('%s | auto=%s score=%s | effective=%s | manual=%s | anatomy=%s' %
              (n,f['role'],f['score'],role_for(n),n in explicit_roles,n in anatomy_names))'''
    new="""        print('%s | auto=not_requested | effective=%s | manual=%s | anatomy=%s' %
              (n,role_for(n),n in explicit_roles,n in anatomy_names))"""
    if code.count(old)!=1:raise RuntimeError('Unexpected producer logging boundary')
    code=code.replace(old,new)
    # The original function captures its own locals for the production packer.
    # Only add the capture callback before its diagnose return.
    marker='        return diagnostic\n'
    if code.count(marker)!=1:raise RuntimeError('Unexpected producer result boundary')
    code=code.replace(marker,"        _capture(locals(), diagnostic)\n"+marker)
    return source,code,dict(vars(dp),_manual_config=manual_config)


def call_producer(inputs, manual=False):
    """Capture actual producer arrays. No mock of skeleton/measure/validators."""
    import detection_pipeline as dp
    import morphology_context as mc
    import sys
    capture={}
    def take(d, result):
        if isinstance(result,dict) and result.get('ready'):
            capture['meta'],capture['arrays']=mc._pack(d)
    if manual and 'manual_roles' in inspect.signature(dp.build_anatomy).parameters:
        source=inspect.getsource(dp.build_anatomy)
        previous=sys.getprofile()
        def profile(frame,event,arg):
            if event=='return' and frame.f_code is dp.build_anatomy.__code__:take(frame.f_locals,arg)
        try:
            sys.setprofile(profile);result=dp.build_anatomy(inputs,manual_roles=True)
        finally:sys.setprofile(previous)
        capture['producer_source_sha256']=hashlib.sha256(source.encode()).hexdigest()
        # No dynamically generated variant after F: both hashes describe the same production source.
        capture['experimental_source_sha256']=capture['producer_source_sha256']
    elif manual:
        source,code,namespace=make_producer();namespace['_capture']=take
        exec(compile(code,'<experiment 115 proposal-independent producer>','exec'),namespace)
        result=namespace['build_anatomy'](inputs)
        capture['producer_source_sha256']=hashlib.sha256(source.encode()).hexdigest()
        capture['experimental_source_sha256']=hashlib.sha256(code.encode()).hexdigest()
    else:
        previous=sys.getprofile()
        def profile(frame,event,arg):
            if event=='return' and frame.f_code is dp.build_anatomy.__code__:take(frame.f_locals,arg)
        try:
            sys.setprofile(profile);result=dp.build_anatomy(inputs)
        finally:sys.setprofile(previous)
    return result,capture




def check_conflicts(inputs,cfg):
    _,roles=manual_config(cfg,inputs['DRAWS'])
    labels=np.zeros(inputs['N'],np.uint8); anatomy=set(cfg['anatomy'])
    for name,role in roles.items():
        ids=inputs['verts'](name); code=1+2*list(ROLE_KEYS).index(role)+int(name in anatomy)
        if np.any((labels[ids]!=0)&(labels[ids]!=code)):
            raise Blocked('Conflicting role or Anatomy on shared physical vertices: '+name)
        labels[ids]=code


def equal_context(a,b):
    am,bm=a['meta'],b['meta']; aa,ba=a['arrays'],b['arrays']
    return {'metadata_equal':am==bm,'array_inventory_equal':set(aa)==set(ba),
            'different_metadata':sorted(k for k in am.keys()|bm.keys() if am.get(k)!=bm.get(k)),
            'different_arrays':sorted(k for k in aa.keys()|ba.keys() if k not in aa or k not in ba or aa[k].dtype!=ba[k].dtype or not np.array_equal(aa[k],ba[k]))}


def validate_capture(result,capture,output,metadata=None):
    import cache_storage as storage
    from context_keys import plain
    if not result.get('ready') or 'meta' not in capture:raise Blocked('Producer not ready: '+'; '.join(result.get('warnings',[])))
    # This is the real 067 validation of serialized bytes, not just pack/unpack.
    result=plain({k:v for k,v in result.items() if k!='_context_stage'})
    storage._validate_analysis_067(result,metadata if metadata is not None else result['draw_meta'])
    p=output/'115_candidate_context.npz';np.savez(p,**capture['arrays'])
    record={'data':capture['meta'],'size':p.stat().st_size,'sha256':storage.sha256(p)}
    try:storage._validate_context_067(record,p,capture['meta']['vertices'],result)
    except BaseException:p.unlink(missing_ok=True);raise
    return result,record


def check_effective_conflicts(capture):
    meta, arrays = capture['meta'], capture['arrays']
    labels=np.zeros(meta['vertices'],np.uint8); anatomy=set(meta['anatomy_names'])
    roles={n:r for r,g in (('skin','skin'),('garment','garments'),('frozen','frozen')) for n in meta[g]}
    for i,name in enumerate(meta['names']):
        ids=np.unique(arrays[f'face_{i}']);code=1+2*list(ROLE_KEYS).index(roles[name])+int(name in anatomy)
        if np.any((labels[ids]!=0)&(labels[ids]!=code)):
            raise Blocked('Conflicting effective leaf role or Anatomy on shared vertices: '+name)
        labels[ids]=code


def verify_manual_result(cfg,result):
    _,roles=manual_config(cfg,[r[0] for r in result['parts']])
    # Virtual subparts may supply additional evidence, but may not silently
    # override a physical draft. Saved virtual policy equivalence is tested
    # separately by the control comparison (no new inference authorized).
    for r in result['parts']:
        if r[1]!=roles[r[0]]:raise Blocked('Producer changed manual parent role: '+r[0])
    if set(result['cfg']['anatomy'])!=set(cfg['anatomy']):raise Blocked('Producer changed explicit Anatomy')
    if result['cfg'].get('virtual_subparts',{})!=cfg.get('virtual_subparts',{}):
        raise Blocked('Producer proposed different virtual-subpart policies; manual reconciliation required')


def diagnostic(result):
    return {k:result.get(k) for k in ('ready','warnings','skeleton_status','stickman','height','landmarks','natural')}


def isolated_trial(model,cfg,output,origin):
    """Actual Analyze producer control and manual variant; cache fully disposable.

    model is a new canonical replica in the experiment temp directory. It is
    deliberately not marked private for the publication round trip: the actual
    production publisher refuses the private marker. CACHE_ROOT is redirected
    before any calls and the entire replica/cache is destroyed on exit.
    """
    import cache_storage as storage
    import detection_cache as dc
    import anatomical_reconstruction as arf
    from engine_input import load_input
    from analysis_context import AnalysisOptions, analysis_options
    import morphology_context as mc
    from accepted_context import read_accepted
    from wwmi_ini import find_ini
    from wwmi_multibuffer import find_multibuffer_ini
    from source_versions import session
    from context_keys import plain
    started=time.perf_counter(); report={'selection_origin':origin,'status':'blocked','isolated_publication':False,'accepted_readback':False,'forced_failure_control':False,'manual_classifier_calls':0,'manual_arf_calls':0}
    if storage.is_private(model) or not model.parent.name.startswith('115-private-'):
        raise RuntimeError('Isolated replica required')
    cache=model.parent/'isolated-cache'
    if cache.exists():raise RuntimeError('Fresh isolated cache required')
    opts=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='production')
    def inputs(settings):
        d=load_input(str(model),'diagnose',config_override=settings)
        # Avoid the optional eager numerical cache save; actual stage/publish
        # below uses the unchanged transactional writer, after all gates pass.
        d['persistent_key']=None
        return d
    def auto(settings):
        d=inputs(settings);validate_input(d)
        with patch.object(dc,'CACHEABLE',True),patch.object(dc,'FORCE',True):
            r,c=call_producer(d)
            report['automatic_cacheable']=bool(dc.CACHEABLE)
        return r,c
    def stop_detector(*a,**kw):
        report['manual_classifier_calls']+=1;raise RuntimeError('115 forced automatic proposal failure')
    def stop_arf(*a,**kw):
        report['manual_arf_calls']+=1;raise RuntimeError('115 forbidden ARF proposal')
    try:
        with patch.object(storage,'CACHE_ROOT',cache),analysis_options(opts):
            session(publish=False)
            if find_multibuffer_ini(model) is not None:raise Blocked('Canonical replica is not conventional input')
            storage.backup_originals(model,required=True)
            if cfg is None:
                r,seed=auto({});report['automatic_seed']=diagnostic(r);del seed
                if not r.get('ready') or not report['automatic_cacheable']:raise Blocked('No ready automatic control and no validated manual selection')
                cfg=explicit_from_result(r);del r;report['selection_origin']='automatic_control_replayed_not_user_manual'
            # Run the unmodified producer with precisely the same explicit roles.
            d=inputs(cfg);cfg,_=manual_config(d['cfg'],d['DRAWS']);report['input']=validate_input(d)
            check_conflicts(d,cfg)
            report['selection']={k:cfg.get(k) for k in ('skin','move','freeze','anatomy','virtual_subparts')}
            storage.write_section(model,'thicc.json',cfg)
            try:
                baseline,base=auto(cfg);report['conventional_control']=diagnostic(baseline);del baseline
            except (Exception,SystemExit) as exc:
                base={};report['conventional_control']={'error':str(exc)}
            # Negative control proves the existing path actually depends on automatic evidence.
            with patch.object(dc,'detection',side_effect=RuntimeError('115 forced automatic proposal failure')):
                try:call_producer(inputs(cfg))
                except RuntimeError as exc:
                    if str(exc)!='115 forced automatic proposal failure':raise
                    report['forced_failure_control']=True
            if not report['forced_failure_control']:raise RuntimeError('Negative control did not reach automatic proposal')
            with patch.object(dc,'detection',stop_detector),patch.object(arf,'diagnose',stop_arf),patch.object(dc,'CACHEABLE',True),patch.object(dc,'FORCE',False):
                result,capture=call_producer(inputs(cfg),manual=True)
            report['manual_diagnostic']=diagnostic(result)
            if report['manual_classifier_calls'] or report['manual_arf_calls']:raise Blocked('Proposal-dependent call in manual producer')
            if not result.get('ready'):raise Blocked('Manual anatomy not ready: '+'; '.join(result.get('warnings',[])))
            verify_manual_result(cfg,result)
            check_effective_conflicts(capture)
            if base and report.get('automatic_cacheable'):
                comparison=equal_context(base,capture);report['comparison']=comparison
                if not comparison['metadata_equal'] or not comparison['array_inventory_equal'] or comparison['different_arrays']:
                    raise Blocked('Numerical context differs from same-role conventional control')
            else:report['comparison']={'available':False,'reason':'Conventional producer did not produce a ready cacheable control'}
            # Run actual consumer validation before publication, then the actual
            # atomic publisher and read-only accepted consumer on the replica.
            from wwmi_ini import parse_draws
            metadata={};parse_draws(find_ini(str(model)),{},metadata)
            validated,record=validate_capture(result,capture,output,metadata)
            try:
                stage=result.get('_context_stage')
                if stage is None:raise Blocked('Existing publisher could not stage the manual result')
                accepted=deepcopy(cfg);accepted.update({k:validated['cfg'][k] for k in ('anatomy','virtual_subparts')})
                for role,key in ROLE_KEYS.items():accepted[key]=[r[0] for r in validated['parts'] if r[1]==role]
                validated['cfg'].update(accepted)
                keys=dc.analysis_key(model,find_ini,accepted)
                wrapper=dc.wrap({'keys':keys,'result':validated,'console':'Experiment 115 manual producer (disposable replica only)','seconds':time.perf_counter()-started,'created_at':time.time(),'detection_version':dc.VERSION})
                mc.publish_analysis(model,find_ini(str(model)),opts,cfg,accepted,wrapper,stage,accept=True)
                report['isolated_publication']=True
                with patch.object(dc,'detection',side_effect=AssertionError('Unexpected detection during readback')):
                    readback=read_accepted(model,accepted)
                if not readback or not readback['result']['ready']:raise Blocked('Existing accepted_context rejected isolated publication')
                report['accepted_readback']=True;report['contract_067_validated']=True
                wrong=deepcopy(accepted);wrong['anatomy']=[]
                if read_accepted(model,wrong):raise RuntimeError('Consumer accepted different Anatomy settings')
                report['changed_anatomy_rejected']=True
                report['producer_source_sha256']=capture['producer_source_sha256'];report['experimental_source_sha256']=capture['experimental_source_sha256']
                report['status']='pass';report['context_meta']=record['data']
            finally:
                # Do not deliver a loadable cache/context file to production.
                (output/'115_candidate_context.npz').unlink(missing_ok=True)
    except (Exception,SystemExit) as exc:
        report['reason']=str(exc);report['error_type']=type(exc).__name__
        if not isinstance(exc,(Blocked,ValueError,OSError,SystemExit)):report['status']='error'
    # Inspect only the disposable storage. Staged files are not active records.
    active=[]
    for path in cache.rglob('cache.json'):
        index=storage.read_json(path,{})
        if index.get('analysis') or index.get('morphology_context'):active.append(str(path.relative_to(cache)))
    report['isolated_active_records']=len(active)
    if report['status']!='pass' and active:
        report['isolated_publication_rejected']=True  # destroyed with replica; never a production write
    report['seconds']=time.perf_counter()-started
    return report


def dependency_paths(src,report):
    from wwmi_draw_resources import report_buffer_paths
    paths=set(report_buffer_paths(report));paths.update(Path(p) for p in report.get('included_files',[]))
    paths.add(Path(report['ini']))
    # Canonical environment resolution reads local INIs in these folders.
    for rel,e in src.s.initial.items():
        if Path(rel).suffix.casefold()=='.ini' and e['kind']=='file':paths.add(src.root/rel)
    for p in list(paths):
        rel=p.relative_to(src.root).as_posix()+'.orig'
        if rel in src.s.initial:paths.add(src.root/rel)
    for p in paths:src.digest(p)
    return paths






def run(root,output,draft=None):
    from wwmi_body_input import export_body
    from wwmi_geometry import named_draws
    from experiment_worker import saved_settings
    from wwmi_multibuffer import _mapped_config
    from types import SimpleNamespace
    started=time.perf_counter();root=Path(root).resolve();output=Path(output).resolve()
    if output.is_relative_to(root):raise ValueError('Output must be outside source mod')
    s=Session(root,output)
    if draft:s.restore(draft)
    summary,inspection=validate_independently(s);src=LocalSource(s)
    inventory,reports=discover_local(src);ranges={r['id']:r for r in inspection['ranges']}
    cfg_saved=saved_settings(root); rows=[]
    for body in inventory['bodies']:
        t=time.perf_counter();key=body['body_key'];result={'body_id':body['id'],'body_key':key,'ini':body['ini'],'status':'blocked','isolated_publication':False,'accepted_readback':False}
        selected=[r for r in inspection['draws'] if r['body_key']==key and r['status']!='unreachable']
        result['inspection_draws']=len(selected)
        try:
            if not selected or any(r['inspection_status'] not in ('local_geometry','local_geometry_runtime_unverified') for r in selected):raise Blocked('Missing physical geometry for one or more draws')
            if body.get('errors') or any(r['status']!='local_geometry' for r in selected):
                result['dependency_blockers']=[{'name':r['name'],'validation':r['validation'],'reason':r.get('reason'),'dependencies':r.get('dependency_evidence',{})} for r in selected if r['status']!='local_geometry' or body.get('errors')]
                raise Blocked('Existing preparation unresolved; physical inspection is not verified Vector/Blend/remap/runtime: '+'; '.join(body.get('errors',[])))
            if src.blocked:raise Blocked('External or unresolved declared paths; no preparation with sanitized dependencies')
            report=reports[body['id']];dependency_paths(src,report)
            # All paths accessed by the canonical reader must be manifest-local.
            if any(e['kind']=='link' for e in s.initial.values()):raise Blocked('Linked resources not supported in this isolated trial')
            with tempfile.TemporaryDirectory(prefix='115-private-',dir=output) as tmp:
                model=Path(tmp)/'replica'
                prepared=export_body(root,deepcopy(body),report,model)
                result['detector_input']=prepared.get('detector_input')
                result['bone_namespace']={k:prepared.get(k) for k in ('global_bones_verified','local_bones_verified','local_conflict')}
                if prepared.get('local_conflict'):raise Blocked('Conflicting local bone weights or namespaces')
                if prepared.get('detector_input')=='local_only_canonical' and global_namespace_declared(report):
                    raise Blocked('Global remap/skeleton declared but not verified; no legacy-local fallback')
                if prepared.get('detector_input') not in ('verified_canonical','local_only_canonical'):raise Blocked('Existing adapter cannot verify bone namespace')
                result['mapping']=physical_mapping(src,report,selected,ranges,model)
                cfg=None;origin='automatic_control_replayed_not_user_manual'
                if draft:
                    # Current visual choices cannot be applied to a different
                    # original geometry merely because indices match.
                    for r in selected:
                        p=ranges[r['inspection_range_id']]['position'];orig=p+'.orig'
                        if orig in s.initial and src.digest(root/p)!=src.digest(root/orig):raise Blocked('Draft Current geometry differs from Original: '+p)
                    cfg=draft_config(selected,inspection);origin='113A_manual_draft'
                elif cfg_saved and any(cfg_saved.get(k) for k in ('skin','move','freeze','anatomy','virtual_subparts')) and len(inventory['bodies'])==1:
                    # Existing exact mapping, including old display names.
                    # Saved virtual child policies require real geometry to map;
                    # do not infer them in this first experiment.
                    if cfg_saved.get('virtual_subparts'):raise Blocked('Saved virtual policies require exact leaf mapping; not yet supported by 115')
                    names=dict(named_draws(report));g=SimpleNamespace(metadata=names,faces=names)
                    cfg=_mapped_config(cfg_saved,g,root/body['ini']);manual_config(cfg,names);origin='saved_explicit_wardrobe'
                elif cfg_saved and len(inventory['bodies'])>1:
                    result['saved_settings_note']='Root settings not attributed to multiple bodies; control only, no user role migration'
                if not src.verify()['passed']:raise RuntimeError('Source changed before anatomy trial')
                body_out=output/body['id'];body_out.mkdir(exist_ok=True)
                result.update(isolated_trial(model,cfg,body_out,origin))
        except (Exception,SystemExit) as exc:
            result.update(reason=str(exc),error_type=type(exc).__name__)
            if not isinstance(exc,(Blocked,ValueError,OSError,SystemExit)):result['status']='error'
        result['body_seconds']=time.perf_counter()-t;rows.append(result)
        print('[115] '+body['id']+' | '+body['ini']+' | '+result['status']+' | '+str(result.get('reason','accepted readback passed')),flush=True)
    verification=src.verify()
    settings_unchanged=saved_settings(root)==cfg_saved
    verification['saved_settings_unchanged']=settings_unchanged
    verification['passed']=verification['passed'] and settings_unchanged
    final={'bodies':len(rows),'status_counts':dict(Counter(r['status'] for r in rows)),
           'isolated_accepted_readbacks':sum(bool(r['accepted_readback']) for r in rows),
           'production_published':False,'source_verification':verification,'inspection_preserved':True,
           'inspection_summary':summary,'discovery_issues':inventory.get('issues',[]),'manual_draft_supplied':bool(draft),'bodies_results':rows,'total_seconds':time.perf_counter()-started}
    s._write('115_summary.json',final)
    if not verification['passed']:raise RuntimeError('Source verification failed; results invalid')
    print('[115] '+json.dumps({k:v for k,v in final.items() if k not in ('bodies_results','inspection_summary','source_verification')}),flush=True)
    if final['status_counts'].get('error'):raise RuntimeError('115 encountered unexpected errors; see 115_summary.json')
    print('[Experiment 115 - Manual Anatomy Producer Compatibility] completed.',flush=True)
    return final
