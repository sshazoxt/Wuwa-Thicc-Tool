"""064E integration adapter for the existing 2.2.12/049J Qt GUI.

Bind its existing selection extension point at application startup. The GUI
continues to own its worker lifecycle, progress, cancellation and rendering.
No source file is rewritten and no analysis/detector code is patched.
"""
from functools import wraps
import os
import inspect

import generated_buffers as buffers
import morphology_library as library


_DIAGNOSTICS={}


def queue_diagnostics(uid, lines):
    _DIAGNOSTICS.clear()
    _DIAGNOSTICS[uid]=list(lines)


def choose_saved(parent, entries, operation):
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QListWidget,QPushButton
    from morphology_history_dialog import date
    dlg=QDialog(parent); dlg.setWindowTitle('Saved Morphology Result'); dlg.resize(700,320)
    layout=QVBoxLayout(dlg)
    text=QLabel('Saved buffers match the current morphology engine, original geometry, accepted Anatomy and settings. Reuse the exact saved result or generate a new one.')
    text.setWordWrap(True); layout.addWidget(text)
    items=QListWidget(dlg)
    for e in entries:
        items.addItem(date(e.get('created_at'))+' | '+(e.get('name') or 'Unnamed')+' | '+str(e.get('tool_version'))+' | '+str(e.get('engine'))+' | '+e['uid'][:12])
    items.setCurrentRow(0); layout.addWidget(items,1)
    actions=QHBoxLayout(); layout.addLayout(actions)
    result={'choice':'cancel'}
    def finish(choice):
        result['choice']=choice; dlg.accept()
    for label,choice in [('Use Saved Buffers','saved'),('Force Preview' if operation=='preview' else 'Force Apply to Mod','force'),('Cancel','cancel')]:
        b=QPushButton(label); actions.addWidget(b); b.clicked.connect(lambda checked=False,c=choice:finish(c))
    if dlg.exec()!=QDialog.DialogCode.Accepted or result['choice']=='cancel': return 'cancel',None
    if result['choice']=='force': return 'force',None
    i=items.currentRow()
    return ('saved',entries[i]['uid']) if 0<=i<len(entries) else ('cancel',None)


def select(app,engine,mod,mode,cfg,expected,chooser=choose_saved):
    """Same return contract as App.select_historical_generation."""
    op='preview' if mode=='dry' else 'apply'
    if mode not in ('dry','write'): return 'generate',None
    if os.path.abspath(app.mod.get())!=os.path.abspath(mod) or app.analyzed_mod!=os.path.abspath(mod):
        raise ValueError('Selected mod changed before morphology.')
    ini=engine.find_ini(mod)
    # These experimental settings can be operation-specific. Retain the
    # previous safety restriction and never offer cache hits for them.
    if cfg.get('_direct_section_045') or cfg.get('bounce',engine.DEFAULT_CFG.get('bounce','normal'))!='normal':
        return 'generate',None
    def check_inputs():
        if os.path.abspath(app.mod.get())!=os.path.abspath(mod) or app.read_cfg(mod)!=cfg:
            raise ValueError('Mod or settings changed before saved-buffer use.')
        if buffers.dependencies(mod,ini,cfg,engine.DEFAULT_CFG,engine.PRESETS)!=expected:
            raise ValueError('Morphology dependencies changed. Run the operation again.')
    def check_write():
        if op=='apply' and app.experiments.blocks_write(mod):
            raise ValueError('Close Live Belly Lab before writing the same mod.')
    check_inputs()
    candidates=library.smart_candidates(mod,expected,report=app.say)
    if candidates:
        choice,uid=chooser(app,candidates,op)
        if choice=='cancel':
            app.say('[Library 064E] CANCEL | '+op.upper()+' | no worker started; buffers unchanged.\n')
            return 'cancel',None
        check_inputs(); check_write()
        if choice=='force':
            app._thicc_064e_force_selected=True
            app.say('[Library 064E] FORCE '+op.upper()+' | saved and session results bypassed; anatomical cache retained.\n')
            return 'generate',None
        if choice!='saved' or uid not in {e['uid'] for e in candidates}:
            raise ValueError('Invalid saved generation selection.')
        cached=library.smart_use(mod,uid,op,ini,cfg,engine.DEFAULT_CFG,engine.PRESETS,expected)
        app.say('[Library 064E] SAVED '+op.upper()+' HIT | '+uid+' | no morphology worker started.\n')
        return 'saved',cached
    # A Preview result that has not been explicitly saved remains eligible
    # for the same exact settings in this process, independently of library.
    check_write()
    cached=buffers.reuse(mod,ini,cfg,engine.DEFAULT_CFG,engine.PRESETS,expected,op,session_only=True)
    if cached is not None:
        app.say('[Library 064E] SESSION '+op.upper()+' HIT | no morphology worker started.\n')
        return 'session',cached
    return 'generate',None


