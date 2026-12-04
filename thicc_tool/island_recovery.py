"""070: conditional recovery of a seam-connected central island.

Uses the existing 048B partition; never changes physical draws or parent votes.
Only runs when trusted Skin lacks pelvis/waist coverage. Arm recovery is an
optional, paired anatomy-only trial after a central island has been verified.
"""
import contextlib
import io
import time

import numpy as np
from scipy.spatial import cKDTree

# Bounds are relative to the model, not a particular character. These are
# conservative experimental limits, not calibrated material probabilities.
CORE_BUDGET = 4
ARM_PAIR_BUDGET = 1
BANDS = {'pelvis': (.49, .60), 'waist': (.60, .72)}


def _coverage(P, ids, lo, hi):
    # Import the exact ARF coverage definition rather than inventing another.
    from anatomical_reconstruction import coverage
    return coverage(P, ids, lo, hi)


def _union(arrays):
    return np.unique(np.concatenate(arrays)) if arrays else np.empty(0, dtype=np.int64)


def _protected(cfg):
    out = set()
    for key in ('skin', 'freeze', 'move', 'anatomy'):
        values = cfg.get(key, ())
        if isinstance(values, (list, tuple, set)):
            out.update(n for n in values if isinstance(n, str))
    saved = cfg.get('virtual_subparts', {})
    if isinstance(saved, dict):
        out.update(n for n, policies in saved.items() if policies)
    return out


def _body_name_allowed(name):
    from detection002 import legacy_geometry as lg
    # Same Body precedence as 069. Naming is a screening hint, not a Skin vote.
    return 'body' in name.casefold() or not (
        lg.NOT_SKIN_RE.search(name) or lg.FREEZE_RE.search(name))


def _distribution(bi, bw, ids):
    bones = bi[ids].ravel()
    weights = bw[ids].ravel()
    if not len(bones) or not np.isfinite(weights).all() or np.any(weights < 0):
        return {}
    mask = weights > .05  # same active influence threshold as Stickman edges
    if not mask.any() or np.any(bones[mask] < 0):
        return {}
    keys, inverse = np.unique(bones[mask], return_inverse=True)
    mass = np.bincount(inverse, weights=weights[mask])
    total = mass.sum()
    return dict(zip(keys, mass / total)) if total > 0 else {}


def _bone_overlap(bi, bw, a, b):
    da, db = _distribution(bi, bw, a), _distribution(bi, bw, b)
    return float(sum(min(v, db.get(k, 0.)) for k, v in da.items()))


def _contact(P, source, target, h, bi, bw, *, bilateral):
    """Independent seam support, not whole-draw nearest-neighbor overlap."""
    supports = []
    sides = (-1, 1) if bilateral else (0,)
    for side in sides:
        a = source[P[source, 0] * side >= 0] if side else source
        b = target[P[target, 0] * side >= 0] if side else target
        if len(a) < 3 or len(b) < 3:
            return None
        dist, ix = cKDTree(P[b]).query(P[a])
        close = dist <= .015 * h  # ARF proximity scale
        # Require actual seam proximity (.003H from 048), not a distant layer.
        if int(close.sum()) < 3 or float(dist.min()) > .003 * h:
            return None
        aa, bb = a[close], np.unique(b[ix[close]])
        if len(bb) < 3:
            return None
        overlap = _bone_overlap(bi, bw, aa, bb)
        if overlap <= .05:
            return None
        supports.append((int(close.sum()), float(dist.min() / h), overlap))
    return supports


def _central_bounds(P, ids, lo, hi, top, missing):
    if len(ids) < 20:
        return False
    q = P[ids]
    if not np.isfinite(q).all():
        return False
    h = hi - lo
    # Bilateral island crossing the missing band and touching the trusted core.
    if q[:, 2].min() > top + .015 * h or not q[:, 0].min() < 0 < q[:, 0].max():
        return False
    for key in missing:
        a, b = BANDS[key]
        if q[:, 2].max() < lo + b * h:
            return False
        band = q[(q[:, 2] >= lo + a * h) & (q[:, 2] < lo + b * h)]
        if len(band) < 20 or (band[:, 0] < 0).sum() < 10 or (band[:, 0] > 0).sum() < 10:
            return False
    return True


