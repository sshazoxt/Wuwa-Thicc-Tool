# Experiment 81A — Virtual Subparts & ADS: Complementarity Gate

Replaces experiment 81 in place (same filename). Run Automated with saved settings, same library and additional mods. No production changes.

## Changes
- Original welded extraction, geometric candidate thresholds, and ADS A/B measurement preserved.
- Before accepting bilateral limb candidates, evaluate existing coverage using active Skin draws excluding the candidate parent; retain its central anchor island if applicable. Global remapped bone IDs permit a combined graph, including selected face geometry. Local IDs are never combined across draws for this gate. Existing hand paths with matching arm labels block recovery; missing global paths permit provisional candidates. Unverified local arm coverage blocks intervention. Feet use existing distal height on the corresponding side (tolerance 2.5% of height).
- If a plausible candidate pair is rejected, leave its entire parent untouched rather than remove possibly valid geometry. Recheck bilateral presence after gating.
- Never promote a parent to Skin or Anatomy. Only already-effective Skin parents enter the controlled ADS A/B. Other accepted candidates are diagnostic only, pending virtual-child integration. Same effective configuration in both variants. Separate Stickman diagnostic uses selected triangle subsets and validated global remap.
- Per-island CSV/JSON includes complementarity decisions. Console logs already_covered, missing_region, coverage_unverified. NO_CANDIDATES is not proof of correct detection. DIAGNOSTIC_ONLY means accepted candidates outside saved Skin; NO_REFERENCE_CHANGE means no actual reference triangles were removed. COMPLETED means A/B ran, not proof of improvement.
- Same filenames and output structure as 81; JSON adds revision A and detected_changes, experimental_parent_promotion is empty in A/B.

## Validation
Python compilation and synthetic gate tests: existing arms rejected, missing arms allowed, unknown local arm coverage held back, existing feet rejected, missing feet allowed, candidate parent excluded. Previous library log confirms Mornye's parent promotion changed its skeleton; the revision removes that intervention. Full real-model A/B has not been rerun here. Suoming and Yangyang should be retested; Mornye should report already_covered or no intervention. The arm gate is provisional (path existence is not proof of material or correct anatomical identity); it is not a universal classifier. No Wardrobe or production patch included.
