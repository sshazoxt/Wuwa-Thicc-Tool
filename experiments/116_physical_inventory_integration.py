"""116 — smoke/regression of the actual 02L-A production input API."""
EXPERIMENT_INFO = {
    'description': '116 - 02L-A Physical Inventory Integration',
    'objective': 'Verify production Buffer First input without INI or Analyze',
    'visual': 'JSON and console (no new GUI)',
    'batch': True, 'writes': False, 'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Current physical hypotheses only; bounded in-memory membership',
}
import argparse
import json
import os
from pathlib import Path
import time

from physical_inventory import load_physical_inventory


def run(root, output):
    root=Path(root).resolve(strict=True); output=Path(output).resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    start=time.perf_counter()
    inv=load_physical_inventory(root)
    scanned=time.perf_counter()
    records=inv.records; groups=inv.groups; samples=[]
    # One explicit diagnostic sample for each index with viable hypotheses.
    # This selection is not persisted and never decides game assembly or roles.
    by_id={r['id']:r for r in records}
    for group in groups:
        candidates=[by_id[h] for h in group['hypotheses'] if by_id[h]['result']=='viable_hypothesis']
        if not candidates: continue
        r=next((x for x in candidates if x['id']==group['preferred_hypothesis']),candidates[0])
        mesh=inv.mesh(r['id'])
        islands=inv.islands(r['id'])
        assert len(mesh.triangles)==r['metrics']['nondegenerate_triangles']
        assert len(islands)==r['metrics']['islands']
        assert len(mesh.vertex_indices)==r['metrics']['referenced_nondegenerate_vertices']
        samples.append({'id':r['id'],'position':r['position'],'index':r['index'],
                        'width':r['index_width_bytes'],'vertices':len(mesh.positions),
                        'triangles':len(mesh.triangles),'islands':len(islands),
                        'group_status':group['status'],'inspection_sample_only':True})
    summary=inv.summary
    summary.update(api='physical_inventory.load_physical_inventory',
                   sampled_meshes=len(samples),source_writes=False,
                   scan_seconds=scanned-start,sample_seconds=time.perf_counter()-scanned,
                   total_seconds=time.perf_counter()-start)
    output.mkdir(parents=True,exist_ok=False)
    for name,data in [('summary',summary),('inventory',{'resources':inv.resources,'positions':inv.positions,
                                                        'groups':groups,'records':records,'samples':samples})]:
        (output/f'116_{name}.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('[116] '+json.dumps({k:summary[k] for k in ('named_positions','named_indices','hypothesis_status_counts','retained_mappings','retained_mapping_bytes','sampled_meshes','scan_seconds','sample_seconds','total_seconds')},ensure_ascii=False),flush=True)
    print('[116] Source verified; physical hypotheses only. No INI, roles, anatomy or cache publication.',flush=True)
    print('[Experiment 116 - 02L-A Physical Inventory Integration] completed.',flush=True)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('mod',nargs='?'); parser.add_argument('--output')
    args=parser.parse_args()
    root=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'116_physical_inventory_integration' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('116_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)
