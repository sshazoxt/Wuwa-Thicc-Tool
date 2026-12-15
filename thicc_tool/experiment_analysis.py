"""061: declarative analysis policy for opted-in private experiments."""
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
import copy

from analysis_context import AnalysisOptions, analysis_options
import cache_storage as storage
import experiment_cache

_ACTIVE = ContextVar('thicc_experiment_analysis_061', default=None)


@dataclass(frozen=True)
class ExperimentAnalysis:
    profile: str = 'production'
    action: str = 'analyze'
    detection_mode: str = 'fast'
    debug: bool = False
    wardrobe_policy: str = 'preserve'
    persistent_cache: bool = True

    def __post_init__(self):
        if self.profile not in ('production', 'research'):
            raise ValueError('analysis.profile must be production or research')
        if self.action not in ('analyze', 'force'):
            raise ValueError('analysis.action must be analyze or force')
        if self.detection_mode not in ('fast', 'full'):
            raise ValueError('analysis.detection_mode must be fast or full')
        if type(self.debug) is not bool or type(self.persistent_cache) is not bool:
            raise ValueError('analysis.debug and persistent_cache must be boolean')
        if self.wardrobe_policy not in ('preserve', 'automatic'):
            raise ValueError('analysis.wardrobe_policy must be preserve or automatic')
        if self.wardrobe_policy == 'automatic' and self.action != 'force':
            raise ValueError('Automatic Wardrobe requires action=force')

    @property
    def options(self):
        return AnalysisOptions(debug=self.debug, detection_mode=self.detection_mode,
                               analysis_profile=self.profile)


def policy_from_metadata(info):
    if 'analysis' not in info:
        return None
    raw = info['analysis']
    if not isinstance(raw, dict):
        raise ValueError('EXPERIMENT_INFO.analysis must be a dictionary')
    if info.get('writes', False):
        raise ValueError('Declarative analysis is restricted to private non-writing experiments')
    unknown = set(raw) - set(ExperimentAnalysis.__dataclass_fields__)
    if unknown:
        raise ValueError('Unknown experiment analysis options: ' + ', '.join(sorted(map(str, unknown))))
    return ExperimentAnalysis(**raw)


def current_policy():
    state = _ACTIVE.get()
    if state is None:
        raise RuntimeError('No active experiment analysis policy')
    return state[0]


def analysis_result():
    state = _ACTIVE.get()
    if state is None:
        raise RuntimeError('No active experiment analysis result')
    return copy.deepcopy(state[1])


@contextmanager
def directed_analysis(mod, policy, *, run=None, find_ini=None):
    """Preflight once, then keep the selected options/cache active for the script.

    Automatic roles are accepted only inside the disposable snapshot. Settings
    are restored on normal completion and on exceptions; production is untouched.
    Legacy scripts without metadata never enter this scope.
    """
    if policy is None:
        yield None
        return
    if not mod or not storage.is_private(mod):
        raise ValueError('Experiment analysis requires a private snapshot')
    mod = Path(mod).resolve()
    if run is None:
        from detection_pipeline import run_detection
        run = run_detection
    if find_ini is None:
        from wwmi_ini import find_ini
    import detection_cache as dc
    opts = policy.options
    saved_path = storage.cache_path(mod, 'thicc.json')
    original = saved_path.read_bytes() if saved_path.is_file() else None
    cache_scope = experiment_cache.activate(mod) if policy.persistent_cache else nullcontext()
    if not policy.persistent_cache and experiment_cache.active(mod):
        raise ValueError('Cannot disable an already active persistent experiment cache')
    print('[Director 061] profile=%s | action=%s | mode=%s | debug=%s | wardrobe=%s | persistent_cache=%s' %
          (opts.analysis_profile, policy.action, opts.effective_detection_mode, opts.debug,
           policy.wardrobe_policy, policy.persistent_cache), flush=True)
    try:
        # An empty private settings file avoids implicit initial-settings writes
        # changing the input identity between preflight and Preview.
        if original is None:
            storage.write_section(mod, 'thicc.json', {})
        with cache_scope, analysis_options(opts):
            automatic = policy.wardrobe_policy == 'automatic'
            result = dc.diagnose(mod, run, find_ini, force=policy.action == 'force',
                                 automatic_proposal=automatic, options=opts)
            if not isinstance(result, dict) or not result.get('ready'):
                raise RuntimeError('Experiment analysis not ready: ' + str((result or {}).get('warnings', [])))
            if automatic:
                if not result.get('_proposal') or not result['_proposal'].get('cacheable'):
                    raise RuntimeError('Automatic experiment proposal incomplete or uncacheable')
                dc.accept_proposal(mod, result, find_ini)
                print('[Director 061] Automatic Wardrobe accepted in private snapshot only', flush=True)
            elif result.get('_proposal'):
                raise RuntimeError('Unexpected automatic proposal under preserve policy')
            token = _ACTIVE.set((policy, result))
            try:
                print('[Director 061] Preflight ready | source=%s' % result.get('_cache', {}).get('source', 'automatic'), flush=True)
                yield result
            finally:
                _ACTIVE.reset(token)
    finally:
        # Restore exact input bytes, not normalized JSON, even after a failure.
        if original is None:
            saved_path.unlink(missing_ok=True)
        elif not saved_path.is_file() or saved_path.read_bytes() != original:
            saved_path.write_bytes(original)