def _surface(P, tri, L):
    """Use the production torso contour and hard-edge classifier on one island.

    No global pair/relation scan, no whole-parent geometry, no second weld
    partition. The classifier is intentionally conservative for a torso.
    """
    from detection002 import surface_profile as sp, surface_relations as sr
    from detection002 import surface_classifier as sc
    span = float(L['crotch'] - L['ankle'])
    if not np.isfinite(span) or span <= 0:
        return ('unresolved', 0., 0.)
    z = np.linspace(L['crotch'] + .04 * span, L['crotch'] + .95 * span, 61)
    profile = sp.profile(P, tri, z, span, 0)
    count = int(sp.valid(profile).sum())
    waist = bool(sp.minima(profile, z, span))
    # Same torso thresholds as the production classifier. Avoid topology when
    # the contour cannot possibly reach the required anatomy score.
    if count / 61 < .35 or not waist:
        return ('unresolved', 0., 0.)
    record = sr.topology(P, tri, max(span * 1e-5, 1e-7), debug=False)
    if record is None:
        return ('unresolved', 0., 0.)
    hist = record[2]
    hard = float(hist[3:].sum()) if hist.sum() > 0 else None
    with contextlib.redirect_stdout(io.StringIO()):
        return sc.classify([dict(name='island', role='unclassified',
                                 counts=[count, 0, 0], waist=waist,
                                 knees=False, hard=hard)], [])['island']


def _trial_landmarks(P, tri, H, measure, cfg):
    with contextlib.redirect_stdout(io.StringIO()):
        L = dict(measure(P, np.unique(tri), H, tri))
    L.update(cfg.get('landmarks', {}))
    values = [L[k] for k in ('ankle', 'knee', 'crotch', 'waist')]
    if not all(np.isfinite(values)) or not all(a < b for a, b in zip(values, values[1:])):
        raise ValueError('Invalid trial landmarks')
    return L


def _graph(P, tri, bi, bw, H):
    # Same engine skeleton as ARF's anatomical coverage trial. A single global
    # graph per trial, never one graph per island and never merged local IDs.
    import skeleton
    ids = np.unique(tri)
    mask = np.zeros(len(P), dtype=bool)
    mask[ids] = True
    with contextlib.redirect_stdout(io.StringIO()):
        region, info = skeleton.label_bones(P, bi, bw, H, vertex_mask=mask, triangles=tri)
        weights = skeleton.region_weights(bi[ids], bw[ids], region)
    seeds, C, paths = info['seeds'], info['centroid'], info.get('paths', {})
    covered = {}
    for side in ('r', 'l'):
        hand = seeds.get('hand_' + side)
        foot = seeds.get('foot_' + side)
        covered['arm_' + side] = bool(hand is not None and paths.get('hand_' + side)
                                      and abs(C[hand, 0]) > .08 * H
                                      and weights['arm_' + side].sum() > 100)
        covered['foot_' + side] = bool(foot is not None and paths.get('foot_' + side)
                                       and C[foot, 2] < .20 * H
                                       and weights['leg_' + side].sum() > 100)
    head = seeds.get('head')
    covered['head'] = bool(head is not None and paths.get('head') and C[head, 2] > .75 * H)
    return dict(ids=ids, covered=covered, seeds=seeds, C=C, weights=weights)


def _arm_candidates(P, groups, parents, core, L, lo, H, bi, bw, stats):
    h = H - lo
    pairs = []
    # Limit expensive graphs to one unambiguous bilateral pair. Neutral naming
    # is permitted for Anatomy; known frozen/explicit parents were excluded.
    for parent in parents:
        found = []
        for i, tri in enumerate(groups[parent], 1):
            ids = np.unique(tri)
            if len(ids) < 20:
                continue
            q = P[ids]
            if not np.isfinite(q).all():
                continue
            low, high, mid = q.min(0), q.max(0), q.mean(0)
            side = 1 if mid[0] > 0 else -1
            if not (low[2] > L['knee'] and low[2] < L['waist'] < high[2]
                    and abs(mid[0]) > .10 * h and np.mean(q[:, 0] * side > 0) > .97):
                continue
            stats['arm_geometry'] += 1
            shoulder = ids[q[:, 2] >= high[2] - .10 * h]
            target = core[(P[core, 0] * side >= 0) & (P[core, 2] >= L['waist'] - .06 * h)]
            contact = _contact(P, shoulder, target, h, bi, bw, bilateral=False)
            if contact is None:
                continue
            found.append(dict(parent=parent, number=i, tri=tri, ids=ids,
                              center=mid, side=side, lo=low, hi=high))
        for a in found:
            if a['side'] != 1:
                continue
            for b in found:
                if b['side'] != -1:
                    continue
                mirror = a['center'].copy(); mirror[0] *= -1
                if np.linalg.norm(mirror - b['center']) > .035 * h:
                    continue
                if min(len(a['ids']), len(b['ids'])) / max(len(a['ids']), len(b['ids'])) < .65:
                    continue
                if max(abs(a['lo'][2]-b['lo'][2]), abs(a['hi'][2]-b['hi'][2])) > .035 * h:
                    continue
                pairs.append((a, b))
    stats['arm_pairs'] = len(pairs)
    return pairs


