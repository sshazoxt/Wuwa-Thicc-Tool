# Patch 048 — Virtual Subparts & Hierarchical Wardrobe

Base: main, commit b9c0545ba313ebe0b38c2af622d0c7be0e0f8678 (047–047C1).

Copy the included files over the project root. Keep the existing repository and dependencies. No installer, migration script or changes to the mod INI are required for virtual subparts.

## Changes
- `thicc_tool/virtual_subparts.py`: welded connected components, geometry-bound IDs, 81A complementary appendage recognition, individual role/anatomy policies. Components 0–2 remain excluded. Candidates are anatomical evidence, not proof of skin material. For an accepted mixed Clothing parent, recovered limbs retain Clothing unless manually changed.
- `thicc_tool/thicc_edit.py`: leaf-level geometry for anatomy, Stickman, arm protection, morphology reference selection and Legacy/ADS calibration; physical faces retained for smoothing and normals. Weighted Detection and ARF still evaluate physical parent draws before virtual partitioning.
- `thicc_tool/thicc_tool_gui.pyw`: collapsed parent rows by default; ellipsis opens child rows; double-click Part to isolate it. Skin/Clothing/Frozen, +/- Anatomy, labels and viewer visibility can be edited on each child. Parent commands apply to its children. Save and analyze commits role/anatomy policies. Force analyze recalculates proposals and asks for acceptance when saved policies differ.
- `thicc_tool/viewer3d.py`: child geometry resolved from the original buffer in every geometry mode.
- `thicc_tool/detection_cache.py`: persist child policies when accepting an automatic proposal; existing engine/config fingerprints invalidate stale full-analysis entries.

## Important limits
Child Show/Hide is viewer-only and lasts until reanalysis. Physical parent Show/Hide still changes the INI. Hiding only a child in the game would require a separate index-buffer drawing strategy and is not implemented. No original triangles are removed. The current automatic classifier only handles the complementary configurations validated in 81A; other islands can be inspected and classified manually. The experimental PreviewSession API and production GUI rendering have not been exercised end-to-end here.

## Verification in the build environment
- Python syntax compilation of all five changed modules.
- Real Suoming original Position/Index buffers: 49 islands; four expected limb candidates (3566, 3566, 1535, 1535 vertices), with coverage gate supplied from the recorded parent-excluded diagnosis (not a new Stickman run).
- Exact equality of physical triangle multiset before/after partition.
- Saved policies reproduce identical reference selection; changing one child role does not change other roles.
- Real buffer viewer geometry lookup in Current, Original, Comparison, Displacement and Preview modes; no Qt/VTK window tested.
- ZIP integrity.

Full engine execution, real Stickman reconstruction, Windows Qt interaction, ADS/Legacy Preview and actual Apply/Restore remain unverified in this environment (complete repository dependencies and Qt/VTK unavailable). Install as a test patch, preferably on a disposable copy of Suoming first. Keep a backup or Git commit of 047C1. Test Force analyze, expand Component 3, isolate islands, change one child's role/anatomy, save and reanalyze, Preview ADS and Legacy, then Apply and Restore on the disposable copy. The 14-mod experiment 81A validated the candidate algorithm, not this production integration.
