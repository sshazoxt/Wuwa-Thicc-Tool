# 048A — Fragmented Anatomical Reference Recovery

Requires patch 048 (based on b9c0545). Copy the included files over the project root. Only `thicc_tool/virtual_subparts.py` changes. No GUI, INI, buffer, configuration schema, or engine deformation changes.

## Root cause
The 048 bootstrap selects only one dominant island crossing X=0 per active Skin draw. Both supplied Suoming models have separate unilateral lower limbs. These were omitted, leaving the lowest bootstrap vertices at Z=52.71555 and Z=50.46378 respectively. The production `measure()` knee search then had no valid sections and `np.nanargmin(v)` raised `All-NaN slice encountered` before detection could run.

## Fix
Preserve successful single-island recognition. On bootstrap failure, extend the already trusted active Skin geometry downward by complementary bilateral islands within the same active draw. Require lower coverage, same-side seam proximity (0.003 H), mirrored centroids (0.035 H), comparable vertex counts (ratio >=0.65), and matching vertical extents. Recompute the original production landmarks; require finite ordered knee/crotch/waist and 61 bilateral contour samples. If no verified composite exists, retain the previous conservative fallback with an explicit reason. Composite anchors are treated as core islands rather than appendage candidates. No hard-coded mod or component names. Existing geometry-keyed manual overrides remain authoritative. Recognition timing covers partition and recognition, not final policy assembly.

## Real buffer tests
Used original Position/Index, the supplied INIs, and active/role/anatomy inputs from the 048 diagnostic log. Executed the actual 048 parser and measure functions, with the repository contour and torso_half formulas. Both original failures reproduced at the knee nanargmin. Corrected composite:
- 422324 vertices, 59 draws: pelvis + upper body + 2 legs + 2 feet (6 islands); knee 37.972947, ankle 9.540536.
- 97190 vertices, 10 draws: body + 2 boots (3 islands); knee 41.972947, ankle 11.540536.
- Both: all nine bootstrap landmarks exactly equal to complete active Skin measurement; 61/61 bilateral sections; exact original triangle multiset conserved. These tests do not depend on a simulated skeletal result.
- Melodic-Suoming regression: 49 islands, four original accepted anatomical candidates, unchanged reference selection, persistence, individual override and five viewer geometry modes. This regression harness supplies the previously recorded missing-hand coverage, rather than executing the full production skeleton graph again.

The complete production worker, new arm classification, Qt/VTK interaction and Apply/Preview were not executed end-to-end in this environment. This patch specifically fixes the NaN bootstrap failure; it does not change the skeletal complementarity gate or address other unrelated detection problems. Verify with Force Analyze on the two affected mods.
