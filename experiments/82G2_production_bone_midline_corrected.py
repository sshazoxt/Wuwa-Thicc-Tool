"""82G2: Production vs Production Bone Midline (corrected).
Exactly four rear images: Original, OFF, Production, Production Bone Midline.
The only experimental change is the midline reference used by the production
regularizer, derived from central skeletal centroids captured during dry mode.
"""
EXPERIMENT_INFO = {
    'description': '82G2 - Production Bone Midline Corrected',
    'objective': 'Replace only the production midline reference with a line built from central bone centroids; generate exactly four rear images.',
    'visual': '01_original.png, 02_off.png, 03_production.png, 04_production_bone_midline.png',
    'batch': True,
    'writes': False,
    'parameter_source': 'current',
    'parameters': 'Current morphology and saved anatomy. No diagnose rerun. No extra variants.'
}

import os, time, json, copy, tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.ndimage import gaussian_filter


def normals(p, t):
    return np.cross(p[t[:,1]] - p[t[:,0]], p[t[:,2]] - p[t[:,0]])


def model_name(src, out):
    for path in (out/'run.json', out.parent/'run.json'):
        try:
            value = json.loads(path.read_text(encoding='utf8')).get('mod')
            if isinstance(value, str) and value:
                return value.replace('\\', '/').rstrip('/').split('/')[-1]
        except Exception:
            pass
    return src.name if src.name.casefold() != 'model' else out.name


def upstream(root, cfg, times):
    import thicc_edit as te
    import final_regularization as fr
    import skeleton
    from anatomical_transition import blend_at_arm_boundary
    from morphology.belly import parameters, apply_belly

    cfg = copy.deepcopy(cfg)
    cfg.setdefault('final_regularization', {})['enabled'] = True

    captured = {}
    context = {}
    orig_regularize = fr.regularize
    orig_label_bones = skeleton.label_bones
    start = time.perf_counter()

    def wrapped_label_bones(*args, **kwargs):
        region, sinfo = orig_label_bones(*args, **kwargs)
        if 'sinfo' not in captured:
            captured['region'] = region
            captured['sinfo'] = sinfo
        return region, sinfo

    def wrapped_regularize(p, new, faces, allow, guard, *args, **kwargs):
        if 'base_p' in captured:
            raise RuntimeError('Regularizer called more than once')
        times['upstream_before_regularizer'] = time.perf_counter() - start
        captured.update(
            base_p=p.copy(),
            before_reg=new.copy(),
            faces=faces.copy(),
            allow=allow.copy(),
            guard=guard.copy(),
            reg_args=args,
            reg_kwargs=kwargs,
        )
        t = time.perf_counter()
        q = orig_regularize(p, new, faces, allow, guard, *args, **kwargs)
        times['production_regularizer'] = time.perf_counter() - t
        captured['production_internal'] = q.copy()
        return q

    def observer(stage, d):
        if stage == 'before_belly':
            context.update(
                arm=d['arm_influence'].copy(),
                allow=d['allow'].copy(),
                guard=d['guard'].copy(),
                H=float(d['H']),
                L=copy.deepcopy(d['L']),
                skin=list(d['SKIN']),
                garments=list(d['GARMENTS']),
                active=list(d['reference']['active']),
                belly_cfg=copy.deepcopy(d['belly_cfg']),
                faces={n: d['tris'](n).copy() for n in d['DRAWS']},
            )

    with patch.object(skeleton, 'label_bones', wrapped_label_bones), \
         patch.object(fr, 'regularize', wrapped_regularize):
        result = te.run(str(root), 'dry', config_override=cfg, positions_only=True, observer=observer)

    times['engine_total'] = time.perf_counter() - start

    required = ['base_p', 'before_reg', 'faces', 'allow', 'guard', 'production_internal', 'sinfo']
    missing = [k for k in required if k not in captured]
    if missing:
        raise RuntimeError('Missing captured runtime data: ' + ', '.join(missing))
    if not context or 'preview_positions' not in result:
        raise RuntimeError('Required downstream context not reached')

    p = captured['base_p']

    def downstream(q):
        q = blend_at_arm_boundary(p, q.copy(), context['arm'], context['allow'], context['H'])
        locked = context['arm'] >= .01
        q[locked] = p[locked]
        if parameters(context['belly_cfg'])['depth'] > 0:
            data = {k: context[k] for k in ('L','skin','garments','active','allow','guard','arm','H')}
            q, _ = apply_belly(p, q.astype(np.float32).astype(float), context['faces'], data, context['belly_cfg'])
        return q.astype(np.float32)

    t = time.perf_counter()
    production_final = downstream(captured['production_internal'])
    times['production_tail_replay'] = time.perf_counter() - t
    if not np.array_equal(production_final, result['preview_positions']):
        raise RuntimeError('Production tail replay mismatch')

    return captured, context, downstream, production_final


