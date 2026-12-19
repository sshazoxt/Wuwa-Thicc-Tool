"""114 — INI enrichment & multi-body reconciliation; source-only experiment."""
EXPERIMENT_INFO = {
    'description':'114 - INI Enrichment & Multi-body Reconciliation',
    'objective':'Enrich physical inventory with declared draw ranges, bodies, shared resources and manual role evidence without publishing anatomy',
    'visual':'Console, JSON, NPZ; no GUI','batch':True,'writes':False,
    'parameter_source':'protocol','source_only':True,
    'parameters':'Current physical inventory first; scoped INI discovery second; optional exact 113A draft via CLI',
}
import argparse
import json
import os
from pathlib import Path
import time
from _ini_enrichment import enrich
from _progressive_wardrobe import Session


def run(root,output,draft=None):
    t=time.perf_counter();s=Session(root,output);ready=time.perf_counter()
    if draft:s.restore(draft)
    summary,report=enrich(s)
    summary.update(inventory_seconds=ready-t,total_seconds=time.perf_counter()-t,manual_draft_supplied=bool(draft),anatomy_published=False)
    s._write('114_summary.json',summary)
    print('[114] '+json.dumps({k:v for k,v in summary.items() if k not in ('verification','discovery_issues')},ensure_ascii=False),flush=True)
    for b in report['inventory']['bodies']:
        rows=[d for d in report['draws'] if d['body_key']==b['body_key']]
        print('[114] '+b['ini']+' | '+str(len(rows))+' draw records | '+str(sum(d['status']=='local_geometry' for d in rows))+' renderable local | preparation errors='+str(len(b['errors'])),flush=True)
    print('[114] Source unchanged='+str(summary['verification']['passed'])+' | prior binary SHA256='+str(summary['verification']['hash_verified_files'])+' | additional SHA256='+str(summary['verification']['extra_hash_verified_files']),flush=True)
    print('[Experiment 114 - INI Enrichment & Multi-body Reconciliation] completed.',flush=True)
    return summary,report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');p.add_argument('--draft');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod first')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path(__file__).resolve().parents[1]/'experiment_results'/('114_'+time.strftime('%Y%m%d_%H%M%S')))
    run(root,Path(target)/'114_ini_enrichment',a.draft)
