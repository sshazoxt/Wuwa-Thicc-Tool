"""118 — validate production INI enrichment on the same inventory as Wardrobe."""
EXPERIMENT_INFO = {
    'description': '118 - 02L-C INI Enrichment Integration',
    'objective': 'Compare authored geometry against 114/114A without a second physical scan or classification',
    'visual': 'JSON and console; native GUI separately',
    'batch': True, 'writes': False, 'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'One Current physical inventory, local INI evidence, exact range selections',
}
import argparse
import json
import os
from pathlib import Path
import time
from physical_inventory import load_physical_inventory
from physical_wardrobe import PhysicalWardrobe, OVERVIEW
from physical_ini_enrichment import IniEnrichment


def run(root,output):
    root=Path(root).resolve(strict=True);output=Path(output).resolve()
    if output.is_relative_to(root):raise ValueError('Output must be outside source mod')
    started=time.perf_counter();inv=load_physical_inventory(root);scanned=time.perf_counter()
    view=PhysicalWardrobe(inv);before=(inv.resources,inv.positions,inv.groups,inv.records);initial=view.requests((OVERVIEW,));selected=view.selected
    e=IniEnrichment(inv);view.adopt_enrichment(e);enriched=time.perf_counter()
    assert view.inventory is inv and e.inventory is inv
    assert before==(inv.resources,inv.positions,inv.groups,inv.records)
    assert view.selected==selected and view.requests((OVERVIEW,))==initial
    # Expose every authored row through the same model. No physical island
    # loading is needed just to list authored names.
    view.set_scope(None);view.expanded.update(view.groups);view.expanded.update(('@physical:authored-extra','@physical:authored-unresolved'))
    rows=list(view.rows());keys={r.key for r in rows}
    assert all(view.draw_key(d) in keys for d in e.draws)
    samples=[];sampled=set()
    for d in e.draws.values():
        if d['inspection_status'] not in ('local_geometry','local_geometry_runtime_unverified'):continue
        rid=d['inspection_range_id'];r=e.ranges[rid]
        # One exact range per body and physical Position/Index/width/base
        # tuple. This samples selection data, not all ranges or native rendering.
        sample_key=(d['body_key'],r['position'],r['index'],r['index_width_bytes'],r['base_vertex'])
        if sample_key in sampled:continue
        sampled.add(sample_key);key=view.draw_key(d['id'])
        scene,clouds=view.scene(view.requests((key,)))
        assert len(scene)==1 and not clouds
        _,p,t,ids=scene[0]
        assert len(t)==r['triangles']-r['degenerate_triangles'] and len(p)==len(ids)
        samples.append({'draw':key,'body_key':d['body_key'],'range_id':rid,'vertices':len(p),'faces':len(t)})
    e._src.verify()
    summary=e.summary();summary.update(source=str(root),physical_inventory_preserved=True,physical_inventory_verification=inv.summary['verification'],
        physical_scan_seconds=scanned-started,enrichment_and_adoption_seconds=enriched-scanned,selection_seconds=time.perf_counter()-enriched,
        total_seconds=time.perf_counter()-started,physical_hypotheses=len(view.records),authored_rows=len(e.draws),sampled_ranges=len(samples),native_gui_executed=False,source_writes=False)
    output.mkdir(parents=True,exist_ok=False)
    report=e.report();report['selection_samples']=samples
    for name,data in [('summary',summary),('enrichment',report)]:
        (output/f'118_{name}.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('[118] '+json.dumps(summary,ensure_ascii=False),flush=True)
    print('[Experiment 118 - 02L-C INI Enrichment Integration] completed.',flush=True)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mod',nargs='?');parser.add_argument('--output')
    args=parser.parse_args();root=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'118_ini_enrichment_integration' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('118_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)
