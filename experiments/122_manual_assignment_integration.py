"""122 — verify explicit Wardrobe via the production input bridge/worker."""
EXPERIMENT_INFO = {
    'description': '122 - 02L-F Manual Assignment Fallback',
    'objective': 'Replay complete existing proposals as explicit roles, disable automatic classification during manual construction, validate isolated accepted context and review boundaries',
    'visual': 'JSON and console', 'batch': True, 'writes': False,
    'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Automatic controls replayed explicitly; not user ground truth. No production settings or writes',
}
import argparse
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
import cache_storage as storage
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import IniEnrichment, LocalSource
from physical_wardrobe import PhysicalWardrobe, OVERVIEW
from wwmi_body_analysis import catalog, prepare_body, DetectionReview
from analysis_worker import diagnose


def replay(view, key, control, *, aliases=None):
    """Only exact, complete whole-draw control proposals; no invented roles."""
    if control.get('split_parents') or control.get('cfg',{}).get('virtual_subparts'):
        raise ValueError('Control has island assignments; whole-draw replay not equivalent')
    parts=control.get('parts',[])
    roles={r[0]:r[1] for r in parts}
    anatomy=control.get('cfg',{}).get('anatomy',[])
    if len(roles)!=len(parts):raise ValueError('Control draw names are not unique')
    if aliases is not None:
        inverse={v:k for k,v in aliases.items()}
        if set(roles)!=set(inverse) or not set(anatomy)<=set(inverse):raise ValueError('Direct control mapping differs')
        roles={inverse[n]:r for n,r in roles.items()};anatomy=[inverse[n] for n in anatomy]
    view.set_authored_body(key);view.adopt_detection_review(key,roles,anatomy)
    return view.manual_request()


def trial(data,e,view,key,row,workspace):
    from wwmi_body_input import select_body
    from accepted_context import read_accepted, read_settings
    import detection_cache, anatomical_reconstruction
    b=select_body(data['inventory'],key); lease=None;aliases=None
    try:
        if b.get('errors')==['Unresolved or invalid DrawIndexed resource bindings']:
            row['route']='private_offline_review';lease=DetectionReview(data,key,e,workspace=workspace);model=lease.model
        else:
            row['route']='stable_existing_catalog';model,_=prepare_body(data,key,enrichment=e)
        control=diagnose(model,['--force','--wardrobe','automatic'])
        row.update(control_ready=bool(control.get('ready')),control_warnings=control.get('warnings',[]),selection_origin='automatic_control_replayed_not_user_manual')
        if not control.get('_proposal'):raise ValueError('No complete automatic control proposal available')
        if data['direct']:
            from physical_wardrobe import ManualAssignment
            # Derive aliases using the same exact physical mapping as GUI.
            names=tuple(d['name'] for d in b['draws'])
            aliases=ManualAssignment(e,key,names,{}).direct_names(model)
        request=replay(view,key,control,aliases=aliases);request.bind(data)
        if lease is not None:lease.configure_manual(request)
        else:request.install_settings(model)
        def forbidden(*a,**kw):
            raise AssertionError('Automatic classification invoked during explicit Wardrobe')
        row['manual_attempted']=True
        with patch.object(detection_cache,'detection',forbidden),patch.object(anatomical_reconstruction,'diagnose',forbidden):
            result=diagnose(model,['--force','--wardrobe','preserve','--manual-roles'])
        if result.get('_cache',{}).get('source')=='inventory_only':raise ValueError('Manual producer returned inventory only: '+'; '.join(result.get('warnings',[])))
        if result.get('_proposal'):raise RuntimeError('Manual result became automatic proposal')
        row.update(manual_ready=bool(result.get('ready')),manual_warnings=result.get('warnings',[]),parts=len(result.get('parts',[])))
        from physical_input_validation import explicit_roles
        expected=explicit_roles(request.cfg,request.names)
        expected_anatomy=set(request.cfg['anatomy'])
        if aliases is not None:
            expected={aliases[n]:r for n,r in expected.items()};expected_anatomy={aliases[n] for n in expected_anatomy}
        if lease is not None:lease.manual_result(result)
        if len(result.get('parts',[]))!=len(expected) or {r[0]:r[1] for r in result['parts']}!=expected or set(result.get('cfg',{}).get('anatomy',[]))!=expected_anatomy:
            raise RuntimeError('Manual assignments not preserved')
        row['explicit_roles_preserved']=True;row['automatic_classifier_disabled']=True
        if lease is None and row['manual_ready']:
            accepted=read_accepted(model,read_settings(model));row['isolated_accepted']=bool(accepted.get('result',{}).get('ready') and accepted.get('keys'))
            if not row['isolated_accepted']:raise RuntimeError('Existing contract did not read back manual context')
            second=diagnose(model,[]);row['normal_cache_hit']=second.get('_cache',{}).get('source')=='full_cache'
            if not row['normal_cache_hit']:raise RuntimeError('Manual context not recovered by ordinary Analyze')
        row['status']='review_only' if lease is not None else 'manual_ready' if row['manual_ready'] else 'manual_incomplete'
    finally:
        if lease is not None:
            lease.close()
            if Path(lease.model).exists():raise RuntimeError('Private review was not removed')


