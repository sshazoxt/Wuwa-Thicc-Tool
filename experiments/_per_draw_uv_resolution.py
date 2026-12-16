"""Experiment 105: compact, read-only per-draw UV contract prototype.

Physical vertices/indices are not allocated here. Geometry is supplied by the
existing WWMI adapter. The UV bank stores local streams once per physical file
and layout, and draw records refer to them using canonical vertex offsets.
Not a production cache or a runtime shader interpreter.
"""
from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import numpy as np
from wwmi_draw_resources import normalize_dxgi_format


def sha(array):
    return hashlib.sha256(np.ascontiguousarray(array).tobytes()).hexdigest()


def read_uv0(report, resource, n):
    """Validate exactly the declared UV0 layout; no guessed runtime selection."""
    path = Path(report['resource_paths'][resource])
    declarations = report['resources']
    # Use the same explicit/inherited format policy as wwmi_geometry.load.
    aliases = [declarations[k] for k, p in report['resource_paths'].items()
               if Path(p) == path]
    supported = {'R16G16_FLOAT': '<f2', 'R32G32_FLOAT': '<f4'}
    layouts = {(normalize_dxgi_format(r.get('format', '')), r.get('stride'))
               for r in aliases if r.get('stride') and
               normalize_dxgi_format(r.get('format', '')) in supported}
    if not layouts:
        strides = {r.get('stride') for r in aliases}
        layouts = {(normalize_dxgi_format(r.get('format', '')), r.get('stride'))
                   for r in declarations.values()
                   if Path(r.get('filename', '').replace('\\', '/')).name.casefold() == 'texcoord.buf'
                   and r.get('stride') in strides
                   and normalize_dxgi_format(r.get('format', '')) in supported}
    if len(layouts) != 1:
        raise ValueError('Ambiguous TEXCOORD layout: ' + str(path))
    fmt, stride = next(iter(layouts)); stride = int(stride)
    dtype = np.dtype(supported[fmt]); width = dtype.itemsize
    if stride < 2*width or stride % width or path.stat().st_size != n*stride:
        raise ValueError('Invalid TEXCOORD stride/count: ' + str(path))
    raw = np.fromfile(path, dtype=dtype)
    if raw.size != n*(stride//width):
        raise ValueError('TEXCOORD changed during read: ' + str(path))
    uv = raw.reshape(n, stride//width)[:, :2].astype('<f4')
    if not np.isfinite(uv).all():
        raise ValueError('Non-finite TEXCOORD0: ' + str(path))
    return path, fmt, stride, uv


@dataclass
class DrawUVBank:
    root: Path
    streams: dict = field(default_factory=dict)
    arrays: dict = field(default_factory=dict)
    draws: dict = field(default_factory=dict)
    _sources: dict = field(default_factory=dict, repr=False)

    def add(self, report, name, draw, start, n, index_range, *, runtime=False):
        """An authored draw remains one draw even if its UV has alternatives."""
        candidates = draw['bindings'].get('vb2', [])
        if runtime and (len(candidates) < 2 or None in candidates):
            raise ValueError('Runtime UV alternatives must be explicit file-backed streams')
        # Missing UV is not the same as a valid all-zero stream.
        if len(candidates) > 1 and not runtime:
            raise ValueError('Uncertified UV-only ambiguity')
        entries = []
        for resource in candidates:
            if resource is None:
                continue
            path = Path(report['resource_paths'][resource]).resolve()
            if not path.is_relative_to(self.root):
                raise ValueError('UV resource outside source mod')
            key = (path, n)
            stream = self._sources.get(key)
            if stream is None:
                path, fmt, stride, array = read_uv0(report, resource, n)
                stream = 'uv_%04d' % len(self.streams)
                self.streams[stream] = {'file':path.relative_to(self.root).as_posix(),
                                        'format':fmt, 'stride':stride, 'vertices':n,
                                        'uv0_sha256':sha(array)}
                self.arrays[stream] = array
                self._sources[key] = stream
            entries.append({'resource':resource, 'stream':stream})
        self.draws[name] = {'offset':start, 'vertices':n, 'index_range':list(index_range),
                            'runtime_selection_unknown':bool(runtime), 'alternatives':entries}

    def coords(self, name, ids, *, resource=None):
        """Viewer prototype: use explicit alternative, or require equal values.

        Never infer which runtime branch is active from a default toggle.
        Return unflipped DirectX UVs. An unresolved choice is not an error in
        physical geometry, but it must not be rendered using guessed UVs.
        """
        row = self.draws[name]
        ids = np.asarray(ids)
        if ids.ndim != 1 or ids.dtype.kind not in 'iu':
            raise ValueError('Expected canonical integer vertex IDs')
        local = ids.astype(np.int64)-row['offset']
        if np.any(local < 0) or np.any(local >= row['vertices']):
            raise ValueError('Vertex outside draw physical block')
        entries = row['alternatives']
        if resource is not None:
            entries = [e for e in entries if e['resource'] == resource]
        if not entries:
            raise ValueError('No explicit UV source for draw')
        values = [self.arrays[e['stream']][local] for e in entries]
        if any(not np.array_equal(values[0], v) for v in values[1:]):
            raise ValueError('Distinct UV alternatives; runtime selection unknown')
        return values[0].copy()

    def manifest(self):
        return {'schema':'experiment_105_uv_bank', 'streams':self.streams, 'draws':self.draws}

    def save(self, folder):
        import json
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=False)
        (folder/'uv_manifest.json').write_text(json.dumps(self.manifest(),indent=2,ensure_ascii=False), encoding='utf-8')
        np.savez_compressed(folder/'uv0_streams.npz', **self.arrays)

    @classmethod
    def restore(cls, folder, root):
        import json
        folder = Path(folder)
        m = json.loads((folder/'uv_manifest.json').read_text(encoding='utf-8'))
        if m['schema'] != 'experiment_105_uv_bank':
            raise ValueError('Unknown experimental UV contract')
        bank = cls(Path(root).resolve(), streams=m['streams'], draws=m['draws'])
        with np.load(folder/'uv0_streams.npz',allow_pickle=False) as archive:
            if set(archive.files) != set(bank.streams):
                raise ValueError('UV bank stream inventory changed')
            for key, info in bank.streams.items():
                a = archive[key]
                if a.shape != (info['vertices'],2) or a.dtype != np.dtype('<f4') or not np.isfinite(a).all() or sha(a) != info['uv0_sha256']:
                    raise ValueError('UV bank stream failed verification: '+key)
                bank.arrays[key] = a
        for draw in bank.draws.values():
            if draw['offset'] < 0 or draw['vertices'] <= 0:
                raise ValueError('Invalid draw UV addressing')
            if any(bank.streams[e['stream']]['vertices'] != draw['vertices'] for e in draw['alternatives']):
                raise ValueError('Draw UV layout mismatch')
        return bank