def discover(engine,mod,mode,cfg,expected,ini):
    """Find saved or session buffers without touching Qt widgets."""
    logs=[]
    operation='preview' if mode=='dry' else 'apply'
    if cfg.get('_direct_section_045') or cfg.get('bounce',engine.DEFAULT_CFG.get('bounce','normal'))!='normal':
        return [],None,logs
    candidates=(library.smart_candidates(mod,expected,report=logs.append)
                if buffers.supports_saved_generations(expected) else [])
    if candidates:
        return candidates,None,logs
    cached=buffers.reuse(mod,ini,cfg,engine.DEFAULT_CFG,engine.PRESETS,expected,operation,session_only=True)
    return [],cached,logs


def use_selected(engine,mod,mode,cfg,expected,uid,read_cfg):
    ini=engine.find_ini(mod)
    if read_cfg(mod)!=cfg or buffers.dependencies(mod,ini,cfg,engine.DEFAULT_CFG,engine.PRESETS)!=expected:
        raise ValueError('Mod settings or morphology dependencies changed. Run the operation again.')
    op='preview' if mode=='dry' else 'apply'
    return library.smart_use(mod,uid,op,ini,cfg,engine.DEFAULT_CFG,engine.PRESETS,expected)


def install(app_class,engine):
    if app_class.__dict__.get('_thicc_064e_installed'): return
    # Refuse an incompatible GUI instead of silently changing its behavior.
    for name,required in [('launch_morphology',('self','m','mode','done','operation_started','config')),
                          ('select_historical_generation',('self','m','mode','cfg','expected')),
                          ('_build',('self',)),('say',('self','s'))]:
        method=getattr(app_class,name,None)
        if not callable(method) or tuple(inspect.signature(method).parameters)!=required:
            raise RuntimeError('064E requires the compatible 02J-I-F Qt GUI: '+name)
    original_build=app_class._build; original_say=app_class.say

    @wraps(original_build)
    def build(self):
        result=original_build(self)
        from morphology_history_dialog import _unify_buttons
        _unify_buttons(self)
        self.say('[Patch 064E] Smart Buffer Reuse & Force Generation completed.\n')
        self.say('[Patch 065] Buffer Metadata Revalidation & Cache Diagnostics completed.\n')
        self.say('[Patch 066] Exact Buffer Metadata Recovery completed.\n')
        return result

    @wraps(original_say)
    def say(self,s):
        # The old poll_analysis callback labels its successful capture as a
        # persistent save. 064D does not do that; fix only those exact lines.
        if s.startswith('[History 049E] Configuration saved: Session only (not saved) | '):
            s=s.replace('[History 049E] Configuration saved: Session only (not saved) | ','[Buffers 064E] Session configuration captured | ',1)
        elif s.startswith('[Buffers 049F] Identical generation retained: '):
            uid=s.split(': ',1)[-1].strip()
            s=s.replace('[Buffers 049F] Identical generation retained: ','[Buffers 064E] Session result ready (not saved): ',1)
            lines=_DIAGNOSTICS.pop(uid,[])
            if lines:s+='\n'.join(lines)+'\n'
        return original_say(self,s)

    app_class._build=build; app_class.say=say; app_class._thicc_064e_installed=True
