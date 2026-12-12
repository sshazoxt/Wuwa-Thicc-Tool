"""064C unified morphology library; retain 049I chooser for existing normal flow."""
from datetime import datetime
import os
from pathlib import Path
import time
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QTableWidget,
    QTableWidgetItem,QAbstractItemView,QPushButton,QInputDialog,QMessageBox,QHeaderView)
import morphology_library as library
import generated_buffers as buffers

def date(value):
    try: return datetime.fromisoformat(value).astimezone().strftime('%Y-%m-%d %H:%M:%S')
    except (ValueError,TypeError): return str(value or 'Unknown')

def table_for(layout, headers):
    table=QTableWidget(0,len(headers)); table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(len(headers)-1,QHeaderView.ResizeMode.Stretch)
    layout.addWidget(table,1)
    return table

def fill(table, rows, values):
    table.setRowCount(len(rows))
    for i,row in enumerate(rows):
        for j,value in enumerate(values(row)): table.setItem(i,j,QTableWidgetItem(str(value)))
    if rows: table.selectRow(0)
    else: table.clearSelection(); table.setCurrentCell(-1,-1)

def button(layout, text, fn):
    b=QPushButton(text); layout.addWidget(b); b.clicked.connect(lambda checked=False:fn()); return b

def choose_buffer(parent, items):
    # Existing Preview/Apply uses this compatibility-filtered chooser until 64E.
    dlg=QDialog(parent); dlg.setWindowTitle('Select Buffer Generation'); dlg.resize(850,350)
    layout=QVBoxLayout(dlg); table=table_for(layout,['Created','Name','Engine','Status','Generation UID'])
    fill(table,items,lambda x:[date(x['generation'].get('created_at')),x['row'].get('name') or 'Unnamed',x['generation'].get('engine','Unknown'),x.get('status',''),x['generation'].get('uid','')])
    actions=QHBoxLayout(); layout.addLayout(actions)
    button(actions,'Use selected',dlg.accept).setEnabled(bool(items)); button(actions,'Cancel',dlg.reject)
    if dlg.exec()!=QDialog.DialogCode.Accepted:return None
    i=table.currentRow(); return items[i] if 0<=i<len(items) else None

def buffer_inventory(app,mod,engine,configuration_uid=None):
    return buffers.inventory(mod,engine.find_ini(mod),app._morphology_consumer_config(mod),engine.DEFAULT_CFG,engine.PRESETS,configuration_uid)

def _unify_buttons(app):
    # Both old entry points invoke this module. Collapse their buttons once the
    # existing GUI opens the library, without rewriting the GUI source at runtime.
    for b in app.findChildren(QPushButton):
        if b.text()=='Configuration History': b.setText('Morphology Library')
        elif b.text()=='Manage Buffers': b.hide()

def show_history(app,mod,engine):
    return show_library(app,mod,engine)

def show_buffers(app,mod,engine,configuration_uid=None,parent=None):
    return show_library(app,mod,engine,parent=parent)

