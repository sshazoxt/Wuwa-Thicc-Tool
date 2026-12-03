Thicc Tool — Patch 057: Wardrobe-aware Analyze
Base: patch 056 installed on commit 560eeeb.

Close Thicc Tool and extract this ZIP at the project root, replacing existing
files. No installer or dependency updates. Only detection_cache.py changes in
production; analysis_worker.py and analysis_context.py from 056 remain required.

The existing GUI saves current Wardrobe settings before Analyze; Save and Analyze
saves them and calls the same analysis entry point. The worker now applies the
following policy at that common entry point:
- Valid full-analysis cache: restore it, preserving current morphology settings.
- Missing/invalid full-analysis cache: bypass detector cache and rebuild.
- Existing Wardrobe: preserve saved choices; never create an automatic proposal
  merely because roles, virtual subparts, or measurements were changed.
- Unconfigured production mod: automatically publish initial classification and
  matching full-analysis snapshot only when ready, cacheable and inputs unchanged.
- Private snapshots: normal Analyze always preserves settings.
- Explicit Force Analyze: existing automatic proposal/confirmation behavior.
- Explicit Force + Preserve: bypass caches without a classification proposal.

A first Analyze after this update can miss due to relevant source hashes changing.
The production morphology context is not yet published by accepted forced analysis;
that remains planned for patch 062. No diagnostic pruning, detector changes, or
morphology engine changes in this patch.

Experiment 86: choose a mod already analyzed, launch from Experiments. The script
changes one non-anatomical unsplit Clothing part to Frozen in its PRIVATE snapshot,
checks cache routing and runs one full Legacy dry Preview with fixed parameters.
It restores private input settings and removes the experimental full-analysis entry
at the end. The source mod and production cache are not edited by the experiment.
Expected last line: EXPERIMENT 86 ... COMPLETED | PASS.

Optional unit tests: python -m unittest discover -s tests -p test_analysis_policy_057.py
Tests use simulated engine and storage; no mod required.
