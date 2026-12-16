# 02K-B — Universal DXGI Format Normalization

Base: 02K-A over 02J-I-H. Extract the incremental ZIP over the project root with Thicc Tool closed. Keep existing caches, backups and history. No mod INI edits required.

## Scope

The input boundary now treats the optional `DXGI_FORMAT_` prefix and letter case as spelling differences for already supported layouts. `wwmi_draw_resources.normalize_dxgi_format` is shared by index validation and `wwmi_geometry.load`, including direct and inherited TEXCOORD layouts. `wwmi_multibuffer._INDEX` accepts the optional prefix in the preliminary index resource predicate. The original resource declarations are retained in reports; the existing authored dependency signatures, UID algorithm, cache schema and validity rules are unchanged. Editing an authored format spelling can still alter an existing dependency signature; this patch does not migrate or redefine cache keys. The existing source inventory tracks changes to the input reader, so morphology engine compatibility hashes can change without changing numerical formulas. No force reanalysis is introduced.

Supported layouts remain R16_UINT/R32_UINT for index streams and R16G16_FLOAT/R32G32_FLOAT for supported TEXCOORD streams. Unknown formats are not treated as a supported layout. Real conflicting declarations, bad range/vertex references and unresolved conditional bindings still fail. Viewer already removes the optional prefix in its own texture reader. No changes to downstream contracts, engines, GUI, export, cache managers, extension filters, native draws, palette resolution, INI include behavior, or existing supported monobuffer readers. This is spelling compatibility, not a new numerical format implementation.

## Real-mod evidence

Reconstructed the uploaded E project plus F, F1, G, G1, H and 02K-A. Compared all files in the original archive and overlays against the current tree: only the three intended production files differ. Ran discovery with full index validation on the supplied Hsin Master slave archive extracted for diagnostics (textures omitted by user). Results:

| Body | Valid before/after | Unsupported layout before/after | Ambiguous before/after | Unresolved before/after |
|---|---:|---:|---:|---:|
| Normal | 0 / 130 | 130 / 0 | 200 / 200 | 110 / 110 |
| Transform | 0 / 130 | 130 / 0 | 200 / 200 | 109 / 109 |

After-change discovery took 1.213 s locally (single observation, not a benchmark). Canonical load for both bodies still correctly raises `Unresolved or invalid DrawIndexed resource bindings`; no real-mod Detection or Morphology run was attempted. Root control INI still reports no supported component hooks. Remaining work includes geometry dependency identification independent of extension (02K-C), conditional bindings, native draws and palettes. Complex parser changes require experiments first.

## Automated verification

`python -m pytest -q tests/test_dxgi_formats_02kb.py tests/test_explicit_disabled_include_02ka.py tests/test_body_discovery_02c.py tests/test_semantic_resources_02b.py tests/test_body_input_02da.py tests/test_architecture_02ji_g.py tests/test_architecture_02ji_g1.py tests/test_architecture_02ji_h.py`

50 passed, 10 subtests passed in 31.09 s (Linux). 15 new parametrized cases include all four index/UV width combinations, byte-identical numeric geometry with short and long names, mixed aliases, genuine conflicting index layouts, inherited UV layout, unsupported formats, index range and vertex validation, and index-only nonstandard candidate detection. Python 3.10 grammar validation passed for all changed/new Python files (not execution under Windows Python 3.10). Full suite and Windows GUI not run. No commit or push.
