"""115A1 — Windows Path Normalization & Round-trip Validation."""
EXPERIMENT_INFO = {
    'description':'115A1 - Windows Path Normalization & Round-trip Validation',
    'objective':'Repeat 115A with canonical manifest path keys; verify the original ID/weight round-trip and unchanged 067 contract',
    'visual':'Console, JSON; no GUI','batch':True,'writes':False,
    'parameter_source':'protocol','source_only':True,
    'parameters':'Read-only source; no 113A draft required; automatic controls or exact saved roles; isolated canonical input and 067 trial',
}
import argparse
import json
import os
from pathlib import Path
import time
from _manual_input_115a import run

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');p.add_argument('--roles',help='Optional explicit experimental configuration by exact body_key, no 113A draft');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod first')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path(__file__).resolve().parents[1]/'experiment_results'/('115A1_'+time.strftime('%Y%m%d_%H%M%S')))
    explicit=json.loads(Path(a.roles).read_text(encoding='utf-8')) if a.roles else None
    run(root,Path(target)/'115A1_windows_path_normalization',explicit,experiment='115A1')
