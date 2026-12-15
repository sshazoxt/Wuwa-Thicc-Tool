# 02J-I-A1 — Deferred GUI Import Correction

Base: applied 02J-I-A. Incremental correction, not 02J-I-B. Overlay these files on the current project. No need to rebuild or delete existing caches.

## Root cause
The 02J-I-A neutral resource extraction accidentally redirected two GUI imports for functions that remained in `wwmi_body_analysis.py`:
- `_analyze_model()` completion callback: `validate_result`.
- `_prepare_operation()` direct-route preflight: `catalog`.
The user log confirms the first error after a valid cached analysis of HSin v1. The second was discovered in the import audit. Restore each import to its actual owner; retain `assert_current`, `scope_for_model` and `_ini_stamps` from the neutral resources module. No new guard or fallback, no change to existing validation/discovery semantics. Full architectural separation of these APIs remains pending under the existing plan.

## Validation
- Three regression tests fail on I-A and pass on I-A1: imports from extracted modules throughout production Python/GUI, execution of the prepared-body completion callback, and direct Restore preflight. The callback tests execute the actual GUI method source with mocked dependencies, without a Qt window.
- Targeted suite: 26 passed, 10 subtests passed (architecture I-A/A1, body activation, morphology selection and direct Restore).
- Python compilation passed. No new real Windows/Qt or HSin test, no full suite rerun.
- No changes to algorithms, cache schema, approved contexts, engines, viewer rendering or resource mappings. Only two production imports corrected. Tests and documentation included.

Completion: [Patch 02J-I-A1] Deferred GUI Import Correction completed.
