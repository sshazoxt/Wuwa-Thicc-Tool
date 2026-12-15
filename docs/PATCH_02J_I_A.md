# 02J-I-A — Neutral Resources & Explicit Viewer Requests

Incremental first stage of 02J-I (Detection, Morphology & Viewer Architectural Decoupling).
Base: applied 02J-H, commit `34c6d61e3426b9288d3685697afb8f93805e4072`, internal version 2.2.14. Overlay the files in this archive on that base. Do not reapply earlier patches. This is not the complete 02J-I.

## Implemented

- `wwmi_ini.py` is the single neutral implementation of conventional INI parsing, draw identity/visibility editing, restricted expression evaluation and standalone guard interpretation. Existing `thicc_edit` and `anatomical_reconstruction` APIs re-export the same functions; there are no duplicate algorithms. No changes to ARF reconstruction or classification formulas.
- `wwmi_body_resources.py` owns prepared-body identity, directory resolution, original-source validation, physical layout and current Position reads. These functions no longer require `wwmi_body_analysis` to invoke `wwmi_body_output` for layout validation. Existing public imports are retained. Current viewer geometry uses the neutral module.
- `viewer_request.py` resolves explicit visual selections, default draws, and virtual visibility; its immutable request contains model, INI, names, mode, wireframe, preview positions and layout. GUI full-body requests no longer select/clear a row in the Wardrobe table. The toolbar uses Wardrobe selection only when Wardrobe is active. A 3D hit returns the part identifier; only the Wardrobe UI handles it as a table selection. Initial Wardrobe presentation selects its own Full Body row. PyVista rendering, Full Body resolution, textures, camera and the existing asynchronous GUI loading path are retained.
- The numerical context reader can use a sealed prior-code production context via the existing 067 data contract, without rebinding or republishing the accepted record. A code-provenance mismatch is not a missing anatomy datum. The existing 067 numerical validation is required; changed actual settings/geometry, explicit invalidation, incompatible schema or research context are not accepted by this cross-version path. No new storage schema or parallel cache.
- Source inventory accounts for the extracted modules. The old combined code-based generation hashes are still in use; they may change with this refactor. Historical generation files and settings are not removed, but automatic reuse of every previous generation is not established. The complete generation key migration belongs to a subsequent stage. Context frames may be recalculated if their existing version key no longer matches.

## Still pending — do not describe this stage as complete architectural independence

- The main production morphology entry still delegates to the shared `thicc_edit.run()` using the original 02J-H mechanism. Detection and Morphology workers are not yet split.
- Accepted prepared body selection and output still access `detection_cache.read` and the shared 067 recovery path; the latter can rebind context and reconstruct assembly. Extract a neutral read-only accepted body contract before separating producers/consumers. Preserve historical and shared instance compatibility.
- GUI `_morph_body_changed()` still uses `_present_body_analysis()`; separate Wardrobe and Morphology presentation and state. The current viewer GUI adapter still reads shared analysis and virtual visibility fields; independent Full Body invocation is only one step. Cached virtual faces and multibuffer geometry still use shared modules with cross-subsystem responsibilities. Finish the viewer data boundary without changing render algorithms.
- Separate entrypoints/workers and hashes, migrate compatible generation identities based on effective accepted context, and verify independence in both directions. Preserve experiments, resource union/fallback, direct Restore, history and safety. Do not add conditions to mask coupling.

## Validation

Full suite in the supplied environment, same test commands on H and I-A:
- H: 284 passed, 27 failed (pytest count includes subtests), 150 subtests passed.
- I-A: 289 passed, 27 failed, 150 subtests passed. No new failed test node IDs. Five new tests passed. The test mock in `test_body_activation_02dc.py` now instruments the actual neutral `scope_for_model` implementation instead of its old import location; the original assertion remains unchanged.
- Targeted morphology/restore/body/cache/texture/architecture suite: 120 passed, 2 pre-existing Live Preview fixture failures (missing Position/Vector pair), 23 subtests passed.
- Compilation of the production Python files and GUI succeeded. AST comparison verifies the extracted parsers and expression helpers are unchanged; source validation only changes the location of the layout import. ADS and Legacy formulas unchanged.
- On the 02J-H `DirectEngineTests` synthetic mesh/context, same parameters and inputs, independent baseline and patched process produced byte-identical Position and Vector arrays for both engines. SHA-256 of ADS positions `5b720fd9aa1b4340ee1e107af5f002a99f455c7029299360f9a68f347fcb2adb`, Legacy positions `5602cbc4e0667b13d80954ac4a154b5f39ba2e2eac49835141d902347ff8b9e6`, both vector outputs `be6905ec401c45877f86c77e86774733554c81a0bd94e3a6cc1167f0feeadea3`.
- No interactive Windows Qt/VTK validation or real HSin buffers available. The first real test should compare Full Body from Wardrobe and Morphology, selector changes, Preview/Apply/Restore, textures, visibility and accepted contexts. Test on a copy if possible. No remote commit/push or changes to the user's installed files.
