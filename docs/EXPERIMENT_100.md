# Experiment 100 — Shared Draw Texture Inventory

Select the source mod in Experiment Director, refresh the list, and use
Run selected. The experiment reads the original INI and texture declarations
through THICC_EXPERIMENT_SOURCE_MOD because private snapshots omit textures
and nested resources. The CLI also accepts original INI paths and --output.
Results are written separately from the source mod and production cache.

A uses existing viewer metadata. B passes validated draws from the WWMI resource
analyzer to the same production texture resolver. Draws are matched by source
file, line and component. Repeated calls are counted separately, but texture
lookup retains the existing file-and-line binding rules. This experiment does
not evaluate runtime shaders or render textures.

Across eleven INIs, the Sanhua test recovered a draw at mod.ini:306 in
customshadertransparency1 (26 to 27); its texture remained ambiguous. Existing
assignments matched between A and B. ZaniTop declared no local image resource
and had 28 no_local results. A separate experiment worker run reproduced the
Sanhua result.
