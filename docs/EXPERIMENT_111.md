# Experiment 111 — Recursive Buffer Discovery

Base: supplied `Wuwa-Thicc-Tool-codex-review (5).zip`, VERSION 2.2.14, notes through 02K-E3. This is the first Buffer First experiment. It adds only experiment code, tests and this note. No production file or existing experiment is changed. It does not replace discovery or E2/E3.

## Run on Windows

1. Extract the incremental ZIP into the project root (the directory containing AGENTS.md, experiments and thicc_tool).
2. Launch Thicc Tool; open **Experiments**, press **Refresh** and **Uncheck all**. Check only `111_recursive_buffer_discovery.py`.
3. Use **Run automated → Library mods…** and select representative models: a standard mod, multibuffer, multibody (e.g. HSin Normal/UL if available) and Master slave. Prefer two per family if available. The Director's existing `source_only=True`, `batch=True`, `writes=False`, `parameter_source='protocol'` route does not require pre-Analyze. No declarative analysis policy is attached. For a mod not listed in Library, use Current mod or direct CLI. Do not Force Analyze or clear caches merely to run this test.
4. Use **Open results** and return the entire run folder, including per-model reports, console and run/summary metadata. Include failures. The expected terminal message on success is `[Experiment 111 - Recursive Buffer Discovery] completed.` The Director also reports subprocess status. Each model is independent.

CLI alternative from project root (no Qt, only NumPy and Python standard library):

```bat
py -3.10 experiments\111_recursive_buffer_discovery.py "C:\path\to\mod" --output "C:\path\to\new-results"
```

The script creates `111_recursive_buffer_discovery` beneath the output directory; it refuses an existing result folder or any output inside the mod. If no output is supplied, it uses a timestamped folder under the project's experiment_results, outside the source. CLI arguments take precedence over Director environment variables. The Director is reused without modifications; no separate runner has been added.

## Design and limits

- The experimental helper has no INI parser or engine imports. Files named `.ini` are enumerated by metadata only; their contents are not opened. No body discovery, anatomy, UID generation or cache access. Folder names like Normal and Transform are not body IDs.
- Recursively inventories regular files and records exclusions with reasons. It refuses links/junctions/reparse points (even internal), nonregular files and repeated directory identities; does not descend into exact operational directory names `cache`, `__pycache__`, `experiment_results`, `_results`, `temp`, `tmp`, `.git`. The counts exclude descendants of these pruned subtrees. Known media, archives, text/scripts and temporary suffixes are excluded by filename policy; recognizable media/container magic excludes disguised files. This is a provisional policy, not proof that no mod can store a buffer with such a name. Unrecognized extensions and extensionless files are inspected. No walk of the surrounding WWMI install. This is not a hardened sandbox against concurrent malicious filesystem replacement; run on a stable local mod.
- Current files and `.orig` backups are separate records, not additional meshes. Backup pairing uses exact sibling path, compares size and records hashes, but does not verify layout or mix Current/Original evidence. Orphan backups remain visible. Identical hashes on two paths do not imply a shared writable destination. Filesystem identity is diagnostic only (device/inode may be unavailable on some filesystems).
- Samples of up to 147,503 bytes per file (three aligned 48 KiB windows plus alignment remainder); small files are inspected entirely. The exact byte ranges are reported. Candidate types follow the existing layouts in `wwmi_geometry.py`, `wwmi_geometry_inventory.py`, `wwmi_canonical.py`, `wwmi_draw_uv.py`: float32 XYZ, index R16/R32, signed byte Vector stride 8, packed Blend stride 8/16, UV float16/float32 pairs, and remap/palette hypotheses. Color stride 4 is an exploratory hypothesis. Other interleaved/custom layouts and arbitrary offsets are not inferred. Sample metrics include finite/nonzero/subnormal fractions, axis spans, index ranges/zero fractions, weight sums and palette shape clues. These are not complete stream validation, not anatomy measurements and not a classifier trained on character names.
- `supported_candidate` means exactly one named layout candidate also has consistent sample evidence (not a confirmed type). `ambiguous` retains alternative layouts or insufficient evidence; even Index with a conventional name remains ambiguous until the vertex space/width is verified. `unidentified` includes empty or unsupported size/layout; `excluded`, `backup` and `error` retain their reasons. File names and extension `.ib` provide only hints. All compatible alternatives are retained, including size-only or sample-contradicted interpretations; no automatic selection, pairing, mesh, island or bone mapping. `confirmed_semantic_layouts` is deliberately zero. Float degeneracy/subnormals are evidence, not a universal rejection of a resource. An index range alone does not establish correct association. Missing layouts and false hints are expected to inform 112, not to force a result.
- Every inspected binary and eligible backup receives two full SHA-256 reads, compared with file metadata before/after; other enumerated entries receive metadata-only checks, not content verification. Excluded subtree contents are not checked. Verification failures or scan/read errors produce reports and nonzero exit. No source files are written. The second hash pass is intentionally conservative and separately timed together with the final rescan. Sample bytes and hash bytes are different measures; file count is not mesh count. `tracemalloc` reports peak traced allocations during discovery, not process RSS. This instrumented time is not a production benchmark; OS disk-cache state is not controlled. No Windows UI latency claim.

