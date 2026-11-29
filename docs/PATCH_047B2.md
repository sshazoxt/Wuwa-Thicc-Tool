# 047B2 — ARF partial upper-body recovery

## Installation
Copy `thicc_tool/anatomical_reconstruction.py` into the existing 047B1 project. This patch is incremental; it does not replace the 047A progressive detection, 047B surface optimization, 047B1 worker serialization correction, GUI or Stickman changes. Run Force Analyze and inspect the proposal before accepting.

## Problem
Hiyuki's upper-body draws `Component 3.身体上` and `Component 3.身体上裸` were respectively unresolved and ambiguous. Their indexed fragmentation veto excluded them from ARF, even though the welded dominant fractions were 0.7207 and 0.9995. The old upper recovery also required a combined arm-weight mean of at least 0.60, an unsuitable necessary condition for a torso containing the chest, shoulders, neck and arms.

## Changes
- Existing positive naming, uncertain-draw, blocked/manual-role, minimum vertex and component restrictions remain.
- For missing upper branches in a unified namespace, screen upper-region candidates (at least half the vertices above 55% of reference height). Reject conflicting surface material evidence. A fragmentation veto can be provisionally overridden only with a welded dominant fraction >= 0.70 and available non-conflicting Surface evidence (accessory support < 2, not a non-anatomical candidate). A deferred detector error is never overridden.
- Test each candidate independently with the existing anatomy plus any lower recoveries, using the production skeleton. Require actual paths, newly restored branches, candidate-local arm weight support (>100 per recovered arm), or the existing high central head/neck bridge criterion. Previously available upper coverage must be preserved.
- Evaluate known inactive variants independently against the same baseline, rather than hiding their contribution after accepting another variant. No equivalence of INI variants is assumed from name alone.
- Validate the final union. Reject combined recovery if it restores nothing, loses previous coverage, or loses individually validated new branches.
- Preserve the existing lower-body veto. Only attempt lower recovery when lower coverage is missing. Local/unknown namespaces retain spatial-only lower recovery; no cross-component bone ID merging is introduced.
- Weighted Detection evidence, weights, score bounds and Early Exit are unchanged; ARF only returns recovered candidates. No buffer writes. Existing engine source hash invalidates the full diagnostic snapshot; Force Analyze is recommended.

## Validation performed
Python syntax compilation, material gate checks, synthetic ARF integration with mocked skeleton and the 047A AnalysisContext: two independent variants with <60% combined arm influence, blocked candidate, non-anatomical material, candidate without branch gain, local namespace, and deferred error gate. Real Hiyuki geometry is not available in this environment; thresholds are conservative provisional criteria and the outcome must be validated on the actual mod. No actual performance benchmark was run.

## Expected diagnostic output
`[ARF] Upper screening: ...`
`[ARF] Independent trial: ... | restored=... | own arm weight=... | accepted=...`
`[ARF] Recovery candidates: ...`
`[ARF] Candidate coverage: ...`
`===== END ARF | ...s =====`

Check both torso variants, restored head/arm/hand paths and final Wardrobe/Anatomy. If a candidate cannot restore a branch independently, its recovery is not guaranteed; this patch deliberately does not force acceptance by name.
