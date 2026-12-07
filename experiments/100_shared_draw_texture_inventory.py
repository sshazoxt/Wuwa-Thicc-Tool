"""Compare viewer texture lookup with a shared WWMI draw inventory."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter

import thicc_edit
import viewer3d
import wwmi_draw_resources


EXPERIMENT_INFO = {
    'description': '100 - Shared Draw Texture Inventory',
    'objective': 'Compare production texture lookup with WWMI source draw metadata.',
    'visual': 'JSON and console',
    'batch': False,
    'writes': False,
    'parameter_source': 'protocol',
    'parameters': 'Read-only A/B using the original INI and local texture resources.',
}


def summarize(parts):
    return dict(sorted(Counter(item['status'] for item in parts.values()).items()))


def location(ini, item):
    source = Path(item.get('source_file', ini)).resolve()
    line = item['source_line'] if 'source_line' in item else item['line']
    return source, line, int(item['component'])


def shared_metadata(ini, draws, baseline):
    names_by_source = defaultdict(list)
    for name, item in baseline.items():
        names_by_source[location(ini, item)].append(name)

    metadata = {}
    occurrences = Counter()
    for draw in draws:
        if draw['validation'] != 'valid':
            continue
        source, line, component = location(ini, draw)
        key = source, line, component
        ordinal = occurrences[key]
        occurrences[key] += 1
        known = names_by_source[key]
        if ordinal < len(known):
            name = known[ordinal]
        else:
            label = draw['label'] or draw['source_section']
            name = f'Component {component}.{label} [{source.name}:{line}]'
            if ordinal:
                name += f' ({ordinal + 1})'
        if name in metadata:
            raise ValueError(f'Duplicate draw identity: {name}')
        metadata[name] = draw
    return metadata


def compare(mod, ini):
    started = perf_counter()
    inventory = wwmi_draw_resources.analyze(ini)
    authored = inventory['structure_type'] == 'multi_buffer'
    baseline = {}
    if authored:
        from wwmi_geometry import load

        baseline = load(ini, report=inventory).metadata
    else:
        thicc_edit.parse_draws(str(ini), metadata=baseline)
    control = viewer3d.resolve_textures(mod, ini, metadata=baseline)['parts']

    # Replace only the source metadata supplied to the production resolver.
    candidate = shared_metadata(ini, inventory['draws'], baseline)
    trial = viewer3d.resolve_textures(mod, ini, metadata=candidate)['parts']
    common_changes = {
        name: {'control': control[name], 'trial': trial[name]}
        for name in sorted(control.keys() & trial.keys())
        if control[name] != trial[name]
    }
    sections = viewer3d._texture_sections(ini)
    declared_textures = {
        section: str(path)
        for section, rows in sections.items()
        if section.startswith('resource')
        and (path := viewer3d._local_resource(rows, mod)) is not None
        and path.suffix.lower() in viewer3d._TEXTURE_SUFFIXES
    }
    return {
        'ini': str(ini),
        'structure': inventory['structure_type'],
        'buffer_pairs': len(inventory['buffer_pairs']),
        'indirect_draws': inventory['indirect_draws'],
        'geometry_validation': dict(Counter(d['validation'] for d in inventory['draws'])),
        'control': summarize(control),
        'trial': summarize(trial),
        'added': {name: trial[name] for name in sorted(trial.keys() - control.keys())},
        'removed': {name: control[name] for name in sorted(control.keys() - trial.keys())},
        'common_changes': common_changes,
        'declared_textures': declared_textures,
        'warnings': inventory['warnings'],
        'elapsed_seconds': round(perf_counter() - started, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=EXPERIMENT_INFO['objective'])
    parser.add_argument('inis', type=Path, nargs='*')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    source = os.environ.get('THICC_EXPERIMENT_SOURCE_MOD')
    cases = [(ini.parent, ini.resolve()) for ini in args.inis]
    if not cases and source:
        mod = Path(source).resolve()
        cases = [(mod, ini) for ini in sorted(mod.glob('*.ini'))
                 if 'disabled' not in ini.name.casefold()]
        cases = [(mod, ini) for mod, ini in cases if any(
            viewer3d._COMPONENT.fullmatch(section) for section in viewer3d._texture_sections(ini)
        )]
    if not cases:
        parser.error('Select a source mod in Experiment Director or pass one or more original INIs.')
    output = args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output = Path(output) if output else Path(tempfile.mkdtemp(prefix='thicc_experiment_100_'))
    output.mkdir(parents=True, exist_ok=True)

    reports = []
    failed = False
    for mod, ini in cases:
        try:
            result = compare(mod, ini)
            print(f'{ini.parent.name}/{ini.name} | {result["structure"]} | '
                  f'A={result["control"]} B={result["trial"]} | '
                  f'added={len(result["added"])} removed={len(result["removed"])} '
                  f'changed={len(result["common_changes"])}', flush=True)
        except (OSError, ValueError, KeyError) as exc:
            failed = True
            result = {'ini': str(ini), 'error': str(exc)}
            print(f'{ini} | ERROR | {exc}', flush=True)
        reports.append(result)
    report_path = output / '100_draw_texture_inventory.json'
    report_path.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Report: {report_path}', flush=True)
    return failed


if __name__ == '__main__':
    started = perf_counter()
    status = 'ERROR'
    try:
        failed = main()
        status = 'REVIEW' if failed else 'COMPLETE'
    finally:
        print(f'Experiment 100 - Shared Draw Texture Inventory | {status} | '
              f'{perf_counter() - started:.3f} s', flush=True)
