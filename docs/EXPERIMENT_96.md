# Experiment 96 — ADS Upper Hip 3-Point Constrained Profile

## Objective

Test an optional contour refinement on top of the current ADS engine. The user specifies the *lateral position* of three internal points rather than adding three independent deformation bumps. The goal is a continuous, round upper-hip silhouette without the angular shoulder or near-groin bulge seen in the earlier mockup. Keep the anatomical waist and groin anchors fixed, and do not change the current ADS lower-body silhouette below the groin. No production ADS, Legacy, detector, cache schema or application version changes are included.

## Files / installation

Copy the archive contents to the repository root, preserving `experiments/`, `docs/` and `thicc_tool/`. The replacement `thicc_tool/experiment_workspace.py` is based on repository commit `d33a59693a64fcbfb9c9e89042223c93cfd75b1e` (retrieved 2026-12-04 local time). Its original Git blob `7343e6ccc02ae51b2d750ea3c684edb9398884e0` was verified by reversing exactly the three registration edits. It adds experiment 96 to the interactive and explicit-writer allowlists; experiment 32 keeps its existing behavior. No general writer access is granted to other experiments.

## How to run

1. Load a mod and Analyze. Verify effective Skin, Clothing, Frozen and anatomy roles in Wardrobe. Select **ADS** in Morphology and set the desired existing controls.
2. Open Experiments, click Refresh, select `96_ads_upper_hip_contour.py`, and click **Run selected**. Do not use Run automated; this experiment has an explicit writer.
3. The independent window imports the current configuration, including unsaved Morphology slider values and current Wardrobe roles. The initial preview uses P1=P2=P3=0.
4. Compare the left pane (unmodified production ADS) with the right pane (experimental contour). Both cameras are linked. Skin only is enabled initially; disable it to inspect clothing and accessories. Use Front/Back/Side/Perspective and Wireframe as needed.
5. Change the three sliders under Hips, then click **Preview (no buffer writes)**. The original ADS baseline is cached in memory for the same ordinary configuration; moving only P1/P2/P3 reuses it. Changes to ordinary controls regenerate the ADS baseline. The calculation runs in a single worker thread; the Qt main thread updates the viewer.
6. Inspect the red measured contour, the blue polynomial target and the dashed gray baseline. Green endpoints are fixed; internal markers are the measured points. Review the effective sliders and status. The requested settings may be jointly reduced if the exact request is incompatible with the curve constraints. No correction is hidden: requested and effective values are both logged.
7. To test in game, close the game, then click **Apply to mod** and confirm. This writes the exact last valid preview pair using the existing `morphology.experimental_apply.write_buffers` transaction. It will not recompute the profile. The action is blocked after settings changes, during computation, after stale/invalid previews, or if the source buffers/INI/settings changed outside the experiment. Original backups are preserved. **Restore original** is available for explicit recovery. The main viewer refreshes on experiment close through the existing applied marker.
8. `Open results` opens `experiment_results/96_upper_hip_<timestamp>/`, containing a JSON and contour CSV per preview. `Screenshot` saves the comparison. The console identifies the experiment with `[96]` and `===== EXPERIMENT 96 - ADS UPPER HIP 3-POINT CONSTRAINED PROFILE COMPLETED =====` on successful close; the existing runner reports Finished/Error and exit code.

### GUI controls

All ADS basic controls remain available: Base shape, Glutes, Hips X/Y, Thighs X/Y, Calves, Belly and advanced Belly parameters. ADS-relevant advanced settings (directional expansion, arm protection, clothing adaptation, inner fill, groin fold, thigh rounding, shading, deformation field, Taubin smoothing, final regularization) are copied and editable. Bounce retains the launch value and is read-only because only Normal is implemented. Legacy-only coupled/relative hip options retain their launch values but are not editable/applicable in this ADS-only experiment. Other launch settings, Wardrobe and landmarks are retained. Changes in the experiment do not save production settings or create production morphology history records.

New Hips controls, independent of Hips X/Y:

