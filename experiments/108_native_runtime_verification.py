"""108 — verify installed WWMI dependency evidence without a runtime capture."""
EXPERIMENT_INFO = {
    'description':'108 - Native Geometry Runtime Dependency Audit',
    'objective':'Read installed runtime INI definitions and report static IA binding evidence and unresolved native candidates; never certify or exclude them.',
    'visual':'Console and JSON runtime dependency audit', 'batch':True, 'writes':False,
    'parameter_source':'protocol','parameters':'Read-only installed d3dx.ini candidate include graph; optional CLI runtime root','source_only':True,
}
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time


def run(root, output, runtime=None):
    from wwmi_body_discovery import discover_bodies, sections
    from wwmi_buffer_install import input_stamps
    from cache_storage import source_scope_key
    from _native_geometry_evidence import collect, evidence_for
    from _runtime_geometry_audit import runtime_root, inventory, inspect_definition, override_candidates, neutral_record
    root,output=Path(root).resolve(),Path(output).resolve()
    installed=runtime_root(root,runtime)
    if output.is_relative_to(root) or (installed and output.is_relative_to(installed)):
        raise ValueError('Output must be outside source mod and runtime installation')
    before=input_stamps([p for p in root.rglob('*') if p.is_file()]); uid=source_scope_key(root)
    output.mkdir(parents=True,exist_ok=False); start=time.perf_counter()
    bodies,reports=discover_bodies(root,validate=True); summaries=[]; details=[]; hazards=set()
    for body in bodies['bodies']:
        report=reports.get(body['id'])
        if report is None: continue
        sec=sections(root/body['ini'],root=root)
        trace=collect(sec,body['hooks'],report['resources'])
        evidence=[evidence_for(d,sec,trace) for d in report['draws'] if d['validation']=='unresolved']
        for e in evidence:
            e['source_file']=os.path.relpath(e['source_file'],root).replace('\\','/')
            hazards.update(e['hazards'])
        records=[neutral_record(e) for e in evidence]
        row={'body':body['ini'],'output_rows':dict(Counter(d['validation'] for d in report['draws'])),
             'incoming_candidates':sum(e['authored_incoming'] and e['match_range_contained'] for e in evidence),
             'strict_incoming':sum(e['strict_incoming'] for e in evidence),
             'neutral_blocking_records':len(records),'runtime_verified_native':0,
             'excluded_from_production':0,'production_errors':body['errors']}
        details.append({'body':body['ini'],'draws':records}); summaries.append(row)
        print('[108] '+json.dumps(row,ensure_ascii=False),flush=True)
    targets=sorted(h.split(':',1)[1] for h in hazards if h.startswith('uninspected_run:'))
    slots=sorted(h.split(':',1)[1] for h in hazards if h.startswith('checktextureoverride:'))
    inv={'definitions':{},'files':{},'issues':[],'exclusions':[],'bytes_read':0}
    runtime_report={'status':'runtime_root_not_found','runtime_verified':False,'targets':[],
                    'checktextureoverride_slots':slots,'unmodeled_commands':sorted(h for h in hazards if h.startswith('unmodeled_command:')),
                    'override_candidates':None,'coverage':'not_inspected'}
    if installed:
        print('[108] Reading candidate runtime include graph (no shader execution)...',flush=True)
        inv=inventory(installed)
        runtime_report.update(status='static_candidate_inventory_only',coverage='not_a_runtime_loader_or_capture',
                              targets=[inspect_definition(t,inv,installed) for t in targets],
                              override_candidates=override_candidates(inv,installed) if slots else None)
    else:
        runtime_report['targets']=[inspect_definition(t,inv,root) for t in targets]
    runtime_report.update(ini_files=len(inv['files']),ini_bytes=inv['bytes_read'],ini_sha256=inv['files'],
                          include_issues=inv['issues'],uninterpreted_exclusions=inv['exclusions'])
    short={'status':runtime_report['status'],'ini_files':len(inv['files']),
           'external_targets':len(targets),'targets_unique_definition':sum(t['definitions_found']==1 for t in runtime_report['targets']),
           'targets_with_explicit_ia_assignments':sum(bool(t['ia_assignments']) for t in runtime_report['targets']),
           'targets_missing_or_duplicate':sum(t['definitions_found']!=1 or bool(t['missing_targets'] or t['duplicate_targets']) for t in runtime_report['targets']),
           'checktextureoverride_slots':len(slots),'candidate_override_sections':(runtime_report['override_candidates'] or {}).get('candidate_sections'),
           'include_issues':len(inv['issues']),'uninterpreted_exclusions':len(inv['exclusions']),
           'runtime_verified_native':0}
    print('[108] runtime '+json.dumps(short,ensure_ascii=False),flush=True)
    for t in runtime_report['targets']:
        print('[108] external '+json.dumps({'target':t['target'],'definitions_found':t['definitions_found'],
              'sources':[x['file'] for x in t['sources']], 'explicit_ia_assignments':len(t['ia_assignments']),
              'resource_or_write_commands':len(t['resource_or_write_commands']), 'missing_targets':t['missing_targets'],
              'duplicate_targets':t['duplicate_targets'],'shader_files':[{'path':f['shader_path'],'available':bool(f['sha256'])} for f in t['shader_files']],
              'unmodeled_commands':len(t['unmodeled'])},ensure_ascii=False),flush=True)
    if runtime_report['override_candidates'] is not None:
        print('[108] override flags '+json.dumps(runtime_report['override_candidates']['flag_counts'],ensure_ascii=False),flush=True)
    if before!=input_stamps([p for p in root.rglob('*') if p.is_file()]) or uid!=source_scope_key(root):
        raise ValueError('Source mod changed')
    elapsed=time.perf_counter()-start
    (output/'108_summary.json').write_text(json.dumps({'bodies':summaries,'runtime':short,'source_uid':uid,'source_files_unchanged':len(before),'elapsed_seconds':elapsed},indent=2,ensure_ascii=False),encoding='utf-8')
    (output/'108_runtime_dependencies.json').write_text(json.dumps(runtime_report,indent=2,ensure_ascii=False),encoding='utf-8')
    (output/'108_native_draw_records.json').write_text(json.dumps(details,indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'[108] Elapsed {elapsed:.3f}s | source files unchanged={len(before)} | UID={uid}',flush=True)
    print('[Experiment 108 - Native Geometry Runtime Dependency Audit] completed.',flush=True)
    return summaries,short

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('mod',nargs='?'); parser.add_argument('--output'); parser.add_argument('--runtime-root'); args=parser.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'108_native_runtime_verification' if target else Path.cwd().parent/'experiment_results'/('108_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,output,args.runtime_root)
