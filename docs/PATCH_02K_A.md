# 02K-A — Explicit Disabled INI Includes

Base: 02J-I-H (including F/F1/G/G1). Extract over the project root with Thicc Tool closed. No cache deletion, mod edits, commit or push.

## Scope

In `wwmi_body_discovery.sections`, distinguish disabled entry points from explicitly requested dependencies. An enabled INI filename may use a direct `include = ...` to load a disabled `.ini` filename (case-insensitive). The included file retains its source path and is recorded in the existing `source_files` / `included_files` dependency lists. The enabled entry INI remains the body owner. Automatic enumeration, recursive includes and disabled directories within the mod root remain excluded. A disabled parent cannot directly include another disabled filename. Existing cycle and duplicate section validation remains unchanged. The rule concerns only the discovery parser; no changes to standalone legacy readers, lightweight Mod Library admission, format normalization, binding interpretation, cache UID policy, GUI or numerical engines.

## Evidence

Reconstructed the supplied E project with F, F1, G, G1 and H applied. Extracted the supplied Hsin Master slave archive's INI and geometry buffer files (111 files, no extraction errors). Before the change, discovery returned 0 bodies and three entry-point issues. After the change, it returned Normal (8 hooks, 440 draws) and Transform (9 hooks, 439 draws). Both explicitly included runtime INIs are present in source dependencies. Neither candidate is geometry-ready: Normal has 200 ambiguous bindings, 130 unsupported layouts and 110 unresolved draws; Transform has 200, 130 and 109 respectively. The common root mod.ini is still reported as lacking supported component hooks. No format, binding or native-draw issue is bypassed. No analysis or deformation of the real mod was attempted.

## Verification

`python -m pytest -q tests/test_explicit_disabled_include_02ka.py tests/test_body_discovery_02c.py tests/test_mod_library_sources.py tests/test_body_input_02da.py tests/test_architecture_02ji_g1.py`: 22 passed in 6.17 s in Linux. New tests cover explicit mixed-case filename and directive with quoted Windows-style separator, valid geometry and dependency provenance, recursive exclusion, disabled-parent exclusion, disabled directory and commented directive exclusion. The entire suite and Windows GUI were not tested. Syntax of the changed Python files was checked against Python 3.10 grammar. Only the discovery module is modified in production. Existing prepared data continues to be subject to existing validation. This patch is the first narrow compatibility change, not support for all structures in the supplied mod.
