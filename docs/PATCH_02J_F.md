# 02J-F — Unified Role Compatibility

Base: provided codex-review commit 3c38286 with 02J-C, 02D-D, 02J-D and 02J-E applied. Incremental patch; only the private pre-morphology filter and its tests are changed.

## Rationale

The HSin log from the 02J-E run showed that 02J-C fell back before checking the remaining anatomical criteria: `shared vertices have incompatible accepted roles`. The accepted contexts may legitimately assign different roles to the same physical vertices in two variants. Those assignments alone do not determine anatomical equivalence.

## Behavior

- Report the count and combinations of conflicting shared vertex roles and the affected leaves (up to 12 per state, sorted by overlap). Do not reject equivalence merely because roles differ.
- Preserve existing checks for accepted production context, shared Skin Core, verified global skinning, scale-relative landmarks and nonshared reference geometry, regional weights, manual landmarks and inner-fill eligibility. A distinct anatomical body must not be combined merely because its Wardrobe was accepted.
- Deduplicate exact oriented physical triangles, including cyclic rotations, with a vectorized identity lookup. Distinct faces and reversed winding are not discarded. For an exact duplicate, resolve the virtual role deterministically: Frozen > Skin > Garment. All vertices belonging to any accepted Frozen leaf remain protected, even if triangles are not identical. Check this invariant before the engine runs. Preserve anchor calibration faces, metadata and weight ownership; an anchor reference may be Frozen for motion purposes. A leaf with mixed resolved roles is split only in the private input. No modifications to the original contexts, assignments, authored INIs or geometry are made by this resolution.
- A Frozen/moving conflict has no exact independent solution on a shared physical vertex. The conservative decision is to preserve Frozen, which can locally restrict movement. If there is no usable unified reference/skin left, do not force generation. The existing engine eligibility and fallback remain in place.
- Preserve existing output mapping, transactional backup/restore, UI and the original engines. The group generation signature uses policy `02J-F-v1`, preventing reuse of incompatible 02J-C group results; no new cache or anatomy invalidation is introduced.

## Validation

7 new tests cover role diagnostics, remaining anatomical gates, duplicate role resolution, partial duplicates, vertex-only overlap, order independence, immutable contexts, real ADS and Legacy dry generation with Frozen vertices, and one execution across Preview/Apply with a role difference. The 67 selected previous regression tests also pass (74 total, 16 subtests, 8 pre-existing NumPy `trapz` deprecation warnings). One old 02J-C test is updated because rejecting role differences was intentionally superseded.

Real HSin buffers are not available. This patch fixes the observed initial rejection, but remaining anatomical criteria may still reject HSin and the existing separate-state fallback may still have its previous triangle conflict. Real deformation quality, timings, and Windows behavior remain to be verified. No Force Analyze is required for otherwise valid accepted contexts.