def show_library(app,mod,engine,parent=None):
    _unify_buttons(app)
    dlg=QDialog(parent or app); dlg.setWindowTitle('Morphology Library — '+Path(mod).name); dlg.resize(820,510)
    layout=QVBoxLayout(dlg)
    layout.addWidget(QLabel('Saved buffer generations for this mod. Load Settings does not install buffers.'))
    table=table_for(layout,['Created','Name','Status']); table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch); table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.ResizeToContents); details=QLabel(); details.setWordWrap(True); layout.addWidget(details)
    actions=QHBoxLayout(); layout.addLayout(actions); rows=[]; legacy=[]; used=False
    def selected():
        i=table.currentRow(); return rows[i] if 0<=i<len(rows) else None
    def guard(fn):
        try: fn()
        except Exception as exc: QMessageBox.warning(dlg,'Morphology Library',str(exc))
    def update():
        r=selected(); ok=r is not None
        for b in (preview,apply,rename,remove): b.setEnabled(ok)
        load.setEnabled(ok and isinstance(r.get('parameters'),dict) and r['parameters'].get('morphology_engine') in ('Legacy','Direct Section','ADS') or ok and bool(r.get('validations')))
        if not ok: details.setText('No saved buffer generations.'); return
        details.setText('Tool version: '+str(r.get('tool_version','Unknown'))+' | Engine: '+str(r.get('engine','Unknown'))+' | Settings: '+str(r.get('settings_provenance') or ('Available' if r.get('parameters') else 'Unknown')))
        validations=r.get('validations') or []
        if r.get('metadata_recovery_066'):
            details.setText(details.text()+' | Metadata recovered (exact buffer match)')
        elif validations:
            v=validations[-1]
            details.setText(details.text()+' | Validated: '+str(v.get('tool_version','Unknown'))+' ('+str(len(validations))+' proof(s))')
    def refresh():
        previous=(selected() or {}).get('uid')
        rows[:],legacy[:]=library.listing(mod)
        current,generated=library.status(mod,rows)
        app.say('[Library 065] Library index reloaded from disk.\n')
        for line in current.get('diagnostic',[]): app.say(line+'\n')
        for entry in rows:
            recovery=entry.get('metadata_recovery_066')
            if recovery: app.say('[Library 066] Recovered metadata: '+repr(entry.get('name') or 'Unnamed')+' | '+str(entry.get('tool_version'))+' | '+str(recovery.get('source'))+'\n')
        table.blockSignals(True)
        try:
            fill(table,rows,lambda r:[date(r.get('created_at')),r.get('name') or 'Unnamed','In Use' if r.get('in_use') else 'Unused'])
            for i,r in enumerate(rows):
                if r.get('in_use'): table.item(i,2).setForeground(QColor('#62b879'))
                if r['uid']==previous:table.selectRow(i)
        finally:table.blockSignals(False)
        save_current.setEnabled(current['enabled']); save_generated.setEnabled(generated['enabled'])
        save_current.setToolTip(current['message']);save_generated.setToolTip(generated['message'])
        save_status.setText(current['message']+'\n'+generated['message'])
        recover.setVisible(bool(legacy)); recover.setText('Recover Legacy Settings (%d)'%len(legacy)); update()
    def load_params(params):
        if not isinstance(params,dict) or not params: raise ValueError('Settings are Unknown.')
        params=dict(params)
        if params.get('morphology_engine')=='ADS':params['morphology_engine']='Direct Section'
        if params.get('morphology_engine') not in ('Legacy','Direct Section'):raise ValueError('Unknown or unsupported engine. Buffers can still be used directly.')
        app.load_history_parameters(params); dlg.accept()
    def use(op):
        nonlocal used
        r=selected()
        if not r:return
        if app.busy or app.analyzed_mod!=os.path.abspath(mod) or os.path.abspath(app.mod.get())!=os.path.abspath(mod):raise ValueError('Mod changed or application busy.')
        if op=='apply' and app.experiments.blocks_write(mod):raise ValueError('Close Live Belly Lab before writing the same mod.')
        desc=('Name: '+str(r.get('name') or 'Unnamed')+'\nCreated: '+date(r.get('created_at'))+'\nTool version: '+str(r.get('tool_version','Unknown'))+'\nEngine: '+str(r.get('engine','Unknown'))+'\nEngine hash: '+str(r.get('engine_hash','Unknown'))+'\nSettings: '+('Available' if r.get('parameters') else 'Unknown')+'\n\n'+('Install exact saved buffers? Original backups and current settings will be preserved.' if op=='apply' else 'Preview exact saved positions? Current settings will be preserved.'))
        if QMessageBox.question(dlg,'Apply to Mod' if op=='apply' else 'Preview',desc)!=QMessageBox.StandardButton.Yes:return
        started=time.monotonic(); app._stop_live(); app.busy=True
        try: result=library.use(mod,r['uid'],op)
        finally: app.busy=False
        app.cache_note.hide(); app.preview_positions=result['preview_positions'] if op=='preview' else None
        app.say('\n[Library 064C] DIRECT '+op.upper()+' HIT | '+r['uid']+' | no morphology worker started.\n')
        if op=='apply':app.say('[Library 064C] '+('Verified buffers installed.' if result['installed'] else 'Identical buffers already installed.')+'\n')
        app.status.setText('Library Preview ready.' if op=='preview' else 'Library buffers applied. Press F10 in game.')
        if result.get('warning'): app.say(result['warning']+'\n')
        app.viewer_mode.set('Comparison'); used=True
        if op=='preview': dlg.accept()
        else: refresh()
        app.show_full_body(operation_started=started)
    def rename_fn():
        r=selected()
        if r:
            name,ok=QInputDialog.getText(dlg,'Rename','Name (optional):',text=r.get('name',''))
            if ok:
                old=r.get('name') or 'Unnamed'; new=name.strip() or 'Unnamed'
                library.edit(mod,r['uid'],name=name)
                app.say('[Library 064E] RENAME | '+r['uid']+' | '+repr(old)+' -> '+repr(new)+'\n')
                refresh()
    def remove_fn():
        r=selected()
        if r and QMessageBox.question(dlg,'Delete','Remove this entry from the shared library? Installed buffers, originals and legacy recovery records will not change.')==QMessageBox.StandardButton.Yes:
            library.edit(mod,r['uid'],delete=True)
            app.say('[Library 064E] DELETE | '+r['uid']+' | '+repr(r.get('name') or 'Unnamed')+' | installed buffers and original backups unchanged.\n')
            refresh()
    def recover_fn():
        sub=QDialog(dlg); sub.setWindowTitle('Recover Legacy Settings'); sub.resize(550,340)
        lay=QVBoxLayout(sub); lay.addWidget(QLabel('Configurations without saved buffers. Load and generate a new result.'))
        t=table_for(lay,['Created','Name']);fill(t,legacy,lambda r:[date(r.get('created_at')),r.get('name') or 'Unnamed'])
        bar=QHBoxLayout();lay.addLayout(bar);button(bar,'Load Settings',sub.accept);button(bar,'Cancel',sub.reject)
        if sub.exec()==QDialog.DialogCode.Accepted and 0<=t.currentRow()<len(legacy):load_params(legacy[t.currentRow()]['parameters'])
    def save_fn(current):
        if app.busy or app.analyzed_mod!=os.path.abspath(mod) or os.path.abspath(app.mod.get())!=os.path.abspath(mod):raise ValueError('Mod changed or application busy.')
        name,ok=QInputDialog.getText(dlg,'Save Current Mod' if current else 'Save Generated Buffers','Name (optional):')
        if not ok:return
        result,created=(library.save_current(mod,name,defaults=engine.DEFAULT_CFG,presets=engine.PRESETS) if current else library.save_generated(mod,name))
        app.say('[Library 064D] '+('Saved manually' if created else 'Already saved')+' | '+result['uid']+' | '+str(result.get('settings_provenance','Unknown'))+'\n')
        refresh()
    preview=button(actions,'Preview',lambda:guard(lambda:use('preview')))
    apply=button(actions,'Apply to Mod',lambda:guard(lambda:use('apply')))
    load=button(actions,'Load Settings',lambda:guard(lambda:load_params((selected() if selected().get('metadata_recovery_066') else (selected().get('validations') or [selected()])[-1]).get('parameters'))))
    rename=button(actions,'Rename',lambda:guard(rename_fn));remove=button(actions,'Delete',lambda:guard(remove_fn))
    saves=QHBoxLayout();layout.addLayout(saves)
    save_current=button(saves,'Save Current Mod',lambda:guard(lambda:save_fn(True)))
    save_generated=button(saves,'Save Generated Buffers',lambda:guard(lambda:save_fn(False)))
    save_status=QLabel();save_status.setWordWrap(True);layout.addWidget(save_status)
    lower=QHBoxLayout();layout.addLayout(lower);recover=button(lower,'Recover Legacy Settings',lambda:guard(recover_fn));button(lower,'Refresh',lambda:guard(refresh));button(lower,'Close',dlg.reject)
    table.itemSelectionChanged.connect(update)
    refresh();app.say('[Patch 064D] Manual Buffer Saving & Metadata Recovery completed.\n');dlg.exec();return used
