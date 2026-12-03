062 — Atomic Analysis Context Publication
Requires validated patches 056–061. Replace only included files.
Analyze/Force Preserve: stage a validated production NPZ, commit its reference and
full analysis together. Force Automatic: transfer only staged record metadata in
proposal, commit settings, full analysis and NPZ reference in one index replacement
on acceptance. Rejected proposals do not alter the active settings/context.
NPZ files are content-addressed; the previous referenced file is removed only after
successful publication. Rejected/unreferenced stage files may remain on disk.
Experimental cache behavior remains unchanged. Legacy and ADS deformation unchanged.
Experiment 91 uses a second disposable model and temporary production-style cache;
no original mod or production cache writes. Four unit tests with synthetic geometry
and disk-backed storage. Real WWMI experiment must be run on the user's system.
