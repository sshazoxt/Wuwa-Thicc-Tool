"""115 — Manual Anatomy Producer Compatibility."""
EXPERIMENT_INFO = {
    'description':'115 - Manual Anatomy Producer Compatibility',
    'objective':'Test explicit role input without automatic proposals and existing 067 validators/publication on isolated canonical replicas',
    'visual':'Console, JSON; no GUI','batch':True,'writes':False,
    'parameter_source':'protocol','source_only':True,
    'parameters':'Read-only source; disposable canonical replica and cache; optional exact 113A draft; no morphology execution',
}
import argparse
import os
from pathlib import Path
import time
from _manual_anatomy_115 import run

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');p.add_argument('--draft');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod first')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path(__file__).resolve().parents[1]/'experiment_results'/('115_'+time.strftime('%Y%m%d_%H%M%S')))
    run(root,Path(target)/'115_manual_anatomy_producer',a.draft)
