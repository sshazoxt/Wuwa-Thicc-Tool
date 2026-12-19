"""115A2: focused, read-only provenance and numerical palette evidence.

Never execute shaders, infer runtime bindings, promote a dependency, classify a
surface, or publish a context. All comparisons use exact physical vertex IDs.
"""
from collections import Counter, defaultdict
from pathlib import Path
import json
import re
import time
import numpy as np

from _progressive_wardrobe import Session
from _ini_enrichment import enrich, draw_vertices, BudgetError
from _independent_geometry import independent_overlay
from _manual_input_115a import inspect_draw, resource_candidates

NAME = 'Runtime Blend Companion & Palette Verification'
MAX_INI_BYTES = 4 * 1024**2
MAX_INI_TOTAL = 16 * 1024**2
MAX_STATEMENTS = 256
MAX_COPY_SOURCES = 16
COPY = re.compile(r'(?:(copy|ref)\s+)?(resource[\w.\\-]+)', re.I)
SECTION = re.compile(r'^\[([^\]]+)\]$')


def compare_palette(raw, direct, palette):
    """Slot-wise exact IDs for positive influences; inverse is a hypothesis.

    A successful inverse reconstruction is algebra, not an observed runtime
    Blend. No weights are manufactured and no source bytes are changed.
    """
    raw, direct, palette = map(np.asarray, (raw, direct, palette))
    if (direct.ndim != 2 or not direct.size or raw.shape != (len(direct), 2*direct.shape[1])
            or direct.shape[1] not in (4, 8) or palette.ndim != 1 or not len(palette)
            or not np.issubdtype(raw.dtype, np.integer) or not np.issubdtype(direct.dtype, np.integer)
            or not np.issubdtype(palette.dtype, np.integer)
            or np.any(raw < 0) or np.any(raw > 255) or np.any(direct < 0)
            or np.any(direct > 65535) or np.any(palette < 0) or np.any(palette > 65535)
            or len(np.unique(palette)) != len(palette)):
        raise ValueError('Invalid Blend/remap/palette comparison layout')
    k = direct.shape[1]
    local = raw[:, :k].astype(np.int64)
    w = raw[:, k:]
    positive = w > 0
    invalid_weights = np.abs(w.astype(np.int64).sum(axis=1)-255) > 2
    inside = local < len(palette)
    mapped = palette[np.where(inside, local, 0)]
    outside = positive & ~inside
    mismatches = positive & inside & (mapped != direct)
    # Explicit inverse of the already verified forward table. This calculation
    # does not read, regenerate or save a runtime Blend buffer.
    inverse = np.full(65536, -1, dtype=np.int64)
    inverse[palette] = np.arange(len(palette))
    reconstructed = inverse[direct]
    missing = positive & (reconstructed < 0)
    wide = positive & (reconstructed > 255)
    comparable = positive & (reconstructed >= 0) & (reconstructed <= 255)
    differs = comparable & (reconstructed != local)
    complete = not (invalid_weights.any() or missing.any() or wide.any())
    exact = not (invalid_weights.any() or outside.any() or mismatches.any())
    return {
        'vertices': len(raw), 'influences': k,
        'positive_influences': int(positive.sum()),
        'invalid_weight_vertices': int(invalid_weights.sum()),
        'local_ids_outside_palette': int(outside.sum()),
        'local_id_mapping_mismatches': int(mismatches.sum()),
        'vertices_with_local_mapping_failure': int(np.any(outside | mismatches, axis=1).sum()),
        'companion_local_ids_match_direct_global_ids': bool(exact),
        'global_ids_missing_from_palette': sorted(map(int, np.unique(direct[missing]))),
        'positive_influences_missing_from_palette': int(missing.sum()),
        'positive_influences_exceed_uint8_local_id': int(wide.sum()),
        'inverse_candidate_representable_in_uint8': bool(complete),
        'inverse_candidate_different_local_slots': int(differs.sum()),
        'inverse_candidate_roundtrip_is_algebraic_only': True,
        'runtime_bytes_compared': False,
    }


