# 049B — Source Version Manager

## Installation

Close Thicc Tool. Extract this ZIP at the repository root and replace the matching files. Requires 049A already installed. No additional installer, dependencies or migration script are required. Keep the central `cache/` folder; do not delete the protected originals or settings.

## Implemented

- `source_versions.py`: SHA-256 source manifest, dependency signatures and startup version registration. `cache/registry.json` retains `current_version` and `version_history` alongside the 049A mod registry. Each version record includes a UTC registration date, source file digests, environment and subsystem hashes. Unchanged startup versions are not appended again.
- Production sources under `thicc_tool/` (Python, JSON data, requirements and launcher scripts) are inventoried. Generated administrative JSONs, virtual environments, bytecode, logs, experiments and cache directories are excluded. The current `morphology/ads_profiles.json` is included. Unassigned production modules are conservatively treated as shared dependencies.
- Source contents are hashed once per process, including worker verification; subsequent cache-key checks use the session snapshot and source file metadata. A changed source manifest requires restarting the GUI; workers inherit the GUI application hash and verify it independently. This is intended for normal edits/patch installation, not adversarial tampering with file metadata. Always close the tool before patching.
- `detection_cache.py`: uses the version manager instead of repeatedly parsing/hashing source files. Keeps the existing content-addressed mesh/config validation and schema. Cache MISS logs identify changed keys. New snapshots include `source_application_hash` as provenance, not as a blanket invalidation condition.
- The current Fast/Full detection semantics remain intact: Fast includes classifier changes in its detector key; Full can reuse unchanged raw evidence and reclassify it. Complete analysis depends on the current classifier, anatomy and measurements.
- `thicc_edit.py`: initializes/validates the source session before engine work, checks it before returning diagnostic/preview results and before writing generated buffers. No changes to deformation mathematics or recognition rules.
- `live_preview.py`: temporary baseline signatures include the appropriate engine/dependency hash and baseline protocol version. Existing mesh/config signature and Belly-only configuration comparison are retained. Old incompatible or unreadable temporary baseline files are ignored.
- `thicc_tool_gui.pyw`: register and pin source version at startup; verify it at launch and result acceptance; retire the temporary morphology baseline on Analyze (including Force Analyze). Rotation avoids reusing a file still held by a terminating Windows worker. Pending live results are rejected via the existing generation mechanism.
- `shape_recognition.py` and `surface_evidence.py`: auxiliary diagnostic caches also include versioned dependency keys.

## Dependency model

| Edited source | Expected effect |
|---|---|
| GUI/viewer-only file | Application hash changes; existing geometric analysis stays compatible |
| Detector or Stickman | Detector, anatomy, measurements, analysis and both morphology keys change |
| Classifier weights/rules | Classifier and downstream keys change; Fast recalculates evidence; Full can reclassify existing evidence |
| Virtual Subparts / ARF | Anatomy, measurements and downstream morphology keys change; raw independent detector evidence can be reused |
| ADS-only implementation or ADS profile data | ADS key changes; Legacy and analysis remain compatible |
| Legacy-only hip repair | Legacy key changes; ADS and analysis remain compatible |
| Shared glute/calf/field/postprocessing code | Both morphology keys change |
| Export/normal-processing code | Export hash and composed morphology result keys change |

The large shared `thicc_edit.py` module is deliberately conservative: editing it can invalidate the complete analysis and both engines. The detector key separately includes the actual loading/geometry construction prefix of `run()` and named loader helpers. Measurement and anatomy dependencies overlap because subpart recognition uses cross-sections and provisional measurements. Calibration contains measurement and Legacy functions, so changes in this shared module can invalidate more than one subsystem. ADS uses residual Legacy fields; those are not treated as independent Legacy-only modules. The dependency inventory is explicit and conservative, not a general-purpose dynamic Python dependency resolver.

`source_versions.morphology_key(engine)` composes the engine, analysis, postprocessing, export and baseline protocol keys. This function is available for subsequent phases; historical generated-buffer storage does not exist yet. The application hash is broader than the geometric hashes; it identifies the complete source revision without unnecessarily invalidating analysis for UI-only changes.

## First run after 049B

Expect an initial cache MISS because the key construction has changed. No old analysis snapshot is blindly accepted or deleted; it is replaced after successful recomputation. Force Analyze continues using its existing proposal/acceptance flow. Settings, manual roles, original copies and other 049A metadata are preserved. Current still displays the buffer applied to the mod, not an automatically regenerated preview. The future generated-buffer manager and applied provenance will address this in 049F–I.

Illustrative console messages:

```text
[Version 049B] Source: <12-character source digest>
[Cache 049B] Temporary morphology baseline invalidated by Analyze.
[Cache] Full analysis MISS: changed: detectors_hash, classifier_hash, analysis_hash
```

The next unchanged analysis should report `FULL HIT`. A UI-only source update changes the registry version but should retain compatible analysis after restarting. A detector update requires rebuilding dependent analysis.

## Internal validation

- Compiled all modified Python and `.pyw` files successfully.
- Executed controlled source-edit tests on a disposable fixture built from the 049A patch, available 047/048B production modules, and small stand-in modules for source files unavailable locally. These exercise the actual source-version manager, not the stand-ins' geometric algorithms.
- Verified independent UI/viewer, detector, classifier, Virtual Subparts, ADS module, ADS JSON data, Legacy-only, shared residual field, postprocessing and export invalidation.
- Verified a changed source during a session is rejected, including an independently spawned worker inheriting the old GUI hash.
- Verified registry version history appends changed versions without replacing existing mod records and ignores repeated registrations of the current version.
- Executed actual analysis-cache transactions with synthetic diagnostic results: cold MISS, repeated FULL HIT, UI-only revision FULL HIT, detector revision MISS, Force Analyze and proposal acceptance.
- Executed actual detector-cache routing with synthetic evidence: repeated HIT, Full-mode reclassification after a classifier-only edit, and Fast-mode recomputation after the same edit.
- Verified ADS and Legacy composed keys are independent for ADS-only changes, and generated settings JSON does not affect source identity.
- Verified the changed engine source invalidates the live signature.

All above automated checks passed. Full real-mod analysis/deformation and Windows Qt/VTK integration were not executed in this environment. The latest accessible GitHub main did not yet contain 049A, so the actual 049A ZIP supplied in the prior step is the patch base. No changes are made to the original backup or recovery logic. The existing metadata-based mesh-file signature for Live Preview is retained; content-addressed persistent context/generations are subsequent phases. No historical buffers, unified JSON format or history GUI are implemented in 049B.

## Suggested smoke test

1. Start with 049A installed and apply 049B while the application is closed.
2. Open the tool. Inspect `cache/registry.json` for `current_version` and `version_history`. Analyze a mod twice: first MISS, then FULL HIT, provided saved settings are unchanged.
3. Force Analyze; accept the result and check that the temporary morphology baseline is invalidated. Preview ADS and Legacy and verify the result is unchanged relative to 049A.
4. Close/reopen without editing code; confirm the same application hash and no additional history entry.

Next phase: **049C — Unified Analysis Cache**.
