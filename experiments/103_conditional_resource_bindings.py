"""Read-only inventory of correlated DrawIndexed resource alternatives."""
EXPERIMENT_INFO = {
    'description': '103 - Conditional Resource Bindings',
    'objective': 'Compare authored draws with resolved binding alternatives; retain all unproved and native/runtime cases.',
    'visual': 'Console, JSON per-body counts and binding evidence',
    'batch': True, 'writes': False, 'parameter_source': 'protocol',
    'parameters': 'Full index validation, no Detection or Morphology.',
    'source_only': True,
}
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
import os
from pathlib import Path
import time


def run(root, output):
    from wwmi_body_discovery import discover_bodies
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.is_relative_to(root):
        raise ValueError('Output must be outside source mod')
    start = time.perf_counter()
    output.mkdir(parents=True, exist_ok=False)
    inventory, reports = discover_bodies(root, validate=True)
    summary = []
    for body in inventory['bodies']:
        report = reports.get(body['id'])
        if report is None:
            print(f"[103] {body['ini']} | no resource report | {body['errors']}", flush=True)
            continue
        counts = Counter(d['validation'] for d in report['draws'])
        authored = defaultdict(Fraction)
        resolved = Fraction(0)
        reasons = Counter()
        unreachable = Counter()
        detail = []
        for draw in report['draws']:
            evidence = draw.get('conditional_binding', {})
            n = evidence.get('variants', 0)
            authored[evidence.get('authored_validation', draw['validation'])] += Fraction(1, n or 1)
            if n:
                resolved += Fraction(1, n)
            elif evidence:
                (unreachable if draw['validation']=='unreachable' else reasons)[evidence['reason']] += 1
            if evidence:
                detail.append({k: draw[k] for k in ('component','source_section','source_file','source_line','count','start','base_vertex','conditions','bindings','position','index','validation','conditional_binding')} | ({'reachability':draw['reachability']} if 'reachability' in draw else {}))
        if any(v.denominator != 1 for v in [*authored.values(), resolved]):
            raise ValueError('Incomplete binding alternatives in inventory')
        row = {'body':body['ini'], 'authored':{k:int(v) for k,v in authored.items()},
               'resolved_authored_conditionals':int(resolved), 'output_rows':dict(counts),
               'pending_reasons':dict(reasons), 'unreachable_reasons':dict(unreachable), 'errors':body['errors']}
        summary.append(row)
        (output / (body['id']+'_conditional_bindings.json')).write_text(json.dumps(detail, indent=2, ensure_ascii=False), encoding='utf-8')
        print('[103] '+json.dumps(row, ensure_ascii=False), flush=True)
    elapsed = time.perf_counter()-start
    (output/'103_summary.json').write_text(json.dumps({'bodies':summary,'issues':inventory['issues'],'elapsed_seconds':elapsed}, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'[103] Elapsed {elapsed:.3f}s', flush=True)
    print('[Experiment 103 - Conditional Resource Bindings] completed.', flush=True)
    return summary


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('mod', nargs='?'); p.add_argument('--output'); args = p.parse_args()
    source = args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: p.error('Select a mod or provide its path')
    target = args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    out = Path(target)/'103_conditional_bindings' if target else Path.cwd().parent/'experiment_results'/('103_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source, out)
