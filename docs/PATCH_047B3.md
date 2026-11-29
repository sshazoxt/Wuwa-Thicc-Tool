# 047B3 — Full Body Whole-Component Parent Guard

Base: 047B2. Replace `thicc_tool/anatomical_reconstruction.py` with the supplied complete file. Run Force Analyze after copying.

The offline Full Body interpreter now treats a single outer IF containing every uncommented DrawIndexed in a TextureOverrideComponent as active, regardless of predicate value, variable origin, or Key bindings. It does not bypass outer IF/ELIF/ELSE alternatives, multiple independent parent blocks, or blocks with a draw outside. Nested conditions and commented draws remain unchanged. This intentionally previews even a component disabled by its sole outer switch. External state is not written or simulated in the original INI.

ARF recovery logic from 047B2 is unchanged. Surface and skeletal detection are unchanged. Indirect draws through CommandLists are not covered by this structural filter.

Validation: supplied Hsin 1.ini, with metadata derived from its Draw comments and commented draw visibility: 19 total, 16 active, 3 inactive, 0 uncertain. Five synthetic structural cases passed (key-bound false parent, nested alternatives, outside draw, multiple parent blocks, parent alternatives, unguarded draw; first case combines two conditions). Python compilation passed. Real GUI integration not executed.