| Control | Normalized location | Range |
|---|---:|---:|
| P1 | 25% from waist toward groin | -100 to +100% |
| P2 | 50% | -100 to +100% |
| P3 | 75% | -100 to +100% |

Zero leaves the ADS value of that point. Positive values request a fraction of the remaining distance to the fixed groin width; negative values request a fraction of the distance toward the waist width. The bilateral controls share the same normalized percentage, but each side is measured independently. This preserves the original asymmetry. There are no fixed anatomical widths in cm. `Reset P1/P2/P3` restores ADS. Initially the maximum anchor is the **measured contour at the production anatomical crotch landmark**, not a separately detected global maximum. If a mod already reaches its maximum above the groin or has a nonmonotonic upper baseline, the constrained refinement can be unavailable or limited. Any greater width below the groin is preserved, allowing existing thigh dominance.

## Numerical design

Let `t=(waist_z-z)/(waist_z-groin_z)`. At 201 heights, intersect active anatomical Skin triangles with horizontal planes, excluding arms using production arm influence. Reference the same production bone-derived center X used by ADS. Sample positive and negative halfwidths separately.

Fit a **single degree-18 Bernstein polynomial** for each side (not four separately joined splines). The fit interpolates all five measured nodes. The Bernstein coefficients are constrained so the first derivative is nonnegative and the second derivative has at most one convex-to-concave sign transition. The regularized objective minimizes fit error and integrated squared third derivative in the normalized anatomical frame. This is stricter than merely requiring C2: it limits the shoulder/secondary bulge failure mode. The first and last three coefficients of the target remain identical to those of the fitted ADS reference; the added correction therefore has zero value, slope and curvature at both anchors. A global linear feasibility check precedes constrained minimization. If the request is infeasible, find a conservative common scale in [0,1] along the requested direction, for both sides and all three controls. This is not claimed to be the global maximum feasible scale. Very small feasible scales are rejected, rather than returning a misleading result. The graph and reports show actual measured values rather than only the ideal polynomial.

### Transfer to geometry

Compute the correction `delta(t) = target_polynomial(t) - reference_polynomial(t)`. Apply a bilateral lateral scale to the already generated final ADS positions relative to the central bone axis, multiplied by the existing arm/frozen/seam mobility. Use the same field on effective Skin and Clothing, including alternative geometry where eligible. Only X changes; Y/Z and all vertices outside the waist–groin interval remain exactly equal to the ADS baseline. The correction is added after normal production morphology/regularization to isolate the experiment, not integrated into the production field yet. For zero controls the entire Position/Vector pair is copied directly, bypassing correction and shading. For nonzero controls, existing `belly_vectors` transports the baseline frames under Adaptive/Geometric shading; Original leaves vectors unchanged as explicitly selected. Legacy shading is not supported for a nonzero experimental correction.

### Validation before Apply

- A single smooth feasible polynomial, exact effective nodes in the fit, nonnegative derivative and at most one curvature sign transition.
- Zero controls return the ADS buffer pair bit-exactly.
- Protected/out-of-band vertices and Y/Z are unchanged.
- Remeasure the actual triangulated Skin contour; node error and anchor drift must not exceed 0.5% of the smaller waist-to-groin width range. Minor triangle-interpolation and float32 discrepancies are measured, not claimed to be exact zero at arbitrary slicing planes. Actual backtracking cannot exceed the same tolerance. Actual profile deviation from the smooth target is compared against a tolerance proportional to the baseline fitting residual and anatomical width range.
- Check physical draws for newly collapsed triangles, reversed normals relative to baseline, edge stretch above 3x or compression below 0.2x. These thresholds are experimental safety proxies, not a proof of a non-self-intersecting mesh. A failed safety check still permits inspection in Preview but disables Apply.
- Source signature and original/current buffer digests are checked before explicit writes. The existing writer stages both buffers and rolls back on a write error. No production cache publication occurs in the experimental refinement.

## Internal validation, 2026-12-04

