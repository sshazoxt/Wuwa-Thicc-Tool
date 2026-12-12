# 02J-E — Direct Buffer Restore

Base: supplied codex-review archive (commit 3c38286) with 02J-C, 02D-D and 02J-D applied. Scope: multicuerpo Restore. Ordinary single-body Restore and the Apply completion flow are not redesigned in this patch. No engine formulas, Detection, Wardrobe assignments, cache schema or context data changes.

## Restore lifecycle

- Use the GUI's already discovered physical catalog when source identity, enabled INI stamps and prepared group inventory match. Validate the original-input contract before writing; if the catalog has an unprepared sibling, resolve the physical resources only using existing discovery (never prepare or Analyze). An invalid known source or changed prepared layout stops the operation with an explicit error.
- Keep 02J-D's strict missing-backup rules and the existing atomic installer, complete file watch set, staging, backup verification and rollback. A buffer that is already original is not replaced. Shared destinations are deduplicated.
- Do not call `refresh_after_write` for Restore. Do not rebuild any prepared model or write `.thicc-body-input.json` to account for an ordinary physical Restore.
- The completion callback clears only the currently displayed Preview positions, chooses Current and invokes the existing Full Body viewer. No automatic Analyze, no Wardrobe reconstruction, no navigation to Wardrobe. The worker does not transfer or replace the generation session registry for Restore.

## Original vs current input validation

`assert_current` keeps exact stamp validation for INIs, immutable dependencies and canonical files. Only a known mapped Position/Vector pair can differ in current file stamps. Require the recorded path set, expected byte sizes, valid original file, and either an unchanged recorded original backup or exact byte equality of the effective original with the corresponding canonical slice. A missing previously recorded backup is rejected. A changed immutable dependency, changed original bytes, or missing current file is rejected. The validation does not publish new metadata. `prepare_body` can also reuse an unchanged original assembly when only current buffer stamps differ; it retains the previous recording of newly created backups during normal explicit preparation/Apply refresh. Existing cache schema and keys remain intact.

No new cache, no new backup format. This patch does not promise to recover lost backups or establish provenance before the initial recorded snapshot. Existing source-version policy is preserved: installation of modified export code may change export provenance; this is not a new anatomy-cache invalidation rule. Restore itself leaves existing generated session entries untouched.

## Diagnostics and tests

Log separately: inventory, backup and original validation, physical transaction, Restore total, and existing GUI end-to-end timing including viewer. The original HSin physical mod and Windows disk timings are unavailable here, so the actual speedup remains to be measured. Synthetic tests with a real persisted 067-compatible numerical context verify that all cached files, their modification times and identities are unchanged by Restore, both accepted-state pointers remain usable, and no preparation or Analyze is called. Tests also cover changed original, lost backup, immutable dependency/INI changes, no-op Restore, newly created backup equivalence, and the GUI completion callback (without a live Qt window).

Regression command:

```
python -m pytest -q tests/test_direct_restore_02je.py tests/test_smart_restore_02jd.py tests/test_body_output_02j.py tests/test_unified_body_02jc.py tests/test_morphology_body_selection_02dd.py tests/test_body_activation_02dc.py tests/test_universal_body_cache_02e.py tests/test_morphology_groups_02h.py tests/test_canonical_generation_layout.py tests/test_body_input_02da.py tests/test_body_discovery_02c.py
```

67 passed, including 9 new tests; 14 subtests passed. Existing ADS tests emit eight NumPy `trapz` deprecation warnings.
