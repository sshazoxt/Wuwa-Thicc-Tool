"""Adapt authored WWMI geometry to the shared analysis and morphology engines."""
from contextlib import contextmanager
from functools import lru_cache
from collections import OrderedDict
from threading import RLock
import os
from pathlib import Path
import copy
import re
import tempfile

import numpy as np


_SECTION = re.compile(r'^\s*\[([^]]+)\]', re.M)
_FILENAME = re.compile(r'^\s*filename\s*=\s*([^;\r\n]+)', re.I | re.M)
_POSITION = re.compile(r'^\s*stride\s*=\s*12\s*(?:;.*)?$', re.I | re.M)
_INDEX = re.compile(r'^\s*format\s*=\s*(?:DXGI_FORMAT_)?R(?:16|32)_UINT\s*(?:;.*)?$', re.I | re.M)
_DRAW_NAME = re.compile(r'^Component\s+(\d+)\..*\[([^\]]+):(\d+)\](?: \(\d+\))?$')


def _candidate(path):
    text = path.read_text(encoding='utf-8-sig', errors='replace')
    sections = list(_SECTION.finditer(text))
    for i, section in enumerate(sections):
        name = section[1].strip().casefold()
        if name == 'include':
            return True
        if not name.startswith('resource'):
            continue
        body = text[section.end():sections[i+1].start() if i+1 < len(sections) else len(text)]
        filename = _FILENAME.search(body)
        if filename is None:
            continue
        resource = filename[1].strip().strip('"').replace('\\', '/').casefold()
        if (
            (_POSITION.search(body) and resource not in ('meshes/position.buf', './meshes/position.buf'))
            or (_INDEX.search(body) and resource not in ('meshes/index.buf', './meshes/index.buf'))
        ):
            return True
    from wwmi_draw_resources import conditional_geometry_candidate
    return conditional_geometry_candidate(text)


@lru_cache(maxsize=64)
def _candidate_version(path, stamp):
    return _candidate(path)


def _resource_candidates(mod, preferred=None):
    root = Path(mod).resolve()
    if not root.is_dir():
        return
    paths = [Path(preferred).resolve()] if preferred else sorted(root.glob('*.ini'))
    for path in paths:
        if 'disabled' in path.name.casefold():
            continue
        try:
            stamp = path.stat()
            if _candidate_version(path, (stamp.st_size, stamp.st_mtime_ns, stamp.st_ctime_ns, stamp.st_ino)):
                yield path
        except OSError:
            continue


def has_resource_candidates(mod):
    return next(_resource_candidates(mod), None) is not None


# One resource inventory cache, replacing the root-only 02 LRU. Include
# membership and source stamps are validation metadata, not analysis identity.
_RESOURCE_REPORTS = OrderedDict()
_RESOURCE_LOCK = RLock()


def _ini_members(folder):
    return tuple(sorted(folder.glob('*.ini')))


def _watch_current(watch):
    return (all(path.resolve() == target for path, target in watch['links'].items())
            and _input_stamps(watch['files']) == watch['files']
            and all(tuple(sorted(root.rglob('*.ini'))) == members
                    for root, members in watch['recursive'].items())
            and all(_ini_members(root) == members
                    for root, members in watch['siblings'].items()))


def _buffer_sizes(report):
    # Size-only validation is what the resolver cached; consumers still hash
    # original contents and validate full indices before using numerical data.
    paths = {Path(p) for d in report['draws']
             for p in (d.get('position'), d.get('index')) if p}
    uv_paths = {Path(report['resource_paths'][r]) for d in report['draws']
                for r in d['bindings'].get('vb2',()) if r in report['resource_paths']}
    return {**{p: stamp[0] if stamp is not None else None
               for p, stamp in _input_stamps(paths).items()}, **_input_stamps(uv_paths)}


