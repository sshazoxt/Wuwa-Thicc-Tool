# 048B — Selective Virtual Subparts & Unilateral Recovery

Requires 048 and 048A. Copy the included files into the project root. No mod buffers or INI files are changed by installing this patch.

## Changes

- Keep 048A single/composite anchor and all existing geometric thresholds.
- Keep exact welded island membership, ordering and persistent identities. Group faces by a stable sort instead of scanning all triangles for every island.
- Automatic detailed recognition now skips single-island draws and multi-island draws whose bounds cannot contain a candidate arm or foot. Within eligible draws, spatial proximity and distance quantiles are evaluated only for islands satisfying the necessary geometry tests. No material-score veto: garment parents can contain missing limbs. `None` for distance indicates an unevaluated island.
- Use effective Skin/Anatomy after ARF for complementary coverage; do not include the candidate parent except for its confirmed central core. Keep local bone namespaces separate. Avoid duplicating the face in the unified graph.
- Confirm bilateral geometry before coverage checks; accept only the missing side when the other side is already covered. Unknown coverage still vetoes automatic intervention. Retain the prior conservative policy for trusted Skin with covered/rejected appendages.
- Keep all welded partitions for Wardrobe, including parents omitted from detailed automatic recognition. Existing 048 controls still permit manual editing. This is NOT lazy topology extraction or a cache-sharing change with Weighted Detection.
- Separate partition and recognition counters/timings in the console (`[048B]`). Existing cache engine-file fingerprint invalidates prior analysis snapshots.

## Validation

Local A/B using actual original Position/Index buffers and production parsing/measurement functions isolated from unavailable repository dependencies, with coverage decisions replayed from the 048A log:

| Mod | Islands examined A/B | Proximity queries B | Isolated time A/B (s) |
|---|---:|---:|---:|
| Melodic-Suoming | 151 / 120 | 6 | 0.914 / 0.686 |
| Suoming 锁暝 | 972 / 2 | 2 | 1.690 / 1.014 |
| Suoming mod test | 54 / 47 | 4 | 0.808 / 0.630 |

All partitions, triangle order within islands, IDs, and nine bootstrap landmarks match exactly. Melodic retains anatomy candidates 1–4, feet 3–4 as morphology references; Suoming 锁暝 retains the composite anchor without intervention. With recorded coverage, Suoming mod test now accepts island 1 only. No full fresh Stickman or full ADS/Legacy Apply run was performed. Timings are isolated measurements, not total application speed; a single A/B per mod, not a benchmark confidence interval.

Additional Melodic real-buffer checks with recorded missing-hand coverage simulated: exact physical face multiset, policy roundtrip, independent child role, and geometry in Current, Original, Comparison, Displacement and Preview. Python syntax and ZIP integrity checked. Qt/VTK GUI interaction and production worker execution not tested locally.

## Production check

Force Analyze the three Suoming mods; confirm four original Melodic islands and valid composite anchors. Verify whether `suoming mod test` obtains a valid left hand path with island 1, and inspect its actual garment/skin role in Wardrobe. Then repeat the existing library batch, including Mornye, Lynae, Yangyang and Lucy. Do not infer full deformation equivalence from the bootstrap test.