def run(root,output):
    root=Path(root).resolve(strict=True);output=Path(output).resolve();old_cache=storage.CACHE_ROOT.resolve()
    if output.is_relative_to(root) or output.is_relative_to(old_cache):raise ValueError('Output must be outside source and production cache')
    output.mkdir(parents=True,exist_ok=False);started=time.perf_counter()
    inv=load_physical_inventory(root);e=IniEnrichment(inv);view=PhysicalWardrobe(inv);view.adopt_enrichment(e)
    before=deepcopy(e.report());physical=(inv.resources,inv.positions,inv.groups,inv.records);rows=[]
    with tempfile.TemporaryDirectory(prefix='122-private-',dir=output) as d:
        temp=Path(d);isolated=temp/'isolated-cache'
        with patch.object(storage,'CACHE_ROOT',isolated):
            data=catalog(root)
            for b in data['inventory']['bodies']:
                begun=time.perf_counter();key=b['body_key'];row=dict(body_id=b['id'],body_key=key,ini=b['ini'],route='not_prepared',manual_attempted=False,isolated_accepted=False,normal_cache_hit=False);rows.append(row)
                try:
                    if data['direct']:
                        # Same exact source dependency verification as 120; no
                        # direct model may publish or create originals at source.
                        from experiment_worker import prepare_snapshot
                        from wwmi_draw_resources import report_buffer_paths
                        replica=temp/('direct-'+b['id']);prepare_snapshot(root,replica)
                        report=data['reports'][b['id']];src=LocalSource(inv)
                        paths={root/r['ini'] for r in data['inventory']['inis']};paths.update(report_buffer_paths(report));paths.update(Path(p) for p in report['included_files'])
                        for p in paths:
                            for source in (p,Path(str(p)+'.orig')):
                                if not source.is_file():continue
                                real=src.path(source);copy=replica/real.relative_to(root)
                                if not copy.is_file() or storage.sha256(copy)!=src.digest(real):raise ValueError('Incomplete direct snapshot: '+str(real.relative_to(root)))
                        (replica/storage.PRIVATE_MARKER).unlink();cd=catalog(replica)
                        if not cd['direct'] or len(cd['inventory']['bodies'])!=1:raise ValueError('Different direct snapshot catalog')
                        ce=IniEnrichment(load_physical_inventory(replica));cv=PhysicalWardrobe(ce.inventory);cv.adopt_enrichment(ce)
                        trial(cd,ce,cv,cd['inventory']['bodies'][0]['body_key'],row,temp);row['route']='direct_snapshot'
                    else:trial(data,e,view,key,row,temp)
                except (ValueError,OSError,SystemExit) as exc:row.update(status='blocked',reason=str(exc),error_type=type(exc).__name__)
                except Exception as exc:row.update(status='error',reason=str(exc),error_type=type(exc).__name__)
                row['seconds']=time.perf_counter()-begun
                print(f"[122] {row['body_id']} | {row['ini']} | {row['route']} | {row['status']} | accepted={row['isolated_accepted']}",flush=True)
    if storage.CACHE_ROOT.resolve()!=old_cache:raise RuntimeError('Production cache scope not restored')
    assert before==e.report() and physical==(inv.resources,inv.positions,inv.groups,inv.records)
    check=LocalSource(inv);check.hashes.update(check.known);check.hashes.update(e._src.hashes);verification=check.verify()
    summary=dict(source=str(root),bodies=len(rows),status_counts=dict(Counter(r['status'] for r in rows)),route_counts=dict(Counter(r['route'] for r in rows)),manual_attempts=sum(r['manual_attempted'] for r in rows),isolated_accepted_readbacks=sum(r['isolated_accepted'] for r in rows),normal_cache_hits=sum(r['normal_cache_hit'] for r in rows),physical_inventory_preserved=True,authored_rows=len(e.draws),source_verification=verification,production_published=False,runtime_certified=False,source_writes=False,total_seconds=time.perf_counter()-started,body_results=rows)
    (output/'122_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('[122] '+json.dumps({k:v for k,v in summary.items() if k!='body_results'},ensure_ascii=False),flush=True)
    if summary['status_counts'].get('error'):raise RuntimeError('122 encountered unexpected errors; see summary')
    print('[Experiment 122 - 02L-F Manual Assignment Fallback] completed.',flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod or provide its path')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'122_manual_assignment_integration' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('122_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)
