# Experiment 93 — Progressive Stickman Precheck A/B

Base: patches 064A–067, main bf2ac0107e044945a05283dc29e14893d30eba37. Extract at repository root. Adds only an experiment and documentation; no production files replaced and no new dependency.

## Run

Open Experiments, Refresh, check `93_progressive_stickman_precheck.py`, then **Run automated → Library mods…**. Select the models and Run. Current mod also works. The Director's initial library pre-analysis is unchanged and excluded from the A/B times. If it fails, that model's experiment is not run; retain the root console and summary. After completion, use Open results and ZIP the entire run folder.

## Protocol

Two independent disposable snapshots of the Director's private input, same saved configuration, original buffers and INI. Both use Production/Fast, Debug off, `diagnose(force=True, automatic_proposal=True)`. A is the installed algorithm with timing instrumentation; B modifies only Individual Stickman in memory, retaining all other detection and morphology algorithms. Neither proposal is accepted, neither trial runs Preview or Apply, and persistent experiment caches are not activated. No production cache or source mod is written. The experiment requires the current source structure, verified by exact replacement anchors; incompatible code aborts rather than silently running another protocol.

B uses conservative geometry/weight bounds, then original-order weighted bone centroids, then the original graph/labeling only if completeness remains possible. Thresholds derive from the current seed and `good` conditions, with small outward floating-point margins. Nonfinite/negative input or empty active bone sets fall back to the original path. No name, skin role, component-specific, arbitrary vertex-count or fixed-height filter is used. A rejected draw receives an explicit zero vote and false completeness. Its region fractions/seeds are not fabricated; these fields are omitted and the reason recorded. For candidates that continue, the existing mass/centroid arithmetic is reused only when the arrays match exactly. Global Stickman and the final anatomical reconstruction keep the original graph function. This is not the later sparse graph or cross-consumer Shared Bone Context experiment.

## Output

- `*_A_current.txt` and `*_B_precheck.txt`: complete forced analysis logs.
- `*_A_current.json` and `*_B_precheck.json`: full weighted evidence captured before ARF, final analysis return fields, metrics and cacheability. Transaction/cache timing metadata and top-level snapshot INI path are excluded from functional comparison.
- `*_comparison.json`: exact comparison, rejection reasons, unsafe rejections, timing classification and exceptions. Only `stickman_regions` and `stickman_seeds` for deliberately prechecked draws are excluded from the equivalence comparison. The original vote must be zero and completeness false for every such draw. Other evidence, roles/strength, scores, bounds, ARF, virtual subparts, landmarks, warnings, anatomy, central axis metadata and final returned result are compared. Private forced automatic analysis does not publish production numerical NPZ; this experiment does not certify numerical context or exported buffers byte equality.
- `*_timings.csv`: total diagnosis, weighted detection, precheck, centroid reuse and bone graph calls/time by Global/Individual/Other. Graph time is nested within weighted/diagnosis time; do not sum them. The A/B pair is A then B, without warmup balancing; timing label uses ±5% as an informational noise band, not a statistical test.
- `*_parts.csv`: per-draw original and candidate votes, roles, rejection reason and graph time.

`PASS`: functional equivalence (except named omitted diagnostics), no unsafe rejection, both analyses ready/cacheable. `FAIL`: functional difference, unsafe rejection or changed Director input. `INCONCLUSIVE`: trial failure or analyses not ready/cacheable. Non-PASS exits nonzero so the Director reports Error and continues to the next model. A faster result alone cannot pass; a slower equivalent result remains functionally PASS but will be flagged in performance metrics. The completion marker names experiment 93 explicitly.

Validation before delivery: Python syntax, synthetic filter/instrumentation checks and original buffer screening; full installed-engine/Windows Director A/B must be performed locally. No claim of production speedup until that run is reviewed.
