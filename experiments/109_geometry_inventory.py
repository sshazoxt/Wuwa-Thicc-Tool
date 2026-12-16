"""109 — physical inventory without anatomical preparation or cache publication."""
EXPERIMENT_INFO = {
    'description':'109 - Buffer First Geometry Inventory',
    'objective':'Validate local geometry independently of unresolved draws and anatomical context.',
    'visual':'Console and JSON inventory', 'batch':True, 'writes':False,
    'parameter_source':'protocol', 'parameters':'Original positions and verified local indices, no detector/engine', 'source_only':True,
}
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time


def run(root, output):
    from wwmi_body_discovery import discover_bodies
    from wwmi_geometry_inventory import load_geometry_inventory
    from wwmi_buffer_install import input_stamps
    from cache_storage import source_scope_key
    root,output=Path(root).resolve(),Path(output).resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    before=input_stamps([p for p in root.rglob('*') if p.is_file()]); uid=source_scope_key(root)
    output.mkdir(parents=True,exist_ok=False); start=time.perf_counter()
    inv,reports=discover_bodies(root,validate=False); results=[]; inventory=[]
    for body in inv['bodies']:
        if body['id'] not in reports: continue
        t=time.perf_counter(); view=load_geometry_inventory(root,body['body_key'])
        counts=Counter(r['geometry_status'] for r in view.records)
        row={'body':view.ini, 'inventory_records':len(view.records), 'geometry_status':dict(counts),
             'local_draws':len(view.draws),'physical_blocks':len(view.blocks),'vertices':len(view.positions),
             'indices':len(view.indices),'vector_unavailable':sum(r['geometry_status']=='available' and not r['vector_available'] for r in view.records),
             'unassigned_position_candidates':len(view.unassigned_position_resources),
             'preparation_errors':list(view.preparation_errors),'anatomy_published':False,
             'elapsed_seconds':round(time.perf_counter()-t,3)}
        inventory.append({'body':view.ini,'records':view.records,'unassigned_position_resources':view.unassigned_position_resources})
        results.append(row); print('[109] '+json.dumps(row,ensure_ascii=False),flush=True)
        del view
    if before!=input_stamps([p for p in root.rglob('*') if p.is_file()]) or uid!=source_scope_key(root):
        raise ValueError('Source mod changed')
    elapsed=time.perf_counter()-start
    (output/'109_inventory.json').write_text(json.dumps(inventory,indent=2,ensure_ascii=False),encoding='utf-8')
    (output/'109_summary.json').write_text(json.dumps({'bodies':results,'source_uid':uid,'source_files_unchanged':len(before),'elapsed_seconds':elapsed},indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'[109] Elapsed {elapsed:.3f}s | source files unchanged={len(before)} | UID={uid}',flush=True)
    print('[Experiment 109 - Buffer First Geometry Inventory] completed.',flush=True)
    return results

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mod',nargs='?');parser.add_argument('--output');args=parser.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'109_geometry_inventory' if target else Path.cwd().parent/'experiment_results'/('109_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,output)