def verified_palette(src, report, scope):
    """Retrieve the exact inverse-verified table already checked by 115A1."""
    from wwmi_geometry import _resource
    specs = report.get('palette_specs', {}).get(scope, [])
    if len(specs) != 1:
        raise ValueError('No unique palette specification')
    path, row, count = specs[0]
    p = src.path(path)
    reverse = _resource(report, 'BlendRemapReverse.buf', p.parent)
    if reverse is None:
        raise ValueError('No declared reverse table')
    reverse = src.path(reverse)
    key = (scope, str(p), src.digest(p), str(reverse), src.digest(reverse), row, count)
    palette = getattr(src, 'palette_checks_115a', {}).get(key)
    if palette is None:
        raise ValueError('115A1 did not verify this palette')
    return palette, {'scope': scope, 'forward': p.relative_to(src.root).as_posix(),
                     'reverse': reverse.relative_to(src.root).as_posix(),
                     'row': row, 'count': count, 'forward_sha256': key[2],
                     'reverse_sha256': key[4]}


def scan_statements(src, report, targets):
    """Lexical evidence only, limited to this body's already discovered INIs.

    No additional includes, shader files, external command lists or other mods.
    Collect exact target statements and one hop of copy-source statements.
    Never evaluate guards or assert that any writer runs.
    """
    omissions = []
    total = 0
    sections = []
    files = set(report.get('source_files', []))
    if report.get('ini'):
        files.add(report['ini'])
    for path in sorted(files):
        try:
            p = src.path(path)
            size = p.stat().st_size
            if size > MAX_INI_BYTES or total + size > MAX_INI_TOTAL:
                raise BudgetError('115A2 INI evidence budget')
            rel = p.relative_to(src.root).as_posix()
            text = src.array(rel, 'u1').tobytes().decode('utf-8-sig', errors='replace')
            total += size
        except (OSError, ValueError, BudgetError) as exc:
            omissions.append({'source': str(path), 'reason': str(exc)})
            continue
        lines = None
        for number, raw in enumerate(text.splitlines(), 1):
            line = raw.split(';', 1)[0].strip()
            if not line:
                continue
            m = SECTION.fullmatch(line)
            if m:
                lines = []
                sections.append((rel, m[1].casefold(), lines))
            elif lines is not None:
                lines.append({'line': number, 'statement': line})

    result = defaultdict(list)
    def collect(wanted):
        copies = set()
        for rel, section, lines in sections:
            for i, item in enumerate(lines):
                line = item['statement']
                if '=' not in line:
                    continue
                left, right = (s.strip().casefold() for s in line.split('=', 1))
                target = left.removeprefix('post ').strip()
                copy = COPY.fullmatch(right)
                shader_output = target.startswith('cs-u') and copy is not None
                bucket = copy.group(2).casefold() if shader_output else target
                if bucket not in wanted:
                    continue
                if len(result[bucket]) >= MAX_STATEMENTS:
                    if len(result[bucket]) == MAX_STATEMENTS:
                        result[bucket].append({'kind': 'statement_budget_exceeded'})
                    continue
                entry = {'source': rel, 'section': section, **item,
                         'target': target, 'rhs': right, 'post': left != target,
                         'prior_statements': lines[max(0, i-12):i],
                         'following_statements': lines[i+1:i+9]}
                entry['kind'] = 'shader_output_binding' if shader_output else 'resource_assignment'
                entry['copy_source'] = copy.group(2).casefold() if copy and not shader_output else None
                entry['copy_operator'] = (copy.group(1) or 'implicit').casefold() if copy and not shader_output else None
                if entry['copy_source']:
                    copies.add(entry['copy_source'])
                result[bucket].append(entry)
        return copies

    targets = set(targets)
    copies = collect(targets)
    collect(set(sorted(copies-targets)[:MAX_COPY_SOURCES]))
    return dict(result), omissions


def provenance(report, statements, targets, companion):
    """One-hop evidence, no symbolic runtime evaluation or inferred writers."""
    entries = []
    copies = set()
    for target in sorted(set(targets)):
        for item in statements.get(target, []):
            entries.append({'resource': target, **item})
            if item.get('copy_source'):
                copies.add(item['copy_source'])
    sources = []
    for key in sorted(copies)[:MAX_COPY_SOURCES]:
        sources.append({'resource': key, 'declared_path': report['resource_paths'].get(key),
                        'is_declared_companion': report['resource_paths'].get(key) == companion,
                        'immediate_writer_statements': statements.get(key, [])})
    return {'target_statements': entries, 'immediate_copy_sources': sources,
            'copy_sources_omitted_by_budget': max(0, len(copies)-MAX_COPY_SOURCES),
            'runtime_provenance_certified': False}


