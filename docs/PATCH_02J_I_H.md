# 02J-I-H — Final Architectural Validation

Base: project ZIP with E, then F, F1, G and G1 applied in that order. Extract this incremental ZIP over the same project root while Thicc Tool is closed. No deletion of caches, histories, backups or mods is required. No commit or push.

## Real G1 validation and findings

Log `Pasted text(20261216-021030).txt`: HSin Normal and Ultimate recovered the accepted contract with FULL CACHE in 0.70 s and 0.77 s; Ultimate specifically reported `relocated canonical original content`. Linked settings recovered. Restore, two-body Preview and Apply completed (GUI end-to-end 5.781 s, 73.719 s and 10.375 s); Apply reused the unified session in 1.288 s with no engine execution, installing 20 changed resources out of 74. Historical analysis output is not fresh detection. Two unresolved Full Body draws and 739 inverted triangles are observed existing issues; not corrected as part of the architecture change. Timings are observations, not controlled performance benchmarks.

The G1 log also repeated migration messages during morphology output, although the corresponding body cache was already established. Investigation: `generated_buffers` and `morphology_library` called `mod_cache_dir`, which can initialize, migrate and publish a cache and update the registry in a fresh worker process. `wwmi_body_output` and `morphology_groups` used `read_section` for settings, which also invokes that initializer. The existing migration metadata was printed on reopening as if migration happened again. A successful deformation must not need any of these initialization calls merely to register or reuse a generation.

## Changes

- `generated_buffers.py`: generation persistence, reuse, history lookup, inventory and deletion open the established instance using `existing_cache_dir`. No automatic initialization on a missing instance.
- `morphology_library.py`: library and session lookup/registration use the established instance; retention only considers siblings with an existing verified cache. It does not create a cache for an unapproved sibling.
- `wwmi_body_output.py`: linked output's configuration verification uses the read-only accepted settings contract, not `read_section`.
- `morphology_groups.py`: linked seeding, independent reads and the settings comparison for an independent save use the read-only accepted settings contract. The existing independent settings write transaction is unchanged.
- `cache_storage.py`: emit the G1 migration event only when a new instance is actually migrated, not when its historical metadata is read during subsequent initialization. This is event logging, not a switch that bypasses validation or hides a dependency.
- `tests/test_architecture_02ji_h.py`: two integration regressions in fresh subprocesses, not simulated cache hits. The producer creates real accepted 067 contexts; consumers run with forbidden imports. The output test makes cache initialization, peer import and shared publication fail immediately if called, and verifies the two-body Preview/Apply/Restore lifecycle, exact original restoration, accepted indexes and registry unchanged, one deformation only. The Viewer test blocks both pipelines and worker imports, exercises unapproved raw inputs, accepted prepared inputs, authored multibuffer geometry, a welded subpart and Original/Current/Preview/Comparison/Displacement; validates faces, coordinates, original references and cache unchanged. Tests finish with `02J-I-H GROUP COMPLETED` and `02J-I-H VIEWER COMPLETED`.
- `tests/test_semantic_resources_02b.py`: the session-isolation fixture now creates actual storage instances before consuming them, instead of mocking `mod_cache_dir`; preserves original isolation assertions.

No new data contract, cache schema, alternative generator, mode flag, formula, physical union algorithm, UID rule or GUI layout change. No changes to either worker entry point or the accepted context validation. The existing result/export source hashes may change for the affected domains; an old generation can require one new Preview if its dependency key no longer matches. Accepted anatomy is not invalidated for this reason. Existing incompatible history is retained.

## Verification

Linux Python 3.13.5, synthetic fixtures, NumPy/SciPy. PySide6 and PyVista are unavailable in this environment. The G1 baseline was reconstructed from the actual delivered files and tested independently.

- G1 full suite: 333 passed, 26 failed, 170 subtests passed, 8 warnings (130.60 s). The 26 include subtest failures; 13 failing test identities are listed in the baseline summary. These failures predate H.
- H full suite (collected before the final fixture correction): 334 passed, 27 failed, 170 subtests passed, 8 warnings (167.96 s). All 13 baseline failing test identities are unchanged. The sole extra failing identity was `test_semantic_resources_02b.py::ResourceTests::test_session_reuse_uses_semantic_identity_not_old_install_addresses` because its mocked initializer did not create a real accepted instance. With the corrected fixture it passed in the 32-test focused suite. The entire suite was not rerun after this correction; do not interpret this as a measured final full-suite result.
- Focused regressions: 43 passed, 20 subtests passed, 8 warnings (82.20 s), covering independent Morphology, workers, G hashes and relocation, multicuerpo and physical union.
- New H integration tests: 2 passed (23.02 s).
- Additional focused GUI startup / neutral resource / accepted context / presentation regressions: 32 passed, 7 subtests passed (3.72 s), including the updated session fixture.
- Real synthetic numerical comparison: in each tree an identical synthetic model and accepted context were created with the same fixture; Legacy and ADS/Direct Section were executed and the returned Position and Vector bytes hashed. G1 and H matched in all four cases:

| Engine | Array | SHA-256 (both trees) |
|---|---|---|
| Legacy | Position | `81c772d1d1238b659f9f87e101fd3b3434ca15f6d2459ce7029dd04b0d246e10` |
| Legacy | Vector | `f4f7be4bcd275e42599a0d130e10353853bb7809f7bdb0f0bf65560384217505` |
| ADS | Position | `63c6bb3525e6f02d4adf70f85aed8535f80ce84c180fbec9c87d425096ee2924` |
| ADS | Vector | `f4f7be4bcd275e42599a0d130e10353853bb7809f7bdb0f0bf65560384217505` |

## Boundaries still requiring validation

This is the closing-stage patch, not a declaration of universal architectural certification. Geometry-only Viewer tests do not exercise native Qt/VTK rendering, picking events, actual texture loading, camera interactions or timing. Windows testing with real mods remains necessary. No new capability has been disabled. Existing GUI restrictions in `configuration_history`, `manage_buffers` and `_live_changed` still limit some complex/multibuffer workflows; they predate H and should not be considered completed support. A shared history/generation representation for those workflows requires separate investigation before changing its persistent contract. Single-model history transactions (`morphology_history._transaction`), shared engine input (`engine_input.load_input`), the Live Preview private snapshot (`live_preview.snapshot`) and independent group settings writes still use neutral general-purpose cache access; the stronger no-initializer assertion in this patch is verified for the coordinated two-body output and Viewer, not for every one of those legacy paths. Their remaining neutral storage coupling should be audited before declaring strict ownership of every cache lifecycle operation. This patch does not add any of those limitations or introduce a call to Analyze/Wardrobe from Morphology.

## Manual Windows checks

1. Start the application and Analyze HSin normally (not Force Analyze). Verify accepted contexts and settings are recovered, move/rename the folder only while workers are inactive, then repeat Analyze.
2. Preview, Apply with identical settings, Apply again, Restore. Check that no migration is reported merely by generating/reusing a result; real migration on a move must still be reported. Verify no Analyze/Wardrobe transition and no second deformation on a compatible Apply.
3. Switch body and Viewer modes, test selection, camera, wireframe, texture and virtual island in both Wardrobe and Morphology, including an unapproved mod in Wardrobe.
4. Test a conventional mod, both engines, Live Preview, History and Manage Buffers where previously supported. Verify backups, output identity, history and manual roles. Compare timings only under matching conditions.
5. If any regression is found, send the complete log. No Force Analyze or cache deletion merely to make H pass.