## Reports

- `111_summary.json`: counts by status/layout, exclusion reasons, source verification, changed paths/errors, sample policy, elapsed times and traced allocation peak. Layout counts include competing hypotheses, not unique geometry.
- `111_resources.json`: one record per enumerated entry, relative path, file size, name/family hints, alternative layouts and evidence, sample ranges, digest and backup metadata. Includes directories/links and exclusion reasons; no writable mapping. Layout hypothesis `records_if_whole_stream` assumes zero offset and whole resource only for diagnostics.
- `111_resources.csv`: compact review of the same inventory. Director output also contains its normal logs and run metadata.

## Actual verification of this delivery

Environment: Linux, Python 3.13.5, NumPy 2.3.5; project target Python 3.10 grammar checked with AST (not a Python 3.10 runtime test). No real mod archive, Qt or Windows test supplied for this run. Nine new pytest cases pass, including three synthetic families, identical buffer evidence with missing/valid/corrupt INI, no parser import in Director invocation subprocess, ambiguity, invalid floats, full-hash/sample boundaries, links and backups, mutation detection and output containment. Three small synthetic fixture runs through the actual `experiment_runner.invocation` subprocess also completed (not a Qt Library batch).

Focused comparison (same 12 existing test files on clean ZIP vs. patched tree, plus new 111 tests): clean base 110 passed, 15 failed, 111 subtests passed; patched 119 passed, 15 failed, 112 subtests passed. Identical failure identities: 13 metadata subtests for scripts 85–92, 98–99, ini_resolver075, multibuffer075 and multibuffer076; two private-snapshot protocol tests (`test_missing_baseline_not_created_by_temporary_override`, `test_private_configuration_restored_on_error_and_next_script`). Existing failures not altered. Full suite not run. No production compatibility certification. Real mod measurements and actual Windows Director execution remain pending.

Run focused new tests: `python -m pytest -q tests/test_recursive_buffer_discovery_111.py`.

Synthetic fixture execution results (tiny inputs; not representative performance):

| Fixture | Files | Supported candidates | Ambiguous | SHA256 verified | Seconds | Peak traced bytes |
|---|---:|---:|---:|---:|---:|---:|
| standard | 5 | 1 | 3 | 4 | 0.0093 | 1084266 |
| multibuffer | 9 | 2 | 6 | 8 | 0.0158 | 1113998 |
| multibody | 17 | 4 | 12 | 16 | 0.0341 | 1185347 |

## Next gate

Review results from the real standard, multibuffer, multibody and Master slave models before designing experiment 112 (Physical Mesh Association & Island Inventory). Determine missing candidate files, misleading names, formats, grouping hints, ambiguous widths, sampling cost and memory. No experimental heuristic is approved for production. Do not alter Morphology, source identity, context 067, cache semantics or existing validation. No commit/push.
