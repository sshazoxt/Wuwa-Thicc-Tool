THICC TOOL 061 — EXPERIMENT ANALYSIS DIRECTOR
Base: validated patch 060. Close the GUI and extract this ZIP at the project root.
Only the included files are replaced/added. No repository operation required.

Experiments opt in with literal metadata:
EXPERIMENT_INFO = {
    'parameter_source': 'saved', 'writes': False,
    'analysis': {
        'profile': 'research', 'action': 'analyze', 'detection_mode': 'fast',
        'debug': False, 'wardrobe_policy': 'preserve', 'persistent_cache': True,
    },
}

Defaults for an existing analysis dictionary: production, analyze, fast,
false, preserve, true. If analysis is absent, retain the legacy script protocol.
Debug promotes to Research/Full. Automatic Wardrobe requires force and is
accepted only inside a disposable snapshot. It may need a fresh numerical
context during Preview; no automatic proposal context is published prematurely.
Persistent cache=false disables cross-snapshot reuse; private local caches
are still permitted. Force bypasses the full analysis cache once at preflight.
The options and isolated cache scope remain active during script execution.
Scripts can use experiment_analysis.analysis_result() and current_policy().
The original private settings bytes are restored after completion or failure.
An invalid/unready preflight prevents script execution. Writing experiments cannot
opt into this director. The existing library pre-analysis workflow is unchanged;
the declared policy applies when the individual script is executed.
The experiment tooltip shows effective policy. No new GUI controls.

Run 90_experiment_analysis_director.py on Suoming. The first run may restore
or regenerate the research analysis depending on cache identity. The second
run should recover the complete analysis if its signature is unchanged.
The script checks the director scope and runs a real cached Legacy Preview.

Local verification: five synthetic tests with mocked engine/storage subset,
real worker runpy and private filesystem; Python 3.10 syntax and ZIP integrity.
Real game model execution must be verified on the user's installation.
Production cache, morphology, detection algorithms and NPZ schema unchanged.
