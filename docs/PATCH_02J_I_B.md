# 02J-I-B — Accepted Context Contract & Read-Only Consumption

Base: **02J-I-A1** (02J-H + 02J-I-A + 02J-I-A1). Incremental ZIP, apply over the validated installed project. No persistent schema change. No changes to detection algorithms, ADS/Legacy formulas, rendering algorithms or physical output rules.

## Changes

- `context_config.py`: relocated the existing default config, anatomical settings list and legacy name normalization. Existing public imports remain aliases.
- `context_keys.py`: relocated JSON canonicalization, hashes, geometry signatures, analysis keys and refresh of cached configuration. `detection_cache` retains its public API for existing callers and experiments. Source inventory accounts for the relocated functions.
- `wwmi_ini.reconstruct`: the original default-state INI guard resolver, unchanged, is now neutral; `anatomical_reconstruction.reconstruct` remains an alias. It resolves active/uncertain draws, not skeletal anatomy, classification or ARF. Cache rebind continues checking the same draw inventory and active assembly, preserving visibility and guard compatibility.
- `wwmi_body_resources.validate_result`: unchanged inventory validator, retained as an alias in `wwmi_body_analysis`.
- `accepted_context.py`: a separate read-only consumer of the accepted 067 contract. Locates existing instance with its verified owner/UID, checks saved settings, sealed analysis, draw inventory, active numerical context, required fields, checksum, role/landmark agreement and explicit invalidation. Does not call the producer read path (`_read_shared_section`), `_import_shared_peers`, `_restore_shared_context`, initialization, migration or publication. Existing compatible shared analysis can be consumed when the matching numerical context is already active locally. A missing/corrupt/incompatible active context cannot be activated by Morphology; explicit Analyze retains existing recovery/migration behavior.
- `morphology_body_selection` and `wwmi_body_output.accepted` use this neutral reader rather than `detection_cache.read`. Current slider settings are preserved. Initial group-configuration creation is still Morphology-owned and unchanged.
- Numerical-context and frame reads use existing instance lookup rather than initializing or migrating the cache. The 067 frame contract can reuse a compatible sealed frame with the same parent SHA-256 across code-provenance changes; existing context is not republished. Optional frame creation remains Morphology-owned. Viewer leaf reads no longer initialize cache storage, and its existing geometry/version eligibility behavior is unchanged.
- No global invalidation, schema migration or extra cache. Private experiment storage remains on its existing exact-key route.

## Validation

Reconstructed the baseline by applying A and A1 to the provided complete H archive. Tests were run in separate local Python 3.13.5 processes, using NumPy 2.3.5 and SciPy 1.17.0, with pytest 9.0.2.

- A1: 292 passed, 27 failed, 150 subtests passed.
- B: 299 passed, 27 failed, 150 subtests passed. Same failing test identities; no new failures. Seven new tests passed. Existing tests that mocked moved functions now instrument their new neutral locations; existing assertions are preserved. The old selector mock now targets the accepted-reader boundary. The group settings test establishes the existing legitimate group initialization before comparing bytes/stamps.
- Real synthetic prepared-body fixture: consumer works with `detection_cache` and `anatomical_reconstruction` unavailable and with recovery/initialization paths raising errors. Selector preserves original context and cache bytes/stamps across simulated old provenance. Missing/corrupt/invalidated contexts and changed anatomy are rejected without repair. Old compatible frame is retained without republication.
- Independent A1/B engine executions on the same DirectEngineTests fixture produced identical Position and Vector bytes: Legacy Position SHA-256 `5602cbc4e0667b13d80954ac4a154b5f39ba2e2eac49835141d902347ff8b9e6`; ADS/Direct Section Position `5b720fd9aa1b4340ee1e107af5f002a99f455c7029299360f9a68f347fcb2adb`; both Vector `be6905ec401c45877f86c77e86774733554c81a0bd94e3a6cc1167f0feeadea3`.
- No real HSin buffers or interactive Windows Qt/VTK session available for this validation. Test HSin state switching, Preview, Apply, Restore, viewer modes and startup after applying B. Do not delete caches or Force Analyze merely because of this patch.

## Remaining scope

This is the accepted-context stage, not complete architectural independence. The combined `thicc_edit.run`, shared worker, selector's Wardrobe presentation, catalog fallback, producer publication within the current context module and source-version/generation-key dependency graph remain to be separated. Some source/generation hashes can change due to relocation; existing accepted 067 data and historical files are preserved, but cross-version generated-buffer reuse is not guaranteed until the dedicated key-compatibility stage. Explicit Analyze still owns activation/recovery when a necessary local context is missing, and can recover compatible historical data through existing mechanisms. No changes were made to the remote repository.