def _recover_arms(P, groups, parents, core, L, lo, H, bi, bw, base_tri, stats):
    pairs = _arm_candidates(P, groups, parents, core, L, lo, H, bi, bw, stats)
    if len(pairs) != ARM_PAIR_BUDGET:
        if pairs:
            print('[070] Arm recovery skipped: multiple plausible pairs.', flush=True)
        return []
    a, b = pairs[0]
    try:
        stats['graphs'] += 1
        before = _graph(P, base_tri, bi, bw, H)
        stats['graphs'] += 1
        after = _graph(P, np.concatenate([base_tri, a['tri'], b['tri']]), bi, bw, H)
    except Exception as exc:
        print('[070] Arm graph trial unavailable:', repr(exc), flush=True)
        return []
    if any(v and not after['covered'].get(k, False) for k, v in before['covered'].items()):
        return []
    # Both arms must independently supply new branch support. Do not select a
    # redundant sleeve merely because the other side fixes a missing branch.
    for item, side in ((a, 'r'), (b, 'l')):
        key = 'arm_' + side
        if not after['covered'][key]:
            return []
        ix = np.searchsorted(after['ids'], item['ids'])
        own = float(after['weights'][key][ix].sum())
        if own <= 100:
            return []
        if before['covered'][key]:
            old = before['seeds']['hand_' + side]
            new = after['seeds']['hand_' + side]
            if abs(after['C'][new, 0]) <= abs(before['C'][old, 0]) + .02 * (H - lo):
                return []
    return [a, b]


def _apply(result, groups, selected):
    """Build a new plan; never modify old roles, buffers or saved config."""
    new = dict(result)
    new['children'] = dict(result['children'])
    new['policies'] = dict(result['policies'])
    new['faces'] = {}; new['parent'] = {}; new['roles'] = {}
    new['anatomy'] = list(result['anatomy'])
    new['reference'] = list(result['reference'])
    new['arms'] = list(result['arms'])
    for name, tri in result['faces'].items():
        if name not in selected:
            new['faces'][name] = tri
            new['parent'][name] = result['parent'][name]
            new['roles'][name] = result['roles'][name]
            continue
        # Selection only includes unsplit, unprotected Clothing parents.
        specs = [dict(s) for s in result['children'][name]]
        policy = {}
        for spec, leaf_tri in zip(specs, groups[name]):
            number, key = spec['number'], spec['id']
            kind = selected[name].get(number)
            if kind == 'core':
                role, anat, classification = 'skin', True, 'island_core_candidate'
                new['reference'].append(key)
            elif kind == 'arm':
                role, anat, classification = 'garment', True, 'arm_candidate'
                new['arms'].append(key)
            else:
                role, anat, classification = 'garment', False, spec['classification']
            spec.update(role=role, anatomy=anat, classification=classification)
            policy[key] = dict(role=role, anatomy=anat)
            new['faces'][key] = leaf_tri
            new['parent'][key] = name
            new['roles'][key] = role
            if anat:
                new['anatomy'].append(key)
        new['children'][name] = specs
        new['policies'][name] = policy
    return new


