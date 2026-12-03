THICC TOOL — PATCH 060: ISOLATED EXPERIMENT CACHE
Requires validated patches 056–059. Close the GUI, extract at repository root.

FILES (complete replacements):
  thicc_tool/detection_cache.py
  thicc_tool/morphology_context.py
  thicc_tool/thicc_edit.py
  thicc_tool/experiment_worker.py
  thicc_tool/experiment_cache.py (new)
  experiments/89_isolated_experiment_cache.py (new)
  tests/test_isolated_cache_060.py (new)

The experimental store is opt-in for this infrastructure patch. Patch 061 will
introduce the experiment director/metadata policy. Existing scripts continue to
run with disposable snapshot storage unless they explicitly opt in. Snapshots
now copy only the saved settings, not production detector evidence; old scripts
must compute any missing evidence locally. Library snapshots carry their origin
identity in .thicc-experiment-origin.json, for separate worker processes.

Usage in an experiment running on a disposable snapshot:
    import experiment_cache as ec
    from analysis_context import AnalysisOptions, analysis_options
    from detection_cache import diagnose
    import thicc_edit as te
    opts = AnalysisOptions(analysis_profile='research', detection_mode='fast', debug=False)
    with ec.activate(mod), analysis_options(opts):
        result = diagnose(mod, te.run, te.find_ini, force=False,
                          automatic_proposal=False, options=opts)
        # force=True explicitly rebuilds; an automatic proposal is optional.
        # Preview in this scope can reuse the matching numerical context.

The source identity comes from the private snapshot marker (or worker environment).
Production paths are not valid for ec.activate. The origin path is a cache
identity, not a destination. No arbitrary experiment script is sandboxed by
Python; this isolates the cooperating engine/cache routes, not untrusted code.

Storage:
  cache/experiments/<source-id>/<signature>/detection.json
  cache/experiments/<source-id>/<signature>/analysis.json
  cache/experiments/<source-id>/<signature>/cache.json
  cache/experiments/<source-id>/<signature>/context/anatomy.npz
  cache/experiments/<source-id>/<signature>/context/frame.npz
The signature differs by record kind. Detector evidence does not depend on
Wardrobe roles; full analysis and numerical context keys include their respective
anatomical-settings hashes. Source code hashes, original geometry, profile,
Fast/Full, Debug, and full INI digest participate in keys. The full INI digest
is deliberately more conservative for experiments (including Show/Hide).
NPZ checksums, schemas, manifest seals, per-key locks and atomic JSON publication
remain in effect. No changes to production cache format or numerical formulas.
The changed source hashes can trigger one normal production cache rebuild.
Research and Production contexts are distinct. No experimental cache eviction
policy is added yet. Delete the experiments directory while the GUI/workers are
closed if its data is no longer needed; never delete cache/mods for that purpose.

Experiment 89: selects saved configuration; forces both profiles, reopens their
records from a second disposable snapshot, checks role and context inventory,
validates distinct keys for debug/anatomy, and runs a real cached Legacy Preview.
It writes experimental cache records intentionally, but no source model data.
It checks the production index, saved settings, geometry buffers and INI.
Full integration must be tested on the user's real mod; local tests exercised
synthetic engine inputs and a compatible temporary-disk storage harness.