def resource_report(ini):
    """Reuse the resolved inventory until an actual resolver input changes."""
    from wwmi_draw_resources import analyze, read_sections
    from wwmi_geometry import _palette_specs
    from wwmi_canonical import default_environment
    path = Path(ini).resolve()
    with _RESOURCE_LOCK:
        cached = _RESOURCE_REPORTS.get(path)
        if cached is not None:
            report, watch, sizes = cached
            if _watch_current(watch) and _buffer_sizes(report) == sizes:
                _RESOURCE_REPORTS.move_to_end(path)
                return report
        watch = {'files': {}, 'recursive': {}, 'siblings': {}, 'links': {}}
        sections = read_sections(path, watch=watch)
        # Record even empty included INIs. Namespace default inputs are the
        # same siblings read by wwmi_canonical, not arbitrary parent files.
        included = tuple(sorted(watch['files']))
        for folder in {path.parent, _mod_boundary(path)}:
            members = _ini_members(folder)
            watch['siblings'][folder] = members
            for member in members:
                if member != path and 'disabled' not in member.name.casefold():
                    watch['files'].setdefault(member, _input_stamps([member])[member])
        report = analyze(path, validate=False, parsed_sections=sections)
        for key, target in report['resource_paths'].items():
            filename = report['resources'][key]['filename'].strip('"').replace('\\', '/')
            lexical = Path(sections[key][0][2]).parent / filename
            watch['links'][lexical] = Path(target)
        report['included_files'] = [str(p) for p in included]
        report['palette_specs'] = _palette_specs(report, sections)
        conflicts = set()
        report['default_environment'] = default_environment(report, _mod_boundary(path), conflicts=conflicts)
        report['namespace_conflicts'] = sorted(conflicts)
        sizes = _buffer_sizes(report)
        if not _watch_current(watch):
            raise ValueError('INI dependencies changed during resource resolution')
        _RESOURCE_REPORTS[path] = (report, watch, sizes)
        _RESOURCE_REPORTS.move_to_end(path)
        while len(_RESOURCE_REPORTS) > 16:
            _RESOURCE_REPORTS.popitem(last=False)
        return report


def find_multibuffer_ini(mod, preferred=None):
    """Keep the existing reader for ordinary folders, including legacy INIs."""
    candidates = []
    for path in _resource_candidates(mod, preferred):
        try:
            report = resource_report(path)
        except ValueError:
            # Legacy INIs may use repeated resource names. Keep their established reader.
            continue
        if report['structure_type'] == 'multi_buffer':
            candidates.append((len(report['draws']), path))
    return max(candidates)[1] if candidates else None


def _mapped_config(cfg, geometry, ini):
    from wwmi_ini import parse_draws
    from virtual_subparts import PREFIX, identity, partition

    cfg = copy.deepcopy(cfg)
    addresses = {}
    old_meta = {}
    parse_draws(str(ini), metadata=old_meta)
    for name, meta in geometry.metadata.items():
        key = (meta['component'], Path(meta['source_file']).name.casefold(), meta['source_line'])
        addresses.setdefault(key, []).append(name)

    def resolve(name):
        if name in geometry.faces:
            return name
        match = _DRAW_NAME.fullmatch(name)
        if match:
            key = (int(match[1]), match[2].casefold(), int(match[3]))
        elif name in old_meta:
            key = (old_meta[name]['component'], ini.name.casefold(), old_meta[name]['line'])
        else:
            return None
        choices = addresses.get(key, [])
        return choices[0] if len(choices) == 1 else None

    def required(name):
        mapped = resolve(name)
        if mapped is None:
            raise ValueError('Cannot resolve saved Wardrobe assignment: ' + name)
        return mapped

    for role in ('skin', 'move', 'freeze', 'anatomy'):
        cfg[role] = list(dict.fromkeys(required(n) for n in cfg.get(role, [])))
    if 'labels' in cfg:
        cfg['labels'] = {resolve(n) or n: label for n, label in cfg['labels'].items()}
    policies = cfg.get('virtual_subparts', {})
    if policies:
        groups = partition(geometry.positions, geometry.faces,
                           {n: meta['component'] for n, meta in geometry.metadata.items()})
        mapped = {}
        for parent, overrides in policies.items():
            name = required(parent)
            keys = {identity(name, i, geometry.positions, t)
                    for i, t in enumerate(groups.get(name, []), 1)}
            for old, policy in overrides.items():
                new = name + old[len(parent):] if old.startswith(parent + PREFIX) else old
                if new not in keys:
                    raise ValueError('Cannot resolve saved Wardrobe island: ' + old)
                mapped.setdefault(name, {})[new] = policy
        cfg['virtual_subparts'] = mapped
    return cfg


from wwmi_buffer_install import input_stamps as _input_stamps


def _mod_boundary(ini):
    return ini.parent.parent if (ini.parent.parent / 'Meshes').is_dir() else ini.parent


def _geometry_snapshot(ini, *, original=True):
    from wwmi_geometry import load

    ini = Path(ini).resolve()
    inventory = resource_report(ini)
    inis, declared, mutable, _ = analysis_inputs(ini, report=inventory)
    paths = inis | declared | {Path(str(path) + '.orig') for path in mutable}
    before = _input_stamps(paths)
    # The resolver checked layouts/ranges. load() independently reads and
    # verifies all indices, original vertices, weights and actual stream sizes.
    # No second INI resolution is needed to obtain the same resource addresses.
    geometry = load(ini, original=original, report=inventory)
    if _input_stamps(paths) != before or resource_report(ini) is not inventory:
        raise ValueError('Mod resources changed during geometry preparation.')
    return geometry, before


