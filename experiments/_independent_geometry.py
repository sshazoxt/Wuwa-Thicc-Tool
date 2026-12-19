"""114A inspection overlay. Preserve 114 and all production reader statuses.
Authored local bytes are not proof of effective runtime bindings or anatomy.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import time

from _ini_enrichment import (BudgetError, binding, draw_geometry, enrich,
                             link_islands, role_evidence)


from physical_ini_ranges import eligibility

def dependency_evidence(d):
    # Declared cardinality only: not validation of resource contents, remaps or bones.
    result = {}
    for slot in ('vb1', 'vb2', 'vb4', 'vs-cb3', 'vs-cb4'):
        keys = d['bindings'].get(slot, [])
        resources = d['binding_resources'].get(slot, [])
        if not keys or keys == [None]:
            state = 'missing_or_incoming'
        elif len(keys) > 1:
            state = 'multiple_or_conditional'
        elif not resources or not resources[0]['path']:
            state = 'declared_nonlocal_or_unresolved'
        else:
            state = 'single_local_declaration_unverified'
        result[slot] = {'state': state, 'bindings': deepcopy(resources)}
    return result


def independent_overlay(s, src, baseline_summary, baseline, raw_draws, baseline_budget):
    started = time.perf_counter()
    # Baseline validation is completed first. The extension cannot consume its
    # budget in advance, change its records, or replace its role evidence.
    budget = {'ranges': dict(baseline_budget['ranges']), 'triangles': baseline_budget['triangles']}
    initial_choices, initial_roles = dict(s.confirmed), dict(s.assignments)
    by_pair = defaultdict(list)
    for h, r in s.records.items():
        by_pair[(r['position'], r['index'], r['index_width_bytes'])].append(h)
    if len(raw_draws) != len(baseline['draws']):
        raise AssertionError('Raw and baseline draw order differ')
    draws = []
    for rec, (report, d) in zip(baseline['draws'], raw_draws):
        # Copy all original fields unchanged. All extension fields are separate.
        row = deepcopy(rec)
        row.update(inspection_status=rec['status'], inspection_range_id=rec['range_id'],
                   inspection_reason=rec['reason'], recovery_gate='not_needed',
                   runtime_state='not_executed_or_certified_by_experiment',
                   anatomy_readiness='not_evaluated',
                   dependency_evidence=dependency_evidence(rec),
                   inspection_hypotheses=list(rec.get('whole_stream_compatible_hypotheses', [])),
                   inspection_association_evidence=rec.get('association_evidence'))
        draws.append(row)
        if rec['status'] != 'unresolved':
            continue
        gate = eligibility(d)
        row['recovery_gate'] = gate
        if gate != 'eligible':
            continue
        # Even eligible draws are not validated until the exact bytes and range
        # pass the same reader used in 114. No inference from filename or prior
        # whole-stream viability. No rewrite of d['validation'] or its bindings.
        try:
            binding(src, report, d, 'vb0', 12)
            binding(src, report, d, 'ib')
            r = draw_geometry(src, report, d, budget)
        except BudgetError as exc:
            row.update(inspection_status='pending_budget', inspection_reason=str(exc))
            continue
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
            row.update(inspection_status='invalid_geometry', inspection_reason=str(exc))
            continue
        viable = [h for h in by_pair[(r['position'], r['index'], r['index_width_bytes'])]
                  if h in s.viable and r['base_vertex'] == 0 and r['start'] % 3 == 0]
        row.update(inspection_status='local_geometry_runtime_unverified' if r['renderable'] else 'degenerate_only',
                   inspection_range_id=r['id'], inspection_reason='authored local range independently validated; runtime guard remains unverified',
                   inspection_hypotheses=viable,
                   inspection_association_evidence='existing_whole_stream_range' if viable else 'new_or_subrange_only')
    validated = time.perf_counter()
    ranges = {r['id']: r for r in budget['ranges'].values()}
    baseline_ranges = {r['id']: r for r in baseline['ranges']}
    for rid, r in baseline_ranges.items():
        if ranges[rid] != r:
            raise AssertionError('Baseline range changed')
    # Use a temporary physical-only view for existing helpers. Never reinterpret
    # an unresolved draw as a certified runtime record, including role proposals.
    physical = []
    range_owners = defaultdict(set)
    resource_owners = defaultdict(set)
    group_pairs = defaultdict(set)
    for row in draws:
        if row['inspection_status'] not in ('local_geometry', 'local_geometry_runtime_unverified'):
            continue
        rid = row['inspection_range_id']; r = ranges[rid]
        physical.append({'range_id': rid, 'whole_stream_compatible_hypotheses': row['inspection_hypotheses']})
        range_owners[rid].add(row['body_key'])
        for path in (r['position'], r['index']):
            resource_owners[path].add(row['body_key'])
        group_pairs[r['index']].add((r['position'], r['index_width_bytes'], r['base_vertex']))
    links = link_islands(s, ranges, physical)
    roles = role_evidence(s, src, ranges)
    if s.confirmed != initial_choices or s.assignments != initial_roles:
        raise AssertionError('Manual decisions changed')
    # Verify all original and extra reads after the extension, not just 114.
    verification = src.verify()
    retained = sum(d['status'] == 'local_geometry' and d['inspection_status'] == 'local_geometry'
                   and d['range_id'] == d['inspection_range_id'] for d in draws)
    expected = baseline_summary['draw_status_counts'].get('local_geometry', 0)
    if retained != expected:
        raise AssertionError('Previously validated draw lost')
    recovered = [d for d in draws if d['inspection_status'] == 'local_geometry_runtime_unverified']
    report = dict(inspection_only=True, source=baseline['source'], source_state=baseline['source_state'],
                  baseline_report='114_enrichment.json', physical_inventory='113_inventory.json',
                  physical_inventory_preserved=True, anatomy_published=False, runtime_executed=False,
                  manual_decisions_unchanged=True, manual_inspection_decisions=baseline['manual_inspection_decisions'],
                  draws=draws, ranges=list(ranges.values()), range_island_links=links,
                  authored_physical_range_owners={k: sorted(v) for k,v in range_owners.items()},
                  authored_physical_resource_owners={k: sorted(v) for k,v in resource_owners.items()},
                  authored_physical_pair_evidence={k: sorted(v) for k,v in group_pairs.items()},
                  roles=roles, role_evidence_scope='physical_inspection_only_not_runtime_or_anatomy',
                  blocked_references=src.blocked, verification=verification)
    summary = dict(bodies=baseline_summary['bodies'], total_draws=len(draws),
                   original_draw_status_counts=baseline_summary['draw_status_counts'],
                   inspection_status_counts=dict(Counter(d['inspection_status'] for d in draws)),
                   recovery_gate_counts=dict(Counter(d['recovery_gate'] for d in draws if d['status']=='unresolved')),
                   eligible_outcome_counts=dict(Counter(d['inspection_status'] for d in draws if d['recovery_gate']=='eligible')),
                   original_local_geometry_retained=retained, original_local_geometry_expected=expected,
                   recovered_local_geometry=len(recovered), recovered_association_counts=dict(Counter(d['inspection_association_evidence'] for d in recovered)),
                   original_unique_ranges=len(baseline_ranges), additional_unique_ranges=len(ranges)-len(baseline_ranges),
                   unique_validated_ranges=len(ranges), shared_authored_physical_ranges=sum(len(v)>1 for v in range_owners.values()),
                   shared_authored_physical_resources=sum(len(v)>1 for v in resource_owners.values()),
                   ranges_with_prior_island_links=len(links), manual_role_evidence=dict(Counter(r['status'] for r in roles['range_role_evidence'].values())),
                   disputed_manual_hypotheses=len(roles['disputed_hypotheses']),
                   buffer_loads=src.loads, buffer_cache_hits=src.hits,
                   verification=verification, anatomy_published=False, runtime_executed=False,
                   timings_seconds={'baseline_enrichment':baseline_summary['timings_seconds']['enrichment_total'],
                                    'independent_validation':validated-started,
                                    'reconciliation_and_verification':time.perf_counter()-validated,
                                    'extension_total':time.perf_counter()-started})
    s._write('114A_geometry_validation.json', report)
    s._write('114A_summary.json', summary)
    if not verification['passed']:
        raise RuntimeError('Source verification failed; reports diagnostic only')
    return summary, report


def validate_independently(s):
    return enrich(s, after_baseline=independent_overlay)
