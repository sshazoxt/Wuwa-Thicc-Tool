"""Read-only physical geometry inventory, independent of anatomical readiness.

The INI supplies addresses, not geometry. This view never publishes a canonical
model, a detector input, writable destinations or an accepted anatomy context.
"""
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from wwmi_body_discovery import discover_bodies
from wwmi_body_input import select_body
from wwmi_buffer_install import input_stamps
from wwmi_draw_resources import normalize_dxgi_format, proven_unreachable, report_buffer_paths
from wwmi_geometry import _read, named_draws


@dataclass
class GeometryInventory:
    source: str
    body_key: str
    ini: str
    original: bool
    records: list
    positions: np.ndarray
    indices: np.ndarray
    draws: dict
    faces: dict
    blocks: dict
    unassigned_position_resources: list
    preparation_errors: tuple


def _within(root, path):
    path = Path(path).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Resource outside selected mod')
    return path


def _binding(root, report, draw, slot, stride=None):
    # Unknown alternatives cannot be silently discarded even when another
    # alternative has an available physical file.
    keys = draw['bindings'].get(slot, [])
    paths = set()
    for key in keys:
        if key not in report['resource_paths']:
            raise ValueError('Unresolved '+slot+' binding')
        if stride is not None and report['resources'][key].get('stride') != str(stride):
            raise ValueError('Unsupported '+slot+' layout')
        paths.add(_within(root, report['resource_paths'][key]))
    if len(paths) != 1:
        raise ValueError('Non-unique '+slot+' binding')
    return next(iter(paths))


def _readonly(array):
    array.setflags(write=False)
    return array


def _record(root, name, draw):
    record = dict(name=name, component=draw['component'], label=draw['label'],
                source_file=Path(draw['source_file']).resolve().relative_to(root).as_posix(),
                source_section=draw['source_section'], source_line=draw['source_line'],
                count=draw['count'], start=draw['start'], base_vertex=draw['base_vertex'],
                conditions=list(draw['conditions']), visible=draw['visible'],
                source_validation=draw['validation'], geometry_status='unavailable',
                geometry_range=None, physical_block=None, vector_available=False,
                reason=None, vector_reason=None)
    for key in ('conditional_binding', 'per_draw_uv', 'reachability'):
        if key in draw:
            record[key] = deepcopy(draw[key])
    return record


