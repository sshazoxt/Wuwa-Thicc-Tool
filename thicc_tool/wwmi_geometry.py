"""Canonical CPU geometry with reversible resource addresses.

This layer neither classifies material nor writes mod files. Consumers can use
ordinary XYZ, triangle and blend arrays without interpreting INI commands.
"""
from dataclasses import dataclass
from pathlib import Path
import re
import numpy as np
from wwmi_draw_resources import analyze, read_sections


def _unique_resource(report, draw, slot, stride=None):
    candidates = set()
    for key in draw['bindings'].get(slot, []):
        path = report['resource_paths'].get(key)
        if path is not None:
            if stride is None or report['resources'][key].get('stride') == str(stride):
                candidates.add(Path(path))
    return next(iter(candidates)) if len(candidates) == 1 else None


def canonical_resource_layout(report):
    """Resolve ordered physical slices without reading geometric arrays.

    This mirrors the block identity in load() without loading vertex arrays.
    Do not infer the expected shape from generated output.
    """
    blocks = set()
    total = 0
    layout = []
    for draw in report['draws']:
        if not draw.get('position'):
            raise ValueError('Unresolved Position resource')
        position = Path(draw['position'])
        vector = _unique_resource(report, draw, 'vb1', 8)
        if vector is None:
            raise ValueError('Unresolved Vector resource: ' + str(position))
        key = (position, vector)
        if key in blocks:
            continue
        blocks.add(key)
        p, v = position.stat().st_size, vector.stat().st_size
        if not p or p % 12 or v != p // 12 * 8:
            raise ValueError('Invalid source position/vector layout: ' + str(position))
        for path, size in ((position, p), (vector, v)):
            backup = Path(str(path) + '.orig')
            if backup.is_file() and backup.stat().st_size != size:
                raise ValueError('Original backup size differs: ' + str(backup))
        count = p // 12
        layout.append([str(position), str(vector), total, count])
        total += count
    if not total:
        raise ValueError('No canonical vertices resolved')
    return layout


def canonical_vertex_count(report):
    return sum(row[3] for row in canonical_resource_layout(report))


def _resource(report, suffix, directory):
    candidates = {Path(p) for p in report['resource_paths'].values()
                  if Path(p).parent == directory and Path(p).name.casefold() == suffix.casefold()}
    return next(iter(candidates)) if len(candidates) == 1 else None


def _read(path, dtype, columns, original=False):
    path = Path(path)
    src = Path(str(path) + '.orig') if original and Path(str(path) + '.orig').is_file() else path
    size = src.stat().st_size
    if not size or size % (np.dtype(dtype).itemsize * columns) or size != path.stat().st_size:
        raise ValueError('Invalid buffer layout: ' + str(src))
    return np.fromfile(src, dtype=dtype).reshape(-1, columns)


def _palette_specs(report, sections=None):
    """Symbolic remapper dispatch dependencies, without reading palette bytes."""
    maps = {}
    for lines in (read_sections(report['ini']) if sections is None else sections).values():
        remap_id = count = forward = source = None
        dispatch = False
        for _, raw, _ in lines:
            if raw.startswith(';') or '=' not in raw:
                continue
            k, v = (x.strip().lower() for x in raw.split('=', 1))
            if k.endswith('\\blend_remap_id'):
                remap_id = int(v) if v.isdecimal() else None
                dispatch = False
            elif k.endswith('\\vg_count'):
                count = int(v) if v.isdecimal() else None
                dispatch = False
            elif k == 'cs-t37':
                forward = report['resource_paths'].get(re.sub(r'^(ref|copy)\s+', '', v))
            elif k == 'cs-u5':
                source = re.sub(r'^(ref|copy)\s+', '', v)
                dispatch = False
            elif k == 'run':
                dispatch = v.rsplit('\\', 1)[-1] == 'skeletonremapper'
            elif dispatch and k.startswith('resource') and v == 'copy ' + str(source):
                if forward is not None and remap_id is not None and count is not None:
                    maps.setdefault(k, set()).add((forward, remap_id, count))
                dispatch = False
    return {key: sorted(values) for key, values in maps.items()}


def _palettes(report):
    """Recover explicit local->global tables, verifying inverse entries."""
    maps = report.get('palette_specs')
    if maps is None:
        maps = _palette_specs(report)
    result = {}
    tables = {}
    for key, values in maps.items():
        if len(values) != 1:
            continue
        filename, row, count = next(iter(values))
        forward = Path(filename)
        reverse = _resource(report, 'BlendRemapReverse.buf', forward.parent)
        if reverse is None or not forward.is_file() or not reverse.is_file():
            continue
        if forward not in tables:
            f = np.fromfile(forward, '<u2'); r = np.fromfile(reverse, '<u2')
            # WWMI palette tables use 1024 entries per remap slot. Validate
            # both table shapes and every used local->global->local round trip.
            tables[forward] = (f.reshape(-1, 1024), r.reshape(-1, 1024)) if len(f) == len(r) and len(f) % 1024 == 0 else None
        table = tables[forward]
        if table is None or not 0 < count <= 1024 or not 0 <= row < len(table[0]):
            continue
        f, r = table
        palette = f[row, :count].astype(np.int64)
        if np.unique(palette).size != count or palette.max() >= r.shape[1]:
            continue
        if not np.array_equal(r[row, palette], np.arange(count)):
            continue
        result[key] = palette
    return result


