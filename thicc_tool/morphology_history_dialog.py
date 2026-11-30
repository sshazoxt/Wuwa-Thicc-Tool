"""049I: configuration history and exact generation management."""
from datetime import datetime
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,
    QComboBox,QTableWidget,QTableWidgetItem,QAbstractItemView,QPushButton,
    QInputDialog,QMessageBox,QHeaderView)
import morphology_history as history
import generated_buffers as buffers


def show_history(app,mod,engine):
    dlg=QDialog(app); dlg.setWindowTitle('Configuration History — '+app.mod.get().rstrip('/\\').split('\\')[-1].split('/')[-1]); dlg.resize(1050,480)
    layout=QVBoxLayout(dlg)
    layout.addWidget(QLabel('Saved configurations. Loading settings does not apply buffers or change Anatomy.'))
    filters=QHBoxLayout(); layout.addLayout(filters)
    search=QLineEdit(); search.setPlaceholderText('Search name or UID…'); filters.addWidget(search,1)
    engines=QComboBox(); engines.addItems(['All engines','ADS','Legacy']); filters.addWidget(engines)
    order=QComboBox(); order.addItems(['Last used','Created']); filters.addWidget(order)
    table=QTableWidget(0,8); table.setHorizontalHeaderLabels(['Name','Engine','Created','Last used','Hips / Glutes / Thighs / Calves','Favorite','Buffers','Applied'])
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
    layout.addWidget(table,1)
    details=QLabel(); layout.addWidget(details)
    actions=QHBoxLayout(); layout.addLayout(actions)
    def btn(label,fn):
        w=QPushButton(label); actions.addWidget(w); w.clicked.connect(lambda checked=False: guarded(fn)); return w
    def guarded(fn):
        try: fn()
        except Exception as exc: QMessageBox.warning(dlg,'Configuration History',str(exc))
    rows=[]; all_rows=[]; applied=set()
    def selected():
        i=table.currentRow()
        return rows[i] if 0<=i<len(rows) else None
    def date(s):
        try: return datetime.fromisoformat(s).astimezone().strftime('%Y-%m-%d %H:%M:%S')
        except (TypeError,ValueError): return str(s or '')
    def refresh(uid=None, reload=True):
        previous=selected(); uid=uid or (previous or {}).get('uid')
        term=search.text().casefold().strip(); choice=engines.currentText()
        if reload:
            all_rows[:]=history.list_history(mod)
            inv=buffer_inventory(app,mod,engine)
            applied.clear(); applied.update(x['row']['uid'] for x in inv if x['applied'])
        rows[:]=[r for r in all_rows if (choice=='All engines' or r['engine']==('Direct Section' if choice=='ADS' else choice)) and term in (r.get('name','')+' '+r['uid']).casefold()]
        rows.sort(key=lambda r:r.get('created_at' if order.currentIndex()==1 else 'last_used',''),reverse=True)
        table.setRowCount(len(rows)); target=-1
        for i,r in enumerate(rows):
            a=r['parameters'].get('amounts',{})
            values=[r.get('name') or 'Unnamed', 'ADS' if r['engine']=='Direct Section' else r['engine'],date(r.get('created_at')),date(r.get('last_used')), ' / '.join(str(a.get(k,'—')) for k in ('hips','butt','thighs','calves')), 'Yes' if r.get('favorite') else 'No',str(len(r.get('generations',[]))), 'Yes' if r['uid'] in applied else 'No']
            for j,v in enumerate(values):
                item=QTableWidgetItem(v); item.setToolTip(r['uid']); table.setItem(i,j,item)
            if r['uid']==uid: target=i
        if rows: table.selectRow(target if target>=0 else 0)
        else: table.clearSelection()
        details.setText(f'{len(rows)} shown / {len(all_rows)} configurations')
    def save():
        name,ok=QInputDialog.getText(dlg,'Save current configuration','Name (optional):')
        if not ok: return
        row=history.record(mod,app.write_cfg(mod,dry=True),engine.DEFAULT_CFG,engine.PRESETS,'save',name=name if name.strip() else None)
        search.clear(); engines.setCurrentIndex(0); refresh(row['uid'])
    def rename():
        r=selected()
        if not r:return
        name,ok=QInputDialog.getText(dlg,'Rename configuration','Name:',text=r.get('name',''))
        if ok: history.edit(mod,r['uid'],name=name); refresh(r['uid'])
    def favorite():
        r=selected()
        if r: history.edit(mod,r['uid'],favorite=not r.get('favorite',False)); refresh(r['uid'])
    def load():
        r=selected()
        if r: app.load_history_parameters(r['parameters']); dlg.accept()
    def remove():
        r=selected()
        if not r:return
        if QMessageBox.question(dlg,'Delete configuration','Delete this saved configuration? Mod buffers will not be changed.')==QMessageBox.StandardButton.Yes:
            history.delete(mod,r['uid']); refresh()
    def use(operation):
        r=selected()
        if not r: return
        options=[x for x in buffer_inventory(app,mod,engine,r['uid']) if x['compatible']]
        if not options: raise ValueError('No compatible cached buffers. Use Load settings and generate a new result from Morphology.')
        item=options[0] if len(options)==1 else choose_buffer(dlg,options)
        if item is None: return
        if app.use_history_buffer(mod,item['row'],item['generation']['uid'],operation): dlg.accept()
    def manage():
        r=selected()
        if r and show_buffers(app,mod,engine,r['uid'],parent=dlg): dlg.accept()
        else: refresh()
    btn('Save current',save); btn('Load settings',load); btn('Rename',rename); btn('Favorite',favorite); btn('Delete',remove)
    actions=QHBoxLayout(); layout.addLayout(actions)
    btn('Preview',lambda:use('preview')); btn('Apply to Mod',lambda:use('apply')); btn('Manage Buffers',manage); btn('Close',dlg.reject)
    search.textChanged.connect(lambda _:guarded(lambda:refresh(reload=False))); engines.currentIndexChanged.connect(lambda _:guarded(lambda:refresh(reload=False))); order.currentIndexChanged.connect(lambda _:guarded(lambda:refresh(reload=False))); table.cellDoubleClicked.connect(lambda *_:guarded(load))
    refresh(); dlg.exec()



