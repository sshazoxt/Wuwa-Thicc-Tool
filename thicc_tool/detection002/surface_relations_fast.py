"""047C: exact-score Surface Relations path validated in experiment 80."""
import numpy as np

def optimized_relations(P, draws, L, bi, bw, unified, ini, meta, evidence, context, stats):
    from detection002 import surface_relations as sr, surface_classifier as sc
    from scipy.spatial import cKDTree
    span = float(L['crotch'] - L['ankle'])
    if not np.isfinite(span) or span <= 0:
        return {}, []
    eps, near = max(span * 1e-5, 1e-7), .035 * span
    cond = sr.conditions(ini, meta or {})
    records, top, pairs = [], {}, []
    for name, t, role in draws:
        if not len(t):
            continue
        part = context.part(name)
        r = sr.topology(P, t, eps, debug=False, vertex_ids=part.vertex_ids,
                        local_faces=part.local_triangles, points=part.points)
        if r is None:
            continue
        s, n, h, *_ = r
        top[name] = float(h[3:].sum()) if h.sum() > 0 else None
        records.append((name, s, n, np.min(s, axis=0), np.max(s, axis=0)))
    for name, hard in top.items():
        evidence[name]['hard'] = hard
    # With zero pair contributions, the production skin-candidate predicate
    # is exactly the production anchor predicate. Use copies: classify mutates records.
    base = sc.classify([dict(r) for r in evidence.values()], [])
    anchors = {n for n, (label, _, _) in base.items() if label == 'skin candidate'}
    stats['anchors'] += len(anchors)
    stats['potential_pairs'] += len(records) * (len(records)-1) // 2
    trees = {}
    def tree(name, points):
        if name not in trees:
            trees[name] = cKDTree(points)
            stats['trees'] += 1
        return trees[name]
    for i, (a, x, n, lo, hi) in enumerate(records):
        for b, y, m, l, k in records[i+1:]:
            if a not in anchors and b not in anchors:
                stats['skip_no_anchor'] += 1
                continue
            exclusive = any(i0 == j0 and c != d for i0, _, c in cond.get(a, ()) for j0, _, d in cond.get(b, ()))
            if exclusive:
                stats['skip_exclusive'] += 1
                continue
            if np.any(np.maximum(lo, l) - np.minimum(hi, k) > near):
                stats['skip_bbox'] += 1
                continue
            d, j = tree(b, y).query(x)
            e, v = tree(a, x).query(y)
            stats['queried_pairs'] += 1
            p, q = d < near, e < near
            u, w = float(p.mean()), float(q.mean())
            # Same directional thresholds and same asymmetric normal calculation
            # as production; preserve pair order and first-wins tie behavior.
            if not ((b in anchors and u >= .65 and w <= .35) or
                    (a in anchors and w >= .65 and u <= .35)):
                stats['skip_proximity'] += 1
                continue
            align = np.median(np.abs(np.sum(n[p] * m[j[p]], axis=1))) if p.any() else np.nan
            if not align >= .65:
                stats['skip_alignment'] += 1
                continue
            low, high = np.maximum(lo, l) - near, np.minimum(hi, k) + near
            def regional(name):
                part = context.part(name)
                return part.vertex_ids[((part.points >= low) & (part.points <= high)).all(1)]
            ia, ib = regional(a), regional(b)
            bone_score = None
            if len(ia) and len(ib):
                A, C, W = sr.bone_cloud(P, ia, bi, bw)
                B, D, V = sr.bone_cloud(P, ib, bi, bw)
                if unified:
                    bm = dict(zip(B, V))
                    bone_score = sum(min(w0, bm.get(k0, 0)) for k0, w0 in zip(A, W))
                elif len(A) and len(B):
                    da, ja = cKDTree(D).query(C)
                    db, jb = cKDTree(C).query(D)
                    ok = (jb[ja] == np.arange(len(A))) & (da < near)
                    bone_score = float(np.minimum(W[ok], V[ja[ok]]).sum())
            pairs.append(dict(names=(a,b), near=(u,w), align=align, bone=bone_score, exclusive=False))
    stats['retained_pairs'] += len(pairs)
    return top, pairs
