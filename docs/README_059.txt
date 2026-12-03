059 — Minimal Production Context
Requires patches 056, 057 and 058. Replace the included files in the project root.

Production now persists only torso/left leg/right leg weights plus armw. Head
and individual arm weights are still computed where the original analysis and
Wardrobe require them, but not retained in the production NPZ. The full bone
graph is computed and the original central-axis validator runs unchanged. The
validated XYZ anchors alone are persisted; Research packing retains the full
graph and all six regional arrays. No approximate or fabricated weights.

All existing Wardrobe/Measurements/Viewer metadata and face membership remain.
The deformation block beginning at world_original = P0 is unchanged from 058.
The context schema is 3. Existing schema-2 anatomical/frame sidecars become
misses and are rebuilt normally. Saved settings, buffers, backups and history
are not explicitly deleted by this patch. The source hash may invalidate old
analysis/morphology results according to the existing cache dependency rules.
Research does not publish through the conventional context store. Persistent
experiment storage and Force Analyze context publication remain 060/062.

Test: run experiments/88_minimal_production_context.py on the analyzed Suoming
mod via the Experiments tab. It uses the private snapshot and a disposable
context directory, exercising the real save/load, not production storage.
It runs one cold Legacy Preview, one cached Legacy Preview (bit-for-bit positions
and vectors comparison), and one cached ADS Preview. It reports actual NPZ and
metadata size differences, with fixed parameters and saved advanced options.
No rendering or mod writes. Synthetic tests: tests/test_minimal_context_059.py.
