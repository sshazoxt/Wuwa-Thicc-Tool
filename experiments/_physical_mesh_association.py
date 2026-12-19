"""Compatibility import: shared Buffer First implementation, promoted in 02L-A."""
import sys
import physical_mesh_association as _implementation
sys.modules[__name__] = _implementation