def load_geometry_inventory(root, body_key, *, original=True):
    """Fresh discovery, then load independently verified local triangles.

    No bone or UV loading is required to render a solid mesh. Unavailable
    records remain in the inventory. A missing Vector can be reported without
    preventing a verified Position/Index mesh from being inspected. The result
    is NOT a detector input, even if every record happens to be available.
    """
    root = Path(root).resolve()
    # Include explicitly referenced disabled INIs in the stability check, not
    # as independent discovery entry points.
    def ini_stamps():
        return input_stamps({p for p in root.rglob('*') if p.suffix.casefold()=='.ini' and p.is_file()})
    ini_before = ini_stamps()
    inventory, reports = discover_bodies(root, validate=False)
    if ini_stamps() != ini_before:
        raise ValueError('INI changed during geometry discovery')
    body = select_body(inventory, body_key)
    report = reports.get(body['id'])
    if report is None:
        raise ValueError('No geometry resource report for selected body')
    paths = {p for p in report_buffer_paths(report) if p.resolve().is_relative_to(root)}
    paths |= {Path(str(p)+'.orig') for p in paths}
    paths |= {Path(p) for p in report.get('included_files', ())}
    before = input_stamps(paths)
    records, blocks, ranges, draws = [], {}, {}, {}
    positions, chunks = [], []
    pos_cache, index_cache, vector_cache = {}, {}, {}
    offset = index_offset = 0
    for name, draw in named_draws(report):
        record = _record(root, name, draw)
        records.append(record)
        if draw['validation'] not in ('valid', 'size_validated'):
            record['reason'] = 'Resource association not validated: '+draw['validation']
            continue
        try:
            pp = _binding(root, report, draw, 'vb0', 12)
            ip = _binding(root, report, draw, 'ib')
            if pp != Path(draw['position']).resolve() or ip != Path(draw['index']).resolve():
                raise ValueError('Resolved resource address differs')
            if pp not in pos_cache:
                p = _read(pp, '<f4', 3, original)
                if not np.isfinite(p).all():
                    raise ValueError('Non-finite Position buffer')
                pos_cache[pp] = p
            p = pos_cache[pp]
            fmt = {normalize_dxgi_format(report['resources'][k].get('format', ''))
                   for k in draw['bindings']['ib']}
            if len(fmt)!=1 or not fmt <= {'R16_UINT','R32_UINT'}:
                raise ValueError('Unsupported or ambiguous index format')
            dtype = '<u2' if fmt == {'R16_UINT'} else '<u4'
            index_key = (ip, dtype)
            if index_key not in index_cache:
                if ip.stat().st_size % np.dtype(dtype).itemsize:
                    raise ValueError('Invalid index buffer size')
                index_cache[index_key] = np.fromfile(ip, dtype=dtype)
            count, start, base = draw['count'], draw['start'], draw['base_vertex']
            if start < 0 or count <= 0 or count % 3:
                raise ValueError('Invalid DrawIndexed range')
            local = index_cache[index_key][start:start+count].astype(np.int64)+base
            if len(local)!=count or local.min()<0 or local.max()>=len(p):
                raise ValueError('Invalid DrawIndexed vertex reference')
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            record['reason'] = str(exc)
            continue
        vp = None
        try:
            candidate = _binding(root, report, draw, 'vb1', 8)
            if candidate not in vector_cache:
                vector_cache[candidate] = len(_read(candidate, 'i1', 8, original))
            if vector_cache[candidate] != len(p):
                raise ValueError('Incompatible Vector vertex count')
            vp = candidate
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            record['vector_reason'] = str(exc)
        key = (pp, vp)
        if key not in blocks:
            if offset+len(p)-1 > np.iinfo(np.uint32).max:
                raise ValueError('Geometry inventory exceeds uint32 address space')
            blocks[key] = (offset, len(p))
            positions.append(p)
            offset += len(p)
        block_start, _ = blocks[key]
        range_key = (key, index_key, start, count, base)
        if range_key not in ranges:
            ranges[range_key] = (index_offset, count)
            chunks.append((local+block_start).astype('<u4'))
            index_offset += count
        draws[name] = ranges[range_key]
        record.update(geometry_status='available', geometry_range=list(draws[name]),
                      physical_block=list(blocks[key]), vector_available=vp is not None)
    for draw in report['draws']:
        if proven_unreachable(draw):
            record = _record(root, None, draw)
            record.update(geometry_status='unreachable', reason='Proven local contradiction')
            records.append(record)
    pos = _readonly(np.concatenate(positions).astype(np.float64) if positions else np.empty((0,3),np.float64))
    idx = _readonly(np.concatenate(chunks) if chunks else np.empty(0,dtype='<u4'))
    faces = {name:idx[start:start+count].reshape(-1,3) for name,(start,count) in draws.items()}
    # List possible local Position resources without guessing an Index pairing.
    assigned = {p for p,_ in blocks}
    unassigned = set()
    for key,path in report['resource_paths'].items():
        p = Path(path).resolve()
        if (report['resources'][key].get('stride') == '12' and p not in assigned
                and p.is_relative_to(root) and p.is_file()):
            unassigned.add(p.relative_to(root).as_posix())
    if before != input_stamps(paths) or ini_before != ini_stamps():
        raise ValueError('Source resources changed during geometry inventory')
    return GeometryInventory(str(root), body_key, body['ini'], original, records, pos, idx, draws, faces,
                             blocks, sorted(unassigned), tuple(body['errors']))