@contextmanager
def canonical_model(ini, cfg, *, owner=None):
    from cache_storage import mark_private, write_section
    from wwmi_ini import parse_draws
    from wwmi_canonical import canonical_ini

    inventory = resource_report(ini)
    geometry, before = _geometry_snapshot(ini)
    if not geometry.bone_verified[geometry.indices].all() or geometry.bone_ids.max() > 65535:
        raise ValueError('Cannot verify global bone indices for all referenced vertices.')
    authored, states = canonical_ini(geometry, _mod_boundary(ini))
    with tempfile.TemporaryDirectory(prefix='thicc-wwmi-') as directory:
        root = Path(directory)
        mesh = root / 'Meshes'
        mesh.mkdir()
        mark_private(root)
        buffers = {
            'Position.buf': geometry.positions.astype('<f4'),
            'Vector.buf': geometry.vectors,
            'Index.buf': geometry.indices.astype('<u4', copy=False),
            'Blend.buf': np.concatenate(
                (geometry.local_ids, np.rint(geometry.bone_weights * 255).astype('u1')), axis=1),
            'BlendRemapVertexVG.buf': geometry.bone_ids.astype('<u2'),
        }
        for name, data in buffers.items():
            data.tofile(mesh / name)
        from wwmi_draw_uv import write_canonical_uv
        write_canonical_uv(geometry,root)
        target = root / 'mod.ini'
        target.write_bytes(authored)
        if set(parse_draws(str(target))) != geometry.faces.keys():
            raise ValueError('Canonical INI does not preserve the original draw names.')
        write_section(root, 'thicc.json', _mapped_config(cfg, geometry, ini))
        from morphology_context import canonical_input
        with canonical_input(root, owner, ini, cfg):
            yield root, geometry, states, before
        if _input_stamps(before) != before or resource_report(ini) is not inventory:
            raise ValueError('Mod resources changed during processing. Analyze the mod again.')


def analysis_inputs(ini, *, report=None):
    """Physical dependencies plus the same resolved semantics used by the adapter."""
    from wwmi_geometry import _unique_resource
    if report is None:
        report = resource_report(ini)
    inputs = {Path(path) for path in report.get('included_files', report['source_files'])}
    inputs.update(p for folder in (ini.parent, _mod_boundary(ini)) for p in folder.glob('*.ini'))
    from wwmi_draw_resources import report_buffer_paths
    buffers = report_buffer_paths(report)
    mutable = {Path(d['position']) for d in report['draws'] if d.get('position')}
    mutable.update(p for d in report['draws'] if (p := _unique_resource(report, d, 'vb1', 8)) is not None)
    buffers.update(mutable)
    return inputs, buffers, mutable, report


def legacy_geometry_signature(inputs, *, experiment=False):
    """Exact 02A migration key; research retains its strict INI hashing.

    Research uses the current dependency inventory, including non-.buf files.
    The default remains the exact historical migration algorithm.
    """
    from cache_storage import _identity_record
    from context_keys import digest
    _, current_buffers, mutable, report = inputs
    buffers = current_buffers if experiment else {Path(p) for p in report['resource_paths'].values() if Path(p).suffix.casefold() == '.buf'}
    ini = Path(report['ini'])
    inis = {Path(path) for path in report['source_files']}
    inis.update(p for folder in (ini.parent, ini.parent.parent) for p in folder.glob('*.ini'))
    records = []
    for path in sorted(inis | buffers):
        backup = Path(str(path) + '.orig')
        source = backup if path in mutable and backup.is_file() else path
        records.append((str(path), _identity_record(source) if source.is_file() else None))
    signature = digest([('structure', 'wwmi_multibuffer'), *records])
    if resource_report(ini) is not report:
        raise ValueError('INI changed while verifying legacy geometry identity')
    return signature


