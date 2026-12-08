"""Lightweight, read-only admission of discovery sources into Mod Library.

Admission is not a production analysis or a guarantee of valid geometry.
The experiment director owns subsequent discovery and resource validation.
"""
import os
import re
from pathlib import Path

_INDEXED_DRAW = re.compile(r'^\s*(?:;[ \t]*)?drawindexed\s*=', re.I | re.M)


def has_recursive_geometry_source(folder):
    root = Path(folder)
    if not root.is_dir():
        return False
    # Match experiment 101's disabled-path convention, without following links.
    for directory, dirs, names in os.walk(root, followlinks=False):
        base = Path(directory)
        dirs[:] = [name for name in dirs
                   if 'disabled' not in name.casefold()
                   and not (base / name).is_symlink()]
        for name in names:
            if not name.casefold().endswith('.ini') or 'disabled' in name.casefold():
                continue
            path = base / name
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                if not path.resolve().is_relative_to(root.resolve()):
                    continue
                if _INDEXED_DRAW.search(path.read_text(encoding='utf-8-sig', errors='replace')):
                    return True
            except OSError:
                continue
    return False