def build_central_bone_line(sinfo, H):
    """Build a midline curve from central skeletal centroids only.
    Uses pelvis and head seeds plus intermediate centroids close to the central
    pelvis-head line. No mesh-geometry fallback is used.
    """
    if 'centroid' not in sinfo or 'seeds' not in sinfo:
        raise RuntimeError('sinfo lacks centroid or seeds')
    C = np.asarray(sinfo['centroid'], dtype=float)
    seeds = dict(sinfo['seeds'])
    if 'pelvis' not in seeds or 'head' not in seeds:
        raise RuntimeError('sinfo["seeds"] lacks pelvis/head references')
    pelvis = int(seeds['pelvis'])
    head = int(seeds['head'])
    if pelvis < 0 or pelvis >= len(C) or head < 0 or head >= len(C):
        raise RuntimeError('Seed indices out of centroid range')
    if not np.isfinite(C[[pelvis, head]]).all():
        raise RuntimeError('Pelvis/head centroids are not finite')

    p0 = C[pelvis]
    p1 = C[head]
    z0, z1 = float(p0[2]), float(p1[2])
    if abs(z1 - z0) < 1e-6:
        raise RuntimeError('Pelvis/head z are degenerate for bone midline')
    if z1 < z0:
        p0, p1 = p1, p0
        pelvis, head = head, pelvis
        z0, z1 = z1, z0

    finite = np.isfinite(C).all(axis=1)
    band = finite & (C[:,2] >= z0) & (C[:,2] <= z1)
    t = np.clip((C[:,2] - z0) / max(z1 - z0, 1e-6), 0.0, 1.0)
    line_x = p0[0] + t * (p1[0] - p0[0])
    # Centrality threshold based on body height; bones close to the central axis qualify.
    # This stays purely bone-based.
    threshold = max(0.05 * float(H), 0.5)
    central = band & (np.abs(C[:,0] - line_x) <= threshold)
    # Always include pelvis/head.
    central[pelvis] = True
    central[head] = True
    ids = np.flatnonzero(central)
    if len(ids) < 2:
        ids = np.array([pelvis, head], dtype=int)

    pts = C[ids]
    order = np.argsort(pts[:,2])
    ids = ids[order]
    pts = pts[order]

    # Merge repeated z values by averaging x/y for stable interpolation.
    rounded_z = np.round(pts[:,2], 6)
    zvals, xvals, yvals = [], [], []
    for z in np.unique(rounded_z):
        mask = rounded_z == z
        zvals.append(float(np.mean(pts[mask,2])))
        xvals.append(float(np.mean(pts[mask,0])))
        yvals.append(float(np.mean(pts[mask,1])))
    zvals = np.asarray(zvals, float)
    xvals = np.asarray(xvals, float)
    yvals = np.asarray(yvals, float)
    if len(zvals) < 2:
        raise RuntimeError('Bone midline collapsed to fewer than 2 points')

    return {
        'pelvis_seed': pelvis,
        'head_seed': head,
        'selected_bone_ids': ids.tolist(),
        'selected_points': [
            {'id': int(i), 'xyz': [float(v) for v in C[i]]}
            for i in ids
        ],
        'threshold_x': float(threshold),
        'z': zvals,
        'x': xvals,
        'y': yvals,
    }


