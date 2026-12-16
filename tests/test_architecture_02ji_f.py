"""02J-I-F: explicit worker ownership, private IPC, and callback routing."""
import codecs
import os
from pathlib import Path
import pickle
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from test_architecture_02ji_c import method, attrs
from test_architecture_02ji_e import BLOCK, CREATE, ROOT


class WorkerTests(unittest.TestCase):
    def execute(self, code, root, *args):
        env=dict(os.environ,PYTHONPATH=os.pathsep.join((str(ROOT/'thicc_tool'),str(ROOT/'tests'))))
        env.pop('THICC_SESSION_SOURCE_HASH',None)
        p=subprocess.run([sys.executable,'-c',code,str(root),*args],cwd=ROOT,env=env,
                         capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
        self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)
        return p.stdout

    def test_reject_cross_dispatch_in_real_process(self):
        from worker_process import spawn
        with tempfile.TemporaryDirectory() as tmp:
            for entry,operation in [('analysis_worker.py','dry'),('morphology_worker.py','diagnose')]:
                result=Path(tmp)/'result.pkl'; log=Path(tmp)/'worker.log'
                p=spawn(entry,tmp,result,operation,[],log)
                self.assertNotEqual(p.wait(timeout=20),0)
                self.assertIn('ValueError',log.read_text(encoding='utf-8'))
                self.assertFalse(result.exists())

    def test_group_ipc_across_fresh_processes_with_no_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.execute(CREATE,root)
            # Each invocation uses the same IPC payload and separate interpreter
            # as the GUI. The session is transferred, not shared in memory.
            code=BLOCK+'''
from pathlib import Path
import pickle,sys,runpy
import cache_storage as storage
from accepted_context import read_settings
from wwmi_body_resources import body_directory
from morphology_groups import load
root=Path(sys.argv[1]); mode=sys.argv[2];storage.CACHE_ROOT=root/'cache'
source=root/'group'; data=pickle.loads((root/'catalog.pkl').read_bytes());inv=data['inventory']
keys=[b['body_key'] for b in inv['bodies']];key=keys[0] if mode=='dry' else keys[1]
model=str(body_directory(source,key)/'model'); params=load(source,inv,key,model,read_settings(model))['parameters']
result=root/'response.pkl'; req=root/'request.pkl'; prior=pickle.loads(result.read_bytes()) if result.exists() else None
req.write_bytes(pickle.dumps(dict(key=key,mode=mode,parameters=params,session=prior['session'] if prior and mode!='restore' else {},known_catalog=data,fallback_key=None)))
sys.argv=['morphology_worker.py',str(source),str(result),'body-output',str(req)]
runpy.run_path('thicc_tool/morphology_worker.py',run_name='__main__')
assert not blocker.forbidden.intersection(sys.modules)
'''
            original=(root/'group'/'Shared'/'Position.buf').read_bytes()
            self.assertIn('worker=Morphology | operation=body-output',self.execute(code,root,'dry'))
            preview=pickle.loads((root/'response.pkl').read_bytes())['body_result']
            self.assertEqual(preview['bodies'],2)
            self.assertEqual((root/'group'/'Shared'/'Position.buf').read_bytes(),original)
            out=self.execute(code,root,'write')
            self.assertIn('Unified session HIT | no engine execution',out)
            self.assertNotIn('Independent Morphology Pipeline completed | mode=dry',out)
            self.assertEqual((root/'group'/'Shared'/'Position.buf').read_bytes(),preview['positions'].tobytes())
            self.execute(code,root,'restore')
            self.assertEqual((root/'group'/'Shared'/'Position.buf').read_bytes(),original)

    def test_authored_multibuffer_preview_dispatch_and_mapping(self):
        # Real two-resource INI, canonical adapter and layout validation;
        # tiny fixture has no full anatomy, so substitute only the engine.
        import numpy as np
        import cache_storage as storage
        import morphology_pipeline
        from morphology_worker import run
        from test_semantic_resources_02b import fixture
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); ini=fixture(root/'mod'); model=ini.parent
            original={p:p.read_bytes() for p in model.rglob('*.buf')}
            calls=[]
            def engine(canonical,mode):
                calls.append(mode)
                mesh=Path(canonical)/'Meshes'
                return {'preview_positions':np.fromfile(mesh/'Position.buf',dtype='<f4').reshape(-1,3),
                        'generated_vectors':np.fromfile(mesh/'Vector.buf',dtype='i1').reshape(-1,8)}
            output=root/'result.pkl'
            with patch.object(storage,'CACHE_ROOT',root/'cache'), patch.object(morphology_pipeline,'run_morphology',engine):
                run(str(model),str(output),'dry',[])
            self.assertEqual(calls,['dry'])
            self.assertEqual(pickle.loads(output.read_bytes())['preview_positions'].shape,(6,3))
            self.assertEqual(original,{p:p.read_bytes() for p in model.rglob('*.buf')})

    def test_live_entry_with_no_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.execute(CREATE,tmp)
            out=self.execute(BLOCK+'''
from pathlib import Path
import json,sys,runpy
import cache_storage as storage
from accepted_context import read_settings
root=Path(sys.argv[1]);storage.CACHE_ROOT=root/'cache'; mod=root/'direct'; work=root/'live';work.mkdir()
(work/'request.json').write_text(json.dumps(read_settings(mod)))
original=(mod/'Meshes'/'Position.buf').read_bytes()
sys.argv=['morphology_worker.py',str(mod),str(work),'live']
runpy.run_path('thicc_tool/morphology_worker.py',run_name='__main__')
assert (work/'positions.npy').is_file()
assert (mod/'Meshes'/'Position.buf').read_bytes()==original
assert not blocker.forbidden.intersection(sys.modules)
''',tmp)
            self.assertIn('worker=Morphology | operation=live',out)


