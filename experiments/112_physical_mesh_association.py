"""112 — physical mesh association and island inventory (read-only)."""
EXPERIMENT_INFO = {
    'description': '112 - Physical Mesh Association & Island Inventory',
    'objective': 'Test full Position/Index topology and physical island mappings without INI or anatomy',
    'visual': 'Console, JSON, CSV, NPZ physical mapping',
    'batch': True,
    'writes': False,
    'parameter_source': 'protocol',
    'source_only': True,
    'parameters': 'Whole-stream Current hypotheses; no production cache publication',
}
import argparse
import csv
import json
import os
from pathlib import Path
import time
import tracemalloc

from _physical_mesh_association import inspect


def run(root,output):
    output=Path(output).resolve(); start=time.perf_counter()
    tracemalloc.start()
    try:
        summary,resources,positions,groups,records=inspect(root,output)
        _,peak=tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    for name,data in [('resources',resources),('positions',positions),('index_groups',groups),('associations',records)]:
        (output/f'112_{name}.json').write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    cols=['position','index','index_width_bytes','association_tier','result','vertices','triangles','out_of_range_indices','nondegenerate_triangles','degenerate_fraction','unique_nondegenerate_triangles','islands','referenced_vertices','mapping','elapsed_seconds']
    with (output/'112_associations.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore'); w.writeheader()
        for r in records: w.writerow({**r,**r['metrics']})
    summary.update(peak_traced_allocations_bytes=peak,memory_measurement='tracemalloc, not RSS',elapsed_seconds=time.perf_counter()-start)
    (output/'112_summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    print('[112] '+json.dumps({k:summary[k] for k in ('named_positions','named_indices','position_candidates','index_candidates','pairs_evaluated','group_status_counts','hypothesis_status_counts','mapping_files','timings_seconds')},ensure_ascii=False),flush=True)
    for g in groups:
        if g['named_index']:
            print(f"[112] {g['index']} | {g['status']} | {len(g['hypotheses'])} hypotheses",flush=True)
    v=summary['verification']
    print(f"[112] Elapsed {summary['elapsed_seconds']:.3f}s | source verification passed={v['passed']} | SHA256 verified files={v['hash_verified_files']} | peak traced allocations={peak/1048576:.2f} MiB",flush=True)
    print('[112] Current whole-stream hypotheses only; no INI or anatomy. Reports: '+str(output),flush=True)
    if not v['passed']:
        print('[Experiment 112 - Physical Mesh Association & Island Inventory] failed source verification.',flush=True)
        raise RuntimeError('Source inventory incomplete or changed; mapping reports not usable')
    print('[Experiment 112 - Physical Mesh Association & Island Inventory] completed.',flush=True)
    return summary,groups,records


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('mod',nargs='?'); parser.add_argument('--output')
    args=parser.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'112_physical_mesh_association' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('112_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,output)