def production_field_with_midline(p, new, faces, allow, guard, L, midline, *, strength=.35, tolerance=.20):
    """Production-style regularizer, changing only the midline reference.
    midline may be a scalar or a z-dependent curve defined by bone centroids.
    """
    p = np.asarray(p, dtype=np.float64)
    new = np.asarray(new, dtype=np.float64)
    d = new - p
    magnitude = np.linalg.norm(d, axis=1)
    mobility = np.clip(np.asarray(allow, dtype=float).reshape(-1), 0, 1) * np.clip(np.asarray(guard, dtype=float).reshape(-1), 0, 1)
    active = (mobility > .02) & (magnitude > 1e-5)
    dz = np.zeros_like(d)
    coverage = np.zeros(len(p), dtype=bool)
    if strength <= 0 or len(p) == 0 or active.sum() < 80:
        return dz, coverage

    z = p[:,2]
    mid_values = np.interp(z, midline['z'], midline['x'], left=midline['x'][0], right=midline['x'][-1])
    x_rel = p[:,0] - mid_values

    for side in (-1, 1):
        ids = np.flatnonzero(active & ((x_rel * side) > 0))
        if len(ids) < 60:
            continue
        zs = z[ids]
        lo, hi = np.percentile(zs, [1, 99])
        span = max(float(hi - lo), 1e-4)
        bins_z, bins_a = 96, 64
        zz = np.linspace(lo, hi, bins_z)
        iz = np.clip(np.rint((zs - lo) / span * (bins_z - 1)).astype(int), 0, bins_z - 1)
        xc = np.bincount(iz, weights=p[ids,0], minlength=bins_z)
        yc = np.bincount(iz, weights=p[ids,1], minlength=bins_z)
        counts = np.bincount(iz, minlength=bins_z).astype(float)
        sx = gaussian_filter(xc, 5, mode='nearest') / np.maximum(gaussian_filter(counts, 5, mode='nearest'), 1e-8)
        sy = gaussian_filter(yc, 5, mode='nearest') / np.maximum(gaussian_filter(counts, 5, mode='nearest'), 1e-8)

        def angles(j):
            return np.mod(np.arctan2(p[j,1] - np.interp(z[j], zz, sy), p[j,0] - np.interp(z[j], zz, sx)), 2*np.pi)

        ia = np.mod(np.floor(angles(ids) / (2*np.pi) * bins_a).astype(int), bins_a)
        weights = np.maximum(mobility[ids], .05)
        grid_w = np.zeros((bins_z, bins_a), dtype=float)
        np.add.at(grid_w, (iz, ia), weights)
        sigma_z = 5.0 + 5.0 * strength
        sigma_a = 2.0 + 2.5 * strength
        smooth_w = gaussian_filter(grid_w, (sigma_z, sigma_a), mode=('nearest', 'wrap'))
        grids = []
        for axis in range(3):
            grid = np.zeros_like(grid_w)
            np.add.at(grid, (iz, ia), weights * d[ids,axis])
            grids.append(gaussian_filter(grid, (sigma_z, sigma_a), mode=('nearest', 'wrap')) / np.maximum(smooth_w, 1e-8))

        def predict(j):
            zf = np.clip((z[j] - lo) / span * (bins_z - 1), 0, bins_z - 1.000001)
            af = angles(j) / (2*np.pi) * bins_a
            z0 = np.floor(zf).astype(int)
            z1 = np.minimum(z0 + 1, bins_z - 1)
            a0 = np.floor(af).astype(int) % bins_a
            a1 = (a0 + 1) % bins_a
            tz = zf - z0
            ta = af - np.floor(af)
            pred = np.zeros((len(j), 3), dtype=float)
            for axis, smooth in enumerate(grids):
                pred[:,axis] = ((1 - tz) * ((1 - ta) * smooth[z0, a0] + ta * smooth[z0, a1]) +
                                tz * ((1 - ta) * smooth[z1, a0] + ta * smooth[z1, a1]))
            return pred

        residual = predict(ids) - d[ids]
        rms = np.sqrt(np.mean(np.sum(residual * residual, axis=1)))
        threshold = float(np.clip(tolerance, 0, 1)) * rms

        j = np.flatnonzero(active & ((x_rel * side) > 0))
        if not len(j):
            continue
        residual = predict(j) - d[j]
        amplitude = np.linalg.norm(residual, axis=1)
        gate = np.maximum(amplitude - threshold, 0) / np.maximum(amplitude, 1e-12)
        correction = residual * (strength * mobility[j] * gate)[:,None]
        dz[j] += correction
        coverage[j] = True
    return dz, coverage


