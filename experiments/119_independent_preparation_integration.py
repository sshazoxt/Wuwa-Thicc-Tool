"""119 — production 02L-D preparation, no classifier or context publication."""
EXPERIMENT_INFO = {
    'description': '119 - 02L-D Independent Resource Preparation',
    'objective': 'Validate input resources and canonical physical mapping using the existing inventory and INI overlay',
    'visual': 'JSON and console', 'batch': True, 'writes': False,
    'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Every discovered body independently; no roles or pre-Analyze',
}
import argparse
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import time
from physical_inventory import load_physical_inventory
from physical_wardrobe import PhysicalWardrobe, OVERVIEW
from physical_ini_enrichment import IniEnrichment, LocalSource
from physical_input_preparation import prepare_body
from cache_storage import is_private


def run(root,output):
    root=Path(root).resolve(strict=True);output=Path(output).resolve()
    if output.is_relative_to(root):raise ValueError('Output must be outside source mod')
    output.mkdir(parents=True,exist_ok=False);started=time.perf_counter()
    inv=load_physical_inventory(root);scanned=time.perf_counter();view=PhysicalWardrobe(inv)
    e=IniEnrichment(inv);view.adopt_enrichment(e);enriched=time.perf_counter()
    before=deepcopy(e.report());physical=(inv.resources,inv.positions,inv.groups,inv.records);requests=view.requests((OVERVIEW,));selected=view.selected
    rows=[];dependencies=[]
    for body in e.bodies:
        with prepare_body(e,body['body_key'],workspace=output) as result:
            model=result['model'];r={k:v for k,v in result.items() if k not in ('model','evidence','body')}
            dependencies.extend(result['evidence']);rows.append(r)
            if result['preparation_status']=='pass':
                assert model.is_dir() and is_private(model)
                assert result['mapping']['verified_draws']==result['inspection_draws']
            else:assert model is None
        if model is not None:assert not model.exists()
        print(f"[119] {r['body_id']} | {r['ini']} | input={r['preparation_status']} | {r.get('reason',r.get('detector_input',''))}",flush=True)
    assert before==e.report() and physical==(inv.resources,inv.positions,inv.groups,inv.records)
    assert view.inventory is inv and view.requests((OVERVIEW,))==requests and view.selected==selected
    # Seal all previously hashed physical resources plus the authored overlay.
    check=LocalSource(inv);check.hashes.update(check.known);check.hashes.update(e._src.hashes)
    verification=check.verify()
    if not all(r.get('source_verification',{}).get('passed') for r in rows):raise RuntimeError('Body source verification failed')
    summary=dict(source=str(root),bodies=len(rows),preparation_status_counts=dict(Counter(r['preparation_status'] for r in rows)),
        dependency_status_counts=dict(Counter(d['status'] for d in dependencies)),dependency_blocker_counts=dict(Counter(k for d in dependencies for k in d['blockers'])),
        direct_remap_roundtrip_draws=sum(r.get('direct_remap_roundtrip_draws',0) for r in rows),
        canonical_mapping_draws=sum(r.get('mapping',{}).get('verified_draws',0) for r in rows if r['preparation_status']=='pass'),
        physical_inventory_preserved=True,inspection_preserved=True,physical_hypotheses=len(view.records),authored_rows=len(e.draws),
        physical_scan_seconds=scanned-started,enrichment_seconds=enriched-scanned,preparation_seconds=time.perf_counter()-enriched,
        total_seconds=time.perf_counter()-started,source_verification=verification,classification_executed=False,runtime_certified=False,anatomy_published=False,source_writes=False,body_results=rows)
    for name,data in [('summary',summary),('dependencies',{'draws':dependencies})]:
        (output/f'119_{name}.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('[119] '+json.dumps({k:v for k,v in summary.items() if k!='body_results'},ensure_ascii=False),flush=True)
    print('[Experiment 119 - 02L-D Independent Resource Preparation] completed.',flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod or provide its path')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'119_independent_preparation_integration' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('119_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)