def candidate_comparison(src, report, key, r, ids, direct_ids, companion, palette):
    """Compare a specifically declared copy-source file, not all nearby files."""
    result = {'resource': key, 'status': 'not_file_backed'}
    if key not in report['resource_paths']:
        return result
    evidence = resource_candidates(src, report, {'bindings': {'vb4': [key]}}, 'vb4', r['vertices'], ids)
    candidate = evidence['candidates'][0]
    result['candidate'] = candidate
    if candidate['status'] != 'validated_local_bytes':
        result['status'] = 'invalid_or_unverified_local_bytes'
        return result
    k = direct_ids.shape[1]
    if candidate['bytes_per_vertex'] != 2*k:
        result['status'] = 'different_influence_layout'
        return result
    raw = src.array(candidate['path'], 'u1').reshape(r['vertices'], 2*k)[ids]
    compare = compare_palette(raw, direct_ids, palette)
    same_weights = np.array_equal(raw[:, k:], companion[:, k:])
    result.update(status='local_copy_source_compared', palette_comparison=compare,
                  weights_exact=bool(same_weights),
                  different_weight_vertices=int(np.any(raw[:, k:] != companion[:, k:], axis=1).sum()),
                  slotwise_global_ids_and_weights_exact=bool(same_weights and compare['companion_local_ids_match_direct_global_ids']),
                  physical_vertex_alignment_assumed_for_comparison_only=True,
                  runtime_equivalence_verified=False)
    return result


def target_candidate(report, d, row):
    """Skip normal draws and the 487 bound-companion route without extra reads."""
    from wwmi_geometry import _resource
    if row['inspection_status'] not in ('local_geometry', 'local_geometry_runtime_unverified'):
        return False
    keys = d.get('bindings', {}).get('vb4', [])
    if not any(k in report['resources'] and k not in report['resource_paths'] for k in keys):
        return False
    p = Path(d['position'])
    if p.name.casefold() != 'position.buf':
        return False
    companion = _resource(report, 'Blend.buf', p.parent)
    direct = _resource(report, 'BlendRemapVertexVG.buf', p.parent)
    if companion is None or direct is None:
        return False
    return not any(Path(report['resource_paths'][k]) == companion for k in keys if k in report['resource_paths'])


