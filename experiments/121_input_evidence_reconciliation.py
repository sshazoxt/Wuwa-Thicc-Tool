"""121 — exact INI descriptor diff and existing E integration controls."""
EXPERIMENT_INFO = {
    'description': '121 - 02L-E1 Relevant Input Evidence Reconciliation',
    'objective': 'Record the real descriptor differences and exercise existing Detection integration without weakening resource or output validation',
    'visual': 'JSON and console', 'batch': True, 'writes': False,
    'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Same isolated 120 control, one physical inventory and authored catalog; compare exact reports and documented non-input DDS omissions',
}
import argparse
from collections import Counter
import importlib
import json
import os
from pathlib import Path
import time
from wwmi_body_analysis import reconcile_input_evidence


def run(root, output):
    output = Path(output).resolve()
    records = []

    def inspect(data, enrichment):
        for body in data['inventory']['bodies']:
            row = dict(body_id=body['id'], body_key=body['body_key'], ini=body['ini'],
                       original_errors=body['errors'])
            records.append(row)
            try:
                physical = enrichment.preparation_report(body['body_key'])
            except ValueError as exc:
                row.update(status='no_physical_report', reason=str(exc))
                continue
            evidence = reconcile_input_evidence(physical, data['reports'].get(body['id']),
                                                enrichment.blocked_references)
            row.update(evidence)
            row['status'] = ('exact_match' if evidence['exact_match'] and evidence['matches'] else
                             'reconciled_non_input_dds' if evidence['matches'] else 'unreconciled')
            print(f"[121] {row['body_id']} | {row['ini']} | {row['status']} | "
                  f"raw differences={evidence['raw_differences']['count']} | "
                  f"remaining={evidence['remaining_differences']['count']}", flush=True)
        (output/'121_reconciliation.json').write_text(json.dumps(records, ensure_ascii=False,
            indent=2, allow_nan=False), encoding='utf-8')

    # Reuse the existing complete 120 trial and isolation, not a new detector.
    trial = importlib.import_module('120_existing_detection_integration')
    result = trial.run(root, output, inspect_catalog=inspect)
    result['evidence_status_counts'] = dict(Counter(row['status'] for row in records))
    result['omitted_non_input_dds_declarations'] = sum(len(row.get('excluded_texture_paths', [])) for row in records)
    result['reconciliation_did_not_authorize_output'] = True
    (output/'121_summary.json').write_text(json.dumps(result, ensure_ascii=False,
        indent=2, allow_nan=False), encoding='utf-8')
    print('[121] '+json.dumps(result['evidence_status_counts'], ensure_ascii=False), flush=True)
    print('[Experiment 121 - 02L-E1 Relevant Input Evidence Reconciliation] completed.', flush=True)
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('mod', nargs='?'); p.add_argument('--output'); a = p.parse_args()
    root = a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root: p.error('Select a mod or provide its path')
    target = a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output = Path(target)/'121_input_evidence_reconciliation' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('121_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root, output)