@dataclass
class Geometry:
    positions: np.ndarray
    vectors: np.ndarray
    indices: np.ndarray
    faces: dict
    draws: dict
    metadata: dict
    local_ids: np.ndarray
    texcoords: np.ndarray
    bone_ids: np.ndarray
    bone_weights: np.ndarray
    bone_verified: np.ndarray
    local_verified: np.ndarray
    local_conflict: bool
    origins: dict
    report: dict

    def split(self, positions, vectors):
        """Return physical buffer arrays, without performing file writes."""
        positions = np.asarray(positions, dtype='<f4')
        vectors = np.asarray(vectors, dtype=np.int8)
        if positions.shape != self.positions.shape or vectors.shape != self.vectors.shape or not np.isfinite(positions).all():
            raise ValueError('Output does not match geometry layout')
        result = {}
        for (position, vector), (start, count) in self.origins.items():
            for path, array in ((position, positions), (vector, vectors)):
                data = array[start:start+count]
                if path in result and not np.array_equal(result[path], data):
                    raise ValueError('Conflicting outputs for shared resource: ' + str(path))
                result[path] = data.copy()
        return result


def named_draws(report):
    """The existing canonical draw identity, in canonical allocation order."""
    seen = set()
    for draw in report['draws']:
        base = 'Component %d.%s [%s:%d]' % (
            draw['component'], draw['label'] or draw['source_section'],
            Path(draw['source_file']).name, draw['source_line'])
        name, i = base, 2
        while name in seen:
            name = '%s (%d)' % (base, i)
            i += 1
        seen.add(name)
        yield name, draw


