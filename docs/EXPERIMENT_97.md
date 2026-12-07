# Experiment 97 — Saved Wardrobe Skeleton Reconstruction

Base: restored production branch main, e25a2e86. No production files, GUI, cache contract, source version inventory or engine formulas are modified. Helpers are private to the experiment and have underscore prefixes so the runner does not discover them as separate experiments.

## Run

Extract at repository root. Select the original mod folder in Thicc Tool. Open Experiments, Refresh, highlight `97_saved_wardrobe_skeleton.py`, click **Run selected**. Do not use a library automated run: its pre-analysis can fail before the experiment gets a chance to resolve the complex model. `parameter_source='saved'`, `writes=False`, `batch=False`. No ready analysis or current slider capture is required. Do not Reset Automatic first.

The worker supplies its ordinary private snapshot. The experiment reads source INI and declared buffers without modifying them, because the standard snapshot does not include all nested and sibling resources. All generated canonical INIs and buffers are temporary private experiment files. The original production analysis and bone labeler are invoked unchanged. No forced readiness, fixed anatomical landmarks, mod-specific identifiers or invented bone correspondences. Original resources and current saved settings are checked for changes.

The experiment explicitly reads the verified current 064B instance settings, because the existing snapshot helper can fall back to the older layout. If the rejected adapter's cached workspace still exists and its manifest matches the exact source, its saved settings are tested as a **separate, optional historical input**, never merged into the current settings. No dependency on the discarded patch's installed code. The experiment maps saved draw names by exact name or unique source component/file/line, and island overrides by their existing geometry identity. Unmapped assignments are reported and the affected case is not treated as valid. If saved assignments cannot be found, the experiment fails instead of inventing Skin roles.

## Cases

A: exact saved Anatomy (ordinary Skin + face fallback if no explicit Anatomy was saved).
B: saved Anatomy union manually saved Skin and known face, preserving every saved material role. This is an experiment-only test of whether Anatomy membership was excluding valid geometry.
C: same union restricted to draws resolved as active and visible in the offline default INI state. Tests whether overlapping alternatives are contaminating the skeleton; no user settings are changed. Unknown runtime draws are not guessed active. Identical candidate sets are skipped.

Each case reports raw production Stickman seeds and branch weights, then invokes the original `detection_cache.diagnose` with `force=True, automatic_proposal=False` and Research/Fast in an independent private model. If original analysis reports both `ready` and `skeleton_status=complete`, it attempts a full dry Morphology calculation using the effective saved configuration and verifies output layout, finite positions and unchanged private input buffers. Zero deformation settings may legitimately produce zero changed vertices. A PASS requires an actual successful ready analysis and dry Preview; geometric assembly alone does not count. This does not test writing the result to the game.

## Output

Console + `experiment_results/97_saved_wardrobe_<timestamp>_<pid>/97_report.json` and `97_parts.csv`. The report retains settings provenance, role name mappings, Anatomy candidate lists, actual seeds and their coordinates, branch weight sums, analysis warnings, landmarks, effective anatomy and Preview outcomes. Send the console and JSON report for the next experiment. A failed run remains a useful diagnostic and is not accepted as production support.

## Local validation

Python syntax compilation completed. The experiment-only resolver was tested on the supplied HSin v1 archive: Base 101 draws / 195588 referenced and verified vertices; UL 101 draws / 196284 referenced and verified vertices. Default offline states: 62 active and 2 unresolved in each. The user's actual saved settings and full production engine execution are not available locally, so skeleton completion and dry Preview are not yet demonstrated. No production integration is included.
