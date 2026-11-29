"""Profile the installed production Surface Detection path, without changing it."""
EXPERIMENT_INFO = {'description': '79 - Surface Detection profiling (production code)', 'objective': 'Measure reference preparation, profiles, cross sections, topology, proximity and classification using the existing AnalysisContext.', 'visual': 'Console timings, call counts and per-draw evidence', 'batch': True, 'writes': False, 'parameter_source': 'protocol', 'parameters': 'Installed 047A production Fast mode; debug-only detectors remain disabled; stops before Welded / Individual Stickman.'}

import os
import sys
import time
from collections import defaultdict
from contextlib import ExitStack
from functools import wraps
from unittest.mock import patch
from pathlib import Path


class SurfaceFinished(BaseException):
    """Intentional stop, not a detector failure (ordinary Exception handlers ignore it)."""


def main():
    import thicc_edit as te
    import detection_cache as cache
    from detection002 import fusion as f, surface_evidence as se
    from detection002 import surface_profile as sp, surface_relations as sr
    from detection002 import surface_classifier as sc
    from detection002 import legacy_geometry as lg
    from analysis_context import AnalysisOptions

    mod = Path(os.environ['THICC_MOD_DIR']).resolve()
    if not (mod / 'Meshes' / 'Position.buf').is_file():
        raise ValueError('Select a WWMI mod in Thicc Tool.')
    if not hasattr(AnalysisOptions(), 'effective_detection_mode'):
        raise RuntimeError('Experiment 79 requires progressive detection 047A or compatible newer code.')
    totals = defaultdict(lambda: [0, 0.0])
    draws = defaultdict(lambda: [0, 0.0])
    passes = []
    classifier_rows = []
    face_names = {}
    context_seen = False
    surface_done = False
    detect_start = None
    stage_end = None
    output = sys.stdout

    def record(table, key, elapsed):
        table[key][0] += 1
        table[key][1] += elapsed

    def timed(obj, attr, label, stack, by_draw=False):
        original = getattr(obj, attr)
        @wraps(original)
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                result = original(*args, **kwargs)
                if label == 'Surface evidence.calculate':
                    if result is None:
                        raise RuntimeError('Surface evidence returned no results')
                    passes.append(dict(result))
                if label == 'Surface classifier.report':
                    classifier_rows.append((len(args[0]), len(args[1])))
                return result
            finally:
                elapsed = time.perf_counter() - start
                record(totals, label, elapsed)
                if by_draw and len(args) > 1:
                    name = face_names.get(id(args[1]), '<unknown draw>')
                    side = args[4] if label == 'Surface profile.profile' and len(args) > 4 else None
                    suffix = {0:'torso', 1:'right', -1:'left'}.get(side, 'all')
                    record(draws, (name, label, suffix), elapsed)
        stack.enter_context(patch.object(obj, attr, wrapper))

    def stop_welded(*args, **kwargs):
        nonlocal surface_done, stage_end
        stage_end = time.perf_counter()
        if not passes:
            raise RuntimeError('Surface did not complete before Welded; incompatible detection sequence or failed Surface.')
        surface_done = True
        raise SurfaceFinished()

    def detect(P, faces, comp, ini, meta, bones_path, load_bones, context=None):
        nonlocal context_seen, detect_start, stage_end, surface_done
        if context is None or context.positions is not P:
            raise RuntimeError('Expected production AnalysisContext and original positions.')
        if context.options.debug or context.options.effective_detection_mode != 'fast':
            raise RuntimeError('Experiment 79 requires production Fast mode with Debug disabled.')
        context_seen = True
        face_names.update((id(t), n) for n, t in faces.items())
        print('[79] Shared context received: %d vertices, %d draws, %d eligible draws' % (len(P), len(faces), sum(comp[n]>=3 for n in faces)), flush=True)
        print('[79] Detection cache bypassed; no cache write; production Fast mode.', flush=True)
        detect_start = time.perf_counter()
        with ExitStack() as stack:
            for obj, attr, label, by_draw in [
                (lg, 'band_stats', 'Reference band_stats', False),
                (lg, 'measure', 'Reference measure', False),
                (se, 'calculate', 'Surface evidence.calculate', False),
                (sp, 'profile', 'Surface profile.profile', True),
                (sp, 'sections', 'Cross sections (profile)', False),
                (sp, 'minima', 'Profile minima', False),
                (sr, 'report', 'Surface relations.report', False),
                (sr, 'topology', 'Relations topology', True),
                (sr, 'bone_cloud', 'Relations bone_cloud', False),
                (sr, 'conditions', 'Relations INI conditions', False),
                (sc, 'report', 'Surface classifier.report', False),
                (sc, 'classify', 'Surface classifier.classify', False),
                (f.skeleton, 'label_bones', 'Reference Stickman', False),
            ]:
                timed(obj, attr, label, stack, by_draw)
            # Production 047A executes Surface before the first welded call.
            # Stop before calculating any downstream weighted detector.
            stack.enter_context(patch.object(f, 'welded_island_evidence', stop_welded))
            # If every draw exits after Surface, evaluate can return normally.
            f.evaluate(P, faces, comp, ini, meta, bones_path, load_bones, context=context)
            stage_end = time.perf_counter()
            surface_done = bool(passes)
        raise SurfaceFinished()

    start = time.perf_counter()
    try:
        # The director already runs in a private snapshot. The hook takes the
        # real shared context at the normal detector entry, before cache IO.
        with patch.object(cache, 'detection', detect):
            te.run(str(mod), 'diagnose', automatic_proposal=True)
    except SurfaceFinished:
        pass
    if not context_seen or not surface_done:
        raise RuntimeError('Production Surface path did not complete.')
    wall = stage_end - detect_start
    def seconds(key): return totals[key][1]
    print('\n===== EXPERIMENT 79 | SURFACE DETECTION PROFILE =====', file=output)
    print('Geometry preparation before detection: %.3fs' % (detect_start-start), file=output)
    print('Surface phase including preparation: %.3fs' % wall, file=output)
    print('Surface calculate calls: %d' % len(passes), file=output)
    print('\nInclusive timings (nested rows are NOT additive):', file=output)
    for key, (count, elapsed) in sorted(totals.items(), key=lambda row: -row[1][1]):
        print('%-34s calls=%5d total=%9.3fs mean=%9.3fms' % (key, count, elapsed, 1000*elapsed/max(count,1)), file=output)
    calc = seconds('Surface evidence.calculate')
    prof = seconds('Surface profile.profile')
    rel = seconds('Surface relations.report')
    cls = seconds('Surface classifier.report')
    mins = seconds('Profile minima')
    print('\nNon-overlapping approximate breakdown:', file=output)
    rows = [('Preparation / reference / outer scheduling', wall-calc),
            ('Surface profiles excluding sections', prof-seconds('Cross sections (profile)')),
            ('Cross sections', seconds('Cross sections (profile)')),
            ('Profile minima', mins),
            ('Relations topology', seconds('Relations topology')),
            ('Relations bone clouds', seconds('Relations bone_cloud')),
            ('Relations INI conditions', seconds('Relations INI conditions')),
            ('Relations remaining (trees, pairs, proximity)', rel-seconds('Relations topology')-seconds('Relations bone_cloud')-seconds('Relations INI conditions')),
            ('Surface classification', cls),
            ('Other Surface calculate work', calc-prof-rel-cls-mins)]
    for key, elapsed in rows:
        print('%-47s %8.3fs %6.1f%%' % (key, elapsed, 100*elapsed/max(wall,1e-12)), file=output)
    print('\nPer-draw profile and topology timings:', file=output)
    aggregate = defaultdict(lambda: defaultdict(float))
    for (name,label,side),(count,elapsed) in draws.items():
        aggregate[name][side if label=='Surface profile.profile' else 'topology'] += elapsed
    for name, parts in sorted(aggregate.items(),key=lambda row:-sum(row[1].values())):
        print('%-48s torso=%7.3fs right=%7.3fs left=%7.3fs topology=%7.3fs' % (name,parts['torso'],parts['right'],parts['left'],parts['topology']),file=output)
    for i, results in enumerate(passes,1):
        print('\nSurface pass %d: %d results' % (i,len(results)), file=output)
        for name,(label,an,ac) in results.items():
            print('%s | %s | anatomy=%s accessory=%s' % (name,label,an,ac), file=output)
    for i,(records,pairs) in enumerate(classifier_rows,1):
        print('Classifier pass %d: records=%d proximity pairs=%d' % (i,records,pairs), file=output)
    print('No downstream morphology, ARF, cache write or buffer modification.', file=output)
    print('===== EXPERIMENT 79 - SURFACE DETECTION PROFILE | FINISHED | %.3fs =====' % (time.perf_counter()-start), flush=True,file=output)


if __name__ == '__main__':
    main()
