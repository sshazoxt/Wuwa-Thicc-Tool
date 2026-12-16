# 02K-D2 — Per-Draw UV Resolution (experimental contract)

Incremental overlay on 02K-D1. This delivery **adds experiment 105, its isolated prototype, regression tests and documentation only**. No production file, formula, detector, GUI, cache/UID algorithm, or original mod is changed. The existing production `Prepare` still fails on Master slave. Do not treat this as a production resolution of the eight ambiguous draws or as an approval of its anatomical context. No commit/push.

## Why an experimental contract first

D1 proves the eight UV candidates are size-valid and distinct, but `wwmi_geometry.load` currently ties a single UV stream to a physical Position/Vector block. The canonical writers (`wwmi_body_input.export_body` and `wwmi_multibuffer.canonical_model`) publish one `TexCoord.buf`. `viewer3d.apply_view_textures` indexes that single UV array. Detection/Surface Classifier and Morphology do not read UV directly in this base. Extending the shared canonical/Viewer representation requires an integration and compatibility decision; do not substitute zeros, a default UV, or an extra physical geometry instance for the runtime alternatives. Do not modify the existing cache formats until the contract is validated.

## Experiment 105

Refresh the Experiments workspace, select `105_per_draw_uv_resolution.py`, select the source mod and **Run selected**. This is a `source_only` read-only diagnostic so no successful pre-analysis is required. CLI: with `thicc_tool` and `experiments` on PYTHONPATH, run `python experiments/105_per_draw_uv_resolution.py "path/to/mod" --output "outside/source"`. With no explicit output, the experiment uses the Director output directory if available or creates an experiment_results timestamped folder. Output is external to the mod. It ends with `[Experiment 105 - Per-Draw UV Resolution] completed.`

1. Run the actual D1 resource discovery and temporarily observe the existing correlated resolver in the isolated experiment process. Reuse the 104 non-UV proof, requiring exactly one non-UV tuple and all explicit UV candidates to be valid. Reject mixed/unknown non-UV tuples or invalid UV streams. This is geometry/UV evidence, not verification of runtime state or bone namespace.
2. Build a diagnostic copy containing validated geometry rows and the newly verified UV-only candidates. Preserve every pending/unreachable record in the evidence JSON. Remove UV bindings only in that diagnostic copy handed to the existing geometry loader; no production model or cache is produced. The loader validates original Position, Vector and index ranges and handles the existing canonical allocation. If draw identities change on this subset, the experiment stops rather than silently remapping them.
3. Store UV0 streams once per local physical file/layout in a compact experimental bank. Each draw records its canonical block offset, vertex count, index range and explicit resource-to-stream alternatives. Identical physical resources are stored once. No UV state is chosen; explicit alternative selection for coordinate inspection only. An implicit coordinate request is refused if distinct alternatives differ on the requested vertices. Missing UV is not an all-zero UV stream. Texture/Albedo state still requires separate resolution even if UVs happen to agree.
4. Round-trip the bank via JSON and NPZ (no pickle), checking stream hashes/shapes/finiteness and exact per-draw coordinate arrays. Verify the existing physical split restores the original Position/Vector bytes. The NPZ files are experimental evidence, not a proposed new production cache. Output: `105_summary.json`, per-body `evidence.json`, `uv_manifest.json`, `uv0_streams.npz`.

## Actual archive results (textures removed by user)

| Measurement | Normal | Transform |
|---|---:|---:|
| Original valid expanded draws | 645 | 645 |
| UV-only candidates / verified | 4 / 4 | 4 / 4 |
| Diagnostic canonical draws | 649 | 649 |
| Other pending draws | 110 | 109 |
| Certified unreachable | 8 | 8 |
| UV errors | 0 | 0 |
| Physical Position/Vector blocks before | 9 | 9 |
| Physical Position/Vector blocks after | 10 | 10 |
| Canonical vertices before | 2,135,824 | 2,133,467 |
| Canonical vertices after | 2,154,698 | 2,152,341 |
| Canonical indices after | 6,240,120 | 6,234,123 |
| Compact UV streams | 7 | 7 |
| UV draw records | 649 | 649 |
| Physical split files, exact original bytes | 17 | 17 |
| Referenced vertices with verified global bones | 0 / 1,215,799 | 0 / 1,213,442 |

The tenth block in both bodies is the actual previously excluded `Normal/Meshes/PromeiaHairPosition.buf` and `Normal/Meshes/PromeiaHairVector.buf` pair (18,874 vertices). The UV alternatives do not add extra physical geometry. Position/Vector files can be shared across different pairs; original-byte split does not prove a future deformation of those shared resources will be compatible. Both bodies have four runtime draws with two distinct valid UV streams; coordinate lookup without explicit selection was refused for all eight. Both still contain the original preparation error. No anatomy/Detection or deformation was executed on the incomplete model. Full production Viewer/Qt, texture binding, export and cache compatibility remain untested for this format; the archive does not contain textures.

Final local run: 12.356 s, not a benchmark. SHA-256 of all 126 extracted files unchanged; source UID unchanged, `b45f577216fdb00233c343c056515de6e88fa2f2cdc61a06141c179bc4ab3607`, identical to D1. All source files in the supplied archive are preserved.

## Automated regression

87 passed in the focused suite (7 new cases, plus D1/D/C/B/A, body discovery and texture resolver/viewer tests). New tests cover runtime alternatives without duplicated vertices/indices, separate known per-draw UVs sharing one range, invalid UV and mixed geometry bindings, corrupted serialized stream rejection, absent UV distinct from zero UV, and deduplicated physical UV aliases. No complete suite or Windows/Qt rendering was run. Python 3.10 syntax verified. The new tests are diagnostic and assert the production D1 rejection is unchanged.

## Next integration

Promote only after the experiment is validated: extend the existing canonical input contract to preserve explicit per-draw UV resources, ensure prepared input/copy/source dependency verification can represent those alternatives without another cache, and have Viewer resolve UVs by draw/physical vertex address, leaving texture rendering solid where runtime selection cannot be established. Keep one anatomical draw for UV-only alternatives and preserve physical geometry/output mapping. Do not make incomplete body preparation pass by omitting the 219 remaining rows; investigate native/replaced geometry in E, bone palettes in F, and full canonical integration in G. No special rules for Master slave.
