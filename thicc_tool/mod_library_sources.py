"""Lightweight, read-only admission of discovery sources into Mod Library.

Admission is not a production analysis or a guarantee of valid geometry.
The experiment director owns subsequent discovery and resource validation.
"""
import re
from pathlib import Path
from wwmi_body_discovery import iter_ini_files

_INDEXED_DRAW = re.compile(r'^\s*(?:;[ \t]*)?drawindexed\s*=', re.I | re.M)


def has_recursive_geometry_source(folder):
    root = Path(folder)
    if not root.is_dir():
        return False
    # Use the same traversal as universal discovery, but stop at the first
    # candidate: library admission must not resolve resources or load buffers.
    for path in iter_ini_files(root):
        try:
            if _INDEXED_DRAW.search(path.read_text(encoding='utf-8-sig', errors='replace')):
                return True
        except OSError:
            continue
    return False
