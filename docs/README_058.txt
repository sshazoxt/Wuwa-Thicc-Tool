Thicc Tool WWMI — 058 Production & Research Diagnostics
Requires patches 056 and 057. Base engine files verified against commit 560eeeb.
Close Thicc Tool and extract the ZIP into the repository root, replacing files.

Production skips diagnostic computations for graph connectivity reports,
pelvis/leg branch reports, head paths, classification provenance, coordinate
statistics, leg root distribution, component statistics, filtering and the
anatomy-chain report. Research enables these blocks (including with Fast).
Debug retains its existing Full-mode behavior from patch 056. Existing silent
stdout wrappers remain unchanged. Required graph, classification, measurements,
validation and morphology calculations remain active. No cache format changes.
The deformation block starting at world_original = P0 is unchanged byte for byte.

Experiment 87: select an analyzed mod, run from Experiments. It forces Production
and Research in Fast mode with identical saved Wardrobe on a private snapshot,
checks diagnostic gating and functional equivalence, compares elapsed times,
and runs one real Legacy Preview using fixed pear parameters. No Apply, no viewer.
It restores its private JSON sections on exit. The elapsed time difference is
informational, not a pass threshold. Test with Suoming first.

Local synthetic tests: python tests/test_diagnostics_058.py (with 056 installed).
Real WWMI preview must be verified locally; no real mod available in build runtime.