def load(ini, *, original=False, report=None):
    if report is None:
        report = analyze(ini)
    if any(d['validation'] not in ('valid', 'size_validated') for d in report['draws']):
        raise ValueError('Unresolved or invalid DrawIndexed resource bindings')
    palettes = _palettes(report)
    positions, vectors, parts, faces, draws, metadata, origins = [], [], [], {}, {}, {}, {}
    bone_ids, bone_weights, bone_verified, local_ids_out, texcoords, local_verified = [], [], [], [], [], []
    local_conflict = False
    index_cache, buffer_cache, ranges, uv_sources = {}, {}, {}, {}
    blocks = {}
    offset = index_offset = 0
    for name, d in named_draws(report):
        pp, ip = Path(d['position']), Path(d['index'])
        vp = _unique_resource(report, d, 'vb1', 8)
        if vp is None:
            raise ValueError('Unresolved Vector resource: ' + str(pp))
        key = (pp, vp)
        uv = _unique_resource(report, d, 'vb2')
        if key in uv_sources and uv_sources[key] != uv:
            raise ValueError('Conflicting TEXCOORD sources for shared geometry: ' + str(pp))
        uv_sources[key] = uv
        if key not in blocks:
            p = _read(pp, '<f4', 3, original)
            v = _read(vp, 'i1', 8, original)
            if len(p) != len(v) or not np.isfinite(p).all():
                raise ValueError('Incompatible position/vector buffers: ' + str(pp))
            start, n = offset, len(p)
            offset += n
            blocks[key] = start, n
            origins[key] = start, n
            positions.append(p); vectors.append(v)
            local_ids_out.append(np.zeros((n, 8), np.uint8))
            if uv is None:
                texcoords.append(np.zeros((n, 2), np.float32))
            else:
                layouts = {(report['resources'][r].get('format', '').upper(), report['resources'][r].get('stride')) for r, path in report['resource_paths'].items() if Path(path) == uv}
                layouts = {(fmt, stride) for fmt, stride in layouts if stride and fmt in ('DXGI_FORMAT_R16G16_FLOAT','DXGI_FORMAT_R32G32_FLOAT')}
                if not layouts:
                    # Unformatted WWMI interleaved streams inherit the declared
                    # TEXCOORD0 layout of the canonical stream with the same stride.
                    strides = {report['resources'][r].get('stride') for r, path in report['resource_paths'].items() if Path(path) == uv}
                    layouts = {(r.get('format','').upper(), r.get('stride')) for r in report['resources'].values()
                               if Path(r.get('filename','').replace('\\','/')).name.casefold() == 'texcoord.buf'
                               and r.get('stride') in strides and r.get('format','').upper() in ('DXGI_FORMAT_R16G16_FLOAT','DXGI_FORMAT_R32G32_FLOAT')}
                if len(layouts) != 1:
                    raise ValueError('Ambiguous TEXCOORD layout: ' + str(uv))
                fmt, stride = next(iter(layouts)); dtype = '<f2' if fmt == 'DXGI_FORMAT_R16G16_FLOAT' else '<f4'
                item = np.dtype(dtype).itemsize
                stride = int(stride)
                if stride < 2*item or stride % item:
                    raise ValueError('Invalid TEXCOORD stride: ' + str(uv))
                a = _read(uv, dtype, stride//item)
                if len(a) != n or not np.isfinite(a[:,:2]).all():
                    raise ValueError('Invalid TEXCOORD0: ' + str(uv))
                texcoords.append(a[:,:2].astype(np.float32))
            bone_ids.append(np.zeros((n, 8), np.int64))
            bone_weights.append(np.zeros((n, 8), np.float64))
            bone_verified.append(np.zeros(n, bool))
            local_verified.append(np.zeros(n, bool))
        start, n = blocks[key]
        if ip not in index_cache:
            fmt = {report['resources'][k].get('format', '').upper() for k,p in report['resource_paths'].items() if Path(p) == ip}
            fmt &= {'DXGI_FORMAT_R16_UINT', 'DXGI_FORMAT_R32_UINT'}
            if len(fmt) != 1:
                raise ValueError('Ambiguous index format: ' + str(ip))
            dtype = '<u2' if 'DXGI_FORMAT_R16_UINT' in fmt else '<u4'
            if ip.stat().st_size % np.dtype(dtype).itemsize:
                raise ValueError('Invalid index buffer size: ' + str(ip))
            index_cache[ip] = np.fromfile(ip, dtype)
        local = index_cache[ip][d['start']:d['start']+d['count']].astype(np.int64) + d['base_vertex']
        if not len(local) or len(local) % 3 or len(local) != d['count'] or local.min() < 0 or local.max() >= n:
            raise ValueError('Invalid DrawIndexed range: ' + str(ip))
        global_index = local + start
        if global_index.max() > np.iinfo(np.uint32).max:
            raise ValueError('Canonical index exceeds uint32')
        range_key = (key, ip, d['start'], d['count'], d['base_vertex'])
        if range_key not in ranges:
            ranges[range_key] = (index_offset, len(global_index))
            index_offset += len(global_index)
            parts.append(global_index.astype('<u4'))
        draws[name] = ranges[range_key]
        faces[name] = global_index.reshape(-1, 3)
        metadata[name] = dict(d, virtual_start=draws[name][0])
        # Positions sharing storage are not duplicated just because a draw uses
        # another runtime palette. Verify the effective global weights per vertex.
        ids = np.unique(local)
        block = list(blocks).index(key)
        bp = _unique_resource(report, d, 'vb4')
        remap = _resource(report, 'BlendRemapVertexVG.buf', pp.parent) if pp.name.casefold() == 'position.buf' else None
        if remap is not None:
            bp = _resource(report, 'Blend.buf', pp.parent)
        if bp is None or not bp.is_file() or bp.stat().st_size not in (n*8,n*16):
            continue
        width = bp.stat().st_size//n; k = width//2
        if bp not in buffer_cache: buffer_cache[bp] = _read(bp,'u1',width)
        raw = buffer_cache[bp][ids]
        local_ids = raw[:,:k].astype(np.int64)
        w = raw[:,k:].astype(np.float64)/255.
        valid = np.abs(w.sum(axis=1)-1.) <= 2/255.
        local_valid = local_verified[block]
        existing = local_valid[ids]
        local_conflict |= bool(np.any(existing & (np.any(local_ids_out[block][ids,:k] != local_ids,axis=1) | np.any(bone_weights[block][ids,:k] != w,axis=1))))
        fresh = valid & ~existing
        local_ids_out[block][ids[fresh],:k]=local_ids[fresh]
        bone_weights[block][ids[fresh],:k]=w[fresh]
        local_valid[ids[valid]]=True
        if remap is not None and remap.stat().st_size == n*k*2:
            if remap not in buffer_cache: buffer_cache[remap] = _read(remap,'<u2',k)
            b = buffer_cache[remap][ids].astype(np.int64)
        else:
            scopes = d.get('skeleton_bindings', [])
            if len(scopes) != 1 or scopes[0] not in palettes:
                continue
            palette = palettes[scopes[0]]
            if np.any(local_ids[w>0] >= len(palette)):
                continue
            b = palette[np.where(w>0, local_ids,0)]
        b = np.where(w>0,b,0)
        dst = bone_ids[block]; weights = bone_weights[block]; verified = bone_verified[block]
        valid = np.abs(w.sum(axis=1)-1.) <= 2/255.
        conflict = verified[ids] & (np.any(dst[ids,:k] != b,axis=1) | np.any(weights[ids,:k] != w,axis=1))
        if conflict.any():
            raise ValueError('Conflicting authored global bone weights for shared vertices: ' + name)
        ids = ids[valid]; dst[ids,:k] = b[valid]; weights[ids,:k] = w[valid]; verified[ids] = True
    if not positions:
        raise ValueError('No valid WWMI geometry')
    return Geometry(np.concatenate(positions).astype(np.float64),np.concatenate(vectors),np.concatenate(parts),faces,draws,metadata,np.concatenate(local_ids_out),np.concatenate(texcoords),np.concatenate(bone_ids),np.concatenate(bone_weights),np.concatenate(bone_verified),np.concatenate(local_verified),local_conflict,origins,report)
