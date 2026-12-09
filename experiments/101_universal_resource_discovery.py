"""Read-only discovery and independent detector input preparation."""
EXPERIMENT_INFO = {
    'description': '101 - Universal Resource Discovery',
    'objective': 'Discover all authored geometry, separate independent object/skeleton scopes, prepare detector-compatible inputs without running detectors.',
    'visual': 'Console, JSON inventory, canonical INI and binary detector inputs',
    'batch': True, 'writes': False, 'parameter_source': 'protocol',
    'parameters': 'Original buffers when backups exist; no morphology or automatic roles.',
    'source_only': True,
}
import argparse, os, json, time
from pathlib import Path
from wwmi_body_discovery import files, sections


def run(root, output):
    root=root.resolve(); output=output.resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    output.mkdir(parents=True,exist_ok=False)
    from wwmi_body_discovery import discover_bodies
    result, reports = discover_bodies(root, validate=True)
    bodies, inventory, issues = result['bodies'], result['inis'], result['issues']
    for b in bodies:
        hook_hash = b['object_hash']
        ini = root / b['ini']
        try:
            if b['errors']:
                b['detector_input'] = 'not_ready'
            else:
                from wwmi_body_input import export_body
                export_body(root, b, reports[b['id']], output/b['id'], evidence=True)
        except Exception as e:
            b['errors'].append(str(e)); issues.append(b['id']+': '+str(e)); b['detector_input']='not_ready'
        print(f"[101] {b['id']} | {b['ini']} | {hook_hash} | draws={len(b['draws'])} | vertices={b.get('vertices','?')} | {b.get('detector_input')} | {b['errors']}",flush=True)
    # Preserve structural status separately from downstream numerical export.
    result['canonical_export_complete'] = not issues and all(
        b.get('detector_input') in ('verified_canonical', 'local_only_canonical') for b in bodies)
    (output/'101_inventory.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'[101] INIs={len(inventory)} | candidates={len(bodies)} | global={sum(b.get("detector_input")=="verified_canonical" for b in bodies)} | local={sum(b.get("detector_input")=="local_only_canonical" for b in bodies)} | issues={len(issues)}',flush=True)
    print('[Experiment 101 - Universal Resource Discovery] completed.',flush=True)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('mod',nargs='?'); p.add_argument('--output'); a=p.parse_args()
    source=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: p.error('Select a mod or provide its path')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    out=Path(target)/'101_discovery' if target else Path.cwd().parent/'experiment_results'/('101_'+time.strftime('%Y%m%d_%H%M%S'))
    run(Path(source),out)
