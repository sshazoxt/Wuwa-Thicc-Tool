# 02J-C — Unified morphology input filter

Base: codex-review commit `3c38286ce76eef78da0f244b92c12189fbcd5fa4` (provided archive).

## Scope

Preview and Apply call an optional input filter immediately after the existing accepted-body preparation and before the 02J-B shared-geometry preflight. Restore, single-body processing, discovery, Detection, Wardrobe, authored INIs, ADS and Legacy formulas are unchanged. No new persistent cache or GUI control. The virtual model is private, disposable, and is not registered as a mod. The context loader has a narrowly scoped in-memory binding for this private input; ordinary context loading is unchanged.

## Eligibility

- All members of the existing linked group must be ready, with accepted production contexts.
- All pairs must share referenced physical Position/Vector vertices, with compatible accepted roles and identical canonical global skinning influences on the shared references. Unverified local bone namespaces fall back; shared accessories alone are insufficient.
- Initial conservative policy: at least half of the smaller Skin Core must have the same physical vertex identity, and nonshared core points must have a close nearest reference (maximum 3% of the smaller hip half-width in both directions) and matching dominant global influence. Relevant landmarks must agree within that same scale-relative tolerance. This is an initial heuristic, not a calibrated universal anatomy classifier.
- Manual landmark overrides must agree. Regional weight availability must match. Incompatible accepted roles, ambiguous resources, unsupported evidence or inner-fill with exclusive core eligibility use the existing separate-state path. The latter avoids altering the current engine's dual-purpose Skin Core contract.

## Unified path

Deduplicate physical Position/Vector blocks and identical oriented triangles, preserve all referenced distinct alternative geometry and accepted roles. Reference anatomy/landmarks/axis and calibration triangles come from a deterministic anchor (largest accepted Skin Core, then stable key), not the selected GUI state. Shared arm protection uses the stricter accepted weight; shared regional weights use the anchor. Exclusive geometry retains its original accepted weights. No new anatomical detector or recalculation of accepted landmarks.

The unchanged production dry pipeline consumes the temporary geometry and accepted virtual context once. Results are split into physical output pairs and each state's canonical view; unreferenced vertices are restored bit-exactly. No per-state geometric reconciliation in this route. The ordinary transactional installation still verifies inputs and backups. Original engine validation/diagnostics remain intact; the old reconciliation validation remains intact on fallback.

Session results use the existing generation registry with a group-wide dependency signature (all states' canonical source records, accepted contexts, settings, resource layouts and code). The stored per-state slices are not interchangeable with independently generated states. Compatible Preview/Apply reuses the complete group result without rerunning the engine or repeating the equivalence test. Ordinary source/context loading and dependency checks still occur. No persistent numerical anatomy is overwritten. No Force Analyze is requested by the filter.

## Validation and limitations

- Synthetic tests: union/deduplication, exclusive geometry, conflicting roles/bones/geometry, private context binding, actual ADS and Legacy dry pipeline without Detection, session reuse across states, context change invalidation, transactional Preview/Apply. Six new tests pass.
- Existing selected regressions: body output (13), morphology groups (4), canonical generation layout (2), universal body cache (5), minimal context (4): all 28 pass.
- Additional historical 057 policy suite: two pass, one fails (`test_diagnose_contract`, expected full_cache vs real). Reproduced the same failure on the unchanged supplied ZIP; not modified here.
- No real HSin buffers were supplied. Whether the actual states pass the conservative criteria, visual quality with real alternatives, and Windows timing remain unverified. If rejected, console reports the reason and 02J-B continues unchanged. No claim that the fallback's previous conflicts have been solved.