The helper passed Python syntax compilation and the headless numerical regression (`python experiments/_hip96_selftest.py`) using six cases on a tessellated synthetic shell. The test checks exact zero, endpoint/derivative constraints, monotonicity, curvature sign changes, measured point accuracy, protected height endpoints, unchanged Y/Z, and triangle proxies.

A separate numerical test used the actual `Position.buf` and `Index.buf` extracted from the supplied Hsin RAR. The Component 7 Body draw was selected using its INI range (250764 indices starting at 229272). For this **internal diagnostic only**, arm bones were excluded using the visible centroid grouping of that particular archived mesh, not a hardcoded ID rule in the experiment. The production integration instead uses the existing arm evidence from ADS. The internal test used the reported waist Z=109.1 and crotch Z=84.8 and X=0 as the reference. It processed 42,852 arm-excluded body triangles; no full production engine was run on this archive. The supplied current geometry was used directly as the ADS baseline.

Measured +X halfwidths (cm) at waist, P1, P2, P3, groin: **7.769, 11.422, 17.604, 21.758, 23.910**. Negative side measured independently: 7.766, 11.429, 17.665, 21.876, 24.032.

| Requested P1/P2/P3 | Common feasible scale | Measured +X P1/P2/P3 (cm) | Max bilateral point error (cm) | Body normal reversals / collapses | Max edge stretch |
|---|---:|---|---:|---:|---:|
| 0 / 0 / 0 | 100% | 11.422 / 17.604 / 21.758 | 0.0000 | 0 / 0 | 1.000 |
| +25 / +40 / +20 | 100% | 14.531 / 20.127 / 22.190 | 0.0123 | 0 / 0 | 1.469 |
| +40 / +40 / +40 | 47.07% | 13.762 / 18.794 / 22.163 | 0.0110 | 0 / 0 | 1.361 |
| +80 / +10 / +80 | 10.11% | 12.425 / 17.671 / 21.931 | 0.0062 | 0 / 0 | 1.155 |
| -20 / -20 / -20 | 24.37% | 11.245 / 17.125 / 21.077 | 0.0035 | 0 / 0 | 1.070 |
| 0 / +60 / 0 | 27.98% | 11.429 / 18.658 / 21.759 | 0.0070 | 0 / 0 | 1.191 |
| +60 / 0 / 0 | 18.16% | 12.775 / 17.608 / 21.757 | 0.0081 | 0 / 0 | 1.217 |
| 0 / 0 / +60 | 33.20% | 11.420 / 17.607 / 22.186 | 0.0031 | 0 / 0 | 1.106 |

For the full +25/+40/+20 request, the measured +X endpoints changed from 7.769 / 23.910 to approximately 7.771 / 23.911 cm (triangle-plane interpolation), while all out-of-band vertices were intended to remain bit-exact. The numerical fit, transfer, contour measurement and body triangle checks took approximately 0.08 s in this environment, excluding production baseline generation, full-draw safety, shading and rendering. Do not treat this as a promised Windows runtime.

The strict one-inflection rule and fixed endpoint derivatives can substantially limit isolated or aggressive point movements. The table makes this explicit. This first experiment prioritizes a smooth profile; after visual evaluation, consider adaptive ranges per point or a relaxed globally constrained spline rather than increasing arbitrary limits. No mod-specific tuning is included in runtime.

## Pending real-environment validation

This environment does not contain PySide6/PyVistaQt or the full repository runtime, so the interactive dialog and actual transactional Apply were not executed here. The Python modules compile, the numerical helper was exercised on real archived geometry and the synthetic self-test passed, and the workspace registration was verified against the original Git blob. This is an experimental candidate, not production approval. Test Hsin first with P1=25/P2=40/P3=20; then reset to zero, try negative and isolated point values, inspect the exact affected region from front and side, clothing, wireframe, and in-game animation. Repeat on a thin mod and a fragmented-body mod. Examine JSON/CSV results if the effective request is limited or Apply is blocked. Do not integrate into ADS production until these results support it.