class GUIRoutingTests(unittest.TestCase):
    def test_owner_selects_worker_and_callbacks(self):
        app=Mock(); app.batch=None
        method('_start_detection_worker')(app,'model',Mock(),True)
        a=app._start_worker.call_args
        self.assertEqual(a.args[1:4],('analysis_worker.py','diagnose',['--force']))
        self.assertIs(a.args[5],app._detection_worker_done)
        self.assertIs(a.kwargs['cancel'],app.cancel_analysis)
        self.assertIs(a.kwargs['finalize'],app._detection_worker_finalized)
        for mode in ('dry','write','restore'):
            method('_start_morphology_worker')(app,'model',mode,None,0,{},None)
            a=app._start_worker.call_args
            self.assertEqual(a.args[1:4],('morphology_worker.py',mode,[]))
            self.assertIs(a.args[5],app._morphology_worker_done)
            self.assertNotIn('cancel',a.kwargs); self.assertNotIn('finalize',a.kwargs)
        self.assertFalse(attrs('poll_worker') & {'analysis_completed','next_library','finish_batch','_present_body_analysis','show_full_body'})
        self.assertFalse(attrs('_morphology_worker_done') & {'analysis_completed','next_library','finish_batch','_present_body_analysis','_analyze_model','tree','body_selector'})

    def test_poll_success_failure_and_cancel(self):
        for cancelled,returncode in [(False,0),(False,1),(True,0)]:
            with self.subTest(cancelled=cancelled,returncode=returncode), tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp)/'work'; folder.mkdir(); result=folder/'result.pkl'; log=folder/'worker.log'
                result.write_bytes(pickle.dumps({'ok':True})); log.write_text('test log',encoding='utf-8')
                app=Mock(); app.job=dict(proc=Mock(returncode=returncode),work=str(folder),result=str(result),log=str(log),offset=0,
                    decoder=codecs.getincrementaldecoder('utf-8')(),tail='',output=None,cancelled=cancelled,
                    complete=Mock(),failed=Mock(),finalize=Mock())
                job=app.job; job['proc'].poll.return_value=returncode
                with patch('source_versions.assert_unchanged'):
                    method('poll_worker',time=time,pickle=pickle,shutil=shutil,traceback=__import__('traceback'))(app)
                self.assertIsNone(app.job); self.assertFalse(app.busy); self.assertFalse(folder.exists())
                self.assertEqual(job['complete'].call_count,int(not cancelled and not returncode))
                self.assertEqual(job['failed'].call_count,int(not cancelled and bool(returncode)))
                job['finalize'].assert_called_once_with(job)
                app.analysis_completed.assert_not_called(); app.next_library.assert_not_called()

    def test_dedicated_completion(self):
        app=Mock(); done=Mock(return_value=True); res={'ready':True}
        method('_detection_worker_done')(app,{'done':done,'mod':'model'},res,0)
        done.assert_called_once_with(res); app.analysis_completed.assert_called_once_with(res,'model')
        app.reset_mock(); done.return_value=False
        method('_detection_worker_done')(app,{'done':done,'mod':'model'},res,0)
        app.analysis_completed.assert_not_called()
        method('_morphology_worker_done')(app,{'done':done},res,0)
        app.analysis_completed.assert_not_called(); app.next_library.assert_not_called()


if __name__=='__main__': unittest.main()