def apply_vertex_safety(p, base, faces, dz, coverage):
    """Same simple safety loop used in the prior production experiments."""
    p = np.asarray(p, float)
    base = np.asarray(base, float)
    f = np.asarray(faces, np.int64).reshape(-1, 3)
    f = f[(f >= 0).all(1) & (f < len(p)).all(1)]
    n0 = normals(p, f)
    baseline = np.einsum('ij,ij->i', n0, normals(base, f)) < 0
    scale = np.ones(len(p), dtype=float)

    def bad_vertices(q):
        extra = (np.einsum('ij,ij->i', n0, normals(q, f)) < 0) & ~baseline
        return np.unique(f[extra].ravel())

    for _ in range(8):
        q = base + scale[:,None] * dz
        bad = bad_vertices(q)
        if np.isfinite(q).all() and not len(bad):
            retained = float(np.dot(np.linalg.norm(dz, axis=1), scale) / max(np.linalg.norm(dz, axis=1).sum(), 1e-12)) if np.any(dz) else 1.0
            return q, {'retained': retained, 'limited_vertices': int(np.count_nonzero(scale[coverage] < .999))}
        if not len(bad):
            break
        scale[bad] *= .5
    q = base + scale[:,None] * dz
    retained = float(np.dot(np.linalg.norm(dz, axis=1), scale) / max(np.linalg.norm(dz, axis=1).sum(), 1e-12)) if np.any(dz) else 1.0
    return q, {'retained': retained, 'limited_vertices': int(np.count_nonzero(scale[coverage] < .999))}


def render_rear_png(path, points, tris, camera):
    import pyvista as pv
    ids = np.unique(tris)
    cells = np.column_stack([np.full(len(tris), 3), np.searchsorted(ids, tris)]).ravel()
    q = points[ids]
    plot = pv.Plotter(off_screen=True, window_size=(820, 980), title=path.stem)
    try:
        plot.set_background('#202531')
        plot.add_mesh(pv.PolyData(q, cells), color='#e5a29a', show_edges=False)
        plot.add_text(path.stem, font_size=12, color='white')
        center, direction, up, parallel_scale, dist = camera
        plot.camera_position = [tuple(center + direction * dist), tuple(center), tuple(up)]
        plot.enable_parallel_projection()
        plot.camera.parallel_scale = parallel_scale
        plot.renderer.reset_camera_clipping_range()
        plot.render()
        plot.screenshot(str(path))
    finally:
        plot.close()
    if not path.is_file():
        raise RuntimeError('Screenshot not created: ' + str(path))