def geometry_signature(inputs):
    """Relocatable geometry contract; no hashes of complete INI text.

    Preserve current draw IDs (including line numbers), effective draw guards,
    visibility and the exact palette/stream dependencies. Physical addresses
    remain in the I/O manifest, not in this anatomical content identity.
    """
    from cache_storage import _identity_record
    from context_keys import digest
    from wwmi_geometry import named_draws
    from wwmi_ini import VAR
    _, buffers, mutable, report = inputs
    root = Path(report['ini']).parent
    def relative(path):
        # Fail closed for sources on a different Windows drive. Such layouts
        # cannot be safely relocated as one mod by this adapter.
        return Path(os.path.relpath(Path(path), root)).as_posix()
    records = []
    for path in buffers:
        backup = Path(str(path) + '.orig')
        source = backup if path in mutable and backup.is_file() else path
        records.append((relative(path), _identity_record(source) if source.is_file() else None))
    resources = {key: (relative(path), {k: v for k, v in report['resources'][key].items()
                                      if k != 'filename'})
                 for key, path in report['resource_paths'].items() if Path(path) in buffers}
    draws = []
    for name, d in named_draws(report):
        # Ignore texture/shader slots: canonical geometry only consumes these
        # four vertex streams and the index/skeleton bindings.
        draws.append((name, d['component'], d['start'], d['count'], d['base_vertex'],
                      relative(d['position']) if d['position'] else None,
                      relative(d['index']) if d['index'] else None,
                      {k: d['bindings'].get(k, []) for k in ('ib','vb0','vb1','vb2','vb4')},
                      d['skeleton_bindings'], d['conditions'], d['visible']))
    palettes = {key: [(relative(path), row, count) for path, row, count in values]
                for key, values in report['palette_specs'].items()}
    variables = {m.group().lower() for d in report['draws'] for guard in d['conditions']
                 for m in VAR.finditer(guard)}
    defaults = {key: value for key, value in report['default_environment'].items() if key in variables}
    signature = digest([('structure', 'wwmi_multibuffer_semantic_02B'),
                        ('buffers', sorted(records)), ('resources', resources),
                        ('draws', draws), ('palettes', palettes), ('defaults', defaults)])
    if resource_report(Path(report['ini'])) is not report:
        raise ValueError('INI changed while computing semantic geometry identity')
    return signature


def diagnose_model(ini, run, cfg, *, automatic=False, owner=None):
    """Prepare the canonical representation, then run the shared detectors."""
    with canonical_model(ini, cfg, owner=owner) as (root, geometry, states, stamps):
        result = run(str(root), 'diagnose', automatic_proposal=automatic)
    result['ini'] = str(ini)
    result['multibuffer'] = True
    result['viewer_layout'] = _viewer_layout(geometry, stamps)
    result['geometry_sources'] = {
        name: (meta['source_file'], meta['source_line'])
        for name, meta in geometry.metadata.items()
    }
    result['default_draws'] = [
        name for name, state in states.items() if state == 'active' and geometry.metadata[name]['visible']
    ]
    return result


def pack_viewer_layout(layout):
    import base64
    import zlib

    return {
        'size': layout['size'],
        'origins': [[str(p), start, count] for p, start, count in layout['origins']],
        'stamps': {str(p): stamp for p, stamp in layout['stamps'].items()},
        'faces': {name: base64.b64encode(zlib.compress(faces.astype('<u4', copy=False).tobytes())).decode('ascii')
                  for name, faces in layout['faces'].items()},
    }


def unpack_viewer_layout(layout):
    import base64
    import zlib

    faces = {name: np.frombuffer(zlib.decompress(base64.b64decode(data, validate=True)), dtype='<u4').reshape(-1, 3)
             for name, data in layout['faces'].items()}
    return {
        'size': layout['size'],
        'origins': [(Path(p), start, count) for p, start, count in layout['origins']],
        'stamps': {Path(p): tuple(stamp) if stamp is not None else None for p, stamp in layout['stamps'].items()},
        'faces': faces,
    }


def preview(mod, ini, run, **kwargs):
    from cache_storage import read_section
    # Overrides may change anatomy. Do not borrow the accepted production
    # context for experimental inputs without an independently matched key.
    owner = mod if kwargs.get('config_override') is None else None
    with canonical_model(ini, read_section(mod, 'thicc.json', {}) or {}, owner=owner) as (root, geometry, _, _stamps):
        result = run(str(root), 'dry', **kwargs)
        if 'generated_vectors' in result:
            geometry.split(result['preview_positions'], result['generated_vectors'])
        elif result['preview_positions'].shape != geometry.positions.shape or not np.isfinite(result['preview_positions']).all():
            raise ValueError('Invalid multibuffer Preview positions.')
        return result


