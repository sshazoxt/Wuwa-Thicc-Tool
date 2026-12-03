"""Per-engine-run shared original geometry. Never reuse across buffer revisions.
Arrays are borrowed read-only by convention; no detector may mutate them.
"""
from dataclasses import dataclass, field
from functools import cached_property
from contextvars import ContextVar
from contextlib import contextmanager
import os
import numpy as np

DETECTION_MODE = 'fast'
ANALYSIS_PROFILE = 'production'
_ACTIVE_OPTIONS = ContextVar('thicc_analysis_options', default=None)

def default_detection_mode():
    mode = os.environ.get('THICC_DETECTION_MODE', DETECTION_MODE).strip().lower()
    if mode not in ('fast', 'full'):
        raise ValueError('Detection mode must be fast or full')
    return mode

def _default(name, fallback):
    active = _ACTIVE_OPTIONS.get()
    return getattr(active, name) if active is not None else fallback()

@dataclass(frozen=True)
class AnalysisOptions:
    debug: bool = field(default_factory=lambda: _default('debug', lambda: False))
    detection_mode: str = field(default_factory=lambda: _default('detection_mode', default_detection_mode))
    analysis_profile: str = field(default_factory=lambda: _default('analysis_profile', lambda: ANALYSIS_PROFILE))

    def __post_init__(self):
        if self.detection_mode not in ('fast', 'full'):
            raise ValueError('Detection mode must be fast or full')
        if self.analysis_profile not in ('production', 'research'):
            raise ValueError('Analysis profile must be production or research')
        if self.debug:
            object.__setattr__(self, 'analysis_profile', 'research')

    @property
    def effective_detection_mode(self):
        return 'full' if self.debug else self.detection_mode

@contextmanager
def analysis_options(options):
    if not isinstance(options, AnalysisOptions):
        raise TypeError('Expected AnalysisOptions')
    token = _ACTIVE_OPTIONS.set(options)
    try:
        yield options
    finally:
        _ACTIVE_OPTIONS.reset(token)

@dataclass(frozen=True)
class AnalysisPolicy:
    force: bool = False
    automatic_proposal: bool = False

    def __post_init__(self):
        if self.automatic_proposal and not self.force:
            raise ValueError('Automatic proposal requires a fresh analysis')

class PartGeometry:
    def __init__(self, context, name):
        self.context, self.name = context, name
    @cached_property
    def triangles(self):
        return self.context._faces(self.name)
    @cached_property
    def vertex_ids(self):
        return np.unique(self.triangles)
    @cached_property
    def local_triangles(self):
        return np.searchsorted(self.vertex_ids, self.triangles)
    @cached_property
    def points(self):
        return self.context.positions[self.vertex_ids]
    @cached_property
    def z_info(self):
        z = self.points[:, 2]
        return float(z.min()), float(z.max()), len(z)

class AnalysisContext:
    def __init__(self, positions, faces, names=None, options=None):
        self.positions = positions
        self.options = options or AnalysisOptions()
        self._faces = faces if callable(faces) else faces.__getitem__
        self._parts = {n: PartGeometry(self, n) for n in (names if names is not None else faces)}
        self._bones = {}
        self._unions = {}
    def part(self, name):
        return self._parts[name]
    def triangles(self, name):
        return self.part(name).triangles
    def vertex_ids(self, name):
        return self.part(name).vertex_ids
    def union(self, names):
        key = tuple(sorted(set(names)))
        if key not in self._unions:
            self._unions[key] = np.unique(np.concatenate([self.vertex_ids(n) for n in key])) if key else np.empty(0, dtype=np.int64)
        return self._unions[key]
    def bones(self, path, count, loader):
        key = (path, count, loader)
        if key not in self._bones:
            self._bones[key] = loader(path, count)
        return self._bones[key]