def recover(P, faces, comp, roles, active, cfg, bi, bw, unified, measure, groups, result):
    """Return original result unchanged unless a unique verified island is found."""
    started = time.perf_counter()
    stats = dict(parents=0, islands=0, geometry=0, bone_seam=0, surface=0,
                 arm_geometry=0, arm_pairs=0, graphs=0, accepted=0)
    try:
        if not unified or bi is None or bw is None:
            return result  # local bone IDs cannot corroborate cross-draw seams
        active = set(active)
        protected = _protected(cfg)
        candidates = [n for n in groups if n in active and comp[n] >= 3
                      and roles.get(n) == 'garment' and n not in protected
                      and n not in result['policies'] and len(groups[n]) > 1]
        if not candidates:
            return result
        skin_names = [n for n in result['reference'] if result['roles'].get(n) == 'skin'
                      and result['parent'][n] in active]
        if not skin_names:
            return result
        skin_tri = np.concatenate([result['faces'][n] for n in skin_names])
        skin = np.unique(skin_tri)
        face_ids = _union([faces[n] for n in faces if comp[n] == 2 and n in active and len(faces[n])])
        if not len(face_ids):
            return result
        # ARF uses the active body floor and known face maximum as reference.
        lo = min(float(P[faces[n], 2].min()) for n in faces if n in active and comp[n] >= 3 and len(faces[n]))
        H = float(P[face_ids, 2].max()); h = H - lo
        if not np.isfinite(h) or h <= 0 or H <= 0:
            return result
        before = _coverage(P, skin, lo, H)
        missing = [key for key in BANDS if not before.get(key, False)]
        if not missing:
            return result  # successful central coverage: no new profiles or graphs
        print('[070] Selective recovery: missing central regions:', missing, flush=True)
        first = min(BANDS[key][0] for key in missing)
        lower = skin[P[skin, 2] < lo + first * h]
        if len(lower) < 20:
            return result
        top = float(P[lower, 2].max())
        anchor = lower[P[lower, 2] >= top - .06 * h]
        viable = []
        for n in candidates:
            if not _body_name_allowed(n):
                continue
            stats['parents'] += 1
            for i, tri in enumerate(groups[n], 1):
                stats['islands'] += 1
                ids = np.unique(tri)
                if not _central_bounds(P, ids, lo, H, top, missing):
                    continue
                stats['geometry'] += 1
                seam = ids[P[ids, 2] <= top + .06 * h]
                contact = _contact(P, seam, anchor, h, bi, bw, bilateral=True)
                if contact is None:
                    continue
                stats['bone_seam'] += 1
                viable.append((n, i, tri, ids, contact))
        if len(viable) > CORE_BUDGET:
            print('[070] Core recovery skipped: ambiguous candidate budget (%d > %d).' % (len(viable), CORE_BUDGET), flush=True)
            return result
        verified = []
        for n, i, tri, ids, contact in viable:
            trial = np.concatenate([skin_tri, tri])
            merged = np.union1d(skin, ids)
            after = _coverage(P, merged, lo, H)
            if not all(after.get(k, False) for k in missing) or any(v and not after.get(k, False) for k, v in before.items()):
                continue
            try:
                L = _trial_landmarks(P, trial, H, measure, cfg)
                stats['surface'] += 1
                surface = _surface(P, tri, L)
            except Exception as exc:
                print('[070] Island trial unavailable:', n, i, repr(exc), flush=True)
                continue
            print('[070] Core trial: %s | island=%03d | seam=%s | surface=%s' % (n, i, contact, surface), flush=True)
            if surface[0] == 'skin candidate':
                verified.append((n, i, tri, ids, L))
        if len(verified) != 1:
            if verified:
                print('[070] Core recovery skipped: multiple verified islands; no automatic tie-break.', flush=True)
            return result
        n, i, tri, ids, L = verified[0]
        selected = {n: {i: 'core'}}
        # Include already accepted anatomy (including face) without copying
        # physical parent triangles that were split by the old 048 policy.
        anat_names = [k for k in result['anatomy'] if k in result['faces']
                      and result['parent'][k] in active]
        base = list(dict.fromkeys(anat_names + skin_names))
        base_tri = np.concatenate([result['faces'][k] for k in base] + [tri])
        core = np.union1d(skin, ids)
        try:
            arms = _recover_arms(P, groups, [p for p in candidates if p != n], core,
                                 L, lo, H, bi, bw, base_tri, stats)
        except Exception as exc:
            print('[070] Optional arm recovery unavailable:', repr(exc), flush=True)
            arms = []
        for arm in arms:
            selected.setdefault(arm['parent'], {})[arm['number']] = 'arm'
        new = _apply(result, groups, selected)
        stats['accepted'] = sum(map(len, selected.values()))
        print('[070] Accepted islands:', selected, flush=True)
        return new
    except Exception as exc:
        # A failed optional detector cannot discard existing valid proposals.
        print('[070] Selective recovery unavailable; original roles retained:', repr(exc), flush=True)
        return result
    finally:
        print('[Patch 070] Selective Island Recovery completed | %s | %.3fs' %
              (stats, time.perf_counter() - started), flush=True)
