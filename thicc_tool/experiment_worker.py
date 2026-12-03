"""Execute trusted experiment scripts, with optional centralized PyVista capture."""
import os
import json
import hashlib
from contextlib import contextmanager
import runpy
import shutil
import sys
from pathlib import Path
import cache_storage as storage
from cache_storage import cache_path, mark_private, is_private, read_section


def saved_settings(source):
    """Read settings without initializing or migrating production storage."""
    source=Path(source).resolve()
    if is_private(source): return read_section(source,'thicc.json')
    canonical=storage.canonical_path(source)
    uid=hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]
    directory=storage.CACHE_ROOT/'mods'/uid
    meta=storage.read_json(directory/'cache.json',{})
    if meta:
        if meta.get('canonical_path')!=canonical or meta.get('mod_uid')!=uid:
            raise ValueError('Production cache identity mismatch')
        if 'settings' in meta: return meta['settings']
    for path in (directory/'thicc.json',source/'thicc.json'):
        if path.is_file(): return storage.read_json(path,None)
    return None


def signature(root):
    root=Path(root)
    files = [p for p in (root/'Meshes').rglob('*') if p.is_file()]
    files += [p for p in root.glob('*.ini') if p.is_file()]
    entries={str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns) for p in files}
    entries['thicc.json']=hashlib.sha256(json.dumps(saved_settings(root),sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')).hexdigest()
    return entries


def prepare_snapshot(source, target):
    source,target=Path(source),Path(target)
    if target.exists():
        if not is_private(target): raise RuntimeError('Existing experiment directory is not a private snapshot.')
        return
    before = signature(source)
    staging = target.with_name(target.name+'.partial')
    shutil.copytree(source/'Meshes', staging/'Meshes')
    try:
        for name in before:
            if not name.startswith('Meshes'+os.sep) and name not in ('thicc.json',):
                shutil.copy2(source/name, staging/name)
        # 060: copy settings only, never seed from production detector evidence.
        settings=saved_settings(source)
        if settings is not None: storage.atomic_json(staging/'thicc.json',settings)
        if signature(source) != before:
            raise RuntimeError('Mod changed during experiment snapshot; restart the run.')
        mark_private(staging)
        # Library batches prepare their snapshot in a separate process.
        # Persist only the source identity, not an open handle or write target.
        origin=storage.read_json(source/'.thicc-experiment-origin.json',{}) if is_private(source) else {'source':str(source.resolve())}
        if origin.get('source'): storage.atomic_json(staging/'.thicc-experiment-origin.json',origin)
        staging.rename(target)
    except BaseException:
        shutil.rmtree(staging,ignore_errors=True)
        raise


def install_capture(output, stem):
    import pyvista as pv
    original_init, original_show = pv.Plotter.__init__, pv.Plotter.show
    count = 0
    def init(self,*args,**kwargs):
        kwargs['off_screen'] = True
        original_init(self,*args,**kwargs)
    def show(self,*args,**kwargs):
        nonlocal count
        count += 1
        path = output / f'{stem}_{count:02d}.png'
        try:
            w,h = self.window_size
            original_show(self, interactive=False, auto_close=False, screenshot=str(path), window_size=(w*2,h*2))
            if not path.is_file(): raise RuntimeError('Screenshot was not created')
            print(f'[Batch] Screenshot: {path}',flush=True)
        finally:
            self.close()
    pv.Plotter.__init__, pv.Plotter.show = init, show


@contextmanager
def script_config(mod, base, override=None, kind='morphology'):
    """Private snapshot only. Preserve the baseline across independent scripts."""
    if not is_private(mod): raise RuntimeError('Experiment configuration requires a private snapshot.')
    path=cache_path(mod,'thicc.json'); base=Path(base)
    missing=base.with_suffix('.missing')
    if not base.exists() and not missing.exists():
        if path.exists(): shutil.copy2(path,base)
        else: missing.touch()
    def restore():
        if base.exists(): shutil.copy2(base,path)
        else: path.unlink(missing_ok=True)
    restore()
    try:
        if override:
            cfg=json.loads(Path(override).read_text(encoding='utf-8'))
            if kind=='morphology':
                from experiment_parameters import overlay
                saved=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
                cfg=overlay(saved,cfg)
            elif kind!='full': raise ValueError('Unknown configuration override kind')
            path.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf-8')
        yield path
    finally: restore()


def execute_script(script, cfgpath=None, *, mod=None):
    source=os.environ.get('THICC_PARAMETER_MODE','protocol')
    print('[Experiment] Parameter source:',source,flush=True)
    output=os.environ.get('THICC_EXPERIMENT_OUTPUT')
    stem=os.environ.get('THICC_EXPERIMENT_STEM')
    from experiment_runner import experiment_details
    from experiment_analysis import policy_from_metadata, directed_analysis
    info=experiment_details(script)
    policy=policy_from_metadata(info)
    if output and stem:
        input_cfg=read_section(mod,'thicc.json') if mod else json.loads(cfgpath.read_text(encoding='utf-8')) if cfgpath and cfgpath.is_file() else None
        path=Path(output)/f'{stem}_input.json'
        path.write_text(json.dumps({'parameter_source':source,'experiment_info':info,'input_configuration':input_cfg,'note':'Input snapshot; script-defined case overrides are logged separately.'},ensure_ascii=False,indent=2),encoding='utf-8')
    if os.environ.get('THICC_EXPERIMENT_MODE')=='batch':
        install_capture(Path(output),stem)
    sys.path.insert(0,str(script.parent))
    sys.argv=[str(script)]
    with directed_analysis(mod,policy):
        runpy.run_path(str(script),run_name='__main__')


def main():
    script=Path(sys.argv[1]).resolve()
    source=os.environ.get('THICC_MOD_DIR','')
    target=os.environ.get('THICC_EXPERIMENT_SNAPSHOT','')
    if source and target:
        src=Path(source); dst=Path(target)
        # Stable identity across disposable snapshots. Never use it for writes.
        if not is_private(src): os.environ['THICC_EXPERIMENT_SOURCE_MOD']=str(src.resolve())
        prepare_snapshot(src,dst)
        ini=os.environ.get('THICC_INI','')
        os.environ['THICC_MOD_DIR']=str(dst)
        if ini: os.environ['THICC_INI']=str(dst/Path(ini).name)
        print('[Experiment] Private model snapshot:',dst,flush=True)
    config=os.environ.get('THICC_EXPERIMENT_CONFIG')
    base=os.environ.get('THICC_EXPERIMENT_BASE_CONFIG')
    mod=os.environ.get('THICC_MOD_DIR')
    output=os.environ.get('THICC_EXPERIMENT_OUTPUT')
    if mod and is_private(mod):
        origin=storage.read_json(Path(mod)/'.thicc-experiment-origin.json',{})
        if origin.get('source'): os.environ['THICC_EXPERIMENT_SOURCE_MOD']=origin['source']
    if config and (not base or not mod): raise RuntimeError('Current control override requires a private snapshot')
    if base and mod:
        with script_config(mod,base,config,os.environ.get('THICC_EXPERIMENT_CONFIG_KIND','morphology')) as path:
            if output and Path(base).is_file():
                archived=Path(output)/'settings.json'
                if not archived.exists(): shutil.copy2(base,archived)
            execute_script(script,path,mod=mod)
    else:
        execute_script(script,mod=mod)

if __name__=='__main__': main()
