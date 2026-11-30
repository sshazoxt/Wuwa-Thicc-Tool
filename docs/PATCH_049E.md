# 049E — Morphology Configuration History

Requires 049A–049D. Copy the contents of the patch into the repository root.
Keep the existing `cache/` folder. No migration of original buffers is needed.

## Changes

- New **Configuration History** button near the engine tabs in Morphology.
- Successful manual Preview and Apply register the selected configuration;
  automatic Live Preview, Analyze and Restore do not create history entries.
- Save current supports an optional user label without generating buffers.
- Load settings restores engine and morphology controls, preserving current
  Wardrobe roles, Anatomy and Measurements. It does not run deformation or Apply.
- Rename, favorite, date ordering, engine filter, name/UID search and deletion.
- Each entry in `cache.json -> morphology_history` includes UID, name, favorite,
  creation/last-used timestamps (UTC), operation, usage count, engine, normalized
  parameters, configuration SHA-256, and an initially empty `generations` list.
- Preset amounts are resolved before hashing. Names, favorites, timestamps,
  inactive engine profiles and anatomical settings do not affect the configuration
  identity. Anatomy, source revision and engine version must be separate generation
  dependencies in 049F/G; do not use the configuration hash alone to reuse buffers.
- Updates use the existing per-mod lock and atomic JSON writer, preserving other
  sections. Entries with associated generations cannot be deleted by this dialog.
- No persistent history is created for private experimental snapshots.
- History modules are classified as UI-only for dependency hashing. The first
  startup may still register a new source version and invalidate existing analysis
  because source_versions.py itself changed.

## Validation performed

Python compilation; real cache_storage.py from 049D with temporary test folders:
record/repeat Preview and Apply, preset normalization, separate engines, advanced
parameter change, name/favorite stability, history reload, preservation of
settings and analysis sections, and deletion guard for linked generations.
No GUI runtime test was performed: PySide6 is unavailable in the test environment.
No full deformation regression was performed. Manual GUI load/round-trip and
actual Preview/Apply integration remain to be verified on Windows.

## Scope

No detection, anatomical context or morphology formulas changed. 049E records
settings only; generated Position/Vector storage and fast Preview/Apply are
049F and 049G respectively. No automatic historical buffer deletion or recovery.
