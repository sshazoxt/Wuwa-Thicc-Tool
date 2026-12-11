# 02J-A — shared physical geometry and responsive body output

Base: `8eab7a3c927aecda6d0525c1fe7db642e86fe5a1` (uploaded 02J repository).

## Scope
- No changes to detector, Wardrobe roles, anatomical contexts, ADS/Legacy formulas, INIs, or the physical installation/rollback implementation.
- Shared-resource reconciliation happens after the existing body-local production generations. Physical vertex identity is the resolved Position/Vector pair plus the original vertex index, never the coordinate, component label or local bone ID. DrawIndexed coverage comes from the verified canonical index buffer (including hidden alternatives).
- Exclusive resources keep the engine's exact output. On a shared resource, a vertex used by one body takes that body's output; an unreferenced vertex stays original. Jointly referenced identical proposals stay bit-exact. Different compatible displacement proposals use a symmetric equal-body mean; this is an explicit new reconciliation policy, not a body-owner preference. Directional vector proposals are normalized before merging; authored metadata is not averaged.
- Stationary-versus-moving proposals (above float32 precision), opposing displacement/direction, ambiguous Position/Vector pairing, conflicting original bytes or vector metadata and newly reversed/collapsed triangles remain errors. The final coordinated geometry is validated against each body's triangles before installation. These are conservative checks, not proof of visual anatomical quality, and do not guarantee resolution of every real-world shared-buffer conflict.
- Preview coordinates all accepted members of the group so its selected-body positions equal the subsequent Apply result if dependencies remain unchanged. When a sibling is not ready, Preview is explicitly provisional and Apply is still blocked. Existing per-body generation lookup and validation are reused; Apply does not rerun the engine for compatible session generations. Reconciliation and physical I/O remain separate. No new persistent cache format.
- CPU-heavy body output runs through the existing analysis worker executable, not the Qt process. Existing session results are passed through a private temporary IPC file and returned on success. Worker output streams to the existing console, with elapsed time and per-stage timings. Conflicting operations remain disabled until completion (no concurrent writes).

## Verification
- Body discovery, input, activation and output test suite: 23 tests passed.
- Morphology groups: 4 tests passed; canonical generation layout: 2 tests passed; universal body cache: 5 tests passed.
- Synthetic tests cover compatible overlap, order-independent Preview, exact matching installed positions, disjoint referenced vertices, actual generation-cache lookup (engine call mocked; Preview two bodies = two engine calls total, unchanged Apply = zero additional calls), conflicting output, incomplete group, unchanged independent resources, Restore and source changes.
- Python syntax checks and `git diff --check` passed.
- Test environment: Linux, synthetic buffers; no PySide6/VTK runtime or real HSin v1 buffers in the supplied archive. Windows GUI responsiveness and real-model deformation/shading quality remain to be validated. No claim of fixing the specific Scene8 conflict until tested with that mod.
