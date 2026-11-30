# 049J — Optimization & Regression Testing

Requires 049A–049I. Close Thicc Tool, extract into the repository root, replace the three scripts. Keep cache/ and .orig files. No schema migration and no changes to detector, anatomy, ADS, Legacy or postprocessing formulas. This is the last planned implementation patch, not a certification of all 14 mods.

## Optimizations and integrity
- Manage Buffers hashes source geometry once for the listing, with a second content verification before returning; engine keys are resolved once per engine. Every individual generation is still verified. Applying or previewing still checks dependencies independently.
- A normal HIT reads each cached Position/Vector payload once and verifies those exact bytes; removes redundant streaming hash pass. Length/layout, metadata identity, SHA-256, finiteness, original-pair protection and rollback are retained. Reject symlinked generation directories or buffer repository.
- If an explicit generation produces byte-identical output for the same computational key after a GUI-only update, retain the original generation and provenance rather than duplicate its data. Distinct computational versions and output bytes remain separate; existing historical entries are not consolidated or deleted.
- Manage Buffers reports actual Position/Vector bytes in referenced and unreferenced generation folders, missing folders and symlink entries. This is mod-wide and does not count original/context/cache.json or staging files. It is read-only accounting, never automatic cleanup; user-directed Delete Selected is unchanged.
- Historical analysis output is framed in the GUI, so old MISS/elapsed messages are distinguishable from current work. Raw stored analysis output remains intact.
- Performance logging adds coarse wall-clock stages: cached lookup/verification/operation (includes preceding settings work and any historical selection time), pre-worker, worker launch/compute/poll, result adoption/storage, existing Viewer time and TOTAL end-to-end. These are GUI wall-clock stages, not a profiler of individual mathematical fields. History selection time can include user confirmation. No claim that cold MISS has reached 2 seconds.
- Modified scripts are already categorized as UI_ONLY by the 049B source manager. Verified in the available repository subset that only application_hash changes; detector, analysis and engine keys stay identical.

## Regression results (local Linux environment)
Actual source geometry and INI from three uploaded archives: Melodic-Suoming 149,983 vertices, archive 20261130-010308 422,324 vertices, archive 20261130-010345 97,190 vertices. Generated output is controlled synthetic deformation, using real storage/verification/copy functions and simulated engine versions. Both engine identities tested, not full mathematical ADS/Legacy execution.

| Vertices | Cached Preview | Cached Apply | Identical installed Apply |
|---:|---:|---:|---:|
| 149983 | 0.031 s | 0.097 s | 0.034 s |
| 422324 | 0.053 s | 0.330 s | 0.077 s |
| 97190 | 0.014 s | 0.075 s | 0.020 s |

Single local measurements of reuse only, excluding GUI/Viewer and initial dependency construction. Not Windows benchmarks. In a single controlled 12-configuration listing of Melodic, source buffer hashes fell from 60 to 10 (INI also hashed twice instead of 12 times); inventory took 0.121 -> 0.043 s, identical classification/Applied flags. Do not extrapolate to total Preview/Apply.

PASS: previous 049C unified migration, conflicts, complete analysis cache replay, Force proposal accept/reject and stale proposal rejection, concurrent section writes and private snapshot isolation; 049D real Melodic 49-island context roundtrip with controlled regional weights, landmarks/axes/triangles, corruption and context invalidation; 049F generation integrity, history/dedup, 049G rollback on second replacement failure, repeated Apply skip, actual GUI HIT callback mocked without Qt; 049I exact current/historical UID, cancellation, installed hashes, deletion preserving installed/original files. New tests: same-size corruption, one-read HIT, UI-only dedup/provenance, disk accounting, symlink block, all possible chunk boundaries for analysis replay framing. All cumulative patch scripts compile.

## Windows release gate — pending
The complete repository and all 14 mods are not available here; native PySide6/VTK GUI, actual ADS/Legacy output checksum comparison versus 048B, all 14 models and visual Melodic thigh seam regression remain pending. Do not mark these as passed. Use the following checklist for Rover, Danjin, Hiyuki, Hsin, Mornye, Yangyang, Melodic-Suoming, Lynae, Carlotta, Suoming original, Suoming mod test, Crimson, Lucy and Aemeath:

1. Analyze twice. Confirm cold/forced and FULL HIT have identical Wardrobe, roles, Anatomy, Measurements, subpart IDs, and recorded console contents. Do not accept a forced proposal unless intended. Confirm a rejected proposal preserves previous results.
2. For each engine, use a new explicit configuration and Preview; compare generated Position/Vector hashes with an independent cold 048B result using identical roles, options, parameters and original geometry. Preview must not alter the mod. Check visible seam/side bumps and garments, not only diagnostics. Use isolated mod copies for comparisons.
3. Repeat Preview and Apply, then Apply again. Confirm HIT, no worker, exact generated hashes, repeated write skipped; capture TOTAL end-to-end. Return sliders to saved values and confirm HIT. Use a different configuration and verify MISS if not previously stored.
4. Verify Configuration History and Manage Buffers, including older exact UID selection, multiple generations, rename/favorite, Applied, cancellation, corruption refusal, and manual deletion preserving mod buffers. Restart GUI and repeat HIT. Restore originals via existing independent Restore path. Do not remove protected backups.
5. Change a source or anatomy in a disposable copy, verify invalidation. Verify new engine version prompts the historical selector only if applicable. Use a copied cache for failure injection, never corrupt production originals.

Known real Windows baseline from user 049G log: four HIT operations 0.609–0.656 s and one new configuration 6.391 s, Melodic only. 049J has not yet been measured on Windows. If new configurations remain slow, profile the worker's internal stages separately before optimizing deformation mathematics.
