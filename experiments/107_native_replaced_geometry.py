"""107 — audit unresolved draw provenance without changing production."""
EXPERIMENT_INFO = {
    'description':'107 - Native & Replaced Geometry Evidence',
    'objective':'Distinguish incoming game stream candidates from unresolved replacement geometry without executing runtime commands.',
    'visual':'Console and JSON evidence per draw', 'batch':True, 'writes':False,
    'parameter_source':'protocol','parameters':'Read-only authored and strict provenance','source_only':True,
}
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time


def run(root, output):
    from wwmi_body_discovery import discover_bodies, sections
    from wwmi_buffer_install import input_stamps
    from cache_storage import source_scope_key
    from _native_geometry_evidence import collect, evidence_for
    root,output=Path(root).resolve(),Path(output).resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    before=input_stamps([p for p in root.rglob('*') if p.is_file()]); uid=source_scope_key(root)
    output.mkdir(parents=True,exist_ok=False); start=time.perf_counter()
    inventory,reports=discover_bodies(root,validate=True); summaries=[]; details=[]
    for body in inventory['bodies']:
        report=reports.get(body['id'])
        if report is None: continue
        sec=sections(root/body['ini'],root=root)
        trace=collect(sec,body['hooks'],report['resources'])
        unresolved=[d for d in report['draws'] if d['validation']=='unresolved']
        evidence=[evidence_for(d,sec,trace) for d in unresolved]
        counts=Counter(x['status'] for x in evidence)
        row={'body':body['ini'],'output_rows':dict(Counter(d['validation'] for d in report['draws'])),
             'unresolved_audited':len(evidence),'origin_evidence':dict(counts),
             'unresolved_by_component':dict(sorted(Counter(x['component'] for x in evidence).items())),
             'match_range_contained':sum(x['match_range_contained'] for x in evidence),
             'authored_incoming':sum(x['authored_incoming'] for x in evidence),
             'strict_incoming':sum(x['strict_incoming'] for x in evidence),
             'uninspected_runtime_operations':sorted({h for e in evidence for h in e['hazards']}),
             'production_errors':body['errors']}
        for e in evidence: e['source_file']=os.path.relpath(e['source_file'],root).replace('\\','/')
        details.append({'body':body['ini'],'draws':evidence}); summaries.append(row)
        print('[107] '+json.dumps(row,ensure_ascii=False),flush=True)
    if before!=input_stamps([p for p in root.rglob('*') if p.is_file()]) or uid!=source_scope_key(root):
        raise ValueError('Source mod changed')
    elapsed=time.perf_counter()-start
    (output/'107_summary.json').write_text(json.dumps({'bodies':summaries,'source_uid':uid,'source_files_unchanged':len(before),'elapsed_seconds':elapsed},indent=2,ensure_ascii=False),encoding='utf-8')
    (output/'107_draw_evidence.json').write_text(json.dumps(details,indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'[107] Elapsed {elapsed:.3f}s | source files unchanged={len(before)} | UID={uid}',flush=True)
    print('[Experiment 107 - Native & Replaced Geometry Evidence] completed.',flush=True)
    return summaries

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('mod',nargs='?');parser.add_argument('--output');args=parser.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'107_native_replaced_geometry' if target else Path.cwd().parent/'experiment_results'/('107_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,output)
