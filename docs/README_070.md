# Patch 070 — Selective Island Recovery

Base: `virtual_subparts.py` from sshazoxt/Wuwa-Thicc-Tool (the unchanged
repository file was checked byte-for-byte via its length and FNV-1a fingerprint,
19890 bytes / 857966723). Apply after 068 and 069. No changes to `fusion.py`,
`anatomical_reconstruction.py`, the detection weights, persistent cache contract,
INI files or mesh buffers. The application VERSION remains unchanged.

## Purpose

Parent-level ARF can reject a mixed draw because its welded dominant fraction
is low even when one island is valid anatomy. Patch 070 is a second-stage
fallback after ARF and the original 048B virtual-subpart recognition. It uses
the already calculated 048B partition and independent leaf policies. It does
not change the original ARF verdict or automatically promote the whole parent.

## Implementation and limits

* No new profiles or graphs when effective Skin already covers the pelvis and
  waist (same Z-band definition as ARF), or when no eligible mixed parent
  exists. This first stage focuses on a missing central body; it does not
  implement a general recovery of all isolated anatomical regions.
* Only active, unsplit, non-frozen Clothing parents with more than one island
  are eligible; explicit saved parent roles, saved anatomy and saved island
  policies are protected. Force Analyze with Automatic Proposal uses the
  existing application's behavior of clearing manual roles in its private
  proposal; saved configuration is not directly modified by this patch.
* Use the known face maximum and active body floor; filter with bilateral
  coverage of the missing region and continuity with existing Skin. Require
  seam proximity on both sides and shared active global bone influences.
  Body naming precedence from 069 is preserved. Naming does not prove Skin.
* Reuse production landmark measurement, torso closed-contour profile,
  narrowing and hard-edge evidence (Surface classifier, without its global
  pair scan). A candidate must restore coverage, yield valid trial landmarks,
  and be a unique `skin candidate`. At most four expensive central trials;
  ambiguous candidates do not trigger automatic selection. The new geometric
  and seam limits are conservative, provisional heuristics, not calibrated
  material probabilities.
* After a central recovery, optionally test one unambiguous bilateral arm
  pair from another mixed parent. Cheap spatial and bone-influence filters
  precede at most two combined skeleton graphs (baseline and trial). Both
  arms must provide their own regional weight and restore or extend arm
  branches without losing existing coverage. Recovered arm islands are
  Clothing + Anatomy (and protected as virtual arms), not automatically Skin.
* Cross-parent recovery is disabled for local or unknown bone namespaces.
  No cross-draw local bone ID merge. Exceptions retain the old plan, and
  optional arm failures retain a verified central proposal.
* Leaf identities, original triangle ranges, partition ordering, and
  role/anatomy policy schema are unchanged. Other islands keep Clothing.
  This fallback uses the existing 048B partition, not a presumed equivalent
  Weighted Detector partition. No extra global weld pass.

## Console

`[070] Selective recovery: missing central regions: ...`

`[070] Core trial: ... | island=... | seam=... | surface=...`

`[070] Accepted islands: ...`

`[Patch 070] Selective Island Recovery completed | {'parents': ..., 'islands': ...,
'geometry': ..., 'bone_seam': ..., 'surface': ..., 'arm_geometry': ...,
'arm_pairs': ..., 'graphs': ..., 'accepted': ...} | ...s`

Zero counters indicate no extra expensive work. A missing accepted-islands
message means no candidate passed the new recovery stage. Parent Weighted
Detection can still show unresolved because its original score is unchanged.
Check the effective leaf roles and the final anatomy warnings.

## Validation

Eleven synthetic tests passed locally, covering the actual 048B partition,
triangle preservation, manual protection, successful-coverage early exit,
local namespace exclusion, bone seam rejection, unresolved Surface,
ambiguous candidates, optional arm failure and anatomy-only leaf application.
Surface/graph outcomes and ARF coverage are mocked or reproduced in these
unit fixtures; they are not real-mod integration tests. Python 3.10 syntax
compatibility was checked. Real Aemeath recognition and timing remain to be
measured. The new heuristic may reject valid islands that do not satisfy
its seam or Surface criteria; no guarantee of recovery is made.

Test command from repository root:

    python -m unittest discover -s tests -p test_island_recovery_070.py

Close Thicc Tool before copying the files. Use Force Analyze / Automatic
Proposal to test the new fallback, and review proposed islands before accepting.
Previously accepted compatible cache entries remain usable under patch 067.
