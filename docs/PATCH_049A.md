# 049A — Centralized Cache Storage

## Installation

Close Thicc Tool, extract this ZIP at the repository root and replace the matching files. This is a direct copy-over patch for production 048B. No additional installer or migration command is required.

## Changes

- `thicc_tool/cache_storage.py`: centralized storage, canonical-path UID, per-mod metadata, registry, verified migration, atomic JSON writes, private snapshot marker and protected original-buffer copies.
- `thicc_tool/thicc_edit.py`, `thicc_tool/detection_cache.py`, `thicc_tool/thicc_tool_gui.pyw`: route configuration and analysis JSON reads/writes to the central directory. Force Analyze acceptance retains the existing user-confirmation semantics. Initialize the registry when the GUI starts.
- `thicc_tool/live_preview.py`, `thicc_tool/morphology/engine.py`, `thicc_tool/experiment_worker.py`, `experiments/preview_no_seam_guard.py`: read centralized settings and detector caches while keeping private snapshots isolated.
- `thicc_tool/shape_recognition.py`, `thicc_tool/surface_evidence.py`: redirect auxiliary diagnostic caches.
- `.gitignore`: exclude the root `cache/` directory and private snapshot marker.

No detector algorithm, anatomical classification rule, ADS/Legacy formula or virtual subpart algorithm is changed. The existing analysis version hashes remain in use; the dedicated source version manager is 049B. As the cache/engine source files change, the existing hash logic may legitimately miss after migration.

## First analysis

The following files are migrated, if present, from the original mod root to `cache/mods/<uid>/`:

- `thicc.json`
- `thicc_detection_cache.json`
- `thicc_analysis_cache.json`
- `thicc_shape_cache.json`
- `.thicc_surface_cache.json`

A byte-identical copy is verified before removing each known legacy file. Unknown JSON files are left alone. If an old file conflicts with an existing central file, the existing central file remains authoritative; the other copy is preserved under `migration_conflicts/<sha256>/`. The console reports its location. Do not run old versions of Thicc Tool against the same source mod during migration.

`cache.json` is the metadata/index file in 049A. Individual JSON formats are retained until 049C. The UID is stable for a normalized path; moved-mod identity matching is not implemented yet. Different copies with identical names remain isolated.

`original/<source_revision>/Position.buf` and `Vector.buf` preserve the original pair, preferring in-mod `.orig`. Original layouts and finite positions are checked; SHA-256 and byte sizes are recorded. Existing copies are never overwritten. Index/Blend/remap fingerprints identify source revisions but their files are not copied by this phase. If neither `.orig` exists on first access, the current pair is recorded as an unverified first-seen baseline, not proof of pristine geometry. An incomplete `.orig` pair or a known changed current pair with no originals is rejected for normal deformation. A corrupt central original copy is not automatically repaired. Existing Restore still uses the in-mod `.orig` files; recovery from the new central backup is deliberately deferred.

## Validation completed internally

- Python compilation of every modified `.py` and `.pyw` file.
- Confirmed the three main 048B base files (`thicc_edit.py`, `thicc_tool_gui.pyw`, `detection_cache.py`) against the GitHub default-branch blob hashes before editing.
- Real buffer storage tests, using extracted copies of the three supplied archives:
  - Melodic-Suoming: 149,983 vertices; 2,999,660 bytes of protected original Position + Vector.
  - Suoming original: 422,324 vertices; 8,446,480 bytes.
  - Suoming mod test: 97,190 vertices; 1,943,800 bytes.
- For each real-buffer test: five synthetic legacy JSON files migrated; unrelated author JSON left untouched; original backup hashes matched; repeated access reused the same backup; every extracted mesh buffer and INI remained byte-identical.
- Conflicting legacy JSON archived without replacing central config; duplicate mod names at different paths isolated.
- Live Preview and experiment snapshot JSON routing and isolation verified; experiment settings override/restore tested.
- Synthetic first-seen, missing/partial `.orig`, changed current and corrupt central backup tests passed.
- Actual `detection_cache.py` transaction code tested for cold analysis, full cache HIT, Force Analyze proposal and acceptance, using stub diagnostic output and fixed hashes. This tests storage/transaction wiring, not actual detection algorithms.

Limitations: no full Windows Qt/VTK GUI, actual ADS/Legacy deformation, real detection on all 14 mods, Windows locking, or full historical generation workflow was executed in this environment. Git clone was unavailable; the base patch files were verified via the GitHub connector. User-side testing remains necessary before accepting 049A as stable. History buttons, generated-buffer storage, version registry hashes and unified JSON sections are subsequent phases, not implemented by this patch.

## Suggested user-side smoke test

1. Start Thicc Tool; verify `cache/registry.json` exists beside `experiments/`.
2. Analyze Melodic-Suoming. Check the migration messages and protected original pair message.
3. Check that only the five known Thicc Tool JSONs have been moved, and that the original mod's buffers and INI remain present.
4. Close/reopen, load the same mod, verify settings, Wardrobe and Measurements, and check that there is no duplicate original revision. Use Force Analyze if needed; accept or reject the proposed roles as before.
5. Execute ordinary Preview, then Apply only if the preview is correct. Confirm that the ADS morphology remains corrected as in 048B. Test one Legacy mod as well.
6. Run a private experiment / Live Preview if used; verify temporary JSONs are not recreated in the real mod root.

The full roadmap is `docs/UNIFIED_CACHE_ROADMAP.md`.
