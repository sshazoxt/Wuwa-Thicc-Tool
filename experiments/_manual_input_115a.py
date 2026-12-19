"""115A: independent, read-only preparation evidence before classification.

The authored runtime report stays immutable. An offline projection is allowed
only after proving invariant local inputs or validating the existing authored
Blend/per-vertex global-remap input contract.
No runtime certification, source install, user-role invention or contract change.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
import json
import numpy as np

from _progressive_wardrobe import Session
from _ini_enrichment import enrich, draw_vertices
from _physical_mesh_association import BudgetError
from _independent_geometry import independent_overlay, eligibility
from physical_input_validation import (resource_candidates, remap_evidence, inspect_draw, project_report, verify_direct_remap_roundtrip)
from _manual_anatomy_115 import (Blocked, ROLE_KEYS, manual_config, isolated_trial,
    physical_mapping, dependency_paths, global_namespace_declared)












def select_roles(saved, body, inventory, report, explicit):
    from wwmi_geometry import named_draws
    from wwmi_multibuffer import _mapped_config
    names=dict(named_draws(report));key=body['body_key']
    if explicit is not None and key in explicit:
        cfg=deepcopy(explicit[key]);manual_config(cfg,names)
        if cfg.get('virtual_subparts'):raise Blocked('Explicit virtual leaf policies require exact mapping')
        return cfg,'explicit_test_roles_not_113A'
    if saved and any(saved.get(k) for k in ('skin','move','freeze','anatomy','virtual_subparts')):
        if len(inventory['bodies'])!=1:return None,'automatic_control_replayed_not_user_manual'
        if saved.get('virtual_subparts'):raise Blocked('Saved virtual leaf policies require exact mapping')
        g=SimpleNamespace(metadata=names,faces=names)
        cfg=_mapped_config(saved,g,Path(report['ini']));manual_config(cfg,names)
        return cfg,'saved_explicit_wardrobe'
    return None,'automatic_control_replayed_not_user_manual'


def run(root,output,explicit=None,*,experiment='115A'):
    names={'115A':'Independent Manual Input Preparation',
           '115A1':'Windows Path Normalization & Round-trip Validation'}
    name=names[experiment]
    from wwmi_body_input import export_body
    from experiment_worker import saved_settings
    started=time.perf_counter();root=Path(root).resolve();output=Path(output).resolve()
    if output.is_relative_to(root):raise ValueError('Output must be outside source mod')
    s=Session(root,output);captured={}
    def after(s,src,summary,baseline,raw,budget):
        captured.update(src=src,inventory=baseline['inventory'],reports={r['body_id']:p for r,(p,d) in zip(baseline['draws'],raw)})
        return independent_overlay(s,src,summary,baseline,raw,budget)
    summary,inspection=enrich(s,after_baseline=after)
    src=captured['src'];inventory=captured['inventory'];reports=captured['reports'];ranges={r['id']:r for r in inspection['ranges']}
    saved=saved_settings(root); rows=[]; all_evidence=[]
    if explicit is not None and (not isinstance(explicit,dict) or set(explicit)-{b['body_key'] for b in inventory['bodies']}):
        raise ValueError('Explicit role map must use exact discovered body keys')
    for body in inventory['bodies']:
        t=time.perf_counter();key=body['body_key'];result={'body_id':body['id'],'body_key':key,'ini':body['ini'],'status':'blocked','preparation_status':'blocked','accepted_readback':False,'isolated_publication':False,'original_preparation_errors':body.get('errors',[])}
        selected=[r for r in inspection['draws'] if r['body_key']==key and r['status']!='unreachable']
        result['inspection_draws']=len(selected); ev=[]
        try:
            report=reports.get(body['id']);
            if not report or not selected:raise Blocked('No named geometry for body')
            from wwmi_geometry import named_draws
            named=dict(named_draws(report))
            # Read available explicit roles before attempting preparation; role
            # failure does not prevent independent dependency diagnostics.
            cfg=None;origin='unavailable';role_error=None
            try:cfg,origin=select_roles(saved,body,inventory,report,explicit)
            except (ValueError,OSError,KeyError,TypeError) as exc:role_error=str(exc)
            result['selection_origin']=origin
            if role_error:result['selection_blocker']=role_error
            if saved and len(inventory['bodies'])>1 and origin=='automatic_control_replayed_not_user_manual':result['saved_settings_note']='Root roles not attributed to sibling bodies'
            roles={n:(role,n in cfg['anatomy']) for role,k in ROLE_KEYS.items() for n in cfg.get(k,[])} if cfg else {}
            for row in selected:
                try:e=inspect_draw(src,report,named[row['name']],row,ranges)
                except (ValueError,OSError,BudgetError) as exc:
                    e={'name':row['name'],'body_key':key,'range_id':row['inspection_range_id'],
                       'original_status':row['status'],'original_validation':row['validation'],
                       'inspection_status':row['inspection_status'],'status':'blocked',
                       'blockers':['dependency_read_or_budget_failure'],'reason':str(exc)}
                if row['name'] in roles:e['explicit_role'],e['explicit_anatomy']=roles[row['name']]
                else:e['explicit_role']='unassigned';e['explicit_anatomy']=None
                ev.append(e);all_evidence.append(e)
            result['dependency_status_counts']=dict(Counter(e['status'] for e in ev))
            result['dependency_blocker_counts']=dict(Counter(x for e in ev for x in e['blockers']))
            if any(e['status']=='blocked' for e in ev):raise Blocked('Required dependencies remain unverified; see per-draw evidence')
            # Missing unrelated texture declarations do not invalidate the bytes;
            # incomplete includes can change semantics, so do not project them.
            if any(x['kind'] in ('include','recursive_include') for x in src.blocked):raise Blocked('Unresolved include; source draw inventory may be incomplete')
            if any(e['kind']=='link' for e in s.initial.values()):raise Blocked('Linked resources not supported in isolated preparation')
            dependency_paths(src,report)
            original=deepcopy(report); projected=project_report(report,selected,ev)
            if report!=original:raise AssertionError('Authored report mutated')
            count=sum(e['status']=='offline_projection_candidate' for e in ev)
            result['projected_draws']=count
            if body.get('errors') and (not count or set(body['errors'])!={'Unresolved or invalid DrawIndexed resource bindings'}):
                raise Blocked('Other body inventory errors remain: '+'; '.join(body['errors']))
            candidate=deepcopy(body)
            # Only the specific old aggregate status can be superseded, AFTER
            # every draw has passed independent evidence, not by skipping checks.
            if count:candidate['errors']=[]
            with tempfile.TemporaryDirectory(prefix='115-private-',dir=output) as tmp:
                model=Path(tmp)/'replica'; prepared=export_body(root,candidate,projected,model)
                result['detector_input']=prepared.get('detector_input')
                result['bone_namespace']={k:prepared.get(k) for k in ('global_bones_verified','local_bones_verified','local_conflict')}
                if prepared.get('local_conflict'):raise Blocked('Conflicting local bone weights or namespaces')
                if prepared.get('detector_input')=='local_only_canonical' and global_namespace_declared(report):raise Blocked('Declared global namespace not verified; no legacy fallback')
                if prepared.get('detector_input') not in ('verified_canonical','local_only_canonical'):raise Blocked('Canonical namespace not verified')
                result['mapping']=physical_mapping(src,projected,selected,ranges,model)
                result['direct_remap_roundtrip_draws']=verify_direct_remap_roundtrip(src,model,result['mapping'],selected,ranges,ev)
                # Validate the exact canonical input even without a ready role selection.
                from _manual_anatomy_115 import validate_input
                from engine_input import load_input
                from unittest.mock import patch
                import cache_storage as storage
                # No production initialization: load_input may consult cache.
                with patch.object(storage,'CACHE_ROOT',Path(tmp)/'input-check-cache'):
                    data=load_input(str(model),'diagnose',config_override=cfg or {})
                    result['canonical_input_validation']=validate_input(data)
                del data
                result['preparation_status']='pass';result['preparation_route']='independent_offline_projection' if count else 'existing_adapter'
                if not src.verify()['passed']:raise RuntimeError('Source changed before trial')
                if role_error:raise Blocked('Explicit selection not ready: '+role_error)
                body_out=output/body['id'];body_out.mkdir(exist_ok=True)
                result.update(isolated_trial(model,cfg,body_out,origin))
        except (Exception,SystemExit) as exc:
            result.update(reason=str(exc),error_type=type(exc).__name__)
            if not isinstance(exc,(Blocked,ValueError,OSError,SystemExit,BudgetError)):result['status']='error'
        result['body_seconds']=time.perf_counter()-t;rows.append(result)
        print(f'[{experiment}] '+body['id']+' | '+body['ini']+' | input='+result['preparation_status']+' | anatomy='+result['status']+' | '+str(result.get('reason','accepted readback passed')),flush=True)
    verification=src.verify();verification['saved_settings_unchanged']=saved_settings(root)==saved
    verification['passed']=verification['passed'] and verification['saved_settings_unchanged']
    final={'bodies':len(rows),'status_counts':dict(Counter(r['status'] for r in rows)),
           'preparation_status_counts':dict(Counter(r['preparation_status'] for r in rows)),
           'draw_dependency_status_counts':dict(Counter(e['status'] for e in all_evidence)),
           'draw_dependency_blocker_counts':dict(Counter(x for e in all_evidence for x in e['blockers'])),
           'offline_bone_route_counts':dict(Counter(e.get('offline_bone_route','not_evaluated') for e in all_evidence)),
           'direct_remap_roundtrip_draws':sum(r.get('direct_remap_roundtrip_draws',0) for r in rows),
           'isolated_accepted_readbacks':sum(bool(r['accepted_readback']) for r in rows),
           'production_published':False,'runtime_certified':False,'inspection_preserved':True,'source_verification':verification,
           'inspection_summary':summary,'discovery_issues':inventory.get('issues',[]),'bodies_results':rows,'total_seconds':time.perf_counter()-started}
    s._write(f'{experiment}_dependencies.json',{'draws':all_evidence,'inspection_report':'114A_geometry_validation.json','runtime_certified':False})
    s._write(f'{experiment}_summary.json',final)
    if not verification['passed']:raise RuntimeError('Source verification failed; results invalid')
    print(f'[{experiment}] '+json.dumps({k:v for k,v in final.items() if k not in ('bodies_results','inspection_summary','source_verification')}),flush=True)
    if final['status_counts'].get('error'):raise RuntimeError(f'{experiment} encountered unexpected errors; see summary')
    print(f'[Experiment {experiment} - {name}] completed.',flush=True)
    return final
