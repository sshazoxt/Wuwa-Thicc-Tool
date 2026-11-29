# 047C — Surface Relations Optimization

Base: 047B3, with 047A progressive detection and 047B Surface Profile installed.
Copy the complete ZIP contents into the project root. No mod files are modified.

## Changes

- `thicc_tool/detection002/surface_evidence.py`: dispatches to the optimized relations path only when the shared AnalysisContext selects Fast and debug is off. Full, Debug and standalone calls without context retain the original exhaustive report. Profile generation, evidence aggregation and the final classifier remain unchanged.
- `thicc_tool/detection002/surface_relations_fast.py`: contains the exact `optimized_relations` function from experiment 80, including base-anchor selection using the existing classifier, INI exclusivity rejection, lazy KDTree construction, directional proximity and normal alignment gates, and deferred bone-cloud calculation. Pair order, thresholds and bone overlap formulas are retained.
- No changes to weights, Surface Profile, topology, bone namespace handling, ARF, Full Body, Stickman, GUI or geometry/export.
- No 047D internal maximum-layer early exit yet.

The existing detector cache fingerprint includes all Python modules in detection002 and the effective detection mode. The changed file and new module therefore invalidate old detection results automatically. Force Analyze is recommended for the first check. Fast intentionally omits diagnostic-only relations; Full/Debug preserve them.

## Validation

Experiment 80 passed exact functional equivalence on seven real library mods before this integration (28 trials). The optimized function in this patch was compared against the archived experiment source via AST equality. Both source files passed Python compilation, and dispatch was tested with the actual 047A AnalysisContext and mocked relation/profile functions for Fast, Full, Debug and no-context invocation. The integrated patch has not been run on the real game buffers here.

The experiment 80 baseline is the pre-047C engine: do not rerun its unmodified A/B protocol on 047C and interpret the installed Fast path as legacy. Use the archived results or the pre-047C engine for that comparison. Full mode remains available via the existing THICC_DETECTION_MODE=full setting (it also affects other detectors).

Hsin's pre-existing Surface ALL NaN failure is not repaired by this patch.
