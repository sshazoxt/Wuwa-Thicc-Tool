# Thicc Tool — Experiment Director

Reference: repository main at bf2ac0107e044945a05283dc29e14893d30eba37 (patches 064A–067). This guide consolidates the existing runner, workspace, parameter protocol and declarative analysis documentation. It does not replace the historical patch notes.

## 1. Running experiments

Open the **Experiments** workspace (also accessible from the console's Experiments control). Scripts are discovered recursively in `experiments/`; Python files starting with `_` and `__pycache__` entries are excluded. **Refresh** updates the list. Hover over a script to see its declared objective, output, batch compatibility, input source and analysis policy. **Up / Down** change the queue order; **Uncheck all** clears the selection.

- **Run selected** runs the highlighted script individually in a subprocess. This is the interactive workflow; scripts must explicitly support any required GUI interaction. Non-writing runs receive a private snapshot when a mod is selected.
- **Run automated → Current mod** runs the checked scripts in order against a private snapshot of the current mod.
- **Run automated → Library mods…** opens the library selection dialog. Select the desired mods (initially checked), then Run. Each model gets a private copy and an initial private analysis before the experiment queue starts. If that pre-analysis fails, the Director records an error and skips its queue. This pre-analysis is separate from any analysis explicitly requested by an experiment.
- **Cancel** terminates the current non-writing subprocess and stops the remaining queue. The interactive writer is an exception and must be closed normally. Ordinary script errors are recorded and the automated queue continues.
- **Open results** opens the latest automated results directory. The workspace displays elapsed time and status; stdout/stderr are streamed to the console. The parent tool's regular processing state is separate.

## 2. Experiment metadata and discovery

Each experiment should declare literal Python metadata, read with AST without importing the script. Use a consecutive numeric prefix, a descriptive filename, and an explicit completion marker containing number and name.

```python
EXPERIMENT_INFO = {
    'description': '93 - Example',
    'objective': 'What the comparison tests',
    'visual': 'JSON, CSV, console',
    'batch': True,
    'writes': False,
    'parameter_source': 'saved',
    'parameters': 'Controlled test description',
}
```

`batch=False` or `writes=True` prevents automated execution. Interactive-only scripts 31 and 32 also cannot be batched. A normal experiment must not write to the real mod. Private snapshots are a workflow isolation mechanism, not an operating-system security sandbox: only run trusted scripts.

Parameter sources:

| Value | Meaning |
|---|---|
| `protocol` | Script-defined parameters; default when omitted. No live slider input. |
| `saved` | Saved per-model configuration supplied to the script. Library pre-analysis may normalize its effective Wardrobe. |
| `current` | Capture the current GUI Morphology controls once; requires ready current-mod analysis. In library mode only morphological controls are overlaid, not roles/anatomy. |

The worker restores private configuration between scripts. Script-specific overrides belong in the experiment; do not assume the Director chooses experimental parameters.

## 3. Optional declarative analysis (061)

A non-writing experiment may add the following literal dictionary to its metadata:

```python
'analysis': {
    'profile': 'production',      # production or research
    'action': 'analyze',          # analyze or force
    'detection_mode': 'fast',     # fast or full
    'debug': False,
    'wardrobe_policy': 'preserve', # preserve or automatic
    'persistent_cache': True,
},
```

These values are defaults when the dictionary exists. Without it, the script owns its analysis protocol. Debug selects Research/Full. Automatic Wardrobe requires Force and is accepted only within the private copy. The declared preflight runs before the script, and an unready result prevents script execution. It does not replace the library-wide initial pre-analysis.

`experiment_analysis.current_policy()` and `analysis_result()` expose the active policy and a copy of the preflight result. Options and optional isolated persistent experiment-cache scope stay active through the script. `persistent_cache=False` disables cross-snapshot reuse, not all local temporary files. Force bypasses the analysis cache at the declared preflight. Scripts performing a controlled multi-variant A/B may omit the declarative policy and explicitly call `detection_cache.diagnose(..., force=True, automatic_proposal=..., options=...)` on independent private snapshots instead. Do not mix candidate results into a shared persistent cache. The production cache contract (067) is not an experiment benchmark control.

## 4. Runtime and output contract

The runner uses a separate Python process with the engine directory on `PYTHONPATH`; the working directory is `experiments/`. `experiment_worker.py` manages private snapshots, config restoration, metadata and `runpy` execution.

| Environment variable | Purpose |
|---|---|
| `THICC_MOD_DIR` | Current private model path for non-writing runs |
| `THICC_INI` | INI path in the private copy |
| `THICC_ENGINE_DIR` | Engine module directory |
| `THICC_EXPERIMENT_DIR` | Experiments directory (`THICC_TEST_DIR` legacy alias) |
| `THICC_EXPERIMENT_MODE` | `legacy` or `batch` |
| `THICC_PARAMETER_MODE` | Declared parameter source |
| `THICC_EXPERIMENT_OUTPUT` | Automated output directory for this model |
| `THICC_EXPERIMENT_STEM` | Unique script prefix within the queue |
| `THICC_EXPERIMENT_SOURCE_MOD` | Original model identity; read-only referent, never a write target |
| `THICC_EXPERIMENT_SNAPSHOT`, `THICC_EXPERIMENT_BASE_CONFIG`, `THICC_EXPERIMENT_CONFIG`, `THICC_EXPERIMENT_CONFIG_KIND` | Worker-managed snapshot and configuration plumbing |

Snapshots copy Meshes, root INIs and settings, not textures or production detection caches. The worker checks source file sizes/mtimes and settings while copying. Automated PyVista `Plotter.show()` calls are intercepted for offscreen PNG capture at twice the configured dimensions; arbitrary GUI dialogs are not automated. Rendering needs a working VTK/OpenGL backend.

Automated results live under `experiment_results/YYYY-MM-DD_HH-MM-SS_microseconds - Experiment Results/`. A library run adds numbered per-mod directories. `run.json` records queue and input sources, `console.txt` captures output, `summary.json` records status and elapsed time, `settings.json` archives the base configuration, and `*_input.json` records per-script metadata/configuration. Additional JSON/CSV/PNG/TXT files are script-defined. Private work directories are removed after completion; result directories persist. Package the entire results folder for review, including failed models and root summary.

## 5. Recommended validation discipline

Use identical original geometry and settings for A and B; force real detection for both; isolate caches and temporary files; archive full results plus a focused diff and timing report. Report classification equivalence separately from speed. Retain error or inconclusive cases. For changes to numerical morphology, use array/byte comparisons where available. Do not interpret diagnostic-only omissions as improved anatomical accuracy. Distinguish nested inclusive timings from additive timings. One A/B pair is not a statistically robust benchmark.

References: `docs/EXPERIMENT_RUNNER_016.md`, `docs/EXPERIMENTS_029.md`, `docs/EXPERIMENT_PROTOCOL_034.md`, `docs/README_061.txt`, `docs/README_063.txt`; `thicc_tool/experiment_runner.py`, `experiment_workspace.py`, `experiment_worker.py`, `experiment_analysis.py`, `library_experiment_analysis.py`.