def buffer_inventory(app,mod,engine,configuration_uid=None):
    return buffers.inventory(mod,engine.find_ini(mod),app.write_cfg(mod,dry=True),engine.DEFAULT_CFG,engine.PRESETS,configuration_uid)


def generation_values(item):
    gen=item['generation']; row=item['row']
    try: stamp=datetime.fromisoformat(gen['created_at']).astimezone().strftime('%Y-%m-%d %H:%M:%S')
    except (KeyError,TypeError,ValueError): stamp=str(gen.get('created_at',''))
    size=sum(x.get('size',0) for x in gen.get('buffers',{}).values())/1048576
    return [row.get('name') or 'Unnamed','ADS' if gen.get('engine')=='Direct Section' else str(gen.get('engine','')),stamp,
            str(gen.get('identity',{}).get('engine_hash',''))[:12],str(gen.get('application_hash',''))[:12],f'{size:.2f} MiB',item['status'],
            'Yes' if item['applied'] else 'No',gen.get('uid','')]


def generation_table(layout):
    table=QTableWidget(0,9); table.setHorizontalHeaderLabels(['Configuration','Engine','Created','Engine version','Source version','Size','Compatibility','Applied','Generation UID'])
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
    layout.addWidget(table,1); return table


def fill_generations(table,items,uid=None):
    table.setRowCount(len(items)); target=0
    for i,item in enumerate(items):
        for j,value in enumerate(generation_values(item)):
            cell=QTableWidgetItem(value); cell.setToolTip(str(item['generation'].get('uid',''))); table.setItem(i,j,cell)
        if item['generation'].get('uid')==uid: target=i
    if items: table.selectRow(target)
    else: table.clearSelection(); table.setCurrentCell(-1,-1)


def choose_buffer(parent,items):
    dlg=QDialog(parent); dlg.setWindowTitle('Select Buffer Generation'); dlg.resize(1200,360)
    layout=QVBoxLayout(dlg); layout.addWidget(QLabel('Choose exact generated buffers. Current and older compatible versions are listed.'))
    table=generation_table(layout); fill_generations(table,items)
    actions=QHBoxLayout(); layout.addLayout(actions)
    use=QPushButton('Use selected'); cancel=QPushButton('Cancel'); actions.addWidget(use); actions.addWidget(cancel)
    use.clicked.connect(dlg.accept); cancel.clicked.connect(dlg.reject)
    if dlg.exec()!=QDialog.DialogCode.Accepted: return None
    index=table.currentRow(); return items[index] if 0<=index<len(items) else None


