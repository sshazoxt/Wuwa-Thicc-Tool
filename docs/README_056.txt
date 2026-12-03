PATCH 056 — ANALYSIS OPTIONS & EXECUTION POLICY
Base: commit 560eeeb81eafbab538f9285ed654994e665bac96

Copy the ZIP folders into Wuwa-Thicc-Tool, replacing the three Python files.
Close Thicc Tool before copying and reopen afterwards.

Scope: scoped AnalysisOptions (production/research, debug, fast/full),
separate forced cache miss and automatic Wardrobe proposal; old GUI flags
keep their existing behavior. Research analysis requires a private snapshot.
Research cache keys differ from production keys. Cache schema and paths stay
unchanged; persistent experiment cache is a later patch. The existing detector
and deformation algorithms are unchanged, and diagnostic pruning is later.
No GUI behavior changes or context publication changes in 056.

API:
  diagnose(mod, te.run, te.find_ini, force=True, automatic_proposal=False,
           options=AnalysisOptions(analysis_profile='production'))
Legacy force=True still requests automatic proposal unless explicitly disabled.
Worker accepts --force --wardrobe preserve, --analysis-profile research,
--detection-mode fast/full, --debug. Research is restricted to private mods.

Experiment 85: select Suoming in the normal GUI and run
85_analysis_policy_preview.py from Experiments (private snapshot).
Checks option isolation, force/preserve, full-cache hit and real dry previews
with fixed basic multipliers, in Legacy and ADS. No Apply, screenshots, or
mod-source writes. Preserves saved Wardrobe; other advanced options remain
as saved. Research execution itself is not benchmarked in this experiment;
its option scope and distinct key are checked. Existing per-snapshot storage
is used; no persistent research cache yet.

Unit tests: python -m unittest discover -s tests -p test_analysis_policy_056.py -v
These exercise the actual policy code with mocked storage and engine.
The three unit tests and syntax compilation passed in the build environment.
Real-mod Preview must be verified on your PC.