def apply(mod, ini, run, *, bounce=None):
    from cache_storage import read_section
    from source_versions import assert_unchanged
    from wwmi_buffer_install import install

    saved = read_section(mod, 'thicc.json', {})
    with canonical_model(ini, saved or {}, owner=mod) as (root, geometry, _, stamps):
        output = run(str(root), 'dry', bounce=bounce)
        physical = geometry.split(output['preview_positions'], output['generated_vectors'])
    assert_unchanged()
    changed = install(physical, stamps, _input_stamps, boundary=_mod_boundary(ini),
                      verify_settings=lambda: read_section(mod, 'thicc.json', {}) == saved)
    print(f'Multibuffer Apply: {changed} of {len(physical)} physical buffers updated.', flush=True)
    return output


def restore(ini):
    from source_versions import assert_unchanged
    from wwmi_buffer_install import install
    from wwmi_geometry import canonical_resource_layout
    from time import perf_counter

    started = perf_counter()
    report = resource_report(ini)
    layout = canonical_resource_layout(report)
    physical = dict.fromkeys(Path(path) for row in layout for path in row[:2])
    # Restore needs resource addresses, not indices, UVs, bones or vertices.
    inis, _, _, _ = analysis_inputs(ini, report=report)
    paths = set(inis) | set(physical) | {Path(str(p) + '.orig') for p in physical}
    stamps = _input_stamps(paths)
    if resource_report(ini) is not report:
        raise ValueError('Resource inventory changed during Restore preparation')
    assert_unchanged()
    prepared = perf_counter()
    changed = install(physical, stamps, _input_stamps, boundary=_mod_boundary(ini), restore=True,
                      verify_settings=lambda: resource_report(ini) is report)
    print(f'Multibuffer Restore: {changed} of {len(physical)} physical buffers restored.', flush=True)
    print(f'[Resource I/O] Restore inventory {prepared-started:.3f}s | installation {perf_counter()-prepared:.3f}s', flush=True)


def _viewer_layout(geometry, stamps=None):
    mutable_buffers = {path for pair in geometry.origins for path in pair}
    mutable_buffers |= {Path(str(path) + '.orig') for path in mutable_buffers}
    return {
        'size': len(geometry.positions),
        'origins': [(p, start, count) for (p, _), (start, count) in geometry.origins.items()],
        'faces': {name: triangles.astype('<u4') for name, triangles in geometry.faces.items()},
        'stamps': {p: stamp for p, stamp in (stamps or {}).items() if p not in mutable_buffers},
    }


def _view_positions(layout, *, original):
    positions = np.empty((layout['size'], 3), dtype=np.float64)
    buffers = {}
    for path, start, count in layout['origins']:
        backup = Path(str(path) + '.orig')
        source = backup if original and backup.is_file() else path
        if source not in buffers:
            buffers[source] = np.fromfile(source, dtype='<f4')
        data = buffers[source]
        if data.size != 3 * count or not np.isfinite(data).all():
            raise ValueError('Invalid position buffer; analyze the mod again: ' + str(source))
        positions[start:start+count] = data.reshape(-1, 3)
    return positions


def view(ini, names, mode, preview_positions, include_ids, *, layout=None):
    if layout is None:
        from wwmi_geometry import load
        layout = _viewer_layout(load(ini, original=False))
    stamps = layout['stamps']
    if _input_stamps(stamps) != stamps:
        raise ValueError('Draw resources changed; analyze the mod again.')

    faces = layout['faces']
    children = any(name not in faces for name in names)
    need_original = mode in ('Original', 'Comparison', 'Displacement')
    baseline = _view_positions(layout, original=True) if need_original or children else None
    if mode == 'Original' and preview_positions is None:
        current = baseline
    elif preview_positions is not None:
        current = np.asarray(preview_positions)
    else:
        current = _view_positions(layout, original=False)
    if current.shape != (layout['size'], 3) or not np.isfinite(current).all():
        raise ValueError('Preview geometry does not match the multibuffer layout.')

    groups = {}
    output = []
    if children:
        from virtual_subparts import PREFIX, identity, islands, tolerance
        weld_tolerance = tolerance(baseline)
    for name in names:
        if name in faces:
            triangles = faces[name]
        else:
            parent = name.rsplit(PREFIX, 1)[0]
            if parent not in groups:
                groups[parent] = {
                    identity(parent, i, baseline, part): part
                    for i, part in enumerate(islands(baseline, faces[parent], weld_tolerance), 1)
                }
            if name not in groups[parent]:
                raise ValueError('Virtual subpart changed; analyze the mod again: ' + name)
            triangles = groups[parent][name]
        ids, local = np.unique(triangles, return_inverse=True)
        original = baseline[ids] if need_original else None
        item = (name, current[ids], local.reshape(-1, 3), original)
        output.append(item + (ids,) if include_ids else item)
    return output
