"""115A2 — focused runtime Blend companion and palette evidence."""
EXPERIMENT_INFO = {
    'description': '115A2 - Runtime Blend Companion & Palette Verification',
    'objective': 'Compare authored Blend/direct remap against verified palette and inspect immediate local provenance of unbound runtime companions',
    'visual': 'Console, JSON; no GUI', 'batch': True, 'writes': False,
    'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Read-only diagnostic; no Analyze, classification, runtime execution, canonical publication or 113A draft',
}
import argparse
import os
from pathlib import Path
import time
from _blend_companion_115a2 import run

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('mod', nargs='?')
    p.add_argument('--output')
    a = p.parse_args()
    root = a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:
        p.error('Select a mod first')
    target = a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path(__file__).resolve().parents[1]/'experiment_results'/('115A2_'+time.strftime('%Y%m%d_%H%M%S')))
    run(root, Path(target)/'115A2_runtime_blend_companion')