def run(root, output):
    started = time.perf_counter()
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.is_relative_to(root):
        raise ValueError('Output must be outside source mod')
    s = Session(root, output)
    captured = {}
    def after(session, src, summary, baseline, raw, budget):
        captured.update(src=src, raw=raw, bodies=baseline['inventory']['bodies'])
        return independent_overlay(session, src, summary, baseline, raw, budget)
    summary, inspection = enrich(s, after_baseline=after)
    inventory_seconds = time.perf_counter()-started
    src = captured['src']
    ranges = {r['id']: r for r in inspection['ranges']}
    if len(inspection['draws']) != len(captured['raw']):
        raise AssertionError('Raw and inspected draws differ')
    rows = []
    scans = {}
    counts = Counter()
    for row, (report, d) in zip(inspection['draws'], captured['raw']):
        if not target_candidate(report, d, row):
            counts['outside_focused_scope'] += 1
            continue
        counts['focused_candidates'] += 1
        record = {'body_key': row['body_key'], 'body_id': row['body_id'], 'name': row['name'],
                  'range_id': row['inspection_range_id'], 'original_status': row['status'],
                  'original_validation': row['validation'], 'inspection_status': row['inspection_status'],
                  'status': 'blocked_unverified', 'runtime_certified': False,
                  'preparation_gate_changed': False, 'palettes': []}
        rows.append(record)
        try:
            evidence = inspect_draw(src, report, d, row, ranges)
            record['115A1_dependency_evidence'] = evidence
            direct = evidence['remap']['direct_remap']
            if 'direct_remap_companion_not_bound' not in evidence['blockers']:
                record['status'] = 'outside_exact_blocker_or_remap_invalid'
                print(f"[115A2] {record['body_id']} | {record['name']} | {record['status']}", flush=True)
                continue
            r = ranges[row['inspection_range_id']]
            ids = draw_vertices(src, r)
            k = direct['influences']
            raw = src.array(direct['companion'], 'u1').reshape(r['vertices'], 2*k)[ids]
            global_ids = src.array(direct['path'], '<u2').reshape(r['vertices'], k)[ids]
            target_keys = [c['resource'] for c in evidence['blend']['candidates']
                           if c['resource'] and c['status']=='missing_or_runtime_resource']
            scopes = [p['scope'] for p in evidence['remap']['palette_candidates']]
            scan_key = (row['body_key'], tuple(sorted(set(target_keys + scopes))))
            if scan_key not in scans:
                scans[scan_key] = scan_statements(src, report, scan_key[1])
            statements, omissions = scans[scan_key]
            record['provenance'] = provenance(report, statements, target_keys,
                                                str(src.path(root/direct['companion'])))
            record['provenance']['omitted_ini_evidence'] = omissions
            record['provenance']['palette_scope_statements'] = {scope: statements.get(scope, []) for scope in scopes}
            record['referenced_vertices'] = len(ids)
            # Preserve the exact verified scope(s), not a guessed best palette.
            for p in evidence['remap']['palette_candidates']:
                if p['status'] != 'inverse_verified':
                    record['palettes'].append({'scope': p['scope'], 'status': p['status']})
                    continue
                palette, identity = verified_palette(src, report, p['scope'])
                comparison = compare_palette(raw, global_ids, palette)
                copies = [candidate_comparison(src, report, c['resource'], r, ids, global_ids, raw, palette)
                          for c in record['provenance']['immediate_copy_sources']]
                record['palettes'].append({'status': 'inverse_verified', **identity,
                                           'authored_companion_comparison': comparison,
                                           'declared_copy_source_comparisons': copies})
            # Positive evidence is useful even though the absent runtime bytes
            # cannot be certified. This deliberately does not promote any input.
            record['status'] = 'blocked_runtime_companion_unverified'
        except (ValueError, OSError, BudgetError) as exc:
            record.update(status='blocked_evidence_unavailable', reason=str(exc))
        print(f"[115A2] {record['body_id']} | {record['name']} | {record['status']}", flush=True)
    verify_started = time.perf_counter()
    verification = src.verify()
    final = {'bodies': len(captured['bodies']), 'total_draws': len(inspection['draws']),
             **counts, 'focused_status_counts': dict(Counter(r['status'] for r in rows)),
             'verified_palette_comparisons': sum(p['status']=='inverse_verified' for r in rows for p in r['palettes']),
             'companion_local_id_exact_comparisons': sum(p.get('authored_companion_comparison',{}).get('companion_local_ids_match_direct_global_ids',False) for r in rows for p in r['palettes']),
             'inverse_representable_comparisons': sum(p.get('authored_companion_comparison',{}).get('inverse_candidate_representable_in_uint8',False) for r in rows for p in r['palettes']),
             'copy_source_exact_comparisons': sum(c.get('slotwise_global_ids_and_weights_exact',False) for r in rows for p in r['palettes'] for c in p.get('declared_copy_source_comparisons',[])),
             'preparation_gates_changed': 0, 'runtime_certified': False,
             'classification_executed': False, 'anatomy_published': False,
             'inspection_preserved': True, 'source_verification': verification,
             'inspection_summary': summary,
             'timings_seconds': {'inventory_and_enrichment': inventory_seconds,
                                 'focused_evidence': verify_started-started-inventory_seconds,
                                 'final_verification': time.perf_counter()-verify_started,
                                 'total': time.perf_counter()-started}}
    s._write('115A2_companion_evidence.json', {'draws': rows, 'inspection_report': '114A_geometry_validation.json',
                                              'runtime_certified': False, 'preparation_gates_changed': 0})
    s._write('115A2_summary.json', final)
    if not verification['passed']:
        raise RuntimeError('Source verification failed; evidence is diagnostic only')
    print('[115A2] '+json.dumps({k:v for k,v in final.items() if k not in ('inspection_summary','source_verification')}), flush=True)
    print(f'[Experiment 115A2 - {NAME}] completed.', flush=True)
    return final