def main():
    from cache_storage import read_section, is_private
    from preview_no_seam_guard import geometry
    from experiment_worker import prepare_snapshot
    import thicc_edit as te

    src = Path(os.environ['THICC_MOD_DIR']).resolve()
    out = Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(__file__).parent / '_results' / ('82G2_' + time.strftime('%Y%m%d_%H%M%S')))
    out.mkdir(parents=True, exist_ok=True)
    stem = '82G2_production_bone_midline_corrected'
    times = {}
    overall = time.perf_counter()
    name = model_name(src, out)

    if any(x in (name + ' ' + out.name + ' ' + src.name).casefold() for x in ('lynae', 'linae', 'hiyuki', '린네')):
        print('===== EXPERIMENT 82G2 - PRODUCTION BONE MIDLINE CORRECTED | SKIPPED =====', flush=True)
        return

    with tempfile.TemporaryDirectory(prefix='thicc82g2-') as tmp:
        t = time.perf_counter()
        root = src if is_private(src) else Path(tmp) / 'model'
        if root != src:
            prepare_snapshot(src, root)
        cfg = read_section(root, 'thicc.json', {})
        if not cfg:
            raise RuntimeError('Save anatomy and morphology before experiment 82G2')
        ini = Path(te.find_ini(str(root)))
        p, _ = geometry(root, ini.name)
        times['snapshot_and_geometry'] = time.perf_counter() - t

        captured, context, downstream, production = upstream(root, cfg, times)
        if not np.array_equal(p, captured['base_p']):
            raise RuntimeError('Original geometry mismatch')

        bone_midline = build_central_bone_line(captured['sinfo'], context['H'])
        base = captured['before_reg']
        t = time.perf_counter()
        dz, coverage = production_field_with_midline(
            p, base, captured['faces'], captured['allow'], captured['guard'], context['L'], bone_midline,
            *captured['reg_args'], **captured['reg_kwargs']
        )
        q_internal, safety = apply_vertex_safety(p, base, captured['faces'], dz, coverage)
        production_bone_midline = downstream(q_internal)
        times['bone_midline_total'] = time.perf_counter() - t

        active = [n for n in context['active'] if n in context['skin'] and n in context['faces'] and len(context['faces'][n])]
        if not active:
            active = [n for n in context['skin'] if n in context['faces'] and len(context['faces'][n])]
        if not active:
            raise RuntimeError('No effective skin geometry available for screenshots')
        tri = np.concatenate([context['faces'][n] for n in active], axis=0)

        off = downstream(base)

        ids = np.unique(tri)
        arrs = [p, off, production, production_bone_midline]
        lo = np.min([a[ids].min(0) for a in arrs], axis=0)
        hi = np.max([a[ids].max(0) for a in arrs], axis=0)
        center = (lo + hi) / 2
        direction = np.array([0., -1., 0.])
        up = np.array([0., 0., 1.])
        right = np.cross(direction, up)
        span = hi - lo
        parallel_scale = max(float(np.abs(up) @ span) / 2, float(np.abs(right) @ span) / 2 / (820/980), 1e-4) * 1.12
        dist = max(np.linalg.norm(span) * 3, 1.)
        camera = (center, direction, up, parallel_scale, dist)

        t = time.perf_counter()
        render_rear_png(out/'01_original.png', p, tri, camera)
        render_rear_png(out/'02_off.png', off, tri, camera)
        render_rear_png(out/'03_production.png', production, tri, camera)
        render_rear_png(out/'04_production_bone_midline.png', production_bone_midline, tri, camera)
        times['render_four_rear_pngs'] = time.perf_counter() - t

        times['total'] = time.perf_counter() - overall
        report = {
            'experiment': '82G2',
            'mod': name,
            'status': 'finished',
            'times': times,
            'bone_midline': {
                'pelvis_seed': int(bone_midline['pelvis_seed']),
                'head_seed': int(bone_midline['head_seed']),
                'selected_bone_ids': bone_midline['selected_bone_ids'],
                'selected_points': bone_midline['selected_points'],
                'threshold_x': float(bone_midline['threshold_x']),
                'z': bone_midline['z'].tolist(),
                'x': bone_midline['x'].tolist(),
                'y': bone_midline['y'].tolist(),
            },
            'captured_sinfo_keys': sorted(list(captured['sinfo'].keys())),
            'safety': safety,
            'note': 'Exactly four rear images generated. Only the production midline reference was replaced by a bone-centroid line captured during the same dry run.',
        }
        (out / f'{stem}_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')

    print(f'===== EXPERIMENT 82G2 - PRODUCTION BONE MIDLINE CORRECTED | FINISHED | {time.perf_counter()-overall:.3f}s =====', flush=True)


if __name__ == '__main__':
    main()
