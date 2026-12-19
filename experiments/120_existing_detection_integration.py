"""120 — exercise the E input bridge and the unchanged Detection worker."""
EXPERIMENT_INFO = {
    'description': '120 - 02L-E Existing Detection Integration',
    'objective': 'Validate existing Detection on prepared bodies, stable cache readback and private offline proposals without authorizing output',
    'visual': 'JSON and console', 'batch': True, 'writes': False,
    'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Automatic control proposals; accept only on disposable stable inputs in an isolated cache; no production settings or writes',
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


def stable_trial(model, expected, row):
    from detection_cache import accept_proposal
    from accepted_context import read_accepted, read_settings
    from wwmi_ini import find_ini
    # Controlled automatic proposal in an isolated cache only. This is not a
    # substitute for preserving the real user's saved roles during GUI Analyze.
    result=diagnose(model,['--force','--wardrobe','automatic'])
    names=[r[0] for r in result.get('parts',[])]
    if expected is not None and (len(names)!=len(expected) or set(names)!=set(expected)):
        raise RuntimeError('Detector did not preserve the canonical draw inventory')
    row.update(parts=len(names),detector_ready=bool(result.get('ready')),warnings=result.get('warnings',[]),
               detector_cache=result.get('_cache',{}).get('source'),isolated_accepted=False,normal_cache_hit=False)
    if result.get('ready') and result.get('_proposal',{}).get('cacheable'):
        accept_proposal(model,result,find_ini)
        accepted=read_accepted(model,read_settings(model))
        row['isolated_accepted']=bool(accepted.get('result',{}).get('ready') and accepted.get('keys'))
        if not row['isolated_accepted']:raise RuntimeError('Existing contract 067 did not read back accepted control')
        second=diagnose(model,[])
        row['normal_cache_hit']=second.get('_cache',{}).get('source')=='full_cache'
        if not row['normal_cache_hit']:raise RuntimeError('Ordinary Analyze did not restore accepted control')
    row['status']='classified' if row['detector_cache']!='inventory_only' else 'detector_review'


def direct_trial(root, data, e, temp, row):
    from experiment_worker import prepare_snapshot
    from wwmi_draw_resources import report_buffer_paths
    from wwmi_ini import parse_draws, find_ini
    from wwmi_multibuffer import find_multibuffer_ini
    # The standard direct route remains unchanged. The Director's existing
    # snapshot helper copies only conventional inputs. Verify exact dependencies
    # and reject incomplete replicas rather than run a different model.
    replica=temp/'direct-copy';prepare_snapshot(root,replica)
    b=data['inventory']['bodies'][0] if data['inventory']['bodies'] else None
    src=LocalSource(e.inventory)
    paths={Path(root)/r['ini'] for r in data['inventory']['inis']}
    if b is not None and b['id'] in data['reports']:
        report=data['reports'][b['id']];paths.update(report_buffer_paths(report));paths.update(Path(p) for p in report['included_files'])
    for p in paths:
        for source in (p,Path(str(p)+'.orig')):
            if not source.is_file():continue
            real=src.path(source);copy=replica/real.relative_to(root)
            if not copy.is_file() or storage.sha256(copy)!=src.digest(real):
                raise ValueError('Direct snapshot does not contain exact dependency: '+str(real.relative_to(root)))
    # Only this newly created disposable replica becomes a production-shaped
    # model, under the already isolated CACHE_ROOT, never the source itself.
    (replica/storage.PRIVATE_MARKER).unlink()
    copy_data=catalog(replica)
    if not copy_data['direct']:raise ValueError('Direct snapshot has different catalog route')
    key=copy_data['inventory']['bodies'][0]['body_key'] if copy_data['inventory']['bodies'] else None
    model,_=prepare_body(copy_data,key)
    # The direct legacy parser has its own established names; do not
    # substitute the authored catalog's canonical naming on this route.
    if find_multibuffer_ini(root) is None:
        expected=list(parse_draws(find_ini(str(root))))
        if find_multibuffer_ini(model) is not None or list(parse_draws(find_ini(model)))!=expected:
            raise ValueError('Direct snapshot draw inventory differs')
    else:
        expected=None  # preserve the multibuffer detector's established naming
        if find_multibuffer_ini(model) is None:raise ValueError('Direct multibuffer snapshot changed route')
    stable_trial(model,expected,row)


def run(root,output, *, inspect_catalog=None):
    root=Path(root).resolve(strict=True);output=Path(output).resolve()
    if output.is_relative_to(root):raise ValueError('Output must be outside source mod')
    output.mkdir(parents=True,exist_ok=False);started=time.perf_counter()
    inv=load_physical_inventory(root);e=IniEnrichment(inv);view=PhysicalWardrobe(inv);view.adopt_enrichment(e)
    before=deepcopy(e.report());physical=(inv.resources,inv.positions,inv.groups,inv.records);requests=view.requests((OVERVIEW,))
    rows=[];old_cache=storage.CACHE_ROOT.resolve()
    with tempfile.TemporaryDirectory(prefix='120-private-',dir=output) as d:
        temp=Path(d);isolated=temp/'isolated-cache'
        if isolated.is_relative_to(root) or isolated.is_relative_to(old_cache):raise ValueError('Isolated cache overlaps a production directory')
        with patch.object(storage,'CACHE_ROOT',isolated):
            data=catalog(root)
            if inspect_catalog is not None:
                inspect_catalog(data, e)
            for b in data['inventory']['bodies']:
                begun=time.perf_counter();key=b['body_key'];row=dict(body_id=b['id'],body_key=key,ini=b['ini'],authored_errors=b['errors'],isolated_accepted=False,normal_cache_hit=False)
                rows.append(row)
                try:
                    if data['direct']:
                        row['route']='direct_snapshot';direct_trial(root,data,e,temp,row)
                    elif b['errors']==['Unresolved or invalid DrawIndexed resource bindings']:
                        row['route']='private_offline_review';lease=DetectionReview(data,key,e,workspace=temp)
                        try:
                            result=diagnose(lease.model,['--force','--wardrobe','automatic']);roles=lease.roles(result)
                            view.adopt_detection_review(key,roles)
                            row.update(status='review_only',parts=len(roles),detector_ready=bool(result.get('ready')),warnings=result.get('warnings',[]),role_counts=dict(Counter(roles.values())),detector_cache=result.get('_cache',{}).get('source'))
                        finally:lease.close()
                        if Path(lease.model).exists():raise RuntimeError('Private review not removed')
                    else:
                        row['route']='stable_existing_catalog';model,body=prepare_body(data,key,enrichment=e)
                        stable_trial(model,list(body['draw_ranges']),row)
                except (ValueError,OSError,SystemExit) as exc:
                    row.update(status='blocked',reason=str(exc),error_type=type(exc).__name__)
                except Exception as exc:
                    row.update(status='error',reason=str(exc),error_type=type(exc).__name__)
                row['seconds']=time.perf_counter()-begun
                print(f"[120] {row['body_id']} | {row['ini']} | {row['route']} | {row['status']} | accepted={row['isolated_accepted']}",flush=True)
    if storage.CACHE_ROOT.resolve()!=old_cache:raise RuntimeError('Production cache scope not restored')
    assert before==e.report() and physical==(inv.resources,inv.positions,inv.groups,inv.records) and view.requests((OVERVIEW,))==requests
    check=LocalSource(inv);check.hashes.update(check.known);check.hashes.update(e._src.hashes);verification=check.verify()
    summary=dict(source=str(root),bodies=len(rows),status_counts=dict(Counter(r['status'] for r in rows)),route_counts=dict(Counter(r['route'] for r in rows)),isolated_accepted_readbacks=sum(r['isolated_accepted'] for r in rows),normal_cache_hits=sum(r['normal_cache_hit'] for r in rows),physical_inventory_preserved=True,authored_rows=len(e.draws),source_verification=verification,production_published=False,runtime_certified=False,source_writes=False,total_seconds=time.perf_counter()-started,body_results=rows)
    (output/'120_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('[120] '+json.dumps({k:v for k,v in summary.items() if k!='body_results'},ensure_ascii=False),flush=True)
    if summary['status_counts'].get('error'):raise RuntimeError('120 encountered unexpected errors; see summary')
    print('[Experiment 120 - 02L-E Existing Detection Integration] completed.',flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod or provide its path')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'120_existing_detection_integration' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('120_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)