def show_buffers(app,mod,engine,configuration_uid=None,parent=None):
    dlg=QDialog(parent or app); dlg.setWindowTitle('Manage Buffers — '+app.mod.get().rstrip('/\\').split('\\')[-1].split('/')[-1]); dlg.resize(1250,480)
    layout=QVBoxLayout(dlg); label=QLabel('Stored generations. Applied is determined by both installed buffer hashes. Deleting cache never changes the mod or originals.'); label.setWordWrap(True); layout.addWidget(label)
    filters=QHBoxLayout(); layout.addLayout(filters)
    search=QLineEdit(); search.setPlaceholderText('Search configuration, UID or version…'); filters.addWidget(search,1)
    engines=QComboBox(); engines.addItems(['All engines','ADS','Legacy']); filters.addWidget(engines)
    states=QComboBox(); states.addItems(['All generations','Compatible','Applied','Incompatible / corrupt']); filters.addWidget(states)
    table=generation_table(layout); details=QLabel(); layout.addWidget(details)
    usage_label=QLabel(); usage_label.setWordWrap(True); layout.addWidget(usage_label)
    actions=QHBoxLayout(); layout.addLayout(actions); items=[]; all_items=[]; outcome={'used':False}
    def selected():
        i=table.currentRow(); return items[i] if 0<=i<len(items) else None
    def guarded(fn):
        try: fn()
        except Exception as exc: QMessageBox.warning(dlg,'Manage Buffers',str(exc))
    def display():
        old=selected(); uid=(old or {}).get('generation',{}).get('uid'); term=search.text().strip().casefold(); choice=engines.currentText(); state=states.currentIndex()
        items[:]=[x for x in all_items if term in ' '.join(generation_values(x)).casefold() and (choice=='All engines' or generation_values(x)[1]==choice) and (state==0 or state==1 and x['compatible'] or state==2 and x['applied'] or state==3 and not x['compatible'])]
        fill_generations(table,items,uid); details.setText(f'{len(items)} shown / {len(all_items)} generations')
    def refresh():
        all_items[:]=buffer_inventory(app,mod,engine,configuration_uid); display()
        u=buffers.buffer_usage(mod)
        usage_label.setText('Mod-wide buffer storage: %.2f MiB tracked (%d generations) | '
            '%.2f MiB unreferenced (%d folders, retained) | %d missing folders | %d unsafe entries' %
            (u['tracked_bytes']/1048576,u['generations'],u['unreferenced_bytes']/1048576,
             u['unreferenced_dirs'],u['missing_dirs'],u['unsafe_entries']))
    def use(operation):
        x=selected()
        if not x:return
        if not x['compatible']: raise ValueError('Selected generation is incompatible or corrupt.')
        if app.use_history_buffer(mod,x['row'],x['generation']['uid'],operation):
            outcome['used']=True; dlg.accept()
    def remove():
        x=selected()
        if not x:return
        if QMessageBox.question(dlg,'Delete generation','Delete selected cached buffers? Installed buffers and original backups will not be changed.')!=QMessageBox.StandardButton.Yes:return
        warning=buffers.delete_generation(mod,x['generation']['uid'])
        if warning: QMessageBox.warning(dlg,'Manage Buffers',warning)
        refresh()
    for title,fn in [('Preview',lambda:use('preview')),('Apply to Mod',lambda:use('apply')),('Delete Selected',remove),('Refresh',refresh),('Close',dlg.reject)]:
        b=QPushButton(title); actions.addWidget(b); b.clicked.connect(lambda checked=False,f=fn:guarded(f))
    search.textChanged.connect(lambda _:guarded(display)); engines.currentIndexChanged.connect(lambda _:guarded(display)); states.currentIndexChanged.connect(lambda _:guarded(display))
    refresh(); dlg.exec(); return outcome['used']
