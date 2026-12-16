"""Neutral process transport; the caller selects the owning entry point."""
import os
from pathlib import Path
import subprocess
import sys


def spawn(entry, model, output, operation, args, log):
    exe=sys.executable
    if os.path.basename(exe).lower()=='pythonw.exe':
        exe=os.path.join(os.path.dirname(exe),'python.exe')
    script=Path(__file__).resolve().parent/entry
    with open(log,'wb') as stream:
        return subprocess.Popen([exe,'-u',str(script),str(model),str(output),operation,*args],
            stdout=stream,stderr=subprocess.STDOUT,
            env={**os.environ,'PYTHONIOENCODING':'utf-8'},
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
