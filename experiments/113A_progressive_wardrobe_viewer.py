"""113A — interactive progressive Wardrobe prototype; source-only."""
EXPERIMENT_INFO = {
    'description':'113A - Progressive Wardrobe & Manual Selection (Viewer)',
    'objective':'Inspect ambiguous local meshes and islands, choose an interpretation, assign draft roles',
    'visual':'PySide6/PyVista interactive Viewer and JSON draft','batch':False,'writes':False,
    'parameter_source':'protocol','source_only':True,
    'parameters':'Current whole-stream hypotheses; no production changes or anatomy publication',
}
import argparse
import os
from pathlib import Path
import time


def run(root,output):
    # Qt/VTK only in the interactive process, never in the data-path batch.
    os.environ.setdefault('QT_API','pyside6')
    from PySide6.QtCore import Qt,QTimer
    from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,
        QLabel,QPushButton,QComboBox,QTreeWidget,QTreeWidgetItem,QListWidget,QListWidgetItem,
        QAbstractItemView,QSplitter,QLineEdit,QCheckBox,QMessageBox,QFileDialog)
    import pyvista as pv
    from pyvistaqt import QtInteractor
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from _progressive_wardrobe import Session,Cancelled
    output=Path(output).resolve()
    if output.is_relative_to(Path(root).resolve(strict=True)):raise ValueError('Output must be outside source mod')
    output.mkdir(parents=True,exist_ok=False)
    app=QApplication.instance() or QApplication([])
    start=time.perf_counter()
    class Window(QMainWindow):
        def __init__(self):
            super().__init__(); self.setWindowTitle('113A — Progressive Wardrobe | EXPERIMENT ONLY'); self.resize(1350,800)
            self.session=None; self.executor=ThreadPoolExecutor(max_workers=1); self.future=None; self.pending=None
            self.epoch=0; self.cancel=None; self.h=None; self.cloud=None; self.island_rows=[]; self.page=0; self.seq=0
            self.closing=False; self.saved=False; self.dirty=False; self.failed=False; self.last_data=[]
            self.latencies=[]; self.dropped=0
            host=QWidget(); self.setCentralWidget(host); layout=QVBoxLayout(host)
            self.notice=QLabel('Current buffers • hypotheses only • no INI • no accepted anatomy'); layout.addWidget(self.notice)
            top=QHBoxLayout();layout.addLayout(top)
            self.open=QPushButton('Open mod folder…');top.addWidget(self.open);self.open.clicked.connect(self.change_mod)
            self.status=QLabel('Scanning physical buffers…');top.addWidget(self.status,1)
            self.save_button=QPushButton('Save experimental draft');top.addWidget(self.save_button);self.save_button.clicked.connect(self.save)
            self.load_button=QPushButton('Load experimental draft…');top.addWidget(self.load_button);self.load_button.clicked.connect(self.restore)
            split=QSplitter();layout.addWidget(split,1);left=QWidget();ll=QVBoxLayout(left);split.addWidget(left)
            self.filter=QLineEdit();self.filter.setPlaceholderText('Filter physical paths…');ll.addWidget(self.filter)
            self.tree=QTreeWidget();self.tree.setHeaderLabels(['Physical resource / hypothesis','Evidence','Geometry']);self.tree.setColumnWidth(0,360);self.tree.setColumnWidth(1,180);self.tree.setUniformRowHeights(True);ll.addWidget(self.tree,4)
            self.filter.textChanged.connect(self.filter_tree);self.tree.currentItemChanged.connect(self.chosen)
            self.detail=QLabel('Select a hypothesis or point-cloud candidate.');self.detail.setWordWrap(True);ll.addWidget(self.detail)
            row=QHBoxLayout();ll.addLayout(row);self.confirm=QPushButton('Confirm inspection hypothesis');self.confirm.clicked.connect(self.confirm_current);row.addWidget(self.confirm)
            self.clear=QPushButton('Clear roles of this hypothesis');self.clear.clicked.connect(self.clear_current);row.addWidget(self.clear)
            self.whole=QCheckBox('Whole mesh');self.whole.setChecked(True);self.whole.toggled.connect(self.request_selection);ll.addWidget(self.whole)
            self.islands=QListWidget();self.islands.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);ll.addWidget(self.islands,2);self.islands.itemSelectionChanged.connect(self.request_selection)
            pg=QHBoxLayout();ll.addLayout(pg);self.prev=QPushButton('Previous');self.next=QPushButton('Next');self.page_label=QLabel('Islands');pg.addWidget(self.prev);pg.addWidget(self.page_label,1);pg.addWidget(self.next)
            self.prev.clicked.connect(lambda:self.set_page(self.page-1));self.next.clicked.connect(lambda:self.set_page(self.page+1))
            roles=QHBoxLayout();ll.addLayout(roles);self.role=QComboBox();self.role.addItems(['Unassigned','Skin','Clothing','Frozen']);roles.addWidget(self.role)
            self.apply_role=QPushButton('Set role');self.apply_role.clicked.connect(lambda:self.assign(role=('unassigned','skin','garment','frozen')[self.role.currentIndex()]));roles.addWidget(self.apply_role)
            self.add_anatomy=QPushButton('Anatomy +');self.add_anatomy.clicked.connect(lambda:self.assign(anatomy=True));roles.addWidget(self.add_anatomy)
            self.remove_anatomy=QPushButton('Anatomy −');self.remove_anatomy.clicked.connect(lambda:self.assign(anatomy=False));roles.addWidget(self.remove_anatomy)
            right=QWidget();rl=QVBoxLayout(right);split.addWidget(right);split.setSizes([820,530]);bar=QHBoxLayout();rl.addLayout(bar)
            self.wire=QCheckBox('Wireframe');self.wire.toggled.connect(self.redraw);bar.addWidget(self.wire)
            self.all=QPushButton('All confirmed hypotheses');self.all.clicked.connect(self.show_all);bar.addWidget(self.all)
            reset=QPushButton('Reset camera');bar.addWidget(reset);reset.clicked.connect(lambda:self.plot.reset_camera())
            self.plot=QtInteractor(right,auto_update=False);rl.addWidget(self.plot.interactor,1);self.plot.set_background('#202733')
            self.timer=QTimer(self);self.timer.setInterval(40);self.timer.timeout.connect(self.poll);self.timer.start()
            self.debounce=QTimer(self);self.debounce.setSingleShot(True);self.debounce.setInterval(120);self.debounce.timeout.connect(self.render_selection)
            self.load(root)
        def set_status(self,s):self.status.setText(s);print('[113A] '+s,flush=True)
        def invalidate(self):
            self.epoch+=1;self.pending=None
            if self.cancel:self.cancel.set()
        def enqueue(self,kind,fn,*,latest=True):
            if latest:self.invalidate()
            self.pending=(self.epoch,kind,fn,time.perf_counter());self.launch()
        def launch(self):
            if self.future is not None or self.pending is None:return
            self.task=self.pending;self.pending=None;self.cancel=Event();self.future=self.executor.submit(self.task[2],self.cancel)
        def poll(self):
            if self.future is None or not self.future.done():return
            fut=self.future;self.future=None;epoch,kind,_,at=self.task
            try:
                value=fut.result()
                if epoch!=self.epoch:self.dropped+=1
                elif kind=='load':self.session=value;self.build_tree();self.set_status(f'Inventory ready in {time.perf_counter()-at:.3f}s | {len(value.viable)} viable hypotheses');self.update_actions()
                elif kind=='selection':
                    self.island_rows,data=value;self.page=0;self.fill_page();self.show_data(data,at)
                elif kind=='render':self.show_data(value,at)
                elif kind in ('assign','restore'):
                    self.dirty=True;self.fill_page();self.set_status('Experimental assignment updated; not accepted anatomy')
                elif kind=='save':
                    self.saved=value['verification']['passed'];self.dirty=not self.saved
                    self.set_status(f"Draft saved | source verification={self.saved} | conflicts={len(value['conflicts'])}")
                    if self.closing:
                        if self.saved:self.finish_close()
                        else:self.closing=False
            except Cancelled:self.dropped+=1
            except Exception as exc:
                if epoch==self.epoch:
                    self.failed=True;self.set_status(f'{kind} error: {exc}')
                    if self.closing:self.closing=False
            self.launch();self.update_actions()
        def load(self,path):
            p=Path(path).resolve(strict=True)
            if output.is_relative_to(p):raise ValueError('Output must be outside source mod')
            self.invalidate();self.session=None;self.h=None;self.cloud=None;self.last_data=[];self.island_rows=[];self.tree.clear();self.islands.clear();self.plot.clear();self.saved=False;self.dirty=False
            self.seq+=1;dest=output/f'mod_{self.seq:03d}';self.set_status('Scanning '+str(p));self.enqueue('load',lambda e:Session(p,dest));self.update_actions()
        def change_mod(self):
            if self.dirty:
                QMessageBox.information(self,'Unsaved draft','Save this experimental draft before changing mod.');return
            p=QFileDialog.getExistingDirectory(self,'Select source mod',str(self.session.root if self.session else root))
            if p:self.load(p)
        def build_tree(self):
            self.tree.blockSignals(True);self.tree.clear();s=self.session
            for g in s.groups:
                top=QTreeWidgetItem([g['index'],g['status'],f"{len(g['hypotheses'])} hypotheses"]);self.tree.addTopLevelItem(top)
                for h in g['hypotheses']:
                    r=s.records[h];m=r['metrics'];label=f"R{r['index_width_bytes']*8} | {r['position']}"
                    if h==g['preferred_hypothesis']:label+=' [diagnostic preference]'
                    ch=QTreeWidgetItem([label,r['result'],f"{m.get('islands',0)} islands / {m.get('triangles',0)} faces"]);top.addChild(ch)
                    ch.setData(0,Qt.ItemDataRole.UserRole,('mesh',h) if h in s.viable else None)
                    ch.setToolTip(0,label);ch.setToolTip(1,str(m))
            for path in sorted(s.point_paths):
                item=QTreeWidgetItem([path,'XYZ hypothesis','Point cloud only']);item.setData(0,Qt.ItemDataRole.UserRole,('cloud',path));self.tree.addTopLevelItem(item)
            other=QTreeWidgetItem(['Other physical records','Not confirmed meshes','Inventory only']);self.tree.addTopLevelItem(other)
            used={g['index'] for g in s.groups}|{r['position'] for r in s.viable.values()}|s.point_paths
            for p,r in s.rows.items():
                if p not in used:other.addChild(QTreeWidgetItem([p,r['status'],'']))
            self.tree.blockSignals(False);self.filter_tree(self.filter.text())
        def filter_tree(self,text):
            q=text.casefold()
            for i in range(self.tree.topLevelItemCount()):
                item=self.tree.topLevelItem(i);own=q in item.text(0).casefold();match=own
                for j in range(item.childCount()):
                    c=item.child(j);visible=own or q in c.text(0).casefold() or q in c.text(1).casefold();c.setHidden(not visible);match|=visible
                item.setHidden(not match)
        def chosen(self,item,old):
            if not self.session:return
            self.debounce.stop();self.invalidate();self.h=None;self.cloud=None;self.last_data=[];self.island_rows=[];self.page=0;self.fill_page();self.plot.clear();self.plot.render()
            value=item.data(0,Qt.ItemDataRole.UserRole) if item else None
            if not value:self.detail.setText('Select a viable hypothesis to inspect.');self.update_actions();return
            kind,key=value;s=self.session
            if kind=='mesh':
                self.h=key;r=s.viable[key];m=r['metrics'];self.detail.setText(f"{r['position']} | R{r['index_width_bytes']*8} | {m['islands']} islands | degenerate {m['degenerate_fraction']:.2%} | hypothesis only")
                self.whole.blockSignals(True);self.whole.setChecked(True);self.whole.blockSignals(False)
                self.enqueue('selection',lambda e:(s.islands(key),s.render_data([('mesh',key,None)],e)))
            else:
                self.cloud=key;self.detail.setText('Point cloud candidate; no faces or manual anatomical role.');self.enqueue('render',lambda e:s.render_data([('cloud',key,None)],e))
            self.set_status('Preparing selected geometry…');self.update_actions()
        def fill_page(self):
            selected={i.data(Qt.ItemDataRole.UserRole) for i in self.islands.selectedItems()};self.islands.blockSignals(True);self.islands.clear();s=self.session
            for i,n,f in self.island_rows[self.page*100:(self.page+1)*100]:
                role,anatomy=s.assignments.get((self.h,i),('unassigned',False)) if s else ('unassigned',False)
                item=QListWidgetItem(f'Island {i} | {n} vertices | {f} triangles | {role}'+(' | Anatomy' if anatomy else ''));item.setData(Qt.ItemDataRole.UserRole,i);self.islands.addItem(item);item.setSelected(i in selected)
            self.islands.blockSignals(False);self.page_label.setText(f'{self.page+1} / {max(1,(len(self.island_rows)+99)//100)} | {len(self.island_rows)} islands')
        def set_page(self,page):
            self.page=max(0,min(page,max(0,(len(self.island_rows)-1)//100)));self.fill_page();self.request_selection()
        def subset(self):return None if self.whole.isChecked() else tuple(sorted(i.data(Qt.ItemDataRole.UserRole) for i in self.islands.selectedItems()))
        def request_selection(self,*args):
            if self.h:self.invalidate();self.debounce.start()
        def render_selection(self):
            if not self.h or not self.session:return
            h=self.h;s=self.session;ids=self.subset()
            if ids==():self.last_data=[];self.plot.clear();self.plot.render();return
            self.enqueue('render',lambda e:s.render_data([('mesh',h,ids)],e));self.set_status('Preparing selection…')
        def show_all(self):
            s=self.session
            if not s or not s.confirmed:return
            self.debounce.stop();req=[('mesh',h,None) for h in s.confirmed.values()];self.enqueue('render',lambda e:s.render_data(req,e));self.detail.setText('All manually confirmed hypotheses; variants may overlap. Not an active assembled body.')
        def show_data(self,data,at):
            self.last_data=data;self.redraw();dt=time.perf_counter()-at;self.latencies.append(dt);self.set_status(f'View updated in {dt:.3f}s | {len(data)} geometry items')
        def redraw(self,*args):
            self.plot.clear();self.plot.set_background('#202733')
            for kind,key,data in self.last_data:
                if kind=='cloud':self.plot.add_mesh(pv.PolyData(data[0].copy()),style='points',point_size=3,render=False,reset_camera=False)
                else:
                    p,t,_,_=data;faces=np.column_stack((np.full(len(t),3,dtype=np.int64),t)).ravel()
                    self.plot.add_mesh(pv.PolyData(p.copy(),faces),style='wireframe' if self.wire.isChecked() else 'surface',color='#b7c9dd',render=False,reset_camera=False)
            self.plot.add_text('Experimental local hypotheses — no accepted anatomy',font_size=9);self.plot.add_axes()
            if self.last_data:self.plot.reset_camera(render=False)
            self.plot.render()
        def confirm_current(self):
            try:self.session.confirm(self.h);self.dirty=True;self.set_status('Inspection hypothesis confirmed manually (not anatomical approval)');self.update_actions()
            except Exception as exc:self.set_status(str(exc))
        def clear_current(self):
            if QMessageBox.question(self,'Clear draft roles','Clear assignments of this hypothesis?')==QMessageBox.StandardButton.Yes:
                self.session.clear(self.h);self.dirty=True;self.fill_page()
        def assign(self,role=None,anatomy=None):
            s=self.session;h=self.h;ids=self.subset();self.debounce.stop()
            self.enqueue('assign',lambda e:(s.assign(h,ids,role,anatomy)));self.update_actions()
        def update_actions(self):
            # Only draft-mutating work locks the selection; ordinary compaction
            # and scanning are asynchronous and newer view requests supersede old.
            active=self.future is not None or self.pending is not None; mutation=(self.future is not None and self.task[1] in ('assign','save','restore')) or (self.pending is not None and self.pending[1] in ('assign','save','restore'))
            self.tree.setEnabled(not mutation);self.islands.setEnabled(not mutation);self.whole.setEnabled(not mutation);self.prev.setEnabled(not mutation);self.next.setEnabled(not mutation)
            self.open.setEnabled(not mutation and not self.dirty and not self.closing)
            selected=self.session is not None and self.h is not None
            confirmed=selected and self.session.confirmed.get(self.session.viable[self.h]['index'])==self.h
            self.confirm.setEnabled(selected and not active);self.clear.setEnabled(confirmed and not active)
            for b in (self.apply_role,self.add_anatomy,self.remove_anatomy):b.setEnabled(confirmed and not active and bool(self.island_rows))
            self.save_button.setEnabled(self.session is not None and not mutation);self.load_button.setEnabled(self.session is not None and not mutation and not self.dirty);self.all.setEnabled(self.session is not None and bool(self.session.confirmed) and not mutation)
        def restore(self):
            if not self.session or self.dirty:return
            path,_=QFileDialog.getOpenFileName(self,'Load an experimental 113 draft',str(output),'JSON (*.json)')
            if path:
                s=self.session;self.debounce.stop();self.enqueue('restore',lambda e:s.restore(path));self.update_actions()
        def save(self):
            if self.session:
                s=self.session;self.debounce.stop();self.enqueue('save',lambda e:s.save());self.update_actions()
        def closeEvent(self,event):
            if self.closing:event.ignore();return
            if (self.future is not None and self.task[1] in ('assign','save','restore')) or (self.pending is not None and self.pending[1] in ('assign','save','restore')):
                event.ignore();self.set_status('Finish the current draft operation before closing.');return
            if self.session is not None:
                self.closing=True;event.ignore();self.save()
            else:
                self.closing=True;event.accept();self.finish_close()
        def finish_close(self):
            self.invalidate();self.timer.stop();self.debounce.stop();self.executor.shutdown(wait=False,cancel_futures=True)
            self.plot.close();self.hide();app.quit()
    w=Window();w.show();app.exec()
    # A stale scan cannot be interrupted inside 112; wait only after UI closes.
    w.executor.shutdown(wait=True,cancel_futures=True)
    import json
    report={'elapsed_seconds':time.perf_counter()-start,'view_latencies_seconds':w.latencies,'discarded_requests':w.dropped,
            'source_verification_passed':w.saved,'had_error':w.failed,'inspection_only':True,'anatomy_published':False}
    (output/'113A_summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('[113A] '+json.dumps(report),flush=True)
    if w.failed or not w.saved:raise RuntimeError('Interactive verification incomplete or failed; review console and draft')
    print('[Experiment 113A - Progressive Wardrobe & Manual Selection (Viewer)] completed.',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod first')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path(__file__).resolve().parents[1]/'experiment_results'/('113A_'+time.strftime('%Y%m%d_%H%M%S')))
    run(root,Path(target)/'113A_progressive_wardrobe_viewer')
