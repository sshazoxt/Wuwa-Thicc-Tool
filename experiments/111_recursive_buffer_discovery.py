"""111 — recursive physical buffer discovery without INI or anatomy."""
EXPERIMENT_INFO = {
    'description': '111 - Recursive Buffer Discovery',
    'objective': 'Discover physical buffers without parsing INI or anatomy',
    'visual': 'Console, JSON, CSV',
    'batch': True,
    'writes': False,
    'parameter_source': 'protocol',
    'source_only': True,
    'parameters': 'Read-only physical discovery; no production cache publication',
}
import argparse
import csv
import json
import os
from pathlib import Path
import time
import tracemalloc

from _physical_buffer_discovery import discover_physical


def run(root, output):
    root=Path(root).resolve(strict=True); output=Path(output).resolve()
    if output.is_relative_to(root):
        raise ValueError('Output must be outside source mod')
    output.mkdir(parents=True,exist_ok=False)
    start=time.perf_counter()
    tracemalloc.start()
    try:
        summary,rows=discover_physical(root)
        _,peak=tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    summary['peak_traced_allocations_bytes']=peak
    summary['memory_measurement']='tracemalloc during discovery; not process RSS'
    def write_json(name,data):
        (output/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    write_json('111_resources.json',rows)
    with (output/'111_resources.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['path','kind','bytes','status','reason','name_hints','layout_hypotheses','sample_bytes','sha256','original_backup'])
        for r in rows:
            writer.writerow([r['path'],r['kind'],r['size'],r['status'],r['reason'], ';'.join(r.get('name_hints',[])),
                             ';'.join(l['layout']+':'+l['evidence'] for l in r['layouts']),r['sample_bytes'],r['sha256'] or '',
                             (r.get('original_backup') or {}).get('path','')])
    summary['elapsed_seconds']=time.perf_counter()-start
    write_json('111_summary.json',summary)
    print('[111] '+json.dumps({k:summary[k] for k in ('regular_files','status_counts','layout_hypotheses','timings_seconds')},ensure_ascii=False),flush=True)
    v=summary['verification']
    print(f"[111] Elapsed {summary['elapsed_seconds']:.3f}s | source verification passed={v['passed']} | SHA256 verified files={v['hash_verified_files']} | stamp entries={v['stamp_entries']} | peak traced allocations={peak/1048576:.2f} MiB",flush=True)
    print('[111] No confirmed mesh/body/anatomy; no INI parsed. Reports: '+str(output),flush=True)
    if not v['passed']:
        print('[Experiment 111 - Recursive Buffer Discovery] failed source verification.',flush=True)
        raise RuntimeError('Source inventory incomplete or changed; inspect 111_summary.json')
    print('[Experiment 111 - Recursive Buffer Discovery] completed.',flush=True)
    return summary,rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('mod',nargs='?'); parser.add_argument('--output')
    args=parser.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source:
        parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'111_recursive_buffer_discovery' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('111_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,output)
