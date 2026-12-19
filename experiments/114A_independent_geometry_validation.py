"""114A — Independent Geometry & Runtime Validation (inspection only)."""
EXPERIMENT_INFO = {
    'description':'114A - Independent Geometry & Runtime Validation',
    'objective':'Validate authored local Position/Index independently of uncertified runtime guards; preserve original draw status and anatomical dependencies',
    'visual':'Console, JSON, NPZ; no GUI','batch':True,'writes':False,
    'parameter_source':'protocol','source_only':True,
    'parameters':'Current physical inventory; original 114 evidence first; independent range validation second; optional exact 113A draft via CLI',
}
import argparse
import json
import os
from pathlib import Path
import time
from collections import Counter
from _independent_geometry import validate_independently
from _progressive_wardrobe import Session


def run(root,output,draft=None):
    t=time.perf_counter();s=Session(root,output);ready=time.perf_counter()
    if draft:s.restore(draft)
    summary,report=validate_independently(s)
    summary.update(inventory_seconds=ready-t,total_seconds=time.perf_counter()-t,manual_draft_supplied=bool(draft))
    s._write('114A_summary.json',summary)
    print('[114A] '+json.dumps({k:v for k,v in summary.items() if k!='verification'},ensure_ascii=False),flush=True)
    by_body={}
    for d in report['draws']:by_body.setdefault(d['body_key'],[]).append(d)
    for rows in by_body.values():
        print('[114A] '+rows[0]['body_id']+' | '+rows[0]['source_file']+' | '+json.dumps(dict(Counter(d['inspection_status'] for d in rows))),flush=True)
    print('[114A] Original local geometry retained='+str(summary['original_local_geometry_retained'])+'/'+str(summary['original_local_geometry_expected'])+' | recovered for inspection='+str(summary['recovered_local_geometry'])+' | runtime/anatomy not certified',flush=True)
    print('[114A] Source unchanged='+str(summary['verification']['passed'])+' | prior binary SHA256='+str(summary['verification']['hash_verified_files'])+' | additional SHA256='+str(summary['verification']['extra_hash_verified_files']),flush=True)
    print('[Experiment 114A - Independent Geometry & Runtime Validation] completed.',flush=True)
    return summary,report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');p.add_argument('--draft');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod first')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path(__file__).resolve().parents[1]/'experiment_results'/('114A_'+time.strftime('%Y%m%d_%H%M%S')))
    run(root,Path(target)/'114A_independent_geometry_validation',a.draft)
