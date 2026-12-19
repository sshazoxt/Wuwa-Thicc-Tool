#! python3.10
from html import escape
import codecs,os,sys,json,subprocess,tempfile,pickle,time,shutil,traceback,struct,importlib
from pathlib import Path
from cache_storage import read_section, write_section, initialize as initialize_cache
os.environ['QT_API']='pyside6'
from PySide6.QtCore import QEvent,Qt,QTimer,QUrl,QItemSelectionModel
from PySide6.QtGui import QDesktopServices,QColor,QActionGroup
from PySide6.QtWidgets import *
HERE=os.path.dirname(os.path.abspath(__file__))
from wwmi_ini import FULL_BODY
from morphology_defaults import with_advanced_defaults, active_profile, switch_profile
sys.path.insert(0,HERE)
from morphology_help import HELP, help_label, help_widget, add_help
from workspace72 import setup_workspace, anatomy_log, say_plain, DiagnosticLog
class FocusWheelCombo(QComboBox):
    def wheelEvent(self, event):
        if self.hasFocus(): super().wheelEvent(event)
        else: event.ignore()

class FocusWheelSlider(QSlider):
    def wheelEvent(self, event):
        if self.hasFocus(): super().wheelEvent(event)
        else: event.ignore()

class FocusWheelSpin(QDoubleSpinBox):
    def wheelEvent(self, event):
        if self.hasFocus(): super().wheelEvent(event)
        else: event.ignore()

class Messages:
    def showwarning(self,t,m): QMessageBox.warning(QApplication.activeWindow(),t,m)
    def showinfo(self,t,m): QMessageBox.information(QApplication.activeWindow(),t,m)
    def showerror(self,t,m): QMessageBox.critical(QApplication.activeWindow(),t,m)
    def askyesno(self,t,m): return QMessageBox.question(QApplication.activeWindow(),t,m)==QMessageBox.StandardButton.Yes
messagebox=Messages()
class Var:
    def __init__(self,w): self.w=w
    def get(self):
        w=self.w
        if isinstance(w,QLineEdit): return w.text()
        if isinstance(w,QComboBox): return w.currentText()
        if isinstance(w,QCheckBox): return w.isChecked()
        return w.value()
    def set(self,v):
        w=self.w
        if isinstance(w,QLineEdit): w.setText(str(v))
        elif isinstance(w,QComboBox): w.setCurrentText(str(v))
        elif isinstance(w,QCheckBox): w.setChecked(bool(v))
        else: w.setValue(float(v))
class Label(QLabel):
    def config(self,**kw):
        if 'text' in kw: self.setText(kw['text'])
        if 'foreground' in kw: self.setStyleSheet('color:'+kw['foreground'])
class Table(QTableWidget):
    keys=['name','label','visibility','role','anatomy','region','zmin','zmax','verts']
    def __init__(self):
        super().__init__(0,10); self.setHorizontalHeaderLabels(['Part','Label','Status','Role','Anatomy','Region','Z min','Z max','Vertices','']); self.setColumnWidth(9,42); self.horizontalHeader().moveSection(9,1); self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.verticalHeader().hide(); self.setAlternatingRowColors(True); self.setShowGrid(False); self.verticalHeader().setDefaultSectionSize(34); self.setColumnWidth(0,230); self.setColumnWidth(1,130); self.setColumnWidth(2,86); self.setColumnWidth(3,92); self.setColumnWidth(4,78); self.dark=True; self.setMouseTracking(True)
    def mousePressEvent(self, event):
        # Explicit Ctrl+click toggle; leave Shift and ordinary selection to Qt.
        if (event.button() == Qt.MouseButton.LeftButton
                and event.modifiers() == Qt.KeyboardModifier.ControlModifier):
            index = self.indexAt(event.position().toPoint())
            if index.isValid():
                self._ctrl_row_press = True
                model = self.selectionModel()
                flags = QItemSelectionModel.SelectionFlag
                model.setCurrentIndex(index, flags.NoUpdate)
                model.select(index, flags.Toggle | flags.Rows)
                event.accept()
                return
        self._ctrl_row_press = False
        super().mousePressEvent(event)
    def mouseMoveEvent(self, event):
        # Pointer motion without a pressed button must never move the current row.
        if not event.buttons() & Qt.MouseButton.LeftButton:
            event.ignore()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if getattr(self, '_ctrl_row_press', False) and event.button() == Qt.MouseButton.LeftButton:
            self._ctrl_row_press = False
            event.accept()
            return
        super().mouseReleaseEvent(event)
    def mouseDoubleClickEvent(self, event):
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
    def selection(self): return sorted({i.row() for i in self.selectedIndexes() if not self.isRowHidden(i.row())})
    def get_children(self): return list(range(self.rowCount()))
    def delete(self,*a): self.setRowCount(0)
    def insert(self,*a,text,values,tags,row=None):
        r=self.rowCount() if row is None else row; self.insertRow(r)
        for c,v in enumerate((text,*values)): self.setItem(r,c,QTableWidgetItem(str(v)))
        self.item(r,tags=tags)
    def item(self,r,which=None,tags=None):
        if which=='text':
            item=super().item(r,0)
            return item.data(Qt.ItemDataRole.UserRole) or item.text()
        if tags:
            color=({'skin':'#a8d5aa','garment':'#a9c7ec','frozen':'#b1b1b8'} if self.dark else {'skin':'#237047','garment':'#315f91','frozen':'#66666f'})[tags[0]]; item=super().item(r,3); item.setForeground(QColor(color)); font=item.font(); font.setBold(True); item.setFont(font); return
        return super().item(r,which)
    def set(self,r,key,*value):
        i=super().item(r,self.keys.index(key))
        if value: i.setText(str(value[0]))
        return i.text()
ROLES = {"skin": "Skin", "garment": "Clothing", "frozen": "Frozen"}
ROLE_KEYS = {v: k for k, v in ROLES.items()}


def detection_score_text(ev):
    """Display partial evidence without inventing an exact final score."""
    coverage=ev.get('coverage')
    suffix=f' | Coverage: {100*coverage:.0f}%' if coverage is not None else ''
    if ev.get('early_exit'):
        partial=ev.get('partial_score'); bounds=ev.get('score_bounds')
        score=f'{partial:+.1f} / 100' if partial is not None else 'N/D'
        interval=f'{bounds[0]:+.1f} to {bounds[1]:+.1f}' if bounds and len(bounds)==2 else 'N/D'
        return f'Early Exit | Accumulated: {score} | Final range: {interval}'+suffix
    if ev.get('score') is not None:
        return f'Score: {ev["score"]:+.1f} / 100'+suffix
    if ev.get('fixed'):
        return 'Fixed component rule'
    return 'Score unavailable'+suffix


def detection_proposal_rows(changes,res):
    """Review actual changes and all proposed Skin parts, including unchanged ones."""
    changed={row[0] for row in changes}; anatomy=set(res['cfg']['anatomy'])
    rows=list(changes)
    for n,role,*_ in res['parts']:
        if role=='skin' and n not in changed:
            flag='Yes' if n in anatomy else 'No'
            source='ARF' if n in res.get('arf_recovered',[]) else 'Weighted / automatic'
            rows.append((n,'skin','skin',flag,flag,source))
    # Show Skin first, preserving the original order within each group.
    rows.sort(key=lambda row: row[2]!='skin')
    return [(*row,'Changed' if row[0] in changed else 'Unchanged') for row in rows]

SLIDERS = [("butt", "Glutes"), ("hips", "Hips"), ("thighs", "Thighs"), ("calves", "Calves")]
LANDMARKS = [("ankle", "Ankle"), ("knee", "Knee"), ("crotch", "Crotch"),
             ("apex", "Glute apex"), ("waist", "Waist"), ("hip_half", "Hip half-width"),
             ("cy", "Pelvis center (y)")]
BOUNCE_LABELS = {"normal": "Normal", "soft": "Soft", "medium": "Medium", "extra": "Extra"}
SETTINGS = os.path.join(HERE, "thicc_tool_settings.json")


ABOUT = """Author: sshazoxt
Indirect co-author / original script: Voidflaq

Geometry editor for Wuthering Waves mods.
Automatic classification is experimental; manual corrections take priority."""
MANUAL = """THICC TOOL — USER MANUAL

Open a mod folder to inspect its physical meshes and islands. Click Analyze to classify with the existing tools. Physical previews are hypotheses, not the active game assembly.
Skin deforms; Clothing follows the body; Frozen remains unchanged.
Anatomy is independent of role and visibility. Correct roles manually, then Save and analyze.
Double-click Part to view its geometry; double-click Label to rename a part. Show / hide changes the INI; refresh the game with F10.
Select parts and click View 3D geometry to inspect them. Ctrl+click toggles individual rows; Shift+click selects a range. Left drag rotates, right drag pans, and the wheel zooms. Screenshot saves a high-resolution PNG.
Preview computes deformation without replacing geometry buffers. Apply writes buffers; Restore recovers .orig geometry, not the INI.
Live Preview is optional and starts 600 ms after a changed slider is released. It stops automatically if the isolated computation exceeds two seconds. Manual Preview prepares a reusable Belly baseline. The viewer is shared between Wardrobe and Morphology. Use Home to load or manage mods; the diagnostic log remains visible in every section.
1.0 is the base contribution; 0 disables that contribution. Blank measurements are automatic. Only Normal bounce is implemented.
Library stores folder references, not copies. Analyze library runs diagnostics sequentially with each mod's saved settings. Cancel stops the batch; completed logs remain.
Keep backups of your mods."""

class App(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('Thicc Tool — WWMI | 2.2.10 · Workspace'); self.resize(1500,900); self.setMinimumSize(1000,650)
        self.preview_positions=None; self.busy=False; self.job=None; self.analysis=None; self.analyzed_mod=None; self.anatomy=set(); self.auto_lm={}; self.pending_mod=None; self.plot=None; self._populate_viewer=None; self._viewer_has_geometry=False; self._closing=False; self.library=[]; self.batch=None; self.library_last_dir=""
        self._body_catalog=None; self._body_source=None; self._body_key=None; self._body_model=None; self._wardrobe_dirty=False
        self._geometry_inspection=None; self._geometry_drafts={}
        self._physical_view=None; self._physical_presented=False; self._physical_failed_body=None
        self._physical_open_analysis=None  # one ordinary Analyze after an actual open
        self._wardrobe_presented=None; self._measurement_draft=None
        self._morphology_binding=None; self._morphology_loaded=None
        try: self._distribution_version=(Path(HERE).parent/'VERSION').read_text(encoding='utf-8-sig').strip()
        except OSError: self._distribution_version='unknown'
        self.setWindowTitle('Thicc Tool — WWMI | '+self._distribution_version+' · Workspace')
        self._update_result={'state':'unchecked','installed':self._distribution_version}; self._update_checking=False
        self._build(); self._load_settings(); self._setup_live()
        self.say("[Patch 72] Workspace Navigation & UX Foundation completed.\n[Patch 72B] Viewer Diagnostic Cleanup completed.\n")
        self._update_poll=QTimer(self); self._update_poll.setInterval(150); self._update_poll.timeout.connect(self._poll_update_check)
        QTimer.singleShot(1000,self._start_update_check)
    def _build(self):
        root=QWidget(); self.setCentralWidget(root); self.main=root; l=QVBoxLayout(root); l.setContentsMargins(16,12,16,12); l.setSpacing(10)
        def button(layout,text,fn):
            b=QPushButton(text); b.clicked.connect(lambda checked=False:fn()); layout.addWidget(b); return b
        def combo(items):
            w=FocusWheelCombo(); w.setFocusPolicy(Qt.FocusPolicy.StrongFocus); w.addItems(list(items)); return Var(w)
        def check(text,value=False):
            w=QCheckBox(text); w.setChecked(value); return Var(w)
        bar=QHBoxLayout(); l.addLayout(bar)
        self.mod=Var(QLineEdit()); self.mod.w.setPlaceholderText('Mod folder'); self.mod.w.setToolTip('Path to the current WWMI mod folder. Press Enter to inspect its buffers.'); bar.addWidget(self.mod.w,1)
        self.mod.w.returnPressed.connect(lambda:self.load_mod_folder(self.mod.get()))
        self.mod.w.textChanged.connect(self._physical_path_changed)
        button(bar,'Browse…',self.pick).setToolTip('Select a WWMI mod folder.')
        self.home_actions=QHBoxLayout(); self.home_actions.setSpacing(8)
        self.analyze_btn=QToolButton(); self.analyze_btn.setText('Analyze'); self.analyze_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.analyze_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.analyze_btn.clicked.connect(lambda checked=False:self.analyze())
        self.analyze_btn.setToolTip('Analyze the current mod, or open more analysis options.')
        am=QMenu(self.analyze_btn)
        self.analyze_current_action=am.addAction('Analyze',lambda:self.analyze())
        self.analyze_current_action.setToolTip('Reuse compatible cached analysis when available.')
        self.force_current_action=am.addAction('Force analyze',lambda:self.analyze(force=True))
        self.force_current_action.setToolTip('Rebuild the detection and review its proposed assignments.')
        am.addSeparator()
        am.addAction('Analyze library',lambda:self.analyze_library()).setToolTip('Analyze saved mod folders, preferring compatible cache.')
        am.addAction('Force analyze library',lambda:self.analyze_library(force=True)).setToolTip('Rebuild analysis for saved mod folders.')
        am.setToolTipsVisible(True); self.analyze_btn.setMenu(am); self.home_actions.addWidget(self.analyze_btn,1)
        self.library_btn=button(self.home_actions,'Library',self.manage_library); self.library_btn.setToolTip('Manage your saved mod folders.')
        self.open_folder_btn=button(self.home_actions,'Open folder',self.open_folder); self.open_folder_btn.setToolTip('Open the current mod folder in File Explorer.')
        self.home_actions.setStretch(1,1); self.home_actions.setStretch(2,1)
        vertical=QSplitter(Qt.Orientation.Vertical); l.addWidget(vertical,1); split=QSplitter(Qt.Orientation.Horizontal)
        left=QWidget(); left.setObjectName("workspacePanel"); ll=QVBoxLayout(left); ll.setContentsMargins(12,12,12,12); ll.setSpacing(8); wardrobe_title=QLabel("Wardrobe"); wardrobe_title.setObjectName("sectionHeading"); wardrobe_header=QHBoxLayout(); wardrobe_header.addWidget(wardrobe_title); wardrobe_header.addStretch(); ll.addLayout(wardrobe_header)
        warning=QLabel('Weighted automatic classification (002). Hover over Role for score and evidence; review in 3D.'); warning.setWordWrap(True); warning.setObjectName('warning'); ll.addWidget(warning); self.wardrobe_warning=warning
        self.physical_refresh_button=button(wardrobe_header,'Inspect buffers',self._inspect_buffers_clicked); self.physical_refresh_button.setToolTip('Open physical geometry independently of Analyze. Refresh if buffers changed.'); self.physical_analyze_button=button(wardrobe_header,'Analyze',self.analyze); self.physical_analyze_button.hide(); self.physical_authored_button=button(wardrobe_header,'Authored draws',self._physical_authored_draws); self.physical_authored_button.hide()
        self.physical_scope_row=QWidget(); physical_scope_layout=QHBoxLayout(self.physical_scope_row); physical_scope_layout.setContentsMargins(0,0,0,0); physical_scope_layout.addWidget(QLabel('Geometry group')); self.physical_scope=FocusWheelCombo(); physical_scope_layout.addWidget(self.physical_scope,1); self.physical_scope.currentIndexChanged.connect(self._physical_scope_changed); self.physical_scope_row.hide(); ll.addWidget(self.physical_scope_row)
        self.physical_ini_body_row=QWidget(); ini_body_layout=QHBoxLayout(self.physical_ini_body_row); ini_body_layout.setContentsMargins(0,0,0,0); ini_body_layout.addWidget(QLabel('Body / variant')); self.physical_ini_body=FocusWheelCombo(); ini_body_layout.addWidget(self.physical_ini_body,1); self.physical_ini_body.currentIndexChanged.connect(self._physical_ini_body_changed); self.physical_ini_body_row.hide(); ll.addWidget(self.physical_ini_body_row)
        self.cache_note=QLabel(''); self.cache_note.setWordWrap(True); self.cache_note.hide(); ll.addWidget(self.cache_note); self.mod.w.textChanged.connect(lambda _:self.cache_note.hide())
        self._virtual_groups={}; self._virtual_parent={}; self._virtual_active=set(); self._virtual_hidden=set(); self._virtual_base_roles={}; self._virtual_specs={}; self._virtual_roles={}; self._virtual_labels={}
        self.body_selector_row=QWidget(); body_row=QHBoxLayout(self.body_selector_row); body_row.setContentsMargins(0,0,0,0)
        body_row.addWidget(QLabel('Body / variant')); self.body_selector=FocusWheelCombo(); self.body_selector.setFocusPolicy(Qt.FocusPolicy.StrongFocus); body_row.addWidget(self.body_selector,1)
        self.body_selector.currentIndexChanged.connect(self._body_changed); self.body_selector_row.hide(); ll.addWidget(self.body_selector_row)
        self.body_notice=QLabel(''); self.body_notice.setWordWrap(True); self.body_notice.hide(); ll.addWidget(self.body_notice)
        self.tree=Table(); ll.addWidget(self.tree,1); self.tree.cellDoubleClicked.connect(self.part_double_clicked); self.tree.cellClicked.connect(self.visibility_clicked); self.tree.horizontalHeaderItem(0).setToolTip("Double-click a Part to view its geometry"); self.tree.horizontalHeaderItem(1).setToolTip("Double-click a Label to rename it")
        row=QHBoxLayout(); ll.addLayout(row)
        self._physical_edit_controls=[button(row,ROLES[k],lambda k=k:self.set_role(k)) for k in ROLES]
        self.wardrobe_visibility_button=button(row,'Show / hide',self.toggle_visibility); self.wardrobe_visibility_button.setToolTip("Immediately save selected DrawIndexed visibility to the INI")
        row=QHBoxLayout(); ll.addLayout(row); self._physical_edit_controls.extend([button(row,'+ Anatomy',lambda:self.set_anatomy(True)),button(row,'− Anatomy',lambda:self.set_anatomy(False))]); self.wardrobe_save_button=button(row,'Save and analyze',self.save_anatomy); self.wardrobe_reset_button=button(row,'Reset automatic',self.reset_auto); self._physical_assignment_buttons=tuple(self._physical_edit_controls); self._physical_edit_controls.extend([self.wardrobe_visibility_button,self.wardrobe_save_button,self.wardrobe_reset_button]); self.tree.itemSelectionChanged.connect(self._physical_selection_changed)
        center=QWidget(); center.setObjectName("workspacePanel"); cl=QVBoxLayout(center); cl.setContentsMargins(12,12,12,12); viewer_title=QLabel("3D Viewer · Selected parts"); viewer_title.setObjectName("sectionHeading"); cl.addWidget(viewer_title)
        row=QHBoxLayout(); cl.addLayout(row); self.viewer_mode=combo(['Current','Original','Preview','Comparison','Displacement']); row.addWidget(self.viewer_mode.w); self.wire=check('Wireframe'); row.addWidget(self.wire.w); button(row,'View 3D geometry',self.view3d).setObjectName('primary')
        self.viewer_status=QLabel("3D engine: starting…"); self.viewer_status.setWordWrap(True); cl.addWidget(self.viewer_status)
        self.viewhost=QFrame(); self.viewhost.setObjectName("viewerHost"); self.viewlayout=QVBoxLayout(self.viewhost); self.viewlayout.setContentsMargins(0,0,0,0); self.placeholder=QLabel('Open a mod to inspect its physical geometry. Analyze when ready to classify.'); self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter); self.placeholder.setWordWrap(True); self.viewlayout.addWidget(self.placeholder,1); cl.addWidget(self.viewhost,1)
        row=QHBoxLayout(); cl.addLayout(row); button(row,'Front',lambda:self.camera('xz')); button(row,'Side',lambda:self.camera('yz')); button(row,'Perspective',lambda:self.camera('iso')); button(row,'Fit',lambda:self.camera('fit')); button(row,'Screenshot',self.viewer_screenshot).setToolTip('Save a high-resolution PNG of the current 3D view.')
        right=QStackedWidget(); right.setObjectName("inspector"); self.workspace_tabs=right; split.addWidget(right); split.addWidget(center); right.addWidget(left); shape=QWidget(); shape.setObjectName("workspacePanel"); sh=QVBoxLayout(shape); sh.setContentsMargins(12,12,12,12); sh.setSpacing(8); scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame); scroll.setWidget(shape); right.addWidget(scroll); self.morph_engine=combo(['Legacy','Direct Section']); self.morph_engine.w.hide(); self.engine_tabs=QTabBar(); self.engine_tabs.addTab('Legacy'); self.engine_tabs.addTab('ADS'); sh.addWidget(self.engine_tabs); self.morph_body_row=QWidget(); morph_body_layout=QHBoxLayout(self.morph_body_row); morph_body_layout.setContentsMargins(0,0,0,0); morph_body_layout.addWidget(QLabel('Body / variant')); self.morph_body_selector=FocusWheelCombo(); morph_body_layout.addWidget(self.morph_body_selector,1); self.morph_body_selector.currentIndexChanged.connect(self._morph_body_changed); self.morph_body_row.hide(); sh.addWidget(self.morph_body_row); self.morphology_group_notice=QLabel(''); self.morphology_group_notice.setWordWrap(True); self.morphology_group_notice.hide(); sh.addWidget(self.morphology_group_notice); button(sh,'Configuration History',self.configuration_history); button(sh,'Manage Buffers',self.manage_buffers)
        self.direct_warning=QWidget(); warning_layout=QHBoxLayout(self.direct_warning); warning_layout.setContentsMargins(0,0,0,0); warning_layout.setSpacing(8)
        warning_icon=QLabel(); warning_icon.setPixmap(self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning).pixmap(20,20)); warning_layout.addWidget(warning_icon,0,Qt.AlignmentFlag.AlignTop)
        warning_text=QLabel('ADS — adaptive Anny reference curves. Extreme settings may cause deformation or clipping.'); warning_text.setObjectName('warning'); warning_text.setWordWrap(True); warning_layout.addWidget(warning_text,1); sh.addWidget(self.direct_warning); self.direct_warning.hide()
        self.engine_profiles={}; self._engine_loading=False; self.morph_engine.w.setToolTip('ADS: adaptive C2 Hips and Thighs profiles; Glutes and Calves retain their original fields.'); self.preset=combo(te.PRESETS); self.preset.set('pear'); sh.addWidget(help_label('Base shape','preset')[0]); sh.addWidget(self.preset.w); self.preset.w.currentTextChanged.connect(lambda _:self.apply_preset()); self.amount={}; self.depth_amount={}; self.width_labels={}; self.depth_rows={}
        for k,t in SLIDERS:
            if k in ('butt','thighs'):
                heading=QLabel('Pelvis' if k=='butt' else 'Legs'); heading.setObjectName('sectionHeading'); sh.addWidget(heading)
            label_row,label=help_label(t,k); self.width_labels[k]=(label,t); row=QHBoxLayout(); sh.addLayout(row); row.addWidget(label_row); label_row.setFixedWidth(150); slider=FocusWheelSlider(Qt.Orientation.Horizontal); slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus); slider.setRange(0,500 if k=='hips' else 200); spin=FocusWheelSpin(); spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus); spin.setRange(0,5 if k=='hips' else 2); spin.setDecimals(2); spin.setSingleStep(.05); spin.setValue(1); slider.setValue(100); slider.valueChanged.connect(lambda v,s=spin:s.setValue(v/100)); spin.valueChanged.connect(lambda v,s=slider:s.setValue(round(v*100))); row.addWidget(slider,1); spin.setFixedWidth(86); row.addWidget(spin); self.amount[k]=Var(spin)
            if k in ('hips','thighs'):
                panel=QWidget(); layout=QVBoxLayout(panel); layout.setContentsMargins(0,0,0,0); r=QHBoxLayout(); layout.addLayout(r); depth_label=help_label(t+' Depth (Y)',k+'_y')[0]; depth_label.setFixedWidth(150); r.addWidget(depth_label)
                d=FocusWheelSpin(); d.setRange(0,5 if k=='hips' else 2); d.setDecimals(2); d.setSingleStep(.05); sl=FocusWheelSlider(Qt.Orientation.Horizontal); sl.setRange(0,500 if k=='hips' else 200); sl.valueChanged.connect(lambda v,s=d:s.setValue(v/100)); d.valueChanged.connect(lambda v,s=sl:s.setValue(round(v*100))); r.addWidget(sl,1); d.setFixedWidth(86); r.addWidget(d); sh.addWidget(panel); self.depth_amount[k]=Var(d); self.depth_rows[k]=panel; panel.hide()
        heading=QLabel("Abdomen"); heading.setObjectName("sectionHeading"); abdomen_header=QHBoxLayout(); abdomen_header.addWidget(heading); abdomen_header.addStretch(); sh.addLayout(abdomen_header)
        # Belly basic and advanced share one persisted configuration, not preset amounts.
        from morphology.belly import LIMITS, basic_parameters
        row=QHBoxLayout(); sh.addLayout(row); belly_label=QLabel('Belly'); belly_label.setFixedWidth(150); row.addWidget(belly_label); add_help(row,'belly'); belly_row=row
        self.belly_advanced=QToolButton(); self.belly_advanced.setText('Advanced'); self.belly_advanced.setCheckable(True); self.belly_advanced.setToolTip('Advanced starts from the current basic profile. Returning to Basic uses the universal amount.'); abdomen_header.addWidget(self.belly_advanced); self.belly_advanced.setStyleSheet('padding: 4px 8px;')
        def belly_control(layout, lo, hi, value, scale=1000, label=None, existing=None):
            row=existing if existing is not None else QHBoxLayout()
            if existing is None: layout.addLayout(row)
            if label is not None: label.setFixedWidth(150); row.addWidget(label)
            slider=FocusWheelSlider(Qt.Orientation.Horizontal); slider.setRange(round(lo*scale),round(hi*scale)); slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            spin=FocusWheelSpin(); spin.setRange(lo,hi); spin.setDecimals(2 if scale==100 else 3); spin.setSingleStep(.01); spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            spin.setValue(value); slider.setValue(round(value*scale)); slider.valueChanged.connect(lambda v:spin.setValue(v/scale)); spin.valueChanged.connect(lambda v:slider.setValue(round(v*scale)))
            row.addWidget(slider,1); spin.setFixedWidth(86); row.addWidget(spin); return slider,spin
        self.belly_slider,self.belly_amount=belly_control(sh,0.,1.,0.,100,existing=belly_row)
        self.belly_group=QGroupBox('Belly advanced controls'); bl=QVBoxLayout(self.belly_group); self.belly_controls={}
        for key,(lo,hi) in LIMITS.items():
            _,spin=belly_control(bl,lo,hi,basic_parameters(0)[key],label=help_label(key.title(),key)[0]); self.belly_controls[key]=spin
        sh.addWidget(self.belly_group); self.belly_group.hide()
        def belly_mode(advanced):
            if advanced:
                for k,v in basic_parameters(self.belly_amount.value()).items(): self.belly_controls[k].setValue(v)
            self.belly_group.setVisible(advanced); self.belly_slider.setEnabled(not advanced); self.belly_amount.setEnabled(not advanced)
        self.belly_advanced.toggled.connect(belly_mode)
        self.advanced_toggle=QToolButton(); self.advanced_toggle.setText('Advanced morphology settings'); self.advanced_toggle.setCheckable(True); self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon); self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow); sh.addWidget(self.advanced_toggle)
        advanced_body=QWidget(); advanced_layout=QVBoxLayout(advanced_body); advanced_layout.setContentsMargins(0,0,0,0); sh.addWidget(advanced_body); advanced_body.hide()
        def toggle_advanced(opened):
            advanced_body.setVisible(opened); self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
        self.advanced_toggle.toggled.connect(toggle_advanced)
        self.relative_silhouette=check('Relative silhouette calibration (experimental)'); advanced_layout.addWidget(help_widget(self.relative_silhouette.w,'relative'))
        row=QHBoxLayout(); advanced_layout.addLayout(row); row.addWidget(QLabel('Target strength')); add_help(row,'target'); spin=FocusWheelSpin(); spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus); spin.setRange(0,2); spin.setDecimals(2); spin.setSingleStep(.1); spin.setValue(1); row.addWidget(spin); self.silhouette_strength=Var(spin)
        profile=QGroupBox('Coupled hip-thigh profile (experimental)'); profile.setCheckable(True); profile.setChecked(False)
        self.hip_profile_group=profile; self.hip_profile={}; pl=QFormLayout(profile)
        for key,label,lo,hi,default in [('upper','Upper spread',.5,2.5,1.4),('lower','Lower spread',.5,2.5,1.65),('peak','Peak height offset',-.3,.3,0.)]:
            spin=FocusWheelSpin(); spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus); spin.setRange(lo,hi); spin.setDecimals(2); spin.setSingleStep(.05); spin.setValue(default); pl.addRow(help_label(label,key)[0],spin); self.hip_profile[key]=Var(spin)
        pl.addRow(help_label('Profile help','coupled')[0]); advanced_layout.addWidget(profile)
        def engine_options():
            legacy=self.morph_engine.get()=='Legacy'
            self.direct_warning.setVisible(not legacy)
            for k,panel in self.depth_rows.items():
                panel.setVisible(not legacy); label,title=self.width_labels[k]; label.setText(title if legacy else title+' Width (X)')
            self.hip_profile_group.setEnabled(legacy)
            self.relative_silhouette.w.setEnabled(legacy)
            self.silhouette_strength.w.setEnabled(legacy)
        self.morph_engine.w.currentTextChanged.connect(lambda _:engine_options())
        engine_options()
        self.engine_tabs.currentChanged.connect(self._switch_morphology_engine)
        self.direction = {}
        directional = QGroupBox('Directional expansion (experimental)'); directional.setCheckable(True); directional.setChecked(False)
        dl=QGridLayout(directional); dl.addWidget(QLabel('Region'),0,0); dl.addWidget(QLabel('X · Width'),0,1); dl.addWidget(QLabel('Y · Depth'),0,2)
        for i,(key,label) in enumerate(SLIDERS,1):
            dl.addWidget(help_label(label,'direction')[0],i,0); pair=[]
            for j in (1,2):
                spin=FocusWheelSpin(); spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus); spin.setRange(0,2); spin.setDecimals(2); spin.setSingleStep(.1); spin.setValue(1); dl.addWidget(spin,i,j); pair.append(Var(spin))
            self.direction[key]=pair
        self.direction_group=directional; advanced_layout.addWidget(directional)
        note=QLabel('1 = unchanged; 0 = no contribution on that axis. Groin fill remains independent. Non-neutral settings skip thigh rounding.'); note.setWordWrap(True); advanced_layout.addWidget(note)
        self.arm_protection=check("Advanced arm protection (experimental)"); advanced_layout.addWidget(help_widget(self.arm_protection.w,'arms'))
        self.advanced_clothing=check("Advanced clothing adaptation (experimental)"); advanced_layout.addWidget(help_widget(self.advanced_clothing.w,'clothing'))
        self.inner=check('Fill inner thigh gap'); self.virtual=check('Morphological groin fold',True); self.rounding=check('Thigh rounding',True)
        advanced_layout.addWidget(help_widget(self.inner.w,'inner')); self.inner.w.setToolTip(HELP["inner"][1]+" Uses the rounded inner-knee transition.")
        for v,k in ((self.virtual,'virtual'),(self.rounding,'rounding')): advanced_layout.addWidget(help_widget(v.w,k))
        self.rounding.w.setToolTip(HELP['rounding'][1]+' Final morphological regularization remains available.')
        advanced_layout.addWidget(QLabel('1.0 = base contribution · 0 = no contribution')); self.bounce=combo(BOUNCE_LABELS.values()); advanced_layout.addWidget(help_label('Bounce · only Normal available','bounce')[0]); advanced_layout.addWidget(self.bounce.w); self.shading=combo(['Original','Adaptive','Legacy','Geometric']); advanced_layout.addWidget(help_label('Surface shading','shading')[0]); advanced_layout.addWidget(self.shading.w); self.field_mode=combo(['Legacy','Continuous']); advanced_layout.addWidget(help_label('Deformation field','field')[0]); advanced_layout.addWidget(self.field_mode.w); self.taubin=check("Taubin displacement smoothing (experimental)"); advanced_layout.addWidget(help_widget(self.taubin.w,'taubin'))
        self.final_reg_group=QGroupBox('Final morphological regularization (experimental)'); self.final_reg_group.setCheckable(True); self.final_reg_group.setChecked(False)
        rl=QFormLayout(self.final_reg_group); self.final_reg_controls={}
        for key,label,default in [('strength','Strength',0.35),('tolerance','Noise tolerance',0.20)]:
            spin=FocusWheelSpin(); spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus); spin.setRange(0,1); spin.setDecimals(2); spin.setSingleStep(.05); spin.setValue(default)
            rl.addRow(help_label(label,key)[0],spin); self.final_reg_controls[key]=Var(spin)
        rl.addRow(help_label('Regularization help','regularization')[0]); advanced_layout.addWidget(self.final_reg_group); sh.addStretch(); actions=QWidget(); al=QHBoxLayout(actions); al.setContentsMargins(0,0,0,0); al.setSpacing(5); self.body_preview_button=button(al,'Preview (no buffer writes)',self.preview); self.body_apply_button=button(al,'Apply to mod',self.apply); self.body_apply_button.setObjectName('primary'); button(al,'Restore original',self.restore);
        for b in actions.findChildren(QPushButton): b.setMinimumHeight(32); b.setStyleSheet('font-size: 12px; padding: 4px 6px;')
        measures=QDialog(self); measures.setWindowTitle('Measurements'); measures.resize(480,360); ml=QFormLayout(measures); self.measurements=measures; self.lm={}; self.wardrobe_measurements_button=button(wardrobe_header,'Measurements',measures.exec); self.wardrobe_measurements_button.setToolTip('View or edit the existing anatomical landmark measurements.'); self._physical_edit_controls.append(self.wardrobe_measurements_button)
        for k,t in LANDMARKS: self.lm[k]=Var(QLineEdit()); self.lm[k].w.setPlaceholderText('Automatic'); ml.addRow(t,self.lm[k].w)
        close_measure=QPushButton('Close'); close_measure.clicked.connect(measures.accept); ml.addRow(close_measure); split.setSizes([940,470]); right.setMinimumWidth(350); split.setStretchFactor(0,2); split.setStretchFactor(1,1); self.workspace_split=split; self.vertical_split=vertical
        logbox=QWidget(); logbox.setObjectName("workspacePanel"); logl=QVBoxLayout(logbox); logl.setContentsMargins(12,8,12,10); row=QHBoxLayout(); logl.addLayout(row); log_title=QLabel('Diagnostic log'); log_title.setObjectName('sectionHeading'); row.addWidget(log_title); row.addStretch(); button(row,'Copy',lambda:QApplication.clipboard().setText(self.log.toPlainText())); button(row,'Clear',lambda:self.log.clear()); self.log=DiagnosticLog(); self.log.setOpenLinks(False); self.log.setOpenExternalLinks(False); self.log.anchorClicked.connect(lambda url:self.show_assignment_guide() if url.toString()=='thicc:anatomy' else None); self.log.setObjectName('diagnosticLog'); self.log.setReadOnly(True); logl.addWidget(self.log); self.logbox=logbox; logbox.setMinimumHeight(110); self.status=Label('Select a WWMI mod folder.'); self.status.setObjectName('footer'); footer=QHBoxLayout(); l.addLayout(footer); footer.addWidget(self.status,1); brand=QLabel('Thicc Tool · Morphology editor · WWMI'); brand.setObjectName('footerBrand'); self.update_notice=QPushButton('Update available'); self.update_notice.setObjectName('updateNotice'); self.update_notice.setStyleSheet('QPushButton {color:#e8bc75; font-weight:600; padding:3px 8px;}'); self.update_notice.setToolTip('Check the new stable release in About.'); self.update_notice.clicked.connect(lambda checked=False:self.about()); self.update_notice.hide(); footer.addWidget(self.update_notice); footer.addWidget(brand,0,Qt.AlignmentFlag.AlignRight)
        self.experiment_status=QLabel('Experiments — Ready'); self.experiment_status.setObjectName('footer'); l.addWidget(self.experiment_status)
        from experiment_workspace import ExperimentWorkspace
        self.experiments=ExperimentWorkspace(self,HERE,te.find_ini); setup_workspace(self,vertical,split,right,center,self.experiments,logbox,actions); vertical.setSizes([650,180])
        self._wardrobe_panel=left; left.installEventFilter(self)
        for title,items in [('File',[('Browse folder',self.pick),('Open folder',self.open_folder),('Exit',self.close)]),('Tools',[('Analyze',self.analyze),('Show / hide',self.toggle_visibility)]),('View',[]),('Help',[('Manual',self.manual),('Anatomical assignments',self.show_assignment_guide),('About',self.about)])]:
            menu=self.menuBar().addMenu(title)
            for text,fn in items: menu.addAction(text,fn)
            if title=='View':
                theme_menu=menu.addMenu('Theme'); self.theme_group=QActionGroup(self); self.theme_group.setExclusive(True); self.theme_actions={}
                for mode in ('Dark','Light'):
                    action=theme_menu.addAction(mode); action.setCheckable(True); self.theme_group.addAction(action); self.theme_actions[mode]=action
                    action.triggered.connect(lambda checked=False,m=mode:self.set_theme(m))
        self.live_check=QCheckBox('Live Preview'); self.live_check.setToolTip('Preview after release and 600 ms idle; 2 s computation budget. No writes.'); al.insertWidget(0,self.live_check); self.live_status=QLabel('Live off'); al.insertWidget(1,self.live_status); self.set_theme('Dark'); self._load_morphology_values({})
    def _adopt_live_cache(self,work):
        src=Path(work,'belly_baseline.pkl')
        if src.is_file():
            try: os.replace(src,self._live_cache)
            except OSError: pass

    def _setup_live(self):
        self._live_cache_dir=tempfile.TemporaryDirectory(prefix="thicc-live-cache-"); self._live_cache=Path(self._live_cache_dir.name,"belly_baseline.pkl")
        self._live_job=None; self._live_generation=0; self._live_drag=set(); self._live_dirty=False
        self._live_delay=QTimer(self); self._live_delay.setSingleShot(True); self._live_delay.setInterval(600); self._live_delay.timeout.connect(self._start_live)
        self._live_poll=QTimer(self); self._live_poll.setInterval(40); self._live_poll.timeout.connect(self._poll_live)
        self.live_check.toggled.connect(self._live_toggle)
        page=self.workspace_tabs.widget(1)
        for w in page.findChildren(QSlider):
            w.sliderPressed.connect(lambda w=w:self._live_pressed(w))
            w.sliderReleased.connect(lambda w=w:self._live_released(w))
            w.valueChanged.connect(self._live_changed)
        for w in page.findChildren(QDoubleSpinBox): w.valueChanged.connect(self._live_changed)
        for w in page.findChildren(QComboBox): w.currentTextChanged.connect(self._live_changed)
        for w in page.findChildren(QCheckBox): w.toggled.connect(self._live_changed)
        for w in page.findChildren(QGroupBox):
            if w.isCheckable(): w.toggled.connect(self._live_changed)
        self.belly_advanced.toggled.connect(self._live_changed)
        self.mod.w.textChanged.connect(lambda _:self._stop_live())
        for v in self.lm.values():
            v.w.textChanged.connect(self._wardrobe_measurements_changed)
            v.w.textChanged.connect(self._live_changed)

    def _live_toggle(self, enabled):
        self._stop_live()
        self.live_status.setText('Live ready' if enabled else 'Live off')

    def _live_pressed(self,w):
        self._live_drag.add(w); self._live_delay.stop(); self._live_generation+=1
        if self._live_job: self._live_dirty=True

    def _live_released(self,w):
        self._live_drag.discard(w)
        if self._live_dirty and not self._live_drag and self.live_check.isChecked(): self._live_delay.start()

    def _live_changed(self,*args):
        if not self.live_check.isChecked() or self.busy or self._closing: return
        self._live_generation+=1; self._live_dirty=True
        self._live_delay.stop()
        if not self._live_drag: self._live_delay.start()

    def _stop_live(self):
        if not hasattr(self,'_live_delay'): return
        self._live_delay.stop(); self._live_generation+=1; self._live_dirty=False; self._live_drag.clear()
        if self._live_job:
            j=self._live_job
            if j['proc'].poll() is None:
                try: j['proc'].terminate()
                except OSError: pass
            # Poll until the child exits before removing its workspace.
        self.live_status.setText('Live ready' if self.live_check.isChecked() else 'Live off')

    def _start_live(self):
        if not self._live_dirty or self._live_drag or self.busy or not self.live_check.isChecked(): return
        if self._live_job: return  # latest request waits for the previous process to exit
        if not self.analysis or not self.analysis.get('ready') or self.analyzed_mod!=self._active_model():
            self._live_dirty=False; self.live_status.setText('Analyze first'); return
        if self._body_is_complex():
            self._live_dirty=False; self.live_status.setText('Live Preview for prepared bodies is pending'); return
        if self.analysis.get('multibuffer'):
            self._live_dirty=False; self.live_status.setText('Use Preview for multibuffer geometry'); return
        try:
            from live_preview import signature
            cfg=self._morphology_consumer_config(self.analyzed_mod)
            sig=signature(self.analyzed_mod,self.analysis['ini'],cfg.get('morphology_engine','Legacy'),cfg)
            work=tempfile.mkdtemp(prefix='thicc-live-'); request=Path(work,'request.json')
            request.write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
            from worker_process import spawn
            started=time.monotonic()
            proc=spawn('morphology_worker.py',self.analyzed_mod,work,'live',[str(self._live_cache)],Path(work,'worker.log'))
            self._live_job=dict(proc=proc,work=work,start=started,generation=self._live_generation,mod=self.analyzed_mod,signature=sig,expired=False,config=cfg)
            self._live_dirty=False; self.live_status.setText('Live computing…'); self._live_poll.start()
        except Exception:
            if 'work' in locals(): shutil.rmtree(work,ignore_errors=True)
            self._live_dirty=False; self.live_status.setText('Live error'); self.say('[Live] '+traceback.format_exc())

    def _poll_live(self):
        j=self._live_job
        if not j: self._live_poll.stop(); return
        elapsed=time.monotonic()-j['start']; proc=j['proc']
        if proc.poll() is None:
            if j['generation']!=self._live_generation or elapsed>=2.0:
                j['expired']=elapsed>=2.0 and j['generation']==self._live_generation
                try: proc.kill()
                except OSError: pass
            return
        self._live_job=None; self._live_poll.stop()
        try:
            current=j['generation']==self._live_generation and not self._live_drag and self.live_check.isChecked() and not self.busy and self.analyzed_mod==j['mod'] and self._active_model()==j['mod'] and self.analysis and self.analysis.get('ready')
            if not current: return
            if j['expired'] or elapsed>2.0:
                self.live_check.setChecked(False); self.live_status.setText('Live >2 s — use Preview'); self.say('[Live] Budget exceeded; automatic preview disabled. Manual Preview remains available.\n'); return
            if proc.returncode: raise RuntimeError(Path(j['work'],'worker.log').read_text(encoding='utf-8',errors='replace')[-2000:])
            from live_preview import signature
            if signature(j['mod'],self.analysis['ini'],j['config'].get('morphology_engine','Legacy'),j['config'])!=j['signature']:
                self.live_status.setText('Mod changed — Analyze'); return
            import numpy as np
            result=np.load(Path(j['work'],'positions.npy'),allow_pickle=False)
            self._adopt_live_cache(j['work'])
            self.preview_positions=result; self.viewer_mode.set('Preview'); self.show_full_body(live=True,live_started=j['start']); self.live_status.setText(f'Live rendering | {elapsed:.2f} s'); self.say(f'[Live] Preview computed in {elapsed:.3f} s (render excluded).\n[Live] amounts={j["config"].get("amounts",{})} belly={j["config"].get("belly_morphology",{})}\n')
        except Exception:
            self.live_check.setChecked(False); self.live_status.setText('Live error — use Preview'); self.say('[Live] '+traceback.format_exc())
        finally:
            shutil.rmtree(j['work'],ignore_errors=True)
            if self._live_dirty and not self._live_drag and self.live_check.isChecked() and not self._live_delay.isActive(): self._live_delay.start()

    def set_theme(self,mode):
        mode=mode if mode in ('Dark','Light') else 'Dark'
        self.theme_mode=mode; self.theme_actions[mode].setChecked(True)
        dark=mode=='Dark'
        bg,panel,field,alt,edge,fg,muted,hover,selected,accent = (
            ('#171717','#222222','#292929','#252525','#3c3c3c','#ededed','#a7a7a7','#343434','#37475a','#8db7e8') if dark else
            ('#f0f1f3','#ffffff','#f7f7f8','#fafafa','#d5d8dd','#24262a','#666b73','#e9edf2','#dce9fa','#3069a6'))
        self.tree.dark=dark
        self.setStyleSheet(f"""
            QWidget {{background:{bg};color:{fg};font-family:'Segoe UI';font-size:13px;}}
            QWidget#workspacePanel,QStackedWidget#inspector,QTabWidget::pane {{background:{panel};border:1px solid {edge};border-radius:10px;}}
            QLabel,QCheckBox {{background:transparent;}}
            QLabel#footerBrand {{color:{muted};font-size:12px;font-weight:600;padding:2px;}}
            QToolTip {{background:{panel};color:{fg};border:1px solid {edge};padding:5px;}}
            QLabel#sectionHeading {{font-size:15px;font-weight:700;padding:2px 0 5px;}}
            QLabel#warning {{color:{'#dfb77c' if dark else '#80531b'};font-size:12px;padding:3px 0;}}
            QLabel#footer {{color:{muted};font-size:12px;padding:5px 2px;}}
            QLineEdit,QPlainTextEdit,QTextBrowser,QComboBox,QDoubleSpinBox {{background:{field};border:1px solid {edge};border-radius:6px;padding:5px 8px;}}
            QLineEdit:focus,QComboBox:focus,QDoubleSpinBox:focus {{border-color:{accent};}}
            QTableWidget {{background:{panel};alternate-background-color:{alt};border:1px solid {edge};border-radius:7px;selection-background-color:{selected};selection-color:{fg};outline:0;}}
            QTableWidget::item {{padding:5px 8px;border-bottom:1px solid {edge};}}
            QTableWidget::item:hover:!selected {{background:{hover};}}
            QHeaderView::section {{background:{hover};color:{muted};font-weight:600;padding:9px 8px;border:0;border-bottom:1px solid {edge};}}
            QPushButton,QToolButton {{background:{field};border:1px solid {edge};border-radius:7px;padding:7px 10px;}}
            QPushButton:hover,QToolButton:hover {{background:{hover};border-color:{accent};}}
            QPushButton:pressed,QToolButton:pressed {{background:{selected};border-color:{accent};}}
            QPushButton#primary {{background:#396ca5;color:white;border-color:#507eaf;font-weight:600;}}
            QPushButton#primary:hover {{background:#487eb9;}}
            QPushButton#primary:pressed {{background:#2d537f;}}
            QPushButton:disabled,QToolButton:disabled {{color:{muted};background:{panel};border-color:{edge};}}
            QToolButton {{padding-right:24px;}}
            QToolButton::menu-button {{width:18px;border-left:1px solid {edge};}}
            QToolButton::menu-arrow {{width:8px;height:8px;}}
            QTabBar::tab {{background:{panel};color:{muted};padding:10px 12px;border-bottom:2px solid transparent;}}
            QTabBar::tab:selected {{color:{fg};border-bottom:2px solid {accent};font-weight:600;}}
            QGroupBox {{border:1px solid {edge};border-radius:7px;margin-top:15px;padding:12px 8px 8px;}}
            QGroupBox::title {{subcontrol-origin:margin;subcontrol-position:top left;left:9px;padding:0 4px;color:{fg};}}
            QSplitter::handle {{background:{bg};width:7px;height:7px;}}
            QFrame#viewerHost {{background:{panel};border:1px solid {edge};border-radius:7px;}}
            QTextBrowser#diagnosticLog {{font-family:Consolas,monospace;font-size:12px;background:{field};}}
            QWidget#navigationRail {{background:{panel};border:1px solid {edge};border-radius:8px;}}
            QToolButton#navigationButton {{background:transparent;border:1px solid transparent;border-left:3px solid transparent;padding:0;border-radius:6px;}}
            QToolButton#navigationButton:hover {{background:{hover};}}
            QToolButton#navigationButton:checked {{background:{selected};border-left:3px solid {accent};}}
            QFrame#modDropArea {{background:{panel};border:2px dashed {edge};border-radius:12px;}}
            QFrame#modDropArea[dragActive="true"],QFrame#modDropArea:hover {{border-color:{accent};background:{hover};}}
            QFrame#modDropArea QLabel {{background:transparent;border:none;}}

            QScrollBar:vertical {{background:{panel};width:11px;margin:0;}}
            QScrollBar:horizontal {{background:{panel};height:11px;margin:0;}}
            QScrollBar::handle {{background:{edge};border-radius:5px;min-height:24px;min-width:24px;}}
            QScrollBar::handle:hover {{background:{muted};}}
            QScrollBar::add-line,QScrollBar::sub-line {{width:0;height:0;}}
            QScrollBar::add-page,QScrollBar::sub-page {{background:transparent;}}
            QSlider::groove:horizontal {{height:5px;background:{edge};border-radius:2px;}}
            QSlider::handle:horizontal {{background:{accent};width:14px;margin:-5px 0;border-radius:7px;}}
            QSlider::sub-page:horizontal {{background:{accent};border-radius:2px;}}
            QProgressBar {{border:1px solid {edge};border-radius:5px;}}
            QProgressBar::chunk {{background:{accent};}}
            QToolTip {{background:{hover};color:{fg};border:1px solid {edge};padding:9px;}}
            QMenu {{background:{panel};border:1px solid {edge};padding:4px;}}
            QMenu::item:selected {{background:{selected};}}
        """)
        for row in self.tree.get_children():
            role=ROLE_KEYS.get(self.tree.set(row,'role'))
            if role: self.tree.item(row,tags=(role,))
            if self._wardrobe_presented is self.analysis: self.refresh_role_tooltip(row)
        self._refresh_workspace72()
        self.log.update_semantic_colors(dark)

    def refresh_role_tooltip(self,row):
        if not self.analysis: return
        name=self.tree.item(row,'text')
        ev=self.analysis.get('role_evidence',{}).get(name,{})
        if not ev:
            if name in {n for k in ('skin','move','freeze') for n in self.analysis.get('cfg',{}).get(k,[])}:
                self.tree.item(row,3).setToolTip('Explicit Wardrobe assignment; no automatic score available.')
            return
        dark=self.tree.dark
        fg='#eeeeee' if dark else '#24262a'
        muted='#b7b7b7' if dark else '#666b73'
        good='#b4d9b6' if dark else '#237047'
        bad='#e8a5a5' if dark else '#a32d2d'
        effective=ROLE_KEYS.get(self.tree.set(row,'role'),self.tree.set(row,'role'))
        parts=[f'<b>{escape(name)}</b>', f'Auto: {escape(str(ev.get("role")))} &nbsp; | &nbsp; Effective: {escape(effective)}']
        if name in self.analysis.get('arf_recovered', []):
            parts.append('ARF: anatomical recovery (original weighted evidence unchanged).')
        if ev.get('fixed'):
            parts.append('Fixed component rule (manual role still overrides).')
        else:
            strength=ev.get('strength')
            if strength: parts.append(f'<b>Strength: {escape(str(strength))}</b>')
            parts.append(escape(detection_score_text(ev)))
            if ev.get('early_exit'):
                parts.append('Role and strength guaranteed by remaining vote bounds. Final score not computed.')
            rows=[]
            labels={'surface':'Surface','stickman':'Stickman','welded':'Welded','shape':'Shape','height':'Height','naming':'Naming','topology':'Topology','vertices':'Vertices'}
            skipped=set(ev.get('skipped_detectors',[]))
            for k,v in ev.get('contributions',{}).items():
                color=muted if v is None or v==0 else good if v>0 else bad
                value=('Skipped' if k in skipped else 'N/D') if v is None else f'{v:+.1f}'
                rows.append(f'<tr><td width="155" style="color:{muted}">{escape(labels.get(k,k))}</td><td align="right" width="65" style="color:{color}">{value}</td></tr>')
            parts.append('<hr><table cellspacing="4" cellpadding="1">'+''.join(rows)+'</table>')
            parts.append(f'<span style="color:{muted}">Surface reference: {escape(str(ev.get("surface_source")))}</span>')
        self.tree.item(row,3).setToolTip(f'<div style="color:{fg};white-space:pre-wrap">'+ '<br>'.join(parts)+'</div>')

    def _virtual_rows(self,parent):
        ids=set(self._virtual_groups.get(parent,()))
        return [i for i in self.tree.get_children() if self.tree.item(i,'text') in ids]

    def _virtual_parent_row(self,parent):
        return next((i for i in self.tree.get_children() if self.tree.item(i,'text')==parent),None)

    def _virtual_materialize(self,parent,pr):
        # The full island metadata already exists; allocate Qt cells only on request.
        for offset,c in enumerate(self._virtual_specs.get(parent,()),1):
            key=c['id']; role=self._virtual_roles[key]; row=pr+offset
            self.tree.insert('', 'end', text='    Island %03d'%c['number'],
                values=(self._virtual_labels.get(key,''),'Hidden' if key in self._virtual_hidden else 'Visible',ROLES[role], 'Yes' if key in self.anatomy else 'No',c.get('region') or '-',f"{c['zmin']:.1f}",f"{c['zmax']:.1f}",c['vertices']),tags=(role,),row=row)
            self.tree.item(row,0).setData(Qt.ItemDataRole.UserRole,key)
            self.tree.item(row,0).setToolTip(key+' | '+c['classification']+' | Show/Hide: viewer only')
            self.tree.item(row,2).setToolTip('Click to show/hide in the 3D viewer only')
            self.tree.item(row,3).setToolTip('Virtual subpart: '+c['classification']+' (anatomical candidate, not a material score).')

    def _virtual_expand(self,parent):
        if self.busy:return
        pr=self._virtual_parent_row(parent)
        if pr is None or not self._virtual_groups.get(parent):return
        started=time.monotonic()
        rows=self._virtual_rows(parent); show=not rows
        self.tree.clearSelection()
        updates=self.tree.updatesEnabled(); self.tree.setUpdatesEnabled(False)
        try:
            if show:self._virtual_materialize(parent,pr)
            else:
                for row in reversed(rows):self.tree.removeRow(row)
            self.tree.selectRow(pr)
            b=self.tree.cellWidget(pr,9)
            if b is not None:b.setToolTip(('Collapse' if show else 'Expand')+' virtual subparts')
        finally:self.tree.setUpdatesEnabled(updates)
        self.say('[Wardrobe 073] %s | %s | islands=%d | %.3f s\n'%('Expanded' if show else 'Collapsed',parent,len(self._virtual_groups[parent]),time.monotonic()-started))

    def _virtual_summary(self,parent):
        ids=self._virtual_groups.get(parent,()); pr=self._virtual_parent_row(parent)
        if pr is None or not ids:return
        roles={self._virtual_roles[key] for key in ids}
        anatomy=[key in self.anatomy for key in ids]
        self.tree.set(pr,'role',ROLES[next(iter(roles))] if len(roles)==1 else 'Mixed')
        if len(roles)==1:
            self._virtual_base_roles[parent]=next(iter(roles))
            self.tree.item(pr,tags=(self._virtual_base_roles[parent],))
        self.tree.set(pr,'anatomy','Yes' if all(anatomy) else 'Partial' if any(anatomy) else 'No')
        if any(anatomy):self.anatomy.add(parent)
        else:self.anatomy.discard(parent)

    def _virtual_view_names(self,names):
        from viewer_request import visible_parts
        return list(visible_parts(names,self._virtual_groups,self._virtual_parent,self._virtual_hidden))

    def part_double_clicked(self,row,col):
        if self.busy: return
        physical=self._active_physical_view()
        if physical is not None:
            if col==0 and 0<=row<self.tree.rowCount():
                key=self.tree.item(row,'text')
                self.tree.clearSelection(); self.tree.selectRow(row)
                self._physical_show(physical,(key,))
            return
        if col == 1:
            self.edit_label(row,col)
        elif col == 0 and 0 <= row < self.tree.rowCount():
            self.tree.clearSelection()
            self.tree.selectRow(row)
            self.view3d(names=(self.tree.item(row,'text'),))

    def say(self,s): say_plain(self,s)
    def show_assignment_guide(self):
        if not self.busy: self.navigate72(1)
        QMessageBox.information(self, "Manual anatomical assignments", "1. Open Wardrobe. Double-click a row in the Part column to isolate and inspect its geometry in the 3D Viewer. Double-click Label only to rename the part.\n\n2. Select the appropriate role: Skin for body geometry that should deform, Clothing for garments that should follow the body, or Frozen for geometry that should remain unchanged.\n\n3. Roles and anatomical participation are separate. Use + Anatomy to include geometry needed to reconstruct the body, or − Anatomy to exclude unrelated accessories or other misleading geometry. A garment may still contain relevant anatomical geometry.\n\n4. Click Save and analyze. Check the green or red result in the diagnostic log; correct the remaining assignments if necessary before proceeding to Morphology.")
    def camera(self,mode):
        if self.plot is None:return
        if mode=='iso':self.plot.view_isometric()
        elif mode=='fit':self.plot.reset_camera()
        elif mode=='xz':self.plot.view_xz()
        else:self.plot.view_yz()
        self.plot.render()
    def viewer_screenshot(self):
        if self.busy: return
        if self.plot is None or not self._viewer_has_geometry:
            return messagebox.showinfo('Screenshot','Display geometry first.')
        name = Path(self.mod.get() or 'Thicc Tool').name
        default = str(Path.home() / (name + '_' + self.viewer_mode.get() + '_' + time.strftime('%Y%m%d_%H%M%S') + '.png'))
        path, _ = QFileDialog.getSaveFileName(self, 'Save 3D screenshot', default, 'PNG image (*.png)')
        if not path: return
        if not path.lower().endswith('.png'): path += '.png'
        try:
            # Preserve the viewport aspect ratio and camera; no window resize.
            import math
            w, h = self.plot.window_size
            scale = max(1, math.ceil(2400 / max(1, int(w), int(h))))
            self.plot.render()
            image = self.plot.screenshot(path, scale=scale, return_img=True)
            self.say(f'[Viewer] Screenshot saved: {path} ({image.shape[1]} x {image.shape[0]})\n')
        except Exception:
            self.say('[Viewer] Screenshot failed:\n' + traceback.format_exc())
            messagebox.showerror('Screenshot','Could not save the image. Check the log.')

    def initialize_viewer(self):
        """Create and warm the embedded graphics context once, on the Qt thread."""
        if self.plot is not None:return
        from pyvistaqt import QtInteractor
        import pyvista as pv
        from viewer3d import populate
        plot=None; widget=None
        try:
            plot=QtInteractor(parent=self.viewhost, auto_update=False)
            # PyVista's custom trackball maps right drag to pan, wheel to zoom.
            plot.enable_custom_trackball_style(left='rotate', middle='pan', right='pan')
            widget=plot.interactor
            # Keep the native rendering widget embedded, never a top-level window.
            if widget.parentWidget() is not self.viewhost:
                widget.setParent(self.viewhost)
            if widget.isWindow():
                widget.setWindowFlags(Qt.WindowType.Widget)
            self.viewlayout.addWidget(widget,1)
            self.placeholder.hide()
            widget.show()
            self.viewlayout.activate()
            # Warm the OpenGL context and mesh rendering path before any mod view.
            plot.set_background('#202733')
            actor=plot.add_mesh(pv.Sphere(theta_resolution=8, phi_resolution=8),
                                color='#202733', reset_camera=True, render=False)
            plot.render()
            plot.remove_actor(actor, reset_camera=False, render=False)
            plot.clear()
            plot.render()
            self.plot=plot
            self._populate_viewer=populate
            widget.installEventFilter(self)
        except Exception:
            if widget is not None:
                self.viewlayout.removeWidget(widget)
            if plot is not None:
                try:plot.close()
                except Exception:pass
            if widget is not None:widget.deleteLater()
            self.placeholder.show()
            raise

    def eventFilter(self, watched, event):
        # A Wardrobe presentation belongs to its own visible panel, not to
        # the operation that last published the active body context.
        if watched is getattr(self,'_wardrobe_panel',None) and event.type()==QEvent.Type.Show:
            self._ensure_wardrobe_presentation()
        if self.plot is not None and watched is self.plot.interactor:
            kind=event.type()
            if kind==QEvent.Type.MouseButtonPress and event.button()==Qt.MouseButton.LeftButton:
                self._viewer_click_origin=(
                    event.position().toPoint()
                    if self._viewer_has_geometry and not self.busy and getattr(self,'_viewer_picker',None)
                    else None
                )
            elif kind==QEvent.Type.MouseMove and getattr(self,'_viewer_click_origin',None) is not None:
                if (event.position().toPoint()-self._viewer_click_origin).manhattanLength()>=QApplication.startDragDistance():
                    self._viewer_click_origin=None
            elif kind==QEvent.Type.Leave:
                self._viewer_click_origin=None
            elif kind==QEvent.Type.MouseButtonRelease and event.button()==Qt.MouseButton.LeftButton:
                origin=getattr(self,'_viewer_click_origin',None)
                self._viewer_click_origin=None
                if origin is not None and (event.position().toPoint()-origin).manhattanLength()<QApplication.startDragDistance():
                    name=self._viewer_pick_part(watched,event.position())
                    if name is not None and self._workspace72_current==1:
                        self._select_wardrobe_part(name)
        return super().eventFilter(watched,event)

    def _viewer_pick_part(self, widget, point):
        picker=getattr(self,'_viewer_picker',None)
        if not picker or self.busy or not self._viewer_has_geometry:
            return
        if self._active_physical_view() is None and self.analyzed_mod!=self._active_model():
            return
        width,height=self.plot.render_window.GetSize()
        if not width or not height or not widget.width() or not widget.height():
            return
        # Qt uses top-left logical pixels. VTK picks in bottom-left framebuffer pixels.
        x=int(point.x()*width/widget.width())
        y=height-1-int(point.y()*height/widget.height())
        if not (0<=x<width and 0<=y<height) or not picker.Pick(x,y,0,self.plot.renderer):
            return
        actor=picker.GetActor()
        hit=self._viewer_part_actors.get(actor.GetAddressAsString('')) if actor is not None else None
        if hit is None:
            return
        return hit[1]

    def _select_wardrobe_part(self,name):
        physical=self._active_physical_view()
        if physical is not None:
            visible={self.tree.item(i,'text'):i for i in self.tree.get_children()}
            row=visible.get(name)
            if row is None and name.startswith('@physical:mesh:'):
                row=visible.get(physical.by_hypothesis.get(name[len('@physical:mesh:'):]))
            if row is None and name.startswith('@physical:island:'):
                h=name[len('@physical:island:'):].rsplit(':',1)[0]
                row=visible.get(physical.hypothesis_key(h),visible.get(physical.by_hypothesis.get(h)))
            if row is None:return
        else: row=self._virtual_parent_row(self._virtual_parent.get(name,name))
        if row is not None:
            self.tree.setCurrentCell(row,0,QItemSelectionModel.SelectionFlag.ClearAndSelect |
                                          QItemSelectionModel.SelectionFlag.Rows)
            self.tree.scrollToItem(self.tree.item(row,0))

    def warmup_viewer(self):
        """Synchronously prepare the native viewer before the main window is revealed."""
        if self._closing or self.plot is not None:return
        self.busy=True
        self.viewer_status.setText('3D engine: initializing graphics…')
        self.say('\n[Viewer] Startup warm-up: initializing before window display…\n')
        started=time.monotonic()
        try:
            self.initialize_viewer()
            self.viewer_status.setText('3D engine: ready — select a part to view.')
            self.say(f'[Viewer] Startup warm-up ready in {time.monotonic()-started:.2f} s.\n')
        except Exception:
            self.viewer_status.setText('3D engine unavailable — View 3D geometry to retry.')
            self.say('\n[Viewer] Startup warm-up failed:\n'+traceback.format_exc())
        finally:self.busy=False

    def show_full_body(self,live=False,live_started=None,operation_started=None):
        viewer_started=time.monotonic()
        if not self.analysis:
            if operation_started is not None: self._morphology_elapsed(operation_started,False)
            return
        self._render_view(live=live,live_started=live_started,operation_started=operation_started,
                    _viewer_started=viewer_started,names=(FULL_BODY,))

    def view3d(self,live=False,live_started=None,operation_started=None,_viewer_started=None,*,names=None):
        """UI View action: translate an explicit Wardrobe selection, if any."""
        if names is None:
            names=tuple(self.tree.item(i,'text') for i in self.tree.selection()) if self._workspace72_current==1 else (FULL_BODY,)
        if self._workspace72_current==1 and not live and operation_started is None:
            physical=self._active_physical_view()
            if physical is not None: return self._physical_show(physical,names)
        return self._render_view(live=live,live_started=live_started,operation_started=operation_started,
                                 _viewer_started=_viewer_started,names=names)

    def _render_view(self,*,names,live=False,live_started=None,operation_started=None,_viewer_started=None):
        """Render explicit geometry selection; no Wardrobe presentation reads."""
        total_started=time.monotonic() if _viewer_started is None else _viewer_started
        if not live: self._stop_live()
        if self.busy:return
        inspection=self._active_geometry_inspection()
        if inspection is not None and not live and operation_started is None:
            return self._render_geometry_inspection(inspection,names)
        if not self.analysis or self.analyzed_mod!=self._active_model(): return messagebox.showinfo('Viewer','Analyze the mod first.')
        full_body=FULL_BODY in names
        from viewer_request import resolve_selection, ViewerRequest, virtual_part_maps
        groups,parents=virtual_part_maps(self.analysis.get('subparts',{}))
        try:
            names,self._full_body_resolution_cache,reference,profile=resolve_selection(
                self.analysis['ini'],names,
                default_draws=self.analysis['default_draws'] if self.analysis.get('multibuffer') else None,
                cache=getattr(self,'_full_body_resolution_cache',None),
                groups=groups,parents=parents,hidden=self._virtual_hidden)
            if reference is not None:
                self.say('[Full Body] %d resolved default draws; %d unknown; %d duplicate ranges skipped.\n'%(len(reference['active']),len(reference['uncertain']),len(reference['duplicates'])))
                if not profile['hit']:
                    for name in reference['uncertain']:
                        self.say('[Full Body 071] Unresolved draw: '+name+'\n')
                    for note in reference['notes']:
                        self.say('[Full Body 071] '+note+'\n')
        except Exception as e:
            self.say('[Full Body] '+str(e)+'\n')
            self.say('[Viewer 071] TOTAL (resolution failed): %.3f s\n'%(time.monotonic()-total_started))
            return
        if not names:
            if full_body:self.say('[Viewer 071] TOTAL (no visible geometry): %.3f s\n'%(time.monotonic()-total_started))
            return messagebox.showinfo('Viewer','No visible selected parts.')
        if not live: self.busy=True
        generation=self._live_generation
        mod=self.analyzed_mod
        if self._body_is_complex():
            from wwmi_body_resources import assert_current
            try: assert_current(mod)
            except (ValueError,OSError) as exc:
                self.busy=False; messagebox.showwarning('Viewer',str(exc)); return
        ini=self.analysis['ini']; wire=self.wire.get(); mode=self.viewer_mode.get(); preview=self.preview_positions if mode in ('Preview','Comparison','Displacement') else None
        if mode=='Preview' and preview is None:
            if not live: self.busy=False; return messagebox.showinfo('Viewer','Run Preview first.')
            return
        self.viewer_status.setText('3D engine: loading geometry…')
        self.say('\n[Viewer] Loading geometry…\n')
        def load(data=None, failure=None):
            if self._closing or mod!=self.analyzed_mod:
                if not live: self.busy=False
                return
            if live and (self.busy or generation!=self._live_generation): return
            if live and live_started is not None and time.monotonic()-live_started>=2.0:
                self.live_check.setChecked(False); self.live_status.setText('Live >2 s — use Preview'); self.say('[Live] Display deadline exceeded before rendering.\n'); return
            rendered=False
            try:
                if failure is not None:
                    raise failure
                # The VTK scene and Qt widgets remain on the GUI thread.
                self.initialize_viewer()
                view_key=(mod,ini,tuple(names),wire)
                same_view=self._viewer_has_geometry and getattr(self,"_view_key",None)==view_key
                camera=self.plot.camera_position if same_view else None
                projection=(self.plot.camera.parallel_projection,self.plot.camera.parallel_scale,self.plot.camera.view_angle) if same_view else None
                self._viewer_has_geometry=False
                if live and same_view and getattr(self,'_view_meshes',None) and mode=='Preview':
                    from viewer3d import update_preview
                    update_preview(self._view_meshes,preview)
                else:
                    self._viewer_picker=None
                    self._viewer_part_actors={}
                    self._view_meshes=self._populate_viewer(
                        self.plot,mod,ini,names,wire=wire,mode=mode,preview_positions=preview,data=data,
                        part_actors=self._viewer_part_actors if full_body else None)
                    if full_body:
                        from vtkmodules.vtkRenderingCore import vtkCellPicker
                        picker=vtkCellPicker()
                        picker.PickFromListOn()
                        for actor,_ in self._viewer_part_actors.values():
                            picker.AddPickList(actor)
                        self._viewer_picker=picker
                self._view_key=view_key
                self._viewer_has_geometry=True
                if camera is not None:
                    self.plot.camera_position=camera
                    self.plot.camera.parallel_projection,self.plot.camera.parallel_scale,self.plot.camera.view_angle=projection
                self.plot.render()
                finished=time.monotonic()
                rendered=True
                elapsed=finished-total_started
                self.viewer_status.setText(f'3D engine: ready | {elapsed:.2f} s')
                self.say(f'[Viewer] Ready in {elapsed:.2f} s.\n')
                if live and live_started is not None:
                    total=time.monotonic()-live_started
                    self.say(f'[Live] End-to-end {total:.3f} s (after debounce).\n')
                    if total>2.0:
                        self.live_check.setChecked(False); self.live_status.setText('Live >2 s — use Preview')
                    else: self.live_status.setText(f'Live ready | {total:.2f} s')
            except Exception:
                self.viewer_status.setText('3D engine: error — check diagnostic log.')
                self.say('\n[Viewer] '+traceback.format_exc())
                if full_body:self.say('[Viewer 071] TOTAL (render failed): %.3f s\n'%(time.monotonic()-total_started))
                if live:
                    self.live_check.setChecked(False); self.live_status.setText('Live viewer error')
                else: messagebox.showerror('Viewer','Could not display geometry. Check the log.')
            finally:
                if not live: self.busy=False
                if operation_started is not None: self._morphology_elapsed(operation_started,rendered)
        if live:
            QTimer.singleShot(50,load)
            return

        from queue import Empty, SimpleQueue
        from threading import Thread
        responses=SimpleQueue()
        request=ViewerRequest(mod,ini,tuple(names),mode,wire,preview,self.analysis.get('viewer_layout'),full_body)

        def prepare():
            try:
                data=request.geometry()
                responses.put((data,None))
            except Exception as exc:
                responses.put((None,exc))

        def poll_view():
            if self._closing: return
            try:
                data,failure=responses.get_nowait()
            except Empty:
                QTimer.singleShot(16,poll_view)
                return
            load(data,failure)

        Thread(target=prepare,daemon=True,name='thicc-view-geometry').start()
        QTimer.singleShot(0,poll_view)
    def run_experiment(self):
        self.navigate72(3)

    def start_analysis(self,m,done,force=False,config=None):
        if self.busy: return
        # Cancel pending live results; a completed baseline is reusable only
        # if the effective accepted context and original geometry still match.
        self._stop_live()
        from physical_wardrobe import ManualAssignment
        self._operation_preflight('Preparing analysis…',
            lambda: self._prepare_detection(m,config),
            lambda _: self._start_detection_worker(m,done,force,manual=True) if isinstance(config,ManualAssignment) else self._start_detection_worker(m,done,force),
            self._detection_preflight_failed)
    def _morphology_elapsed(self,started,rendered):
        elapsed=time.monotonic()-started
        self.say('[Performance 049G] TOTAL end-to-end: %.3f s%s\n'%(elapsed,'' if rendered else ' (viewer not completed)'))

    def run_task(self,mode,done=None,save=True):
        started=time.monotonic()
        self._stop_live()
        if self.busy:return
        m=self._check_mod()
        if not m:return
        if self._body_is_complex():
            return self._run_body_output(mode,started)
        if mode in ('write','restore') and self.experiments.blocks_write(m):
            return messagebox.showwarning('Experiments','Close Live Belly Lab before writing the same mod.')
        config=None
        if save:
            if not self.analysis or self.analyzed_mod!=os.path.abspath(m):return messagebox.showwarning('Thicc Tool','Analyze the mod before continuing.')
            if not self.analysis.get('ready'):return messagebox.showwarning('Thicc Tool','Analysis incomplete or Anatomy changed. Review and save/analyze.\n\n'+'\n'.join(self.analysis.get('warnings',[])))
            try:
                config=self._morphology_consumer_config(m,base={})
            except ValueError as e:return messagebox.showerror('Thicc Tool',str(e))
        self.launch_morphology(m,mode,done,operation_started=started,config=config)
    def select_historical_generation(self,m,mode,cfg,expected):
        from generated_buffers import historical_candidates, delete_historical, generation_ini, reuse
        args=(m,generation_ini(m,te.find_ini),cfg,te.DEFAULT_CFG,te.PRESETS,expected)
        operation='preview' if mode=='dry' else 'apply'
        deleted=False
        while True:
            rows=historical_candidates(*args)
            if not rows: return ('cancel' if deleted else 'generate'),None
            labels=[]
            for gen in rows:
                size=sum(x['size'] for x in gen['buffers'].values())/1048576
                labels.append(f"{gen.get('created_at','')} | {gen.get('configuration_name') or 'Unnamed'} | {gen['engine']} | engine {gen['identity']['engine_hash'][:12]} | source {gen.get('application_hash','')[:12]} | {size:.2f} MiB | {gen['uid'][:12]}")
            dialog=QDialog(self); dialog.setWindowTitle('Historical Generation — 049H')
            layout=QVBoxLayout(dialog)
            label=QLabel('No current engine generation matches. Earlier verified generations have the same original geometry, Anatomy and configuration. Select one to reuse explicitly, or generate with the current engine.')
            label.setWordWrap(True); layout.addWidget(label)
            items=QListWidget(dialog); items.addItems(labels); items.setCurrentRow(0); layout.addWidget(items)
            buttons=QHBoxLayout(); layout.addLayout(buttons)
            choice={}
            def choose(action):
                choice['action']=action; choice['index']=items.currentRow(); dialog.accept()
            for title,action in [('Use for '+operation.title(),'reuse'),('Generate New','generate'),('Delete Selected','delete'),('Cancel','cancel')]:
                button=QPushButton(title,dialog); button.clicked.connect(lambda checked=False,a=action:choose(a)); buttons.addWidget(button)
            dialog.resize(1120,320)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return 'cancel',None
            action=choice.get('action','cancel')
            if action in ('generate','cancel'): return action,None
            index=choice.get('index',-1)
            if not 0<=index<len(rows): continue
            gen=rows[index]
            if action=='delete':
                if not messagebox.askyesno('Delete historical generation','Delete cached generation '+gen['uid']+'? Installed mod buffers and original backups will not be changed.'):
                    continue
                warning=delete_historical(*args,gen['uid'])
                deleted=True
                if warning: messagebox.showwarning('Generated Buffers',warning)
                self.say('[Buffers 049H] Historical generation deleted: '+gen['uid']+'\n')
                continue
            if operation=='apply' and not messagebox.askyesno('Apply historical generation','Apply buffers produced by an older engine version? The original geometry and current configuration match, but the result may differ from the current engine.'):
                continue
            cached=reuse(*args,operation,historical_uid=gen['uid'])
            if cached is None: raise ValueError('Selected historical generation is no longer valid. No buffers applied.')
            return 'reuse',cached

    def launch_morphology(self,m,mode,done,operation_started=None,config=None):
        if self.busy: return
        labels={'dry':'Preparing preview…','write':'Preparing Apply…','restore':'Preparing restore…'}
        self._operation_preflight(labels[mode],
            lambda: self._prepare_operation(m,mode,done,config),
            lambda data: self._finish_morphology_preflight(m,mode,done,operation_started,data))

    def _operation_preflight(self,label,work,complete,failed=None,progress=None):
        from queue import Empty, SimpleQueue
        from threading import Thread

        self.busy=True
        self.status.setText(label)
        self.main.setEnabled(False)
        self.menuBar().setEnabled(False)
        responses=SimpleQueue()
        begun=time.monotonic()

        def drain_progress():
            if progress is None: return
            chunks=[]
            # Bound work per GUI tick so a verbose engine cannot starve Qt.
            for _ in range(64):
                try: chunks.append(progress.get_nowait())
                except Empty: break
            if chunks: self.say(''.join(chunks))

        def prepare():
            try:
                responses.put((work(),None))
            except (Exception,SystemExit) as exc:
                responses.put((None,str(exc)))

        def poll():
            drain_progress()
            try:
                result,error=responses.get_nowait()
            except Empty:
                if progress is not None:
                    self.status.setText('%s  (%d s elapsed)'%(label,time.monotonic()-begun))
                QTimer.singleShot(50 if progress is not None else 16,poll)
                return
            # Worker has exited, so the remaining progress is finite.
            if progress is not None and not progress.empty():
                responses.put((result,error))
                QTimer.singleShot(0,poll)
                return
            self.main.setEnabled(True)
            self.menuBar().setEnabled(True)
            self.busy=False
            if error is not None:
                self.status.setText('Preparation failed. Check the log.')
                self.say('[Preparation] '+error+'\n')
                if failed is not None:
                    failed(error)
                else:
                    messagebox.showerror('Thicc Tool',error)
            else:
                complete(result)

        Thread(target=prepare,daemon=True,name='thicc-operation-preflight').start()
        QTimer.singleShot(0,poll)

    def _detection_preflight_failed(self,error):
        if self.batch is None:
            if self._try_geometry_after_detection_failure(error): return
            messagebox.showerror('Thicc Tool',error)
        else:
            QTimer.singleShot(0,self.next_library)

    def _prepare_detection(self,m,config):
        from source_versions import assert_unchanged
        assert_unchanged()
        from physical_wardrobe import ManualAssignment
        if isinstance(config,ManualAssignment):
            config.install_settings(m); return
        if config is not None:
            cfg=self.read_cfg(m)
            candidate={**cfg,**config}
            landmark_names={k for k,_ in LANDMARKS}
            candidate['landmarks']={
                **{k:v for k,v in cfg.get('landmarks',{}).items() if k not in landmark_names},
                **config['landmarks']}
            if not self._body_is_complex():
                candidate.pop('waist_morphology',None)
            if candidate!=cfg:
                write_section(m,'thicc.json',candidate)

    def _prepare_operation(self,m,mode,done,config):
        """Morphology-only preflight; never prepares or produces anatomy."""
        from source_versions import assert_unchanged
        assert_unchanged()
        from wwmi_body_resources import scope_for_model, _ini_stamps, catalog
        if scope_for_model(m) is not None:
            raise ValueError('Prepared body export is not enabled yet.')
        # Restore can be invoked without an earlier analysis. Also guard
        # newly added body INIs before any physical operation on an old view.
        previous=self._body_catalog
        if (previous is None or previous['source']!=str(Path(m).resolve())
                or previous['ini_stamps']!=_ini_stamps(Path(m).resolve())):
            previous=catalog(m)
        if not previous['direct']:
            raise ValueError('Multiple or adapted bodies require the coordinated output stage. Analyze first.')
        cfg=None
        if config is not None or mode in ('dry','write'):
            cfg=self.read_cfg(m)
            if config is not None:
                candidate={**cfg,**config}
                candidate.pop('waist_morphology',None)
                if candidate!=cfg:
                    write_section(m,'thicc.json',candidate)
                cfg=candidate
        if mode not in ('dry','write'):
            return None,None,None,None

        from generated_buffers import dependencies, generation_ini, reuse
        ini=generation_ini(m,te.find_ini)
        expected=dependencies(m,ini,cfg,te.DEFAULT_CFG,te.PRESETS)
        if done is not None:
            return cfg,expected,None,None
        operation='preview' if mode=='dry' else 'apply'
        if getattr(self,'_thicc_064e_installed',False):
            from morphology_reuse_ui import discover
            candidates,cached,logs=discover(te,m,mode,cfg,expected,ini)
            return cfg,expected,cached,(candidates,logs)
        cached=reuse(m,ini,cfg,te.DEFAULT_CFG,te.PRESETS,expected,operation)
        return cfg,expected,cached,None

    def _finish_morphology_preflight(self,m,mode,done,operation_started,data):
        history_cfg,generation_inputs,cached,offer=data
        if generation_inputs is not None and done is None:
            historical=False
            try:
                if offer is not None:
                    candidates,logs=offer
                    for line in logs: self.say(line)
                    if candidates:
                        from morphology_reuse_ui import choose_saved, use_selected
                        op='preview' if mode=='dry' else 'apply'
                        choice,uid=choose_saved(self,candidates,op)
                        if choice=='cancel':
                            self.status.setText('Saved buffer selection cancelled.')
                            return
                        if choice=='force':
                            self.say('[Library 064E] FORCE '+op.upper()+' | saved and session results bypassed; anatomical cache retained.\n')
                        elif choice=='saved' and uid in {e['uid'] for e in candidates}:
                            if mode=='write' and self.experiments.blocks_write(m):
                                raise ValueError('Close Live Belly Lab before writing the same mod.')
                            self._operation_preflight('Loading saved buffers…',
                                lambda: use_selected(te,m,mode,history_cfg,generation_inputs,uid,self.read_cfg),
                                lambda result: self._finish_morphology_preflight(m,mode,done,operation_started,
                                    (history_cfg,generation_inputs,result,None)))
                            return
                    elif cached is not None:
                        self.say('[Library 064E] Session buffers reused.\n')
                elif cached is None and not getattr(self,'_thicc_064e_installed',False):
                    action,cached=self.select_historical_generation(m,mode,history_cfg,generation_inputs)
                    if action=='cancel':
                        self.status.setText('Historical selection cancelled.')
                        return
                    historical=action=='reuse'
            except Exception as exc:
                self.status.setText('Cache operation failed.')
                self.say('[Buffers 049H] '+traceback.format_exc())
                return messagebox.showerror('Generated Buffers',str(exc))
            if cached is not None:
                if operation_started is not None:
                    self.say('[Performance 049J] Cached lookup + verification + operation: %.3f s\n'%(time.monotonic()-operation_started))
                gen=cached['generation']; self.cache_note.hide()
                self.say('\n[Buffers 049H] HISTORICAL HIT: '+gen['uid']+' | '+gen['engine']+' | no worker started.\n' if historical else '\n[Buffers 049G] MORPHOLOGY HIT: '+gen['uid']+' | '+gen['engine']+' | no worker started.\n')
                self.say('===== BEGIN CACHED MORPHOLOGY OUTPUT (historical) =====\n'+gen.get('console','').rstrip()+'\n===== END CACHED MORPHOLOGY OUTPUT =====\n')
                if mode=='write':
                    self.say('[Apply 049G] '+('Verified cached buffers installed.' if cached['installed'] else 'Identical buffers already installed; writing skipped.')+'\n')
                else: self.say('[Preview 049G] Cached geometry loaded; mod buffers unchanged.\n')
                if cached['warning']: self.say('[Buffers 049G] '+cached['warning']+'\n')
                self.preview_positions=cached['preview_positions'] if mode=='dry' else None
                self.status.setText('Cached Preview ready.' if mode=='dry' else 'Cached buffers applied. Press F10 in game.')
                self.viewer_mode.set('Comparison')
                self.show_full_body(operation_started=operation_started)
                return
            self.say('[Buffers 049G] MORPHOLOGY MISS: no compatible verified generation. Starting worker.\n')
        self._start_morphology_worker(m,mode,done,operation_started,history_cfg,generation_inputs)

    def _start_detection_worker(self,m,done,force,manual=False):
        self._start_worker(m,'analysis_worker.py','diagnose',
            ['--force','--wardrobe','preserve','--manual-roles'] if manual else ['--force'] if force else [], 'Analyzing mod…',
            self._detection_worker_done,self._detection_worker_error,
            output=self._display_analysis_output, cancel=self.cancel_analysis,
            finalize=self._detection_worker_finalized,done=done,
            display_name=(f"Mod {self.batch['index']}/{self.batch['total']} — {self._analysis_display_name(m)}"
                          if self.batch else self._analysis_display_name(m)))

    def _start_morphology_worker(self,m,mode,done,operation_started,history_cfg,generation_inputs):
        self._start_worker(m,'morphology_worker.py',mode,[], 'Processing geometry…',
            self._morphology_worker_done,self._morphology_worker_error,
            done=done,history_cfg=history_cfg,generation_inputs=generation_inputs,
            operation_started=operation_started)

    def _start_worker(self,m,entry,mode,args,label,complete,failed,output=None,cancel=None,finalize=None,display_name=None,**metadata):
        """Neutral GUI process transport: callbacks own publication and errors."""
        from worker_process import spawn
        self._save_settings(); work=tempfile.mkdtemp(prefix='thicc-qt-'); result=os.path.join(work,'result.pkl'); log=os.path.join(work,'analysis.log')
        worker_started=time.monotonic()
        try:
            proc=spawn(entry,m,result,mode,args,log)
        except Exception:
            shutil.rmtree(work,ignore_errors=True)
            failed(dict(mod=m,mode=mode),traceback.format_exc())
            if finalize is not None: finalize(dict(cancelled=False),launch_failed=True)
            return
        self.cache_note.hide(); self.status.setStyleSheet(''); self.status.setText('Working…'); self.busy=True
        self.job=dict(mod=m,proc=proc,work=work,result=result,log=log,mode=mode,start=time.monotonic(),cancelled=False,offset=0,decoder=codecs.getincrementaldecoder('utf-8')(errors='replace'),tail='',worker_started=worker_started,complete=complete,failed=failed,output=output,finalize=finalize,**metadata)
        self.say('\n'); self.main.setEnabled(False); self.menuBar().setEnabled(False)
        self.overlay=QDialog(self); self.overlay.setWindowTitle('Thicc Tool'); self.overlay.setWindowModality(Qt.WindowModality.ApplicationModal); self.overlay.setWindowFlags(Qt.WindowType.Dialog|Qt.WindowType.CustomizeWindowHint|Qt.WindowType.WindowTitleHint); p=QVBoxLayout(self.overlay); p.setContentsMargins(28,25,28,25); p.addWidget(QLabel(label)); self.elapsed=QLabel('0 s'); p.addWidget(QLabel(display_name or self._analysis_display_name(m))); p.addWidget(self.elapsed); progress=QProgressBar(); progress.setRange(0,0); p.addWidget(progress)
        if cancel is not None:
            self.cancel_button=QPushButton('Cancel analysis'); self.cancel_button.clicked.connect(cancel); p.addWidget(self.cancel_button)
        self.overlay.reject=lambda:None; self.overlay.resize(380,150); self.overlay.show(); self.timer=QTimer(self); self.timer.timeout.connect(self.poll_worker); self.timer.start(100)

    def cancel_analysis(self):
        j=self.job
        if not j or j['mode']!='diagnose' or j['cancelled']:return
        j['cancelled']=True; self.cancel_button.setEnabled(False); self.elapsed.setText('Cancelling…')
        if j['proc'].poll() is None:j['proc'].terminate()
    def _display_analysis_output(self,j,chunk,finished):
        # Worker output remains unchanged on disk and in the unified cache.
        # Frame historical replay in the GUI, including when the marker is
        # divided across polling chunks. No detector version bump is needed.
        text=j.pop('analysis_pending','')+chunk
        if not finished:
            split=text.rfind('\n')+1
            j['analysis_pending']=text[split:]; text=text[:split]
        marker='[Cache] FULL HIT — complete analysis loaded.'
        if not j.get('analysis_replay'):
            lines=text.splitlines(keepends=True)
            for i,line in enumerate(lines):
                if line.startswith(marker):
                    lines[i]=line.rstrip('\r\n')+'\n===== BEGIN CACHED ANALYSIS OUTPUT (historical) =====\n'
                    text=''.join(lines); j['analysis_replay']=True; break
        if finished and j.pop('analysis_replay',False):
            if text and not text.endswith('\n'): text+='\n'
            text+='===== END CACHED ANALYSIS OUTPUT =====\n'
        if text: self.say(text)
    def poll_worker(self):
        j=self.job
        if j is None: return
        finished=j['proc'].poll() is not None
        with open(j['log'],'rb') as stream:
            stream.seek(j['offset']); data=stream.read(); j['offset']=stream.tell()
        chunk=j['decoder'].decode(data,final=finished)
        if j['output'] is not None: j['output'](j,chunk,finished)
        elif chunk: self.say(chunk)
        if chunk: j['tail']=(j['tail']+chunk)[-1500:]
        if not finished:
            if not j['cancelled']:self.elapsed.setText(f"{int(time.monotonic()-j['start'])} s elapsed")
            return
        worker_finished=time.monotonic()
        self.timer.stop(); self.overlay.hide(); self.overlay.deleteLater(); self.main.setEnabled(True); self.menuBar().setEnabled(True); self.job=None; self.busy=False
        try:
            if j['cancelled']: return
            if j['proc'].returncode:raise RuntimeError(j['tail'])
            from source_versions import assert_unchanged
            assert_unchanged()
            with open(j['result'],'rb') as f:res=pickle.load(f)
            j['complete'](j,res,worker_finished)
        except Exception:
            j['failed'](j,traceback.format_exc())
        finally:
            shutil.rmtree(j['work'],ignore_errors=True)
            if j['finalize'] is not None: j['finalize'](j)

    def _detection_worker_done(self,j,res,worker_finished):
        accepted=j['done'](res) if j['done'] else None
        if j['done'] and accepted is not False:
            self.analysis_completed(res,j['mod'])

    def _detection_worker_error(self,j,error):
        self.say(error); self.status.setText('Error: check the log.')
        self.say(f"\n[Analysis failed] {self._analysis_display_name(j['mod'])}. See the error above.\n")
        if self.batch is None:
            if self._try_geometry_after_detection_failure('Detection failed; see diagnostic log.'): return
            self.notify_analysis_completion()

    def _detection_worker_finalized(self,j,launch_failed=False):
        if j['cancelled']:
            self.say('\nAnalysis cancelled by user.\n'); self.status.setText('Analysis cancelled.')
            if self.batch is None and self.analysis is None: self._restore_physical_view('Analysis cancelled.')
        if self.batch is not None:
            if j['cancelled']: self.finish_batch(True)
            elif launch_failed: QTimer.singleShot(0,self.next_library)
            else: self.next_library()

    def _morphology_worker_error(self,j,error):
        self.say(error); self.status.setText('Error: check the log.')
        messagebox.showerror('Thicc Tool','Process error. Check the log.')

    def _morphology_worker_done(self,j,res,worker_finished):
        if j['done']:
            j['done'](res)
            return
        if j['mode'] in ('dry','write'):
            worker_start=j.get('worker_started',j['start'])
            if j.get('operation_started') is not None:
                self.say('[Performance 049J] Before worker (settings + lookup): %.3f s\n'%(worker_start-j['operation_started']))
            self.say('[Performance 049J] Worker wall time (launch + compute + polling): %.3f s\n'%(worker_finished-worker_start))
            post_started=worker_finished
        self.status.setText({'dry':'Preview ready. Check the log.','write':'Applied. Press F10 in game.','restore':'Original restored.'}[j['mode']])
        if j['mode']=='dry':
            self._adopt_live_cache(j['work'])
            self.preview_positions=res.get('preview_positions') if isinstance(res,dict) else None
            if self.preview_positions is None:
                self.status.setText('Preview unavailable. Check the log.'); return
        else: self.preview_positions=None
        if j['mode'] in ('dry','write') and j.get('history_cfg') is not None:
            try:
                from generated_buffers import generation_ini, save as save_generation
                if self.read_cfg(j['mod']) != j['history_cfg']:
                    raise ValueError('Settings changed during processing; result not attributed to an uncertain configuration.')
                console=Path(j['log']).read_text(encoding='utf-8',errors='replace')
                row,gen,created=save_generation(j['mod'],generation_ini(j['mod'],te.find_ini),j['history_cfg'],te.DEFAULT_CFG,te.PRESETS,
                    j['generation_inputs'],res,console,'preview' if j['mode']=='dry' else 'apply')
                self.say('[History 049E] Configuration saved: '+(row['name'] or row['uid'][:12])+' | '+row['engine']+'\n')
                self.say('[Buffers 049F] '+('Generation saved: ' if created else 'Identical generation retained: ')+gen['uid']+'\n')
            except Exception as exc:
                self.say('[Buffers 049F] Result completed, generation save failed: '+str(exc)+'\n')
                messagebox.showwarning('Generated Buffers','Geometry operation completed, but generation could not be saved: '+str(exc))
        if j['mode'] in ('dry','write'):
            self.say('[Performance 049J] Result adoption + generation storage: %.3f s\n'%(time.monotonic()-post_started))
        if self.analysis and self.analyzed_mod==os.path.abspath(j['mod']):
            self.viewer_mode.set('Current' if j['mode']=='restore' else 'Comparison')
            self.show_full_body(operation_started=j.get('operation_started') if j['mode'] in ('dry','write') else None)
        elif j['mode'] in ('dry','write') and j.get('operation_started') is not None:
            self._morphology_elapsed(j['operation_started'],False)
    def notify_analysis_completion(self):
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            QApplication.beep()
        QApplication.alert(self, 5000)

    def analysis_completed(self,res,mod):
        self.navigate72(1)  # Show Wardrobe after accepted analysis.
        c=res.get('_cache',{}); source=c.get('source','real'); seconds=c.get('seconds',0)
        labels={'real':'Real analysis','full_cache':'FULL CACHE','detection_cache':'DETECTION CACHE + new morphology','reclassified':'CACHED DETECTORS + new classification'}
        labels['inventory_only']='Inventory only — classification unavailable'
        label=labels.get(source,source); cached=source in ('full_cache','detection_cache','reclassified')
        status='Ready' if res.get('ready') else 'Incomplete — review parts'
        self.cache_note.setText(label + (' — Analyze → Force analyze to rebuild.' if cached else '' if source=='inventory_only' else ' — detection recalculated.')); self.cache_note.setStyleSheet('color:#2e9d70' if cached else 'color:#748ec7'); self.cache_note.show()
        self.status.setStyleSheet('color:#2e9d70' if cached else '')
        self.status.setText(f'{label} | {seconds:.2f} s | {status}'+(' | Analyze > Force analyze to rebuild' if cached else ''))
        self.say(f'\n[Analysis finished] {self._analysis_display_name(mod)}\n'
                 f'{label} | Time: {seconds:.2f} s | {status}\n')
        if cached:
            self.say('Use Analyze → Force analyze to rebuild.\n')
        skeleton_status = {"complete":"Skeleton reconstructed", "old_format":"Legacy format: local bone indices", "incomplete":"Unified skeleton incomplete", "failed":"Could not reconstruct unified skeleton", "pending":"Anatomy pending"}.get(res.get("skeleton_status"), "Unknown status")
        if not res.get('ready'):
            self.say('You can edit component roles and anatomical assignments in Wardrobe.\n')
        anatomy_log(self, res, skeleton_status)
        if self.batch is None:
            self.notify_analysis_completion()
        else:
            if self.batch.get('body_scope') is not None:
                self.batch['body_scope']['results'].append(source)
            else:
                self.batch['sources'].append(source)

    def manage_library(self):
        if self.busy: return
        d=QDialog(self); d.setWindowTitle('Mod library'); d.resize(760,380)
        l=QVBoxLayout(d); l.addWidget(QLabel('Saved mod folders. Removing an entry does not delete files.'))
        w=QListWidget(); w.addItems(self.library); l.addWidget(w)
        row=QHBoxLayout(); l.addLayout(row)
        def add(path=None):
            start=self.library_last_dir or os.path.dirname(self.mod.get()) or os.path.expanduser('~')
            if not os.path.isdir(start): start=os.path.expanduser('~')
            path=path or QFileDialog.getExistingDirectory(d,'Add mod folder',start)
            if not path:return
            path=os.path.abspath(path)
            from mod_library_sources import has_recursive_geometry_source
            if not self.valid_folder(path) and not has_recursive_geometry_source(path):
                return QMessageBox.warning(d,'Library','Select a WWMI mod folder containing geometry or an enabled INI with indexed draw instructions in its subfolders.')
            self.library_last_dir=os.path.dirname(path)
            if not any(os.path.normcase(x)==os.path.normcase(path) for x in self.library):
                self.library.append(path); w.addItem(path)
            self._save_settings()
        def remove():
            i=w.currentRow()
            if i>=0:self.library.pop(i); w.takeItem(i); self._save_settings()
        def load():
            i=w.currentRow()
            if i>=0: folder=self.library[i]; d.accept(); self.load_mod_folder(folder)
        for name,fn in [('Add folder',lambda:add()),('Add current',lambda:add(self.mod.get())),('Remove',remove),('Open',load),('Close',d.accept)]:
            b=QPushButton(name); b.clicked.connect(fn); row.addWidget(b)
        w.itemDoubleClicked.connect(lambda _:load()); d.exec()
    def valid_folder(self,m):
        if any(os.path.isfile(os.path.join(m,'Meshes',n)) for n in ('Position.buf','Position.buf.orig')):
            return True
        from wwmi_multibuffer import has_resource_candidates
        from mod_library_sources import has_recursive_geometry_source
        return has_resource_candidates(m) or has_recursive_geometry_source(m)
    def analyze_library(self,force=False):
        self._stop_live()
        if self.busy:return
        if not self.library:return self.manage_library()
        self.batch={'paths':list(self.library),'total':len(self.library),'index':0,'original':self.mod.get(),'force':force,'sources':[]}
        self.say('\n=== LIBRARY ANALYSIS ===\n'); self.next_library()
    def next_library(self):
        b=self.batch
        if b is None:return
        scope=b.get('body_scope')
        if scope is not None:
            if scope['pending']:
                self._prepare_selected_body(scope['pending'].pop(0),force=b['force'])
                return
            results=scope['results']
            self.say('[02D-B] Body analyses: %d/%d\n'%(len(results),scope['total']))
            if len(results)==scope['total']:
                b['sources'].append('real' if any(x not in ('full_cache','detection_cache','reclassified') for x in results) else 'full_cache')
            b.pop('body_scope',None)
        while b['paths']:
            m=b['paths'].pop(0); b['index']+=1
            self.say(f"\n=== Mod {b['index']}/{b['total']}: {m} ===\n")
            if not self.valid_folder(m): self.say('Skipped: missing geometry buffers.\n'); continue
            self.mod.set(m); self.analyze(False,force=b['force'])
            if self.busy:return
            self.say('Could not start analysis.\n')
        self.finish_batch(False)
    def finish_batch(self,cancelled):
        original=self.batch["original"] if self.batch else ""
        sources=self.batch.get("sources",[]) if self.batch else []
        total=self.batch.get('total',0) if self.batch else 0
        self.batch=None
        if self.analyzed_mod and self._body_source:self.mod.set(self._body_source)
        elif self.analyzed_mod:self.mod.set(self.analyzed_mod)
        elif original:self.mod.set(original)
        msg='Library analysis cancelled.' if cancelled else 'Library analysis finished. Review the diagnostic log.'
        self.say('\n'+msg+'\n'); self.status.setText(msg); self._save_settings()
        if not cancelled:
            real=sources.count('real'); cached=len(sources)-real
            self.say(f'Completed: {len(sources)} / {total}\n'
                     f'Failed or skipped: {total-len(sources)}\n'
                     f'Real: {real}\nCached: {cached}\n')
            self.notify_analysis_completion()
            if self._body_is_complex() and self.analysis:
                self.viewer_mode.set('Current'); QTimer.singleShot(0,self.show_full_body)
    def analyze_saved(self):
        old=self.analysis; self.analysis=None
        try:self.analyze()
        finally:self.analysis=old
    def manual(self): self.show_text('Manual',MANUAL)
    def _start_update_check(self):
        if self._update_checking or self._closing: return
        import threading, queue
        self._update_checking=True
        self._update_result={'state':'checking','installed':self._distribution_version}
        self._update_queue=queue.Queue()
        def check_worker():
            try:
                from importlib import util
                spec=util.spec_from_file_location('thicc_release_updater',Path(HERE).parent/'update_manager.py')
                updater=util.module_from_spec(spec); spec.loader.exec_module(updater)
                result=updater.check(Path(HERE).parent)
            except Exception as e:
                result={'state':'error','installed':self._distribution_version,'error':str(e)}
            self._update_queue.put(result)
        threading.Thread(target=check_worker,daemon=True).start()
        self._update_poll.start()

    def _poll_update_check(self):
        import queue
        try: result=self._update_queue.get_nowait()
        except queue.Empty:return
        self._update_poll.stop(); self._update_checking=False; self._update_result=result
        available=result.get('state')=='available'
        self.update_notice.setText('Update available — '+result.get('latest',''))
        self.update_notice.setVisible(available)
        if available: self.say('\n[Updates] Stable release '+result['latest']+' available. Open Help > About to update.\n')

    def _update_status_text(self):
        r=self._update_result; state=r.get('state')
        if state=='checking': return 'Checking GitHub Releases…'
        if state=='available': return 'New version available: '+r['latest']
        if state=='current': return 'Installed version is up to date. Latest release: '+r['latest']
        if state=='none': return 'No stable GitHub release has been published yet.'
        if state=='error': return 'Could not check for updates: '+r.get('error','Unknown error')
        return 'Not checked yet.'

    def _launch_release_update(self):
        r=self._update_result
        if r.get('state')!='available': return
        if self.busy or self.experiments.run:
            return messagebox.showinfo('Updates','Finish the current operation before updating.')
        root=Path(HERE).parent
        if (root/'.git').exists() or not r.get('installable') or not (Path(HERE)/'.venv'/'Scripts'/'python.exe').is_file():
            QDesktopServices.openUrl(QUrl(r.get('url','https://github.com/sshazoxt/Wuwa-Thicc-Tool/releases'))); return
        if not messagebox.askyesno('Thicc Tool — Update', 'Close Thicc Tool and open the update launcher? Saved settings and cache will be preserved. Save any unsaved morphology edits first.'):
            return
        try:
            ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
            env=dict(os.environ); env.pop('THICC_SESSION_SOURCE_HASH',None); env.pop('THICC_READY_FILE',None)
            subprocess.Popen([str(ps),'-NoProfile','-ExecutionPolicy','Bypass','-STA','-WindowStyle','Hidden','-File',str(root/'update_launcher.ps1'),'-WaitPid',str(os.getpid()),'-RequestedTag',r['tag']],cwd=str(root),env=env,creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0)|getattr(subprocess,'DETACHED_PROCESS',0))
            self.close()
        except Exception as e: messagebox.showerror('Updates',str(e))

    def about(self):
        info='Thicc Tool '+self._distribution_version+' Workspace / engine '+te.VERSION+'\nPython: '+sys.version+'\nExecutable: '+sys.executable
        for name in ('numpy','scipy','PySide6','pyvista','pyvistaqt','vtk'):
            try:info+='\n'+name+': '+str(getattr(importlib.import_module(name),'__version__','Available'))
            except Exception as e:info+='\n'+name+': '+str(e)
        try:
            env_cache=json.loads(Path(HERE,'thicc_environment_cache.json').read_text(encoding='utf-8'))
            info+='\nEnvironment cache: '+str(env_cache.get('status','unknown'))+' | '+str(env_cache.get('validated_utc',''))
        except Exception:
            info+='\nEnvironment cache: not available (direct launch or not yet validated)'
        info+='\nVirtual environment: '+str(sys.prefix!=sys.base_prefix)
        d=QDialog(self); d.setWindowTitle('About — Thicc Tool'); l=QVBoxLayout(d)
        box=QPlainTextEdit(info+'\n\n'+ABOUT); box.setReadOnly(True); l.addWidget(box,2)
        group=QGroupBox('Updates · Stable GitHub Releases'); gl=QVBoxLayout(group); l.addWidget(group,1)
        label=QLabel(); label.setTextFormat(Qt.TextFormat.PlainText); label.setWordWrap(True); gl.addWidget(label)
        notes=QPlainTextEdit(); notes.setReadOnly(True); notes.setPlaceholderText('Release notes will appear here.'); gl.addWidget(notes)
        row=QHBoxLayout(); gl.addLayout(row)
        check=QPushButton('Check for updates'); check.clicked.connect(lambda checked=False:self._start_update_check()); row.addWidget(check)
        releases=QPushButton('GitHub Releases'); releases.clicked.connect(lambda checked=False:QDesktopServices.openUrl(QUrl('https://github.com/sshazoxt/Wuwa-Thicc-Tool/releases'))); row.addWidget(releases)
        install=QPushButton('Update now'); install.setObjectName('primary'); row.addWidget(install)
        def refresh():
            r=self._update_result; label.setText('Installed: '+self._distribution_version+' | '+self._update_status_text())
            check.setEnabled(not self._update_checking); install.setEnabled(r.get('state')=='available')
            automatic=r.get('installable') and not (Path(HERE).parent/'.git').exists() and (Path(HERE)/'.venv'/'Scripts'/'python.exe').is_file()
            install.setText('Update now' if automatic else 'Open release page')
            text=r.get('notes','')
            if notes.toPlainText()!=text: notes.setPlainText(text)
        def update():
            d.accept(); QTimer.singleShot(0,self._launch_release_update)
        install.clicked.connect(update); refresh(); timer=QTimer(d); timer.timeout.connect(refresh); timer.start(200)
        if self._update_result.get('state')=='unchecked': self._start_update_check()
        d.resize(760,690); d.exec(); timer.stop()
    def show_text(self,title,text):
        d=QDialog(self); d.setWindowTitle(title); l=QVBoxLayout(d); box=QPlainTextEdit(text); box.setReadOnly(True); l.addWidget(box); d.resize(760,540); d.exec()
    def closeEvent(self,event):
        if self.busy:event.ignore();return
        if self.experiments.run:
            messagebox.showinfo('Experiments','Finish or cancel the experiment run before closing Thicc Tool.'); event.ignore(); return
        if not self._save_body_morphology_safe(): event.ignore(); return
        self._stop_live(); self._save_settings(); self._closing=True
        if self._live_job:
            j=self._live_job; j["proc"].kill(); j["proc"].wait(); shutil.rmtree(j["work"],ignore_errors=True); self._live_job=None
        self._live_cache_dir.cleanup()
        if self.plot is not None:self.plot.close()
        event.accept()
    def _load_settings(self):
        try:
            s = json.load(open(SETTINGS, encoding="utf-8"))
            self.library_last_dir=s.get("library_last_dir", ""); self.mod.set(s.get("last_mod", "")); self.library=list(dict.fromkeys(x for x in s.get("library",[]) if isinstance(x,str)))
            if s.get("workspace_sizes"):
                saved_sizes=s["workspace_sizes"]
                if len(saved_sizes)==2 and all(n>0 for n in saved_sizes):
                    self._workspace72_saved_sizes=list(saved_sizes); self.workspace_split.setSizes(saved_sizes)
            if s.get("vertical_sizes"): self.vertical_split.setSizes(s["vertical_sizes"])
            self.set_theme(s.get("theme","Dark"))
        except Exception:
            pass
        self.navigate72(1 if self.mod.get().strip() and os.path.isdir(self.mod.get().strip()) else 0)
        self.apply_preset()

    def startup_auto_analysis(self):
        if self._closing or self.busy or self.analysis is not None:
            return
        mod=self.mod.get().strip()
        if not mod:
            return
        if not os.path.isdir(mod):
            self.say('[02L-B] Saved mod unavailable; physical inspection skipped.\n')
            return
        self.say('[02L-H2] Restoring last mod: physical inspection, then normal Analyze (cache preferred).\n')
        self.load_mod_folder(mod)

    def _save_settings(self):
        try:
            json.dump({"last_mod": self.mod.get(), "library": self.library, "library_last_dir": self.library_last_dir, "workspace_sizes": self._workspace72_sizes(), "vertical_sizes": self.vertical_split.sizes(), "console_collapsed": False, "theme": self.theme_mode}, open(SETTINGS, "w", encoding="utf-8"))
        except Exception:
            pass

    def apply_preset(self):
        for k, v in te.PRESETS[self.preset.get()].items():
            self.amount[k].set(v)
            if k in self.depth_amount and self.morph_engine.get()=="Direct Section": self.depth_amount[k].set(v)

    def pick(self):
        if self.busy:
            return
        d = QFileDialog.getExistingDirectory(self, "Select the mod folder", self.mod.get() or os.path.expanduser("~"))
        if d:
            self.load_mod_folder(d)

    def load_mod_folder(self, folder, *, refresh=False):
        """Show physical geometry first; normal opens then restore the original Analyze flow."""
        if self.busy or self.batch is not None: return False
        folder=str(folder).strip()
        if not folder or not os.path.isdir(folder):
            messagebox.showwarning('Thicc Tool','Select an existing mod folder.')
            return False
        try: source=str(Path(folder).resolve(strict=True))
        except OSError as exc:
            messagebox.showwarning('Thicc Tool',str(exc)); return False
        if not refresh and self._active_physical_view() is not None and self._physical_view.source==source:
            self.navigate72(1)
            view=self._physical_view
            # Explicitly opening an already inspected folder reuses its
            # physical snapshot. Do not discard an unsaved manual draft.
            if not (view.manual_roles or view.manual_anatomy):
                self._physical_open_analysis=source
                self._physical_scene_finished(view)
            return True
        if self.analysis and self.analyzed_mod and self._wardrobe_dirty:
            if not messagebox.askyesno('Wardrobe','Discard unsaved Wardrobe changes? To keep them, cancel and use Save and analyze first.'):
                return False
        if not self._save_body_morphology_safe(): return False
        self._stop_live()
        self._clear_body_view()
        self._body_catalog=None; self._body_source=None; self._body_key=None; self._body_model=None
        self._physical_failed_body=None
        self.mod.set(source); self.body_selector_row.hide(); self.navigate72(1)
        # Inspect/Refresh buffers is an explicit inspection-only action.
        # Browse, startup, library Open and Enter continue through ordinary Analyze.
        self._physical_open_analysis=None if refresh else source
        self._start_physical_inventory(source)
        return True

    def _physical_source_matches(self,source):
        text=self.mod.get().strip()
        if not text:return False
        try: return os.path.normcase(str(Path(text).resolve()))==os.path.normcase(source)
        except (OSError,ValueError,RuntimeError):return False

    def _active_physical_view(self):
        view=self._physical_view
        if not self._physical_presented or view is None or self._closing: return None
        return view if self._physical_source_matches(view.source) else None

    def _physical_mode(self,active):
        was_physical=self._physical_presented
        self._physical_presented=active
        self.physical_scope_row.setVisible(active)
        self.physical_ini_body_row.setVisible(active and self._physical_view is not None and self._physical_view.enrichment is not None and len(self._physical_view.enrichment.bodies)>1)
        self.physical_analyze_button.setVisible(active)
        self.physical_authored_button.setVisible(active and self._physical_failed_body is not None)
        self.physical_refresh_button.setText('Refresh buffers' if active else 'Inspect buffers')
        for button in self._physical_edit_controls: button.setEnabled(not active)
        editable=active and self._physical_view is not None and self._physical_view.enrichment is not None
        if editable:
            for button in self._physical_edit_controls:
                if button not in (self.wardrobe_visibility_button,self.wardrobe_measurements_button):button.setEnabled(True)
        # Anatomy and role apply only to named character components.
        self.tree.setColumnHidden(4,active and not editable)
        for column in (5,6,7): self.tree.setColumnHidden(column,active)
        self.tree.horizontalHeaderItem(1).setText('Label')
        self.tree.horizontalHeaderItem(2).setText('Status')
        self.tree.horizontalHeaderItem(1).setToolTip('Original component label' if active else 'Double-click a Label to rename it')
        self.tree.setColumnHidden(9,active)
        if active and not was_physical:
            self._physical_column_widths=(self.tree.columnWidth(0),self.tree.columnWidth(3))
            self.tree.setColumnWidth(3,132)
        if active!=was_physical:
            self.tree.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch if active else QHeaderView.ResizeMode.Interactive)
        if not active and was_physical:
            for col,width in zip((0,3),getattr(self,'_physical_column_widths',(230,92))):
                self.tree.setColumnWidth(col,width)
        if active and self._physical_open_analysis is not None:
            self.wardrobe_warning.setText('Local geometry first — restoring saved analysis or classifying next.')
        else:
            self.wardrobe_warning.setText(('Assign Skin or Clothing to the relevant parts, or Analyze for suggestions.' if editable else 'Geometry inspection — Analyze to classify.') if active else 'Weighted automatic classification (002). Hover over Role for score and evidence; review in 3D.')
        if active:
            self.viewer_mode.set('Current'); self.viewer_mode.w.setEnabled(False)
            self.workspace_tabs.widget(1).setEnabled(False)
            self.body_preview_button.setEnabled(False); self.body_apply_button.setEnabled(False)
            self.live_check.setChecked(False)
            self._physical_selection_changed()
        else:
            self.viewer_mode.w.setEnabled(True)

    def _physical_path_changed(self,*_):
        if self._physical_open_analysis is not None and not self._physical_source_matches(self._physical_open_analysis):
            self._physical_open_analysis=None
        view=self._physical_view
        if view is None or self._physical_source_matches(view.source):return
        # Release the previous source snapshot even when its analyzed table is active.
        self._physical_view=None; self._physical_failed_body=None
        if not self._physical_presented:return
        # Typed text no longer identifies the displayed snapshot. Do not render old rows.
        self._physical_mode(False); self.tree.setRowCount(0)
        self._viewer_has_geometry=False; self._viewer_picker=None; self._viewer_part_actors={}; self._physical_scene_key=None
        if self.plot is not None: self.plot.clear(); self.plot.render()
        self.viewer_status.setText('Open folder or press Enter to inspect physical geometry.')

    def _inspect_buffers_clicked(self):
        if self.busy:return
        # Returning from the authored E3 fallback reuses the original physical
        # inventory. Refresh is explicit and required after external edits.
        if (not self._physical_presented and self.analysis is None and self._physical_view is not None
                and self._physical_source_matches(self._physical_view.source)):
            self._remember_geometry_draft()
            self._restore_physical_view('Returned to physical inspection.',self._physical_failed_body[0] if self._physical_failed_body else None)
            return
        self.load_mod_folder(self.mod.get(),refresh=True)

    def _start_physical_inventory(self,source):
        from physical_inventory import load_physical_inventory
        from physical_wardrobe import PhysicalWardrobe
        self._physical_view=None
        self._physical_mode(True)
        self.body_notice.setText('Discovering physical geometry…'); self.body_notice.show()
        self.viewer_status.setText('3D engine: waiting for physical inventory…')
        begun=time.monotonic()
        def complete(view):
            if self._closing or not self._physical_source_matches(source):return
            self._physical_view=view
            self._present_physical_view(view)
            self.say('[02L-B] Physical inventory | %d viable hypotheses | %.3f s | no INI or classification\n'%(len(view.records),time.monotonic()-begun))
            self._physical_show(view,view.selected)
        def failed(reason):
            if not self._physical_source_matches(source):return
            self.body_notice.setText('Physical inventory unavailable. Analyze can still use the existing INI workflow.'); self.body_notice.show()
            self.viewer_status.setText('Physical geometry unavailable — see diagnostic log.')
            self.status.setText('Physical discovery failed — Analyze remains available.')
            self.say('[02L-B] Physical inventory failed: '+reason+'\n')
            self._resume_open_analysis(source)
        self._operation_preflight('Discovering physical buffers…',lambda:PhysicalWardrobe(load_physical_inventory(source)),complete,failed)

    def _resume_open_analysis(self,source):
        # Opening a mod used to enter ordinary Analyze (074). The physical
        # viewer is a precursor, not a replacement for that lifecycle.
        # Consume the one-shot before dispatch: selection, failure fallback,
        # cancellation and later renders must never start another Analysis.
        if self._physical_open_analysis!=source:return
        if self._closing or not self._physical_source_matches(source):
            self._physical_open_analysis=None; return
        if self.busy:return
        self._physical_open_analysis=None
        if self.batch is not None or not self.valid_folder(source):
            if self._active_physical_view() is not None:self._physical_mode(True)
            return
        self.say('[02L-H2] Physical inspection complete. Continuing normal Analyze (saved settings and cache preferred).\n')
        # Exactly the previous opening policy: no configuration formed from
        # provisional rows, no Force, no Save and analyze, no parallel reader.
        self._discover_for_analysis(source,None,None,False)

    def _physical_scene_finished(self,view):
        if self._active_physical_view() is not view:return
        if not view.enrichment_attempted:
            self._start_ini_enrichment(view)
        elif view.enrichment is not None or view.enrichment_error is not None:
            self._resume_open_analysis(view.source)

    def _present_physical_view(self,view):
        # Single Wardrobe, no shadow table, no accepted roles copied into hypotheses.
        self._geometry_inspection=None; self._wardrobe_presented=None
        self._inspection_controls(False)
        self._physical_mode(True)
        authored_bodies=self._body_catalog['inventory']['bodies'] if self._body_catalog is not None and self._body_source==view.source and not self._body_catalog['direct'] else []
        self.body_selector_row.setVisible(len(authored_bodies)>1)
        self.cache_note.hide()
        combo=self.physical_scope; old=combo.blockSignals(True)
        try:
            combo.clear()
            for folder in view.folders: combo.addItem('Root folder' if folder=='.' else folder,folder)
            if len(view.folders)>1: combo.addItem('All resource folders (may overlap)',None)
            if not view.folders: combo.addItem('No physical meshes',None)
            idx=combo.findData(view.scope)
            combo.setCurrentIndex(idx if idx>=0 else 0)
        finally: combo.blockSignals(old)
        combo.setEnabled(len(view.folders)>1)
        self.physical_scope_row.setVisible(len(view.folders)>1 and not view._wardrobe_draws())
        self._physical_ini_body_options(view)
        self._physical_rows(view)

    def _physical_ini_body_options(self,view):
        combo=self.physical_ini_body; old=combo.blockSignals(True)
        try:
            combo.clear()
            if view.enrichment is None or not view.enrichment.bodies:combo.addItem('Physical geometry',None)
            if view.enrichment is not None:
                counts={}
                for b in view.enrichment.bodies:counts[b['ini']]=counts.get(b['ini'],0)+1
                seen={}
                for b in view.enrichment.bodies:
                    ini=b['ini']; seen[ini]=seen.get(ini,0)+1
                    combo.addItem(ini+(' · variant %d'%seen[ini] if counts[ini]>1 else ''),b['body_key'])
            idx=combo.findData(view.authored_body); combo.setCurrentIndex(idx if idx>=0 else 0)
        finally:combo.blockSignals(old)
        self.physical_ini_body_row.setVisible(view.enrichment is not None and len(view.enrichment.bodies)>1)

    def _physical_ini_body_changed(self,index):
        view=self._active_physical_view()
        if self.busy or view is None or index<0:return
        from physical_wardrobe import OVERVIEW
        view.set_authored_body(self.physical_ini_body.itemData(index)); view.selected=(OVERVIEW,)
        self.physical_scope_row.setVisible(len(view.folders)>1 and not view._wardrobe_draws())
        self._physical_rows(view); self._physical_show(view,view.selected)

    def _start_ini_enrichment(self,view):
        if self.busy or self._active_physical_view() is not view or view.enrichment_attempted:return
        from physical_ini_enrichment import IniEnrichment
        view.enrichment_attempted=True
        def complete(result):
            if self._active_physical_view() is not view:return
            try:previous=view.wardrobe_requests(view.selected)
            except ValueError:previous=None
            view.adopt_enrichment(result)
            if self._physical_open_analysis==view.source and result.bodies:
                # Preserve the established initial body order on normal Open.
                view.set_authored_body(result.bodies[0]['body_key'])
            else:view.select_initial_body()
            # Same table and source. Switch the virtual view to verified ranges;
            # no second inventory scan or classifier call.
            self._present_physical_view(view)
            summary=result.summary(); states=summary['inspection_status_counts']
            self.say('[02L-C] INI enrichment | %d bodies | %d draws | %d local ranges | %d runtime-unverified draws | %.3f s | no classification\n'%(summary['bodies'],summary['total_draws'],summary['unique_validated_ranges'],states.get('local_geometry_runtime_unverified',0),summary['timings_seconds']['total']))
            for issue in result.issues:self.say('[02L-C] '+issue+'\n')
            self.status.setText('INI enrichment ready — Analyze to classify.' if summary['total_draws'] else 'No authored draws resolved — physical geometry retained.')
            try: changed=view.wardrobe_requests(view.selected)!=previous
            except ValueError:changed=False
            if changed:self._physical_show(view,view.selected)
            else:self._resume_open_analysis(view.source)
        def failed(reason):
            if self._active_physical_view() is not view:return
            view.enrichment_error=reason
            self.say('[02L-C] INI enrichment unavailable: '+reason+'\n')
            self.status.setText('INI enrichment unavailable — physical geometry retained.')
            self.body_notice.setText(self.body_notice.text()+' INI enrichment unavailable; see log.')
            self._resume_open_analysis(view.source)
        self._operation_preflight('Enriching authored INI metadata…',lambda:IniEnrichment(view.inventory),complete,failed)

    def _physical_selection_changed(self):
        view=self._active_physical_view()
        if view is None:return
        # Full Body remains selectable/renderable but its role and Anatomy
        # buttons are disabled. Save operates on the body, not the selection.
        editable=False
        if not self.busy and view.enrichment is not None:
            try:
                view._component_selection(self.tree.item(i,'text') for i in self.tree.selection())
                editable=True
            except ValueError:pass
        for button in self._physical_assignment_buttons:button.setEnabled(editable)

    def _physical_rows(self,view):
        selected=set(view.selected); tree=self.tree
        tree.setUpdatesEnabled(False); blocked=tree.blockSignals(True)
        try:
            tree.setRowCount(0)
            for r in view.wardrobe_rows():
                role='View only'; anatomy='—'; tag='frozen'
                tip='Only a virtual or inspection view; no role or Anatomy assignment.'
                if r.key.startswith('@physical:draw:'):
                    d=view.enrichment.draws[r.key[len('@physical:draw:'):]]
                    if view._renderable(d):
                        tag,include,origin,default_anatomy=view.assignment_fields(d)
                        role=ROLES[tag]+(' (default)' if origin=='default' else ' · Suggested' if origin=='suggested' else ' · Saved' if origin=='saved' else '')
                        anatomy='Yes' if include else 'No'
                        tip=('Default, confirmed on Save and analyze.' if origin=='default' else
                             'Unaccepted automatic suggestion.' if origin=='suggested' else
                             'Saved role from validated cache; inspection only.' if origin=='saved' else 'Explicit manual draft.')
                        if default_anatomy:tip+=' Anatomy uses the Skin / face default unless you change it.'
                    else:tip='Component geometry unavailable. See diagnostic log.'
                tree.insert('', 'end', text=r.name,values=(r.label,r.state,role,anatomy,'—','—','—',r.vertices),tags=(tag,))
                i=tree.rowCount()-1
                tree.item(i,0).setData(Qt.ItemDataRole.UserRole,r.key)
                tree.item(i,0).setToolTip(r.name+'\n'+r.detail)
                tree.item(i,2).setToolTip(r.detail)
                tree.item(i,3).setToolTip(tip)
                tree.item(i,4).setToolTip(tip)
                if r.key in selected:
                    tree.selectionModel().select(tree.model().index(i,0),QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
            if not tree.selection() and tree.rowCount():tree.selectRow(0)
            view.selected=tuple(tree.item(i,'text') for i in tree.selection())
        finally:
            tree.blockSignals(blocked); tree.setUpdatesEnabled(True)
        self._physical_selection_changed()
        draws=view._wardrobe_draws()
        if draws:
            local=sum(view._renderable(d) for d in draws)
            note='%d components · %d with local geometry. Full Body is an inspection view.'%(len(draws),local)
            if local<len(draws):note+=' Some components are unavailable.'
            if view.authored_body in view.review_saved:
                note+=' Saved roles restored for inspection; output not authorized.'
                if view.authored_body in view.review_mixed:note+=' Saved island policy preserved; whole-draw save unavailable.'
            elif view.review_roles:note+=' Suggestions are not accepted anatomy.'
            if view.manual_roles or view.manual_anatomy:note+=' Manual draft — Save and analyze to confirm.'
        else:
            note='Local geometry only; component names and anatomy are not yet available.'
            if view.enrichment_error is not None:note+=' INI unavailable; see log.'
        if self._physical_failed_body is not None:note='Analyze could not prepare accepted anatomy. '+note
        self.body_notice.setText(note); self.body_notice.show()
        if view.authored_body in view.review_saved:
            self.cache_note.setText('SAVED WARDROBE — inspection only.')
            self.cache_note.setStyleSheet('color:#2e9d70'); self.cache_note.show()
            self.status.setText('Saved Wardrobe restored — output unresolved; physical inspection only.')
            self.wardrobe_warning.setText('Saved roles restored. Output unresolved — inspection only.')
        else:
            self.cache_note.hide()
            self.status.setText('Physical geometry ready — Analyze to classify.')

    def _physical_scope_changed(self,index):
        view=self._active_physical_view()
        if self.busy or view is None or index<0:return
        view.set_scope(self.physical_scope.itemData(index)); self._physical_rows(view)
        self._physical_show(view,view.selected)

    def _physical_read_failed(self,reason):
        self._viewer_has_geometry=False; self._viewer_picker=None; self._viewer_part_actors={}
        if self.plot is not None: self.plot.clear(); self.plot.render()
        self.viewer_status.setText('Physical geometry unavailable — refresh buffers if the source changed.')
        self.status.setText('Physical inspection failed. Check the log.')
        self.say('[02L-B] '+reason+'\n')

    def _physical_show(self,view,names):
        if self.busy or self._active_physical_view() is not view:return
        from physical_wardrobe import OVERVIEW
        if not names: names=(OVERVIEW,)
        view.selected=tuple(names)
        try: request=view.wardrobe_requests(names)
        except ValueError as exc:
            if any(n.startswith(('@physical:draw:','@physical:authored-')) for n in names):
                self.status.setText(str(exc)+' Previous view retained.'); return
            self._viewer_has_geometry=False; self._viewer_picker=None; self._viewer_part_actors={}; self._physical_scene_key=None
            if self.plot is not None: self.plot.clear(); self.plot.render()
            self.viewer_status.setText(str(exc)); self.status.setText(str(exc))
            self._physical_scene_finished(view); return
        wire=self.wire.get(); begun=time.monotonic()
        def complete(scene):
            if self._active_physical_view() is not view:return
            meshes,clouds=scene
            try:
                self.initialize_viewer()
                controller=getattr(self.plot,'_thicc_texture_controller',None)
                if controller is not None: controller.begin(view.source,'','Inspection',True); controller.finish([])
                self._viewer_has_geometry=False; self._viewer_picker=None; self._viewer_part_actors={}; self._view_meshes=[]; self._view_key=None
                if not meshes and not clouds:
                    self.plot.clear(); self.plot.render(); self.viewer_status.setText('No solid local geometry available. Inspect a component or use Analyze.'); self.status.setText('Physical inventory ready.'); self._physical_scene_finished(view); return
                from wardrobe_geometry import populate_solid
                key=(view.source,request,wire)
                same=getattr(self,'_physical_scene_key',None)==key
                camera=self.plot.camera_position if same else None
                projection=(self.plot.camera.parallel_projection,self.plot.camera.parallel_scale,self.plot.camera.view_angle) if same else None
                populate_solid(self.plot,meshes,wire=wire,part_actors=self._viewer_part_actors,caption='Local geometry — game assembly not certified',point_clouds=clouds)
                if self._viewer_part_actors:
                    from vtkmodules.vtkRenderingCore import vtkCellPicker
                    picker=vtkCellPicker(); picker.PickFromListOn()
                    for actor,_ in self._viewer_part_actors.values(): picker.AddPickList(actor)
                    self._viewer_picker=picker
                if camera is not None:
                    self.plot.camera_position=camera; self.plot.camera.parallel_projection,self.plot.camera.parallel_scale,self.plot.camera.view_angle=projection
                self._physical_scene_key=key; self._viewer_has_geometry=True; self.plot.render()
                elapsed=time.monotonic()-begun
                self.viewer_status.setText('Physical preview | %d meshes, %d point clouds | %.2f s'%(len(meshes),len(clouds),elapsed))
                self.say('[02L-B] Physical view ready | %d meshes | %d point clouds | %.3f s\n'%(len(meshes),len(clouds),elapsed))
                self.status.setText('Physical geometry ready — Analyze to classify.')
            except Exception:self._physical_read_failed(traceback.format_exc())
            self._physical_scene_finished(view)
        def failed(reason):
            if self._active_physical_view() is not view:return
            self._physical_read_failed(reason)
            self._physical_scene_finished(view)
        self._operation_preflight('Loading physical geometry…',lambda:view.scene(request),complete,failed)

    def _restore_physical_view(self,error,body=None):
        view=self._physical_view
        if self.batch is not None or view is None or not self._physical_source_matches(view.source):return False
        if body is not None and not view.records and not view.clouds and not (view.enrichment and view.enrichment.ranges):return False
        self._physical_failed_body=(body,error) if body is not None else None
        already_visible=self._active_physical_view() is view and self._viewer_has_geometry
        if not already_visible: self._present_physical_view(view)
        else:
            self._physical_mode(True); self.physical_scope_row.setVisible(len(view.folders)>1 and not view._wardrobe_draws())
            self._physical_rows(view)
        self.navigate72(1)
        self.status.setText('Analyze unavailable — physical geometry retained.')
        self.say('[02L-B] Retained physical inventory: '+str(error)+'\n')
        if not already_visible: self._physical_show(view,view.selected)
        return True

    def _physical_authored_draws(self):
        if self.busy or self._physical_failed_body is None:return
        body,error=self._physical_failed_body
        # Preserve the pre-existing E3 fallback as an explicit action after Analyze.
        self._physical_mode(False)
        if self._body_catalog is not None: self.body_selector_row.setVisible(len(self._body_catalog['inventory']['bodies'])>1)
        self.tree.setRowCount(0); self._viewer_has_geometry=False; self._viewer_picker=None; self._viewer_part_actors={}
        if self.plot is not None: self.plot.clear(); self.plot.render()
        self._open_geometry_inspection(body,error)

    def open_folder(self):
        if os.path.isdir(self.mod.get()):
            os.startfile(self.mod.get())

    def _check_source(self):
        m = self.mod.get().strip()
        if not m or not self.valid_folder(m):
            messagebox.showwarning('Thicc Tool','Select a WWMI mod folder containing geometry or enabled indexed-draw INIs.')
            return None
        return str(Path(m).resolve())

    def _active_model(self):
        source=self.mod.get().strip()
        if not source: return None
        root=str(Path(source).resolve())
        if root==self._body_source and self._body_catalog is not None:
            return self._body_model
        return root

    def _body_is_complex(self):
        return bool(self._body_catalog is not None and self._body_source==str(Path(self.mod.get()).resolve()) and not self._body_catalog['direct'])

    def _check_mod(self):
        if self._active_geometry_inspection() is not None:
            messagebox.showinfo('Thicc Tool','Geometry inspection only. An accepted anatomical context is required for morphology.')
            return None
        if self._check_source() is None: return None
        model=self._active_model()
        if model is None:
            messagebox.showinfo('Thicc Tool','Select and analyze a body in Wardrobe first.')
        return model

    def _body_label(self,key):
        # All selectors use the neutral inventory, not one another's widgets.
        bodies=self._body_catalog['inventory']['bodies']
        for i,body in enumerate(bodies,1):
            if body['body_key']==key:
                label=body['ini']
                if sum(other['ini']==label for other in bodies)>1: label+=' · Body '+str(i)
                if body.get('errors'): label+=' (unresolved resources)'
                return label
        return ''

    def _analysis_display_name(self, model):
        if self._body_is_complex() and model==self._body_model:
            label=self._body_label(self._body_key)
            return Path(self._body_source).name+' — '+label
        return Path(model).name

    def _clear_body_view(self,*,keep_physical=False):
        # Analyze may clear its previous body state while the same physical
        # snapshot remains visible. Opening another source always clears it.
        keep_physical=keep_physical and self._active_physical_view() is not None
        if not keep_physical:
            self._physical_mode(False)
            self._physical_scene_key=None
        self._remember_geometry_draft()
        self._geometry_inspection=None
        self._inspection_controls(False)
        self._inspection_all_local=False
        self._morphology_binding=None; self._morphology_loaded=None
        self.morphology_group_notice.hide(); self.morph_body_row.hide(); self.workspace_tabs.widget(1).setEnabled(True)
        self.body_preview_button.setEnabled(True); self.body_apply_button.setEnabled(True)
        self.analysis=None; self.analyzed_mod=None; self.pending_mod=None
        self.preview_positions=None
        self._wardrobe_dirty=False; self.anatomy=set(); self.auto_lm={}
        self._wardrobe_presented=None; self._measurement_draft=None; self._virtual_hidden=set()
        self.cache_note.hide()
        for field in self.lm.values(): field.set('')
        if keep_physical:
            self._physical_mode(True); self.physical_scope_row.setVisible(len(self._physical_view.folders)>1 and not self._physical_view._wardrobe_draws())
        else:
            self._viewer_has_geometry=False; self._viewer_picker=None; self._viewer_part_actors={}
            self.tree.setRowCount(0)
            if self.plot is not None: self.plot.clear(); self.plot.render()

    def _refresh_morph_body_selector(self, states=None):
        if not self._body_is_complex():
            self.morph_body_row.hide(); return
        bodies=self._body_catalog['inventory']['bodies']
        if states is None:
            from wwmi_body_output import readiness
            states=readiness(self._body_catalog)
        combo=self.morph_body_selector
        combo.blockSignals(True)
        try:
            combo.clear()
            for body in bodies:
                key=body['body_key']; ready,reason=states.get(key,(False,'Not analyzed'))
                if key==self._body_key and self.analysis and not self.analysis.get('ready'):
                    ready=False; reason='Review in Wardrobe'
                label=self._body_label(key)
                locked=not ready and 'until Restore original' in reason
                combo.addItem(label+(' — Ready' if ready else ' — Locked until Restore' if locked else ' — Review'),key)
                item=combo.model().item(combo.count()-1)
                item.setForeground(QColor('#28a745' if ready else '#e69532'))
                item.setEnabled(ready); item.setSelectable(ready); item.setToolTip(reason)
            idx=combo.findData(self._body_key)
            combo.setCurrentIndex(idx if idx>=0 and combo.model().item(idx).isEnabled() else -1)
            combo.setPlaceholderText('Select a ready body')
            self.morph_body_row.setVisible(len(bodies)>1)
        finally: combo.blockSignals(False)
        self._sync_output_restriction()

    def _sync_output_restriction(self):
        from morphology_groups import fallback_owner
        binding=self._morphology_binding
        owner=None; blocked=False
        if binding and binding['linked']:
            try:
                owner=fallback_owner(binding['identity'])
            except (ValueError,OSError,RuntimeError) as exc:
                blocked=True
                self.morphology_group_notice.setText(str(exc)); self.morphology_group_notice.show()
            else:
                blocked=owner is not None and owner!=self._body_key
                labels=[b['ini'] for b in self._body_catalog['inventory']['bodies'] if b['body_key'] in binding['identity']['body_keys']]
                if owner is None:
                    notice='Linked morphology settings: '+', '.join(labels)+'. Changes apply to the whole group; Wardrobe remains independent.'
                else:
                    name=next(b['ini'] for b in self._body_catalog['inventory']['bodies'] if b['body_key']==owner)
                    notice='Single-state fallback: '+name+'. Other linked states are locked until Restore original. Shared elements may be modified in those states.'
                self.morphology_group_notice.setText(notice); self.morphology_group_notice.show()
        self.body_preview_button.setEnabled(not blocked)
        self.body_apply_button.setEnabled(not blocked)

    def _morph_body_changed(self,index,*,on_selected=None):
        if self.busy or index<0 or not self._body_is_complex(): return
        item=self.morph_body_selector.model().item(index)
        if item is None or not item.isEnabled(): return
        key=self.morph_body_selector.itemData(index)
        if key==self._body_key: return
        # Morphology selects an already accepted body by its stable identity.
        # Never dispatch the Wardrobe selector or the Analyze lifecycle.
        def restore_selector():
            previous=self.morph_body_selector.blockSignals(True)
            try: self.morph_body_selector.setCurrentIndex(self.morph_body_selector.findData(self._body_key))
            finally: self.morph_body_selector.blockSignals(previous)
        if self._wardrobe_dirty:
            restore_selector()
            return messagebox.showwarning('Morphology','Save and analyze pending Wardrobe assignments before changing body.')
        self._stop_live()
        if not self._save_body_morphology_safe():
            restore_selector(); return
        source=self._body_source; inventory=self._body_catalog['inventory']
        started=time.monotonic()
        def work():
            from morphology_body_selection import load_cached_body
            return load_cached_body(source,inventory,key)
        def complete(data):
            model,res,binding,console=data
            # Adopt the neutral active-body pointer. Wardrobe presents that
            # context only when its panel is explicitly opened.
            self._body_key=key; self._body_model=model; self.pending_mod=None
            self.log.clear()
            self.say('[02D-D] Morphology body: '+self._analysis_display_name(model)+' | accepted cache only\n')
            self.say('===== BEGIN CACHED ANALYSIS OUTPUT (historical) =====\n'+console.rstrip('\n')+'\n===== END CACHED ANALYSIS OUTPUT =====\n')
            self._adopt_body_context(model,res,body_switch=True)
            self._load_morphology_context(model,res,binding=binding)
            self._sync_output_restriction()
            self.status.setText('Body ready | FULL CACHE')
            if on_selected is None: self._show_current_body()
            self.say('[Patch 02J-I-C] Morphology presentation completed | accepted context + viewer; Wardrobe untouched.\n')
            self.say('[Patch 02D-D] Morphology Body Pointer completed | cache + presentation %.3f s | no Analyze\n'%(time.monotonic()-started))
            if on_selected is not None: on_selected()
        def failed(error):
            restore_selector()
            self.status.setText('Body selection unavailable; previous body retained.')
            messagebox.showwarning('Morphology',error)
        self._operation_preflight('Loading accepted body context…',work,complete,failed)

    def _run_body_output(self,mode,started,*,fallback_key=None):
        from copy import deepcopy
        from queue import SimpleQueue
        from morphology_groups import save, edited_parameters, require_output_owner
        if mode in ('write','restore') and self.experiments.blocks_write(self._body_source):
            return messagebox.showwarning('Experiments','Close Live Belly Lab before writing the same mod.')
        try:
            binding=deepcopy(self._morphology_binding)
            current=None; measurement_draft=None
            if mode!='restore':
                if not self.analysis or not self.analysis.get('ready') or binding is None:
                    raise ValueError('Review Wardrobe and use Save and analyze first.')
                require_output_owner(binding['identity'],self._body_key)
                model=self._active_model()
                measurement_draft=deepcopy(self._measurement_draft)
                if isinstance(measurement_draft,str): raise ValueError(measurement_draft)
                current=self._capture_body_morphology()
        except (ValueError,OSError,RuntimeError) as exc:
            return messagebox.showwarning('Morphology',str(exc))
        source,key=self._body_source,self._body_key
        known_catalog=self._body_catalog
        loaded=deepcopy(self._morphology_loaded)
        progress=SimpleQueue()
        saved_binding=[]
        def work():
            from morphology_library import _SESSION_RESULTS
            if mode!='restore':
                if measurement_draft is not None:
                    saved=read_section(model,'thicc.json',{}) or {}
                    expected={k:v for k,v in saved.get('landmarks',{}).items() if k in dict(LANDMARKS)}
                    if measurement_draft!=expected:
                        raise ValueError('Anatomical assignments or measurements changed. Save and analyze first.')
                if current!=loaded and save(binding,edited_parameters(binding['parameters'],current)):
                    progress.put('[02H] '+('Linked group' if binding['linked'] else 'Independent body')+' morphology settings saved.\n')
                saved_binding.append(binding)
            params=binding['parameters'] if binding else {}
            # The normal worker process isolates CPU-heavy Python/GIL work from
            # Qt. Use the same session registry and verified generation lookup.
            from worker_process import spawn
            with tempfile.TemporaryDirectory(prefix='thicc-body-output-') as folder:
                request=Path(folder)/'request.pkl'; result=Path(folder)/'result.pkl'; log=Path(folder)/'worker.log'
                with request.open('wb') as stream:
                    pickle.dump({'key':key,'mode':mode,'parameters':params,'session':{} if mode=='restore' else _SESSION_RESULTS,'known_catalog':known_catalog,'fallback_key':fallback_key},stream)
                decoder=codecs.getincrementaldecoder('utf-8')(errors='replace')
                proc=spawn('morphology_worker.py',source,str(result),'body-output',[str(request)],log)
                tail=''
                with log.open('rb') as stream:
                    while True:
                        finished=proc.poll() is not None
                        chunk=decoder.decode(stream.read(),final=finished)
                        if chunk:
                            progress.put(chunk); tail=(tail+chunk)[-2500:]
                        if finished: break
                        time.sleep(.05)
                if proc.returncode or not result.is_file():
                    raise RuntimeError(tail.strip().splitlines()[-1] if tail.strip() else 'Body output worker failed.')
                with result.open('rb') as stream: response=pickle.load(stream)
                # Restore neither consumes nor changes generated session results.
                if mode!='restore':
                    _SESSION_RESULTS.clear(); _SESSION_RESULTS.update(response['session'])
                return response['body_result']
        def sync_saved():
            # Settings may already have committed even when geometry fails.
            if saved_binding:
                self._morphology_binding=saved_binding[-1]
                self._morphology_loaded=current
        def complete(result):
            sync_saved()
            self._body_output_done(result,started)
        def failed(error):
            sync_saved()
            if fallback_key is not None: self._refresh_morph_body_selector()
            self.status.setText('Body output failed. Check the log.')
            messagebox.showerror('Morphology',error)
        self._operation_preflight({'dry':'Generating body preview…','write':'Generating linked bodies…','restore':'Restoring group…'}[mode],work,complete,failed,progress=progress)

    def _choose_body_fallback(self,result):
        choices=result['choices']
        labels=[self._body_label(k) or ini for k,ini in choices]
        # Include the INI when labels coincide, so each choice is unambiguous.
        labels=[label if labels.count(label)==1 else label+' — '+ini for label,(_,ini) in zip(labels,choices)]
        default=next((i for i,(k,_) in enumerate(choices) if k==self._body_key),0)
        text=('The linked states could not be deformed together. No game buffers were installed.\n\n'
              +result['error']+'\n\nSelect one state to retry. The other linked states will be disabled for morphology until Restore original. '
              'Shared elements may still change in those states. Cancel to leave the group unchanged.')
        label,ok=QInputDialog.getItem(self,'Linked morphology — single-state fallback',text,labels,default,False)
        if not ok:
            self.status.setText('Unified generation failed; no fallback selected.')
            return
        key=choices[labels.index(label)][0]
        def retry(): self._run_body_output(result['mode'],time.monotonic(),fallback_key=key)
        if key==self._body_key:
            retry(); return
        combo=self.morph_body_selector; index=combo.findData(key)
        if index<0 or not combo.model().item(index).isEnabled():
            return messagebox.showwarning('Morphology','The chosen state is unavailable. Review its accepted cache.')
        blocked=combo.blockSignals(True)
        try: combo.setCurrentIndex(index)
        finally: combo.blockSignals(blocked)
        self._morph_body_changed(index,on_selected=retry)

    def _body_output_done(self,result,started):
        mode=result['mode']
        if result.get('fallback_required'):
            self._choose_body_fallback(result)
            return
        if result.get('fallback_owner') or result.get('fallback_unlocked'):
            self._refresh_morph_body_selector()
        for warning in result.get('warnings',[]): self.say('[02J] Output committed; refresh warning: '+warning+'\n')
        self.say('[Patch 02J-B] %s completed | %d bodies | %d physical buffers | %d changed.\n'%
                 (mode,result['bodies'],result['physical'],result['changed']))
        if mode=='dry':
            self.preview_positions=result['positions']; self.viewer_mode.set('Comparison')
            self.status.setText('Single-state Preview ready; other linked states locked.' if result.get('fallback_owner') else 'Selected-body preview only; linked bodies need analysis.' if result.get('provisional') else 'Body Preview ready; game buffers unchanged.')
            self.show_full_body(operation_started=started)
        elif mode=='restore':
            self.preview_positions=None
            self.viewer_mode.set('Current')
            self.status.setText('Group original buffers restored.')
            self.show_full_body(operation_started=started)
        else:
            self.preview_positions=None; self.viewer_mode.set('Current')
            self.status.setText('Group applied. Press F10 in game.')
            self.say('[Patch 02J-H] Morphology output completed | existing context retained; no Analyze\n')
            self.show_full_body(operation_started=started)

    def _body_changed(self, index):
        if self.busy or index<0 or not self._body_is_complex():return
        key=self.body_selector.itemData(index)
        if key==self._body_key:return
        self._stop_live()
        if not self._save_body_morphology_safe():
            self.body_selector.blockSignals(True)
            self.body_selector.setCurrentIndex(self.body_selector.findData(self._body_key))
            self.body_selector.blockSignals(False)
            return
        if self._wardrobe_dirty and self.analysis and self.analyzed_mod==self._active_model():
            try: self.write_cfg(self.analyzed_mod)
            except (ValueError,OSError) as exc:
                self.body_selector.blockSignals(True)
                self.body_selector.setCurrentIndex(self.body_selector.findData(self._body_key))
                self.body_selector.blockSignals(False)
                messagebox.showerror('Wardrobe',str(exc)); return
            self.say('[02D-B] Manual assignments saved for the previous body.\n')
        # Refresh the inventory in case the source changed since selection.
        self._discover_for_analysis(self._body_source,key,None,False)

    def _discover_for_analysis(self, source, key, config, force):
        from wwmi_body_resources import catalog
        if not self._save_body_morphology_safe():
            return
        from physical_wardrobe import ManualAssignment
        def discover():
            data=catalog(source)
            if isinstance(config,ManualAssignment):config.bind(data)
            return data
        self._operation_preflight('Discovering body resources…',discover,
            lambda data:self._catalog_ready(data,key,config,force),
            lambda error:self._body_prepare_failed(error))

    def _catalog_ready(self,data,key,config,force):
        from physical_wardrobe import ManualAssignment
        manual=isinstance(config,ManualAssignment)
        if manual:key=config.body_key
        old_source=self._body_source
        previous=self._body_catalog
        if old_source==data['source'] and previous is not None and previous['direct']!=data['direct']:
            # Do not apply settings from a differently named representation.
            self._clear_body_view(keep_physical=True); self._body_model=None; self._body_key=None
            if not manual:config=None
        if old_source!=data['source']:
            self._clear_body_view(keep_physical=True)
            self._body_model=None; self._body_key=None
        self._body_catalog=data; self._body_source=data['source']
        inv=data['inventory']; bodies=inv['bodies']
        for issue in inv['issues']: self.say('[02D-B] Discovery: '+issue+'\n')
        self.body_selector.blockSignals(True)
        self.body_selector.clear()
        if data['direct']:
            self.body_selector_row.hide(); self.body_notice.hide(); self.morph_body_row.hide()
            self._body_key=None; self._body_model=data['source']
            self.body_selector.blockSignals(False)
            self._analyze_model(self._body_model,force=force,config=config)
            return
        for b in bodies:
            self.body_selector.addItem(self._body_label(b['body_key']),b['body_key'])
        self.body_selector_row.setVisible(len(bodies)>1)
        self.body_selector.blockSignals(False)
        self.say('[02D-B] Discovered %d bodies | %d morphology groups | %d shared physical buffers\n'%
                 (len(bodies),len(inv['morphology_groups']),len(inv['shared_physical_buffers'])))
        keys=[b['body_key'] for b in bodies]
        if self.batch is not None:
            self.batch['body_scope']={'total':len(keys),'pending':keys[1:],'results':[]}
            key=keys[0]; config=None
        elif key not in keys:
            key=keys[0]; config=None
        self._prepare_selected_body(key,force=force,config=config)

    def _prepare_selected_body(self,key,force=False,config=None):
        from wwmi_body_analysis import prepare_body, assert_current
        from wwmi_body_input import select_body
        data=self._body_catalog; body=select_body(data['inventory'],key)
        if self._body_key!=key:
            self._clear_body_view(keep_physical=True); self._body_model=None
        elif self._body_model is not None:
            try: assert_current(self._body_model)
            except (ValueError,OSError):
                self._clear_body_view(keep_physical=True); self._body_model=None
        self._body_key=key
        self.body_selector.blockSignals(True)
        self.body_selector.setCurrentIndex(self.body_selector.findData(key))
        self.body_selector.blockSignals(False)
        group=next((g for g in data['inventory']['morphology_groups'] if key in g['body_keys']),None)
        note='Body-specific analysis and morphology.'
        if group and group['linked']:
            note+=' Linked morphology settings: %d bodies share %d Position/Vector buffers.'%(len(group['members']),len(group['shared_physical_buffers']))
        self.body_notice.setText(note); self.body_notice.show()
        self.say('[02D-B] Preparing '+body['ini']+' | %d elements\n'%len(body['draws']))
        physical=self._active_physical_view()
        enrichment=physical.enrichment if physical is not None else None
        from physical_wardrobe import ManualAssignment
        manual=config if isinstance(config,ManualAssignment) else None
        if ((force or manual is not None) and enrichment is not None and
                body.get('errors')==['Unresolved or invalid DrawIndexed resource bindings'] and self.batch is None):
            # A private proposal is an EXPLICIT review (Force or Save and
            # analyze), never an alternate route for normal Analyze/Open.
            from wwmi_body_analysis import DetectionReview
            # Keep the last validated readback/draft visible until an
            # explicit review actually returns a matching proposal.
            def prepare_review():
                lease=DetectionReview(data,key,enrichment)
                try:
                    if manual is not None:lease.configure_manual(manual)
                    return lease
                except BaseException:
                    lease.close(); raise
            self._operation_preflight('Preparing read-only Detection review…',prepare_review,
                lambda lease:self._start_physical_detection_review(physical,body,lease),
                lambda error:self._body_prepare_failed(error,body))
            return
        def failed(error):
            if not force and manual is None and enrichment is not None and self.batch is None:
                self._read_blocked_body_cache(data,body,physical,error)
            else:
                self._body_prepare_failed(error,body)
        # Known catalog errors cannot be repaired by exporting a private
        # projection. Consult the existing accepted instance without running a
        # producer (the normal worker could rebuild on a real cache MISS).
        if not force and manual is None and body.get('errors') and enrichment is not None and self.batch is None:
            failed('; '.join(body['errors']))
            return
        self._operation_preflight('Preparing selected body…',lambda:prepare_body(data,key,enrichment=enrichment),
            lambda prepared:self._body_prepared(prepared,force,config),failed)

    def _read_blocked_body_cache(self,data,body,view,error):
        from wwmi_body_analysis import read_inspection_cache
        from physical_wardrobe import OVERVIEW
        key=body['body_key']
        def complete(saved):
            if self._active_physical_view() is not view or self._body_key!=key:return
            # Preserve the existing output gate. This is only Wardrobe
            # readback, not a second accepted-context producer or Morphology.
            view.clear_detection_review(key)
            switched=view.authored_body!=key and key in {b['body_key'] for b in view.enrichment.bodies}
            if switched:
                view.set_authored_body(key); view.selected=(OVERVIEW,)
                self._physical_ini_body_options(view)
            self._body_prepare_failed(error,body)
            if self._active_physical_view() is not view:return
            label=Path(data['source']).name+' — '+body['ini']
            if 'roles' not in saved:
                self.say('[02L-H2] No compatible accepted cache for inspection | '+label+' | '+saved.get('reason','')+
                         ' | No automatic Force. Physical geometry retained.\n')
                self.wardrobe_warning.setText('Assign roles manually, or use Force analyze for an explicit suggestion review.')
                if switched:self._physical_show(view,view.selected)
                return
            view.adopt_detection_review(key,saved['roles'],saved['anatomy'],saved['mixed'],saved=True,labels=saved['labels'])
            self._physical_rows(view)
            self.say('[02L-H2] Accepted cache HIT | '+label+' | saved Wardrobe restored for inspection; output unavailable.\n')
            self.say('[Cache] Historical analysis report (not recalculated):\n'+saved['console'].rstrip()+'\n')
            self.say('[02L-H2] End cached report | no Detection worker started.\n')
            self.status.setText('Saved Wardrobe restored — output unresolved; physical inspection only.')
            self.wardrobe_warning.setText('Saved roles restored. Output unresolved — no analysis or anatomy publication performed.')
            if switched:self._physical_show(view,view.selected)
        self._operation_preflight('Recovering saved Wardrobe…',
            lambda:read_inspection_cache(data,key,view.enrichment),
            complete,lambda reason:complete({'reason':reason}))

    def _start_physical_detection_review(self,view,body,lease):
        # Reuse the existing Detection worker and transport. Never invoke
        # _present_body_analysis, accept_proposal or Morphology for this lease.
        if self._active_physical_view() is not view:
            lease.close(); return
        self._body_model=None
        self.say(('[02L-F] Read-only explicit Wardrobe review | ' if getattr(lease,'manual',None) is not None else '[02L-E] Read-only automatic Detection proposal | ')+body['ini']+' | no accepted context or export authorization\n')
        def complete(job,result,finished):
            if self._active_physical_view() is not view:return
            manual=getattr(lease,'manual',None)
            roles=lease.manual_result(result) if manual is not None else lease.roles(result)
            if manual is None:
                view.adopt_detection_review(body['body_key'],roles,result.get('cfg',{}).get('anatomy',[]),bool(result.get('split_parents')))
            self._physical_failed_body=(body,'Authored output bindings remain unresolved')
            self._physical_mode(True); self._physical_rows(view)
            if manual is not None:
                self.status.setText('Manual review '+('ready' if result.get('ready') else 'incomplete')+' — output unresolved; draft retained for this session.')
                self.say('[02L-F] Manual review | ready=%s | %d draws | no anatomy published\n'%(bool(result.get('ready')),len(roles)))
            else:
                self.status.setText('Detection suggestions ready — output bindings unresolved; no accepted context.')
                self.say('[02L-E] Read-only Detection review | %d suggestions | no anatomy published\n'%len(roles))
        def failed(job,error):
            self.say(str(error)+'\n'); self._body_prepare_failed('Read-only Detection review unavailable; see log.',body)
        def finalize(job,launch_failed=False):
            lease.close()
            if job.get('cancelled'):self.status.setText('Detection review cancelled — physical geometry retained.')
        try:
            args=['--force','--wardrobe','preserve','--manual-roles'] if getattr(lease,'manual',None) is not None else ['--force','--wardrobe','automatic']
            self._start_worker(lease.model,'analysis_worker.py','diagnose',args,
                'Reviewing Detection suggestions…',complete,failed,output=self._display_analysis_output,
                cancel=self.cancel_analysis,finalize=finalize,display_name=body['ini'])
        except BaseException:
            lease.close();raise

    def _body_prepared(self,prepared,force,config):
        model,body=prepared; self._body_model=model
        self._analyze_model(model,force=force,config=config)

    def _body_prepare_failed(self,error,body=None):
        self._clear_body_view(keep_physical=True); self._body_model=None
        if body is None:
            self._body_catalog=None; self._body_source=None; self._body_key=None
            self.body_selector_row.hide(); self.body_notice.hide(); self.morph_body_row.hide()
        elif self.batch is None:
            if self._restore_physical_view(error,body) is True:return
            self._open_geometry_inspection(body,error)
            return
        if self.batch is None:
            if self._restore_physical_view(error) is not True: messagebox.showerror('Thicc Tool',error)
        else: QTimer.singleShot(0,self.next_library)

    def _try_geometry_after_detection_failure(self,error):
        if self.analysis is not None or self.batch is not None: return False
        if not self._body_catalog: return self._restore_physical_view(error) is True
        if str(Path(self.mod.get()).resolve())!=self._body_source: return False
        bodies=self._body_catalog['inventory']['bodies']
        body=next((b for b in bodies if b['body_key']==self._body_key),None)
        if body is None and len(bodies)==1: body=bodies[0]
        if body is None: return self._restore_physical_view(error) is True
        self._body_prepare_failed(error,body)
        return True

    def _active_geometry_inspection(self):
        view=self._geometry_inspection
        if view is None or self._closing: return None
        if view.inventory.source!=str(Path(self.mod.get()).resolve()): return None
        if view.inventory.body_key!=self._body_key: return None
        return view

    def _geometry_draft_key(self,view):
        return (view.inventory.source,view.inventory.body_key,view.fingerprint)

    def _remember_geometry_draft(self):
        view=self._geometry_inspection
        if view is not None: self._geometry_drafts[self._geometry_draft_key(view)]=view.draft()

    def _inspection_controls(self,active):
        self.wardrobe_save_button.setText('Save draft' if active else 'Save and analyze')
        self.wardrobe_reset_button.setText('Clear draft' if active else 'Reset automatic')
        self.wardrobe_visibility_button.setToolTip('Toggle inclusion in All local geometry — INI unchanged' if active else 'Immediately save selected DrawIndexed visibility to the INI')
        self.viewer_mode.w.setEnabled(not active)
        if active:
            self.viewer_mode.set('Current')
            self.workspace_tabs.widget(1).setEnabled(False)
            self.body_preview_button.setEnabled(False); self.body_apply_button.setEnabled(False)
            self.live_check.setChecked(False)

    def _open_geometry_inspection(self,body,error):
        from wardrobe_geometry import open_wardrobe
        from cache_storage import CACHE_ROOT
        source,key=self._body_source,body['body_key']
        self._body_key=key
        self.body_notice.setText('Anatomical preparation failed. Loading available local geometry…'); self.body_notice.show()
        def work():
            view=open_wardrobe(source,key)
            try: view.load(CACHE_ROOT)
            except (OSError,ValueError,TypeError) as exc: view.notice=str(exc)
            return view
        def complete(view):
            if self._closing or self._body_source!=source or self._body_key!=key or str(Path(self.mod.get()).resolve())!=source: return
            draft=self._geometry_drafts.get(self._geometry_draft_key(view))
            if draft is not None: view.restore(draft)
            self._geometry_inspection=view
            self._inspection_controls(True)
            if self.plot is not None:
                controller=getattr(self.plot,'_thicc_texture_controller',None)
                if controller is not None: controller.begin(source,view.inventory.ini,'Inspection',True); controller.finish([])
            self._present_geometry_inspection(view)
            self.navigate72(1)
            self.status.setText('Geometry inspection ready — anatomy not validated')
            self.say('[02K-E3] Geometry-only Wardrobe | %d available | %d unavailable | %d unreachable | anatomy not published\n'%(view.counts['available'],view.counts['unavailable'],view.counts['unreachable']))
            if view.notice: self.say('[02K-E3] Draft not loaded: '+view.notice+'\n')
        def failed(reason):
            if self._restore_physical_view(reason,body) is True:return
            # Keep even the authored draw list visible if geometry loading fails.
            for draw in body['draws']:
                self.tree.insert('', 'end', text=draw['name'],values=('', 'Visible' if draw['visible'] else 'Hidden','Read only','—','Resources unresolved','—','—','—'),tags=('frozen',))
            self.body_notice.setText('Geometry inspection unavailable: '+reason); self.body_notice.show()
            messagebox.showerror('Thicc Tool',error+'\n\nGeometry inspection: '+reason)
        self._operation_preflight('Loading local geometry inventory…',work,complete,failed)

    def _present_geometry_inspection(self,view):
        self._physical_mode(False)
        self.viewer_mode.w.setEnabled(False)
        self.tree.setRowCount(0)
        self.tree.setUpdatesEnabled(False)
        try:
            self.tree.insert('', 'end', text='All local geometry',values=('All alternatives; not game assembly','View only','Read only','—','Local geometry','—','—','—'),tags=('frozen',))
            self.tree.item(0,0).setData(Qt.ItemDataRole.UserRole,FULL_BODY)
            for name,record in view.records.items():
                available=view.editable(name); state=record['geometry_status']
                role=view.roles.get(name)
                z0,z1,nv=view.stats[view.inventory.draws[name]] if available else ('—','—','—')
                visible=('Hidden (view)' if name in view.hidden else 'Local') if available else 'Unavailable' if state=='unavailable' else 'Unreachable'
                label=view.labels.get(name,record.get('label') or '')
                text=name if record['name'] else 'Component %s — unreachable [%s:%s]'%(record['component'],Path(record['source_file']).name,record['source_line'])
                self.tree.insert('', 'end', text=text,values=(label,visible,ROLES[role] if role else 'Unassigned' if available else 'Read only','Yes' if name in view.anatomy else 'No' if available else '—', 'Geometry only' if available else state, '%.1f'%z0 if available else z0,'%.1f'%z1 if available else z1,nv),tags=(role or 'frozen',))
                row=self.tree.rowCount()-1
                self.tree.item(row,0).setData(Qt.ItemDataRole.UserRole,name)
                detail='Local triangles; original INI visibility: '+('enabled' if record['visible'] else 'disabled') if available else record.get('reason') or state
                self.tree.item(row,0).setToolTip(detail)
                self.tree.item(row,2).setToolTip('Click to toggle inclusion in All local geometry' if available else detail)
                self.tree.item(row,3).setToolTip('Manual draft; not a validated anatomical role' if available else detail)
            for i,path in enumerate(view.inventory.unassigned_position_resources):
                self.tree.insert('', 'end', text='Unassigned resource: '+path,values=('','Candidate','Read only','—','No verified index pairing','—','—','—'),tags=('frozen',))
                self.tree.item(self.tree.rowCount()-1,0).setData(Qt.ItemDataRole.UserRole,'@candidate:'+str(i))
            self.tree.selectRow(0)
        finally: self.tree.setUpdatesEnabled(True)
        self.body_notice.setText('GEOMETRY ONLY | %d local draws, %d unavailable, %d unreachable. Manual roles are drafts. Select parts and View 3D geometry. All local geometry includes alternate outfits; not the active game state.'%(view.counts['available'],view.counts['unavailable'],view.counts['unreachable']))
        self.body_notice.show(); self.viewer_status.setText('3D engine: select local parts to inspect')

    def _refresh_geometry_rows(self,view,rows):
        for row in rows:
            name=self.tree.item(row,'text')
            if not view.editable(name): continue
            role=view.roles.get(name)
            self.tree.set(row,'role',ROLES[role] if role else 'Unassigned'); self.tree.item(row,tags=(role or 'frozen',))
            self.tree.set(row,'anatomy','Yes' if name in view.anatomy else 'No')
            self.tree.set(row,'visibility','Hidden (view)' if name in view.hidden else 'Local')
            self.tree.set(row,'label',view.labels.get(name,view.records[name].get('label') or ''))

    def _render_geometry_inspection(self,view,names):
        from wardrobe_geometry import populate_solid
        wire=self.wire.get(); names=tuple(names)
        def complete(data):
            if self._active_geometry_inspection() is not view: return
            if not data:
                self._viewer_has_geometry=False; self._viewer_picker=None; self._viewer_part_actors={}
                if self.plot is not None: self.plot.clear(); self.plot.render()
                self.viewer_status.setText('No available local triangles in selection')
                return
            try:
                self.initialize_viewer()
                # A previous textured scene must not keep references to actors.
                controller=getattr(self.plot,'_thicc_texture_controller',None)
                if controller is not None: controller.begin(view.inventory.source,view.inventory.ini,'Inspection',True); controller.finish([])
                self._viewer_has_geometry=False; self._view_meshes=[]; self._viewer_picker=None; self._viewer_part_actors={}
                populate_solid(self.plot,data,wire=wire,part_actors=self._viewer_part_actors if FULL_BODY not in names else None)
                if self._viewer_part_actors:
                    from vtkmodules.vtkRenderingCore import vtkCellPicker
                    picker=vtkCellPicker(); picker.PickFromListOn()
                    for actor,_ in self._viewer_part_actors.values(): picker.AddPickList(actor)
                    self._viewer_picker=picker
                self._view_key=None; self._inspection_all_local=FULL_BODY in names; self._viewer_has_geometry=True; self.plot.render()
                self.viewer_status.setText('Local geometry only | %d meshes | solid / wireframe'%len(data))
                self.status.setText('Geometry inspection — anatomy not validated')
            except Exception:
                self._viewer_has_geometry=False; self._viewer_picker=None
                self.viewer_status.setText('3D engine: inspection render failed')
                self.say('[02K-E3] '+traceback.format_exc())
        self._operation_preflight('Preparing local triangles…',lambda:view.meshes(names),complete)

    def read_cfg(self, m):
        cfg = read_section(m, "thicc.json", {})
        try:
            te.normalize_legacy_part_names(cfg, te.parse_draws(te.find_ini(m)))
        except (OSError, ValueError, SystemExit):
            pass
        return cfg

    def _morphology_values(self):
        cfg={}
        cfg["bounce"] = next(k for k, v in BOUNCE_LABELS.items() if v == self.bounce.get())
        cfg["surface_shading"] = self.shading.get()
        cfg["morphology_engine"] = self.morph_engine.get()
        cfg["deformation_field"] = self.field_mode.get()
        cfg["displacement_smoothing"] = self.taubin.get()
        cfg["final_regularization"] = dict(enabled=self.final_reg_group.isChecked(), **{k:v.get() for k,v in self.final_reg_controls.items()})
        cfg["advanced_arm_protection"] = bool(self.arm_protection.get())
        cfg["advanced_clothing"] = bool(self.advanced_clothing.get())
        cfg["coupled_hips"] = self.hip_profile_group.isChecked()
        cfg["hip_profile"] = {k:v.get() for k,v in self.hip_profile.items()}
        cfg["relative_silhouette"] = bool(self.relative_silhouette.get())
        cfg["silhouette_strength"] = self.silhouette_strength.get()
        cfg["directional_enabled"] = self.direction_group.isChecked()
        cfg["directional_values"] = {k:[v.get() for v in pair] for k,pair in self.direction.items()}
        cfg["directional_expansion"] = cfg["directional_values"] if cfg["directional_enabled"] else {}
        cfg["preset"] = self.preset.get()
        base = te.PRESETS[self.preset.get()]
        cfg["amounts"] = {k: round(self.amount[k].get(), 2) for k, _ in SLIDERS
                          if abs(self.amount[k].get() - base[k]) > 1e-6}
        cfg["inner_fill"] = bool(self.inner.get())
        cfg["inner_gap_mode"] = "Rounded transition"
        from morphology.belly import basic_parameters, parameters
        belly_values = {k:v.value() for k,v in self.belly_controls.items()} if self.belly_advanced.isChecked() else basic_parameters(self.belly_amount.value())
        cfg["belly_morphology"] = dict(amount=self.belly_amount.value(), advanced=self.belly_advanced.isChecked(), **belly_values)
        parameters(cfg["belly_morphology"])
        cfg["virtual_inguinal"] = bool(self.virtual.get())
        cfg["surface_rounding"] = bool(self.rounding.get())
        cfg["direct_depth"] = {k:v.get() for k,v in self.depth_amount.items()} if self.morph_engine.get()=="Direct Section" else {}
        return cfg
    def _load_morphology_values(self,cfg):
        cfg=with_advanced_defaults(cfg,self.morph_engine.get())
        self.shading.set(cfg.get("surface_shading", "Original"))
        self.field_mode.set(cfg.get("deformation_field", "Legacy"))
        self.taubin.set(bool(cfg.get("displacement_smoothing", False)))
        reg=cfg.get("final_regularization", {})
        self.final_reg_group.setChecked(bool(reg.get("enabled", False)))
        for k,v in self.final_reg_controls.items(): v.set(reg.get(k, {"strength":0.35,"tolerance":0.20}[k]))
        self.arm_protection.set(bool(cfg.get("advanced_arm_protection", False)))
        self.advanced_clothing.set(bool(cfg.get("advanced_clothing", False)))
        self.hip_profile_group.setChecked(bool(cfg.get("coupled_hips",False)))
        for k,v in self.hip_profile.items(): v.set(cfg.get("hip_profile",{}).get(k,{"upper":1.4,"lower":1.65,"peak":0.}[k]))
        self.relative_silhouette.set(bool(cfg.get("relative_silhouette", False)))
        self.silhouette_strength.set(cfg.get("silhouette_strength", 1.0))
        self.direction_group.setChecked(bool(cfg.get("directional_enabled", False)))
        for key,pair in self.direction.items():
            for control,value in zip(pair,cfg.get("directional_values", {}).get(key,[1,1])): control.set(value)
        self.bounce.set(BOUNCE_LABELS.get(cfg.get("bounce", "normal"), "Normal"))
        self.preset.set(cfg.get("preset") if cfg.get("preset") in te.PRESETS else "pear")
        self.apply_preset()
        for k, v in cfg.get("amounts", {}).items():
            if k in self.amount:
                self.amount[k].set(v)
        self.inner.set(bool(cfg.get("inner_fill", False)))
        from morphology.belly import basic_parameters
        belly=cfg.get("belly_morphology", {})
        self.belly_advanced.setChecked(False)
        self.belly_amount.setValue(belly.get("amount",0.))
        self.belly_advanced.setChecked(bool(belly.get("advanced",False)))
        for k,v in basic_parameters(self.belly_amount.value()).items(): self.belly_controls[k].setValue(belly.get(k,v))
        self.virtual.set(bool(cfg.get("virtual_inguinal", True)))
        self.rounding.set(bool(cfg.get("surface_rounding", True)))
        for k,v in self.depth_amount.items(): v.set(cfg.get("direct_depth",{}).get(k,self.amount[k].get()))
    def _switch_morphology_engine(self,index):
        if self._engine_loading: return
        engine=('Legacy','Direct Section')[index]
        old=self.morph_engine.get()
        if old==engine: return
        self._stop_live()
        self.engine_profiles[old]=self._morphology_values()
        self._engine_loading=True
        try:
            self.morph_engine.set(engine)
            target=switch_profile(self.engine_profiles,self.engine_profiles[old],engine)
            self._load_morphology_values(target)
        finally: self._engine_loading=False
        self.preview_positions=None
        self.viewer_mode.set('Current')
        self._stop_live()
        self._live_changed()

    def _capture_body_morphology(self):
        from morphology_groups import morphology_values
        active=self._morphology_values()
        profiles={**self.engine_profiles,self.morph_engine.get():active}
        return morphology_values({**active,'engine_profiles':profiles})

    def _save_body_morphology(self):
        binding=self._morphology_binding
        if binding is None: return
        from morphology_groups import save, edited_parameters
        current=self._capture_body_morphology()
        if current==self._morphology_loaded: return
        if save(binding,edited_parameters(binding['parameters'],current)):
            self.say('[02H] '+('Linked group' if binding['linked'] else 'Independent body')+' morphology settings saved.\n')
        self._morphology_loaded=current

    def _save_body_morphology_safe(self):
        try:
            self._save_body_morphology()
            return True
        except (ValueError,OSError,RuntimeError) as exc:
            self.say('[02H] Settings not saved: '+str(exc)+'\n')
            if messagebox.askyesno('Morphology settings',str(exc)+'\n\nDiscard unsaved morphology changes and continue? Existing saved data will be retained.'):
                self._morphology_binding=None; self._morphology_loaded=None
                return True
            return False

    def _morphology_consumer_config(self,m,*,base=None):
        # Read the accepted settings; only overlay controls owned by Morphology.
        # Wardrobe assignments and Measurements are inputs from Analyze, not
        # settings to reconstruct from the presentation table during output.
        cfg=self.read_cfg(m) if base is None else dict(base)
        active=self._morphology_values()
        self.engine_profiles[self.morph_engine.get()]=active
        cfg.update(active)
        cfg['engine_profiles']=dict(self.engine_profiles)
        cfg.pop('waist_morphology',None)
        return cfg

    def _wardrobe_landmark_overrides(self):
        lm = {}
        for k, _ in LANDMARKS:
            s = self.lm[k].get().strip().replace(",", ".")
            if not s:
                continue
            try:
                v = float(s)
            except ValueError:
                raise ValueError("Invalid measurement in '%s': %s" % (k, s))
            if k not in self.auto_lm or abs(v - self.auto_lm[k]) > 0.05:
                lm[k] = v
        return lm

    def _wardrobe_measurements_changed(self,*args):
        if self._wardrobe_presented is not self.analysis or not self.analysis:
            return
        try: self._measurement_draft=self._wardrobe_landmark_overrides()
        except ValueError as exc: self._measurement_draft=str(exc)

    def write_cfg(self, m, dry=False, *, base=None):
        cfg = self.read_cfg(m) if base is None else dict(base)
        active=self._morphology_values()
        self.engine_profiles[self.morph_engine.get()]=active
        binding=self._morphology_binding
        owned=bool(self._body_is_complex() and m==self._active_model()) or bool(binding and os.path.abspath(m)==os.path.abspath(binding['model']))
        if not owned:
            cfg.update(active)
            cfg["engine_profiles"]=dict(self.engine_profiles)
            cfg.pop("waist_morphology",None)
        elif not dry:
            # For adapted inputs, parameter ownership is separate from the
            # Wardrobe transaction. Refresh the body-local base after saving
            # singleton settings, without copying a linked group into it.
            self._save_body_morphology()
            if base is None: cfg=self.read_cfg(m)
        if self.analysis and self.analyzed_mod == os.path.abspath(m) and self._wardrobe_presented is not self.analysis:
            from context_config import ANATOMICAL_SETTINGS
            from copy import deepcopy
            for key in ANATOMICAL_SETTINGS:
                if key in self.analysis['cfg']: cfg[key]=deepcopy(self.analysis['cfg'][key])
        if self.analysis and self.analyzed_mod == os.path.abspath(m) and self._wardrobe_presented is self.analysis:
            roles = {self.tree.item(i, "text"): ROLE_KEYS.get(self.tree.set(i, "role"),self._virtual_base_roles.get(self.tree.item(i,"text"),'garment'))
                     for i in self.tree.get_children() if self.tree.item(i,"text")!=FULL_BODY and self.tree.item(i,"text") not in self._virtual_parent}
            cfg['virtual_subparts']={n:{key:dict(role=self._virtual_roles[key],anatomy=key in self.anatomy)
                                        for key in self._virtual_groups[n]} for n in self._virtual_active if n in self._virtual_groups}
            cfg["anatomy"] = [n for n in roles if n in self.anatomy]
            cfg["skin"] = [n for n, r in roles.items() if r == "skin"]
            cfg["freeze"] = [n for n, r in roles.items() if r == "frozen"]
            cfg["move"] = [n for n, r in roles.items() if r == "garment"]
        if self._wardrobe_presented is self.analysis and self.analysis and self.analyzed_mod==os.path.abspath(m):
            lm=self._wardrobe_landmark_overrides()
            cfg["landmarks"] = {**{k: v for k, v in cfg.get("landmarks", {}).items() if k not in self.lm}, **lm}
        elif self.analysis and self.analyzed_mod==os.path.abspath(m):
            # No table exists for this accepted body yet. Keep the published
            # assignments rather than reading the previous body's widgets.
            cfg['landmarks']=dict(self.analysis['cfg'].get('landmarks',{}))
        if dry: return cfg
        write_section(m, "thicc.json", cfg)

    def analyze(self, save_current=True, force=False):
        self._stop_live()
        if self.busy:return
        source=self._check_source()
        if source is None:return
        self._physical_open_analysis=None
        physical=self._active_physical_view()
        if physical is not None:
            physical.selected=tuple(self.tree.item(i,'text') for i in self.tree.selection())
        current=self._active_model()
        key=self._body_key if source==self._body_source else None
        if physical is not None and physical.authored_body is not None:key=physical.authored_body
        config=None
        if not force and save_current and self.analysis and self.analyzed_mod==current:
            try: config=self.write_cfg(current,dry=True,base={})
            except ValueError as exc: messagebox.showerror('Thicc Tool',str(exc)); return
        self._discover_for_analysis(source,key,config,force)

    def _analyze_model(self,m,force=False,config=None):
        self.pending_mod = None
        def done(res):
            if not res:
                return False
            from physical_wardrobe import ManualAssignment
            if isinstance(config,ManualAssignment) and res.get('_cache',{}).get('source')=='inventory_only':
                reason='Explicit anatomy unavailable: '+'; '.join(res.get('warnings',[]))
                if self._restore_physical_view(reason):return False
            if self._body_is_complex():
                from wwmi_body_resources import assert_current
                from wwmi_body_resources import validate_result
                assert_current(m); validate_result(m,res)
            if force and res.get('_proposal'):
                from detection_cache import accept_proposal
                saved=self.read_cfg(m)
                old_roles={n:r for k,r in (('skin','skin'),('freeze','frozen'),('move','garment')) for n in saved.get(k,[])}
                old_anatomy=set(saved.get('anatomy',[])); new_anatomy=set(res['cfg']['anatomy'])
                changes=[]
                for n,role,*_ in res['parts']:
                    old=old_roles.get(n,'automatic')
                    if old!=role or (n in old_anatomy)!=(n in new_anatomy):
                        changes.append((n,old,role,'Yes' if n in old_anatomy else 'No','Yes' if n in new_anatomy else 'No','ARF' if n in res.get('arf_recovered',[]) else 'Weighted / automatic'))
                current_names={row[0] for row in res['parts']}
                for n in sorted((set(old_roles)|old_anatomy)-current_names):
                    changes.append((n,old_roles.get(n,'automatic'),'Removed','Yes' if n in old_anatomy else 'No','No','Missing draw'))
                if saved.get('virtual_subparts',{})!=res['cfg'].get('virtual_subparts',{}):
                    changes.append(('Virtual subparts','—','—','—','—','New island classification'))
                skin_names=[n for n,role,*_ in res['parts'] if role=='skin']
                self.say('\n[Force analyze] Proposed Skin (%d): %s\n' % (len(skin_names), ', '.join(skin_names) or 'None'))
                if not res.get('ready'):
                    self.say('\n[Force analyze] Proposed anatomy is incomplete: '+ '; '.join(res.get('warnings',[]))+'\n')
                if read_section(m, "thicc.json") is not None and changes and not self.confirm_detection_changes(changes,res):
                    self.say('\n[Force analyze] Saved configuration retained.\n'); self.status.setText('Automatic proposal rejected — saved configuration unchanged.'); return False
                import contextlib, io
                proposal_output=io.StringIO()
                try:
                    with contextlib.redirect_stdout(proposal_output):
                        accept_proposal(m,res,te.find_ini)
                finally:
                    if proposal_output.getvalue(): self.say(proposal_output.getvalue())
                self.say('[Patch 071E] Proposal Publication Optimization completed.\n')
                self.say('\n[Force analyze] Accepted configuration saved; analysis reused.\n')
            return self._present_body_analysis(m,res)
        self.start_analysis(m, done, force=force, config=config)

    def _adopt_body_context(self,m,res,*,body_switch=False):
        """Neutral active model and geometry state; no Wardrobe widgets."""
        if body_switch and self.plot is not None:
            self.plot.clear(); self.plot.render()
        self._geometry_inspection=None
        self.analysis=res
        self.analyzed_mod=os.path.abspath(m)
        self._wardrobe_dirty=False
        self._measurement_draft=None
        self._virtual_hidden=set()
        self._viewer_has_geometry=False
        self.preview_positions=None

    def _ensure_wardrobe_presentation(self):
        """Materialize only on a Wardrobe request, never from Morphology."""
        if (self.analysis and self.analyzed_mod==self._active_model()
                and self._wardrobe_presented is not self.analysis):
            self._present_wardrobe_context(self.analysis)
            if self.analysis.get('_cache',{}).get('source')=='full_cache':
                self.cache_note.setText('FULL CACHE — accepted body context.')
                self.cache_note.setStyleSheet('color:#2e9d70'); self.cache_note.show()

    def _present_wardrobe_context(self,res):
        """Project an existing analysis onto Wardrobe, including measurements."""
        if self._body_is_complex():
            blocked=self.body_selector.blockSignals(True)
            try: self.body_selector.setCurrentIndex(self.body_selector.findData(self._body_key))
            finally: self.body_selector.blockSignals(blocked)
        self.anatomy = set(res["cfg"].get("anatomy", []))
        self._virtual_groups={}; self._virtual_parent={}; self._virtual_active=set(res.get('split_parents',[])); self._virtual_base_roles={}; self._virtual_specs={}; self._virtual_roles={}; self._virtual_labels=dict(res['cfg'].get('labels',{}))
        self.tree.delete(*self.tree.get_children())
        self.tree.insert('', 'end', text=FULL_BODY, values=('Default INI assembly','Virtual','View only','—','—','—','—','—'),tags=('frozen',))
        self.tree.item(0,0).setToolTip('Read-only assembled default configuration; not saved as a real part.')
        self.tree.selectRow(0)
        for n, role, z0, z1, nv, reg in res["parts"]:
            self.tree.insert("", "end", text=n,
                             values=(res["cfg"].get("labels", {}).get(n, ""), "Visible" if res["draw_meta"][n]["visible"] else "Hidden", ROLES[role], "Yes" if n in self.anatomy else "No", reg or "-", "%.1f" % z0, "%.1f" % z1, nv),
                             tags=(role,))
            parent_row=self.tree.rowCount()-1
            self.tree.item(parent_row,2).setToolTip("Visibility editing for prepared bodies is pending" if self._body_is_complex() else "Click to show/hide immediately in the INI")
            self.refresh_role_tooltip(parent_row)
            specs=res.get('subparts',{}).get(n,[])
            if specs:
                self._virtual_base_roles[n]=role
                self._virtual_groups[n]=[c['id'] for c in specs]
                button = QToolButton()
                button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
                button.setStyleSheet('padding: 0px;')
                button.setText('⋯')
                button.setToolTip('Expand virtual subparts')
                button.clicked.connect(lambda checked=False, parent=n: self._virtual_expand(parent))
                self.tree.setCellWidget(parent_row, 9, button)
                self._virtual_specs[n]=specs
                for c in specs:
                    key=c['id']; self._virtual_parent[key]=n
                    self._virtual_roles[key]=c['role']
                    if c['anatomy']:self.anatomy.add(key)
                    else:self.anatomy.discard(key)
                self._virtual_summary(n)
        self.say('[Patch 073] Lazy Wardrobe completed | rows=%d | islands deferred=%d\n'%(self.tree.rowCount(),len(self._virtual_parent)))
        cfg=res["cfg"]
        over = cfg.get("landmarks", {})
        L = res["landmarks"]
        self.auto_lm = res.get("natural", L)
        for k, _ in LANDMARKS:
            value = over.get(k, L.get(k))
            field=self.lm[k]
            blocked=field.w.blockSignals(True)
            try: field.set(str(value) if value is not None else "")
            finally: field.w.blockSignals(blocked)
        self._wardrobe_presented=res
        self._wardrobe_measurements_changed()

    def _load_morphology_context(self,m,res,*,binding=None):
        """Load controls owned by Morphology from accepted data and settings."""
        cfg = res["cfg"]
        self._morphology_binding=None; self._morphology_loaded=None
        self.morphology_group_notice.hide(); self.workspace_tabs.widget(1).setEnabled(True)
        morph_cfg=cfg
        if self._body_is_complex():
            from morphology_groups import load, effective_config
            try:
                self._morphology_binding=binding if binding is not None else load(self._body_source,self._body_catalog['inventory'],self._body_key,m,cfg)
                morph_cfg=effective_config(cfg,self._morphology_binding)
                for message in self._morphology_binding['messages']:
                    self.say('[02H] '+message+'\n')
                if self._morphology_binding['linked']:
                    keys=self._morphology_binding['identity']['body_keys']
                    labels=[b['ini'] for b in self._body_catalog['inventory']['bodies'] if b['body_key'] in keys]
                    self.morphology_group_notice.setText('Linked morphology settings: '+', '.join(labels)+'. Changes apply to the whole group; Wardrobe remains independent.')
                    self.morphology_group_notice.show()
                    self.say('[02H] Shared morphology configuration loaded; Wardrobe and anatomy remain independent.\n')
            except (ValueError,OSError,RuntimeError) as exc:
                # Keep Wardrobe usable even if a group index is damaged.
                # Never overwrite or silently repair that index.
                self.say('[02H] Morphology settings unavailable: '+str(exc)+'\n')
                self.morphology_group_notice.setText('Morphology settings unavailable: '+str(exc))
                self.morphology_group_notice.show()
                self.workspace_tabs.widget(1).setEnabled(False)
        self._engine_loading=True
        try:
            self.engine_profiles=dict(morph_cfg.get("engine_profiles",{}))
            engine=morph_cfg.get("morphology_engine","Legacy")
            if engine not in ("Legacy","Direct Section"): engine="Legacy"
            self.morph_engine.set(engine); self.engine_tabs.setCurrentIndex(0 if engine=="Legacy" else 1)
            self._load_morphology_values(active_profile(morph_cfg,engine))
            self.engine_profiles[engine]=self._morphology_values()
        finally: self._engine_loading=False
        if self._morphology_binding is not None:
            self._morphology_loaded=self._capture_body_morphology()
            self.say('[Patch 02H] Morphology Group Linking completed.\n')
        self._stop_live()  # loading saved values is not a user edit

    def _show_current_body(self):
        self.viewer_mode.set('Current')
        QTimer.singleShot(0,self.show_full_body)

    def _present_body_analysis(self,m,res):
        """Explicit Analyze completion: publish data and present Wardrobe."""
        self._physical_failed_body=None; self._physical_mode(False)
        self._physical_scene_key=None
        self.body_preview_button.setEnabled(True); self.body_apply_button.setEnabled(True)
        self._remember_geometry_draft()
        self._adopt_body_context(m,res)
        self._inspection_controls(False)
        self._present_wardrobe_context(res)
        if self._body_is_complex():
            self.say('[Patch 02D-B] Body Analyze & Wardrobe integration completed | %d physical elements\n'%len(res['parts']))
        self._load_morphology_context(m,res)
        self.status.config(text="Analysis ready." if res.get("ready") else "Analysis incomplete: review parts and analyze again.")
        self._refresh_morph_body_selector()
        if self.batch is None: self._show_current_body()
        return True

    def confirm_detection_changes(self,changes,res):
        dlg=QDialog(self); dlg.setWindowTitle('Automatic detection changes'); layout=QVBoxLayout(dlg)
        skin_names=[n for n,role,*_ in res['parts'] if role=='skin']
        evs=res.get('role_evidence',{})
        auto_skin=sum(ev.get('role')=='skin' for ev in evs.values())
        label=QLabel('Force analyze found %d changed parts. Automatic Skin: %d. Proposed effective Skin: %d. Replace saved classification and Anatomy?' % (len(changes),auto_skin,len(skin_names))); label.setWordWrap(True); layout.addWidget(label)
        skin_summary=QLabel('Proposed Skin (including unchanged): '+(', '.join(skin_names) or 'None')); skin_summary.setTextFormat(Qt.TextFormat.PlainText); skin_summary.setWordWrap(True); layout.addWidget(skin_summary)
        if not res.get('ready'):
            warning=QLabel('New analysis is incomplete: '+ '; '.join(res.get('warnings',[]))); warning.setWordWrap(True); layout.addWidget(warning)
        rows=detection_proposal_rows(changes,res)
        table=QTableWidget(len(rows),9); table.setHorizontalHeaderLabels(['Part','Saved role','Proposed role','Saved anatomy','Proposed anatomy','Source','Change','Weighted role','Weighted evidence']); table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i,row in enumerate(rows):
            ev=evs.get(row[0],{})
            values=(*row,ev.get('role','—'),detection_score_text(ev) if ev else '—')
            for j,value in enumerate(values):
                item=QTableWidgetItem(str(value)); item.setToolTip(str(value)); table.setItem(i,j,item)
        table.resizeColumnsToContents(); table.setColumnWidth(0,min(table.columnWidth(0),280)); table.setColumnWidth(8,min(table.columnWidth(8),440)); table.horizontalHeader().setStretchLastSection(True); layout.addWidget(table)
        buttons=QDialogButtonBox(); accept=buttons.addButton('Accept changes',QDialogButtonBox.ButtonRole.AcceptRole); reject=buttons.addButton('Keep saved',QDialogButtonBox.ButtonRole.RejectRole); reject.setDefault(True); buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject); layout.addWidget(buttons); dlg.resize(1180,520)
        return dlg.exec()==QDialog.DialogCode.Accepted

    def visibility_clicked(self, row, col):
        # A normal click on Status is an immediate action on that row only.
        # Ctrl/Shift remain selection modifiers, not visibility commands.
        if col != 2 or not 0 <= row < self.tree.rowCount(): return
        if QApplication.keyboardModifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier): return
        if self.tree.item(row, 'text') == FULL_BODY: return
        self.toggle_visibility(rows=[row])

    def toggle_visibility(self, rows=None):
        if self._physical_presented is True:return
        view=self._active_geometry_inspection()
        if view is not None:
            if self.busy: return
            rows=self.tree.selection() if rows is None else rows
            view.toggle(self.tree.item(i,'text') for i in rows)
            self._refresh_geometry_rows(view,rows)
            self.status.setText('All local geometry visibility changed; source INI unchanged.')
            if self._viewer_has_geometry and getattr(self,'_inspection_all_local',False):
                self._render_geometry_inspection(view,(FULL_BODY,))
            return
        if self.busy or not self.analysis or not self.analyzed_mod:
            return
        if rows is None: self._ensure_wardrobe_presentation()
        if self._active_model() != self.analyzed_mod:
            messagebox.showwarning("Wardrobe", "Analyze this folder first.")
            return
        rows = [i for i in (self.tree.selection() if rows is None else rows)
                if self.tree.item(i, 'text') != FULL_BODY]
        if not rows:
            messagebox.showinfo("Wardrobe", "Select one or more parts.")
            return
        children = [i for i in rows if self.tree.item(i, 'text') in self._virtual_parent]
        physical = [i for i in rows if i not in children]
        # Commit real DrawIndexed changes first. A failed write must not alter
        # the table, virtual visibility, or report a successful operation.
        if physical and self._body_is_complex():
            return messagebox.showinfo('Wardrobe','Editing source INI visibility for prepared bodies is pending.')
        if physical and self.analysis.get('multibuffer'):
            return messagebox.showinfo('Wardrobe','Editing draw visibility is unavailable for multibuffer mods.')
        if physical:
            meta = self.analysis['draw_meta']
            ini = self.analysis['ini']
            try:
                selected = {self.tree.item(i, 'text'): meta[self.tree.item(i, 'text')] for i in physical}
                visible = not any(v['visible'] for v in selected.values())
                self._stop_live()
                new = te.set_visibility(ini, selected, visible)
            except (ValueError, OSError, KeyError) as e:
                self.say('[Wardrobe] ERROR: INI visibility not saved: '+str(e)+'\n')
                self.status.config(text='Visibility not saved.')
                messagebox.showerror('Wardrobe', str(e)); return
            self.analysis['draw_meta'] = new
            for i in self.tree.get_children():
                n = self.tree.item(i, 'text')
                if n in new and n not in self._virtual_parent and n != FULL_BODY:
                    self.tree.set(i, 'visibility', 'Visible' if new[n]['visible'] else 'Hidden')
            for n, old in selected.items():
                state = 'SHOW' if visible else 'HIDE'
                if old['visible'] == visible:
                    self.say(f'[Wardrobe] {state} | {n} | already in requested state\n')
                else:
                    self.say(f'[Wardrobe] {state} | {n} | {new[n]["draw"]}\n')
            self.say('[Wardrobe] INI saved: '+str(ini)+' | Press F10 in game.\n')
            self.status.config(text='Visibility saved in INI. Press F10 in game.')
        if children:
            names = [self.tree.item(i, 'text') for i in children]
            show = all(n in self._virtual_hidden for n in names)
            for i,n in zip(children,names):
                if show: self._virtual_hidden.discard(n)
                else: self._virtual_hidden.add(n)
                self.tree.set(i, 'visibility', 'Visible' if show else 'Hidden')
                self.say('[Wardrobe] '+('SHOW' if show else 'HIDE')+' | '+n+' | viewer only (INI unchanged for this island)\n')
            self._viewer_has_geometry=False
            if self.plot is not None: self.plot.clear(); self.plot.render()
            if not physical: self.status.config(text='Virtual visibility changed in viewer only.')
            QTimer.singleShot(0,self.show_full_body)

    def edit_label(self, row, col):
        if self._physical_presented is True:return
        view=self._active_geometry_inspection()
        if view is not None:
            if self.busy or col!=1: return
            name=self.tree.item(row,'text')
            if not view.editable(name): return
            value,ok=QInputDialog.getText(self,'Draft label','Custom name:',text=self.tree.set(row,'label'))
            if ok:
                view.labels[name]=value.strip(); self._refresh_geometry_rows(view,[row])
            return
        self._stop_live()
        if self.busy or col != 1 or not self.analyzed_mod: return
        if self.analyzed_mod != self._active_model(): return
        if self.tree.item(row,"text")==FULL_BODY:return
        value, ok = QInputDialog.getText(self, "Label", "Custom name:", text=self.tree.set(row,"label"))
        if not ok: return
        cfg=self.read_cfg(self.analyzed_mod); labels=cfg.setdefault("labels",{}); name=self.tree.item(row,"text")
        if value.strip(): labels[name]=value.strip()
        else: labels.pop(name,None)
        write_section(self.analyzed_mod, "thicc.json", cfg)
        self.tree.set(row,"label",value.strip())
        if name in self._virtual_parent:self._virtual_labels[name]=value.strip()

    def set_role(self, role):
        if self._physical_presented is True:
            view=self._active_physical_view()
            if self.busy or view is None:return
            try:
                view.selected=tuple(self.tree.item(i,'text') for i in self.tree.selection()); view.assign_manual(view.selected,role)
                self._physical_rows(view)
            except ValueError as exc:messagebox.showwarning('Wardrobe',str(exc))
            return
        view=self._active_geometry_inspection()
        if view is not None:
            if self.busy: return
            rows=self.tree.selection(); view.assign((self.tree.item(i,'text') for i in rows),role)
            self._refresh_geometry_rows(view,rows); return
        self._stop_live()
        if self.busy or not self.analysis or self.analyzed_mod != self._active_model(): return
        sel = [i for i in self.tree.selection() if self.tree.item(i,"text")!=FULL_BODY]
        if not sel:
            messagebox.showinfo("Thicc Tool", "Select one or more parts in the table.")
            return
        if self.analysis: self.analysis["ready"] = False
        self._wardrobe_dirty=True
        if self._body_is_complex(): self._refresh_morph_body_selector()
        affected=set()
        for i in sel:
            n=self.tree.item(i,'text')
            if n in self._virtual_parent:
                parent=self._virtual_parent[n]; self._virtual_active.add(parent); affected.add(parent)
                self._virtual_roles[n]=role
            elif n in self._virtual_groups:
                self._virtual_base_roles[n]=role; affected.add(n)
                for key in self._virtual_groups[n]:self._virtual_roles[key]=role
                for j in self._virtual_rows(n):
                    self.tree.set(j,'role',ROLES[role]);self.tree.item(j,tags=(role,))
            self.tree.set(i, "role", ROLES[role])
            self.tree.item(i, tags=(role,))
            self.refresh_role_tooltip(i)
        for parent in affected:self._virtual_summary(parent)

    def set_anatomy(self, include):
        if self._physical_presented is True:
            view=self._active_physical_view()
            if self.busy or view is None:return
            try:
                view.selected=tuple(self.tree.item(i,'text') for i in self.tree.selection()); view.include_manual(view.selected,include)
                self._physical_rows(view)
            except ValueError as exc:messagebox.showwarning('Wardrobe',str(exc))
            return
        view=self._active_geometry_inspection()
        if view is not None:
            if self.busy: return
            rows=self.tree.selection(); view.include((self.tree.item(i,'text') for i in rows),include)
            self._refresh_geometry_rows(view,rows); return
        self._stop_live()
        if self.busy or not self.analysis or self.analyzed_mod != self._active_model():
            return
        rows=[i for i in self.tree.selection() if self.tree.item(i,"text")!=FULL_BODY]
        if not rows:return
        if self.analysis: self.analysis["ready"] = False
        self._wardrobe_dirty=True
        if self._body_is_complex(): self._refresh_morph_body_selector()
        affected=set()
        for i in rows:
            n = self.tree.item(i, "text")
            if n in self._virtual_parent:
                parent=self._virtual_parent[n];self._virtual_active.add(parent);affected.add(parent)
            elif n in self._virtual_groups:
                affected.add(n)
                for key in self._virtual_groups[n]:
                    if include:self.anatomy.add(key)
                    else:self.anatomy.discard(key)
                for j in self._virtual_rows(n):
                    self.tree.set(j,'anatomy','Yes' if include else 'No')
            if include:self.anatomy.add(n)
            else:self.anatomy.discard(n)
            self.tree.set(i, "anatomy", "Yes" if include else "No")
        for parent in affected:self._virtual_summary(parent)

    def save_anatomy(self):
        if self._physical_presented is True:
            view=self._active_physical_view()
            if self.busy or view is None:return
            try:config=view.manual_request()
            except ValueError as exc:return messagebox.showwarning('Wardrobe',str(exc))
            defaults=config.default_roles
            question='Use these roles and Anatomy for the selected body?'
            if defaults:
                question+='\n\n%d unedited components will use Frozen. They are listed as defaults in Wardrobe.'%len(defaults)
            question+='\nAnatomy defaults to Skin and the face reference unless edited. Full Body is never assigned. Compatible input saves Wardrobe settings; unresolved output is a session-only review. No mod geometry is written.'
            if not messagebox.askyesno('Save and analyze',question):
                return
            self._discover_for_analysis(config.source,config.body_key,config,False)
            return
        view=self._active_geometry_inspection()
        if view is not None:
            if self.busy: return
            from cache_storage import CACHE_ROOT
            try: path=view.save(CACHE_ROOT)
            except (OSError,ValueError,TypeError) as exc: return messagebox.showerror('Wardrobe draft',str(exc))
            self._remember_geometry_draft()
            self.status.setText('Manual geometry draft saved — anatomy not validated')
            self.say('[02K-E3] Draft saved: '+str(path)+' | no Analyze or context publication\n')
            return
        self._stop_live()
        if self.busy:
            return
        m = self._check_mod()
        if not m or os.path.abspath(m) not in (self.analyzed_mod, getattr(self, "pending_mod", None)):
            return
        if not self.anatomy:
            messagebox.showwarning("Thicc Tool", "Select at least one anatomical part.")
            return
        cfg = self.read_cfg(m)
        cfg["anatomy"] = [self.tree.item(i, "text") for i in self.tree.get_children()
                          if self.tree.item(i, "text") in self.anatomy]
        if self.analysis:
            try:
                self.write_cfg(m)
                cfg = self.read_cfg(m)
            except (ValueError,OSError,RuntimeError) as e:
                messagebox.showerror("Thicc Tool", str(e))
                return
        write_section(m, "thicc.json", cfg)
        self.analyze_saved()

    def reset_auto(self):
        if self._physical_presented is True:
            view=self._active_physical_view()
            if self.busy or view is None:return
            try:
                if messagebox.askyesno('Wardrobe','Clear manual draft edits for the selected body? Saved Wardrobe is unchanged.'):
                    view.clear_manual(); self._physical_rows(view)
            except ValueError as exc:messagebox.showwarning('Wardrobe',str(exc))
            return
        view=self._active_geometry_inspection()
        if view is not None:
            if self.busy: return
            if messagebox.askyesno('Wardrobe draft','Clear manual draft assignments? Save draft to persist the reset.'):
                view.clear(); self._refresh_geometry_rows(view,self.tree.get_children())
                if self._viewer_has_geometry and getattr(self,'_inspection_all_local',False):
                    self._render_geometry_inspection(view,(FULL_BODY,))
            return
        self._stop_live()
        if self.busy:
            return
        m = self._check_mod()
        if not m:
            return
        cfg = self.read_cfg(m)
        for k in ("skin", "freeze", "move", "anatomy"):
            cfg[k] = []
        cfg.pop('virtual_subparts',None)
        cfg["landmarks"] = {}
        write_section(m, "thicc.json", cfg)
        self.analyze_saved()

    def configuration_history(self):
        if self.busy: return
        m=self._check_mod()
        if not m or not self.analysis or self.analyzed_mod!=os.path.abspath(m):
            return messagebox.showwarning('Configuration History','Analyze the mod first.')
        self._stop_live()
        if self._body_is_complex():
            return messagebox.showinfo('Configuration History','Body morphology history will be enabled with the coordinated output stage.')
        if self.analysis.get('multibuffer'):
            return messagebox.showinfo('Configuration History','Buffer history is unavailable for multibuffer mods.')
        from morphology_history_dialog import show_history
        try: show_history(self,m,te)
        except Exception as exc: messagebox.showerror('Configuration History',str(exc))

    def manage_buffers(self):
        if self.busy: return
        m=self._check_mod()
        if not m or not self.analysis or self.analyzed_mod!=os.path.abspath(m):
            return messagebox.showwarning('Manage Buffers','Analyze the mod first.')
        self._stop_live()
        if self._body_is_complex():
            return messagebox.showinfo('Manage Buffers','Body morphology history will be enabled with the coordinated output stage.')
        if self.analysis.get('multibuffer'):
            return messagebox.showinfo('Manage Buffers','Buffer history is unavailable for multibuffer mods.')
        from morphology_history_dialog import show_buffers
        try: show_buffers(self,m,te)
        except Exception as exc: messagebox.showerror('Manage Buffers',str(exc))

    def use_history_buffer(self, m, row, uid, operation):
        started=time.monotonic(); self._stop_live()
        if self._body_is_complex(): raise ValueError('Prepared body export is not enabled yet.')
        if self.busy or self.analyzed_mod!=os.path.abspath(m) or self._active_model()!=os.path.abspath(m):
            raise ValueError('Mod changed or application busy.')
        if not self.analysis or not self.analysis.get('ready'):
            raise ValueError('Analysis incomplete or Anatomy changed. Save/analyze first.')
        if operation=='apply' and self.experiments.blocks_write(m):
            raise ValueError('Close Live Belly Lab before writing the same mod.')
        from generated_buffers import inventory, dependencies, reuse
        import morphology_history as history
        ini=te.find_ini(m)
        options=inventory(m,ini,self._morphology_consumer_config(m),te.DEFAULT_CFG,te.PRESETS,row['uid'])
        item=next((x for x in options if x['generation']['uid']==uid and x['compatible']),None)
        if item is None: raise ValueError('Selected buffer is missing, corrupt or incompatible.')
        if operation=='apply' and not messagebox.askyesno('Apply selected generation',
                'Install the exact selected Position.buf and Vector.buf?\n'+uid+'\n'+item['status']+' engine generation. Original backups are preserved.'):
            return False
        self.load_history_parameters(item['row']['parameters'])
        cfg=self._morphology_consumer_config(m)
        if history.configuration_hash(history.parameters(cfg,te.DEFAULT_CFG,te.PRESETS))!=row['configuration_hash']:
            raise ValueError('Saved settings cannot be represented exactly by current controls; no buffers installed.')
        write_section(m,'thicc.json',cfg)
        expected=dependencies(m,ini,cfg,te.DEFAULT_CFG,te.PRESETS)
        self.busy=True
        try: cached=reuse(m,ini,cfg,te.DEFAULT_CFG,te.PRESETS,expected,operation,selected_uid=uid)
        finally: self.busy=False
        if cached is None: raise ValueError('Selected generation is no longer compatible; no worker started.')
        gen=cached['generation']; self.cache_note.hide()
        self.say('\n[Buffers 049I] SELECTED HIT: '+gen['uid']+' | '+gen['engine']+' | no worker started.\n')
        self.say('===== BEGIN CACHED MORPHOLOGY OUTPUT (historical) =====\n'+gen.get('console','').rstrip()+'\n===== END CACHED MORPHOLOGY OUTPUT =====\n')
        if cached['warning']: self.say(cached['warning']+'\n')
        if operation=='apply': self.say('[Apply 049I] '+('Verified cached buffers installed.' if cached['installed'] else 'Identical buffers already installed; writing skipped.')+'\n')
        self.preview_positions=cached['preview_positions'] if operation=='preview' else None
        self.status.setText('Selected Preview ready.' if operation=='preview' else 'Selected buffers applied. Press F10 in game.')
        self.viewer_mode.set('Comparison'); self.show_full_body(operation_started=started)
        return True

    def load_history_parameters(self, params):
        # History restores morphology only. Current Wardrobe and Measurements
        # remain authoritative, even if the original geometry has changed.
        self._stop_live()
        old_engine=self.morph_engine.get()
        self.engine_profiles[old_engine]=self._morphology_values()
        engine=params['morphology_engine']
        self._engine_loading=True
        try:
            self.morph_engine.set(engine)
            self.engine_tabs.setCurrentIndex(0 if engine=='Legacy' else 1)
            self._load_morphology_values(params)
            self.engine_profiles[engine]=self._morphology_values()
        finally: self._engine_loading=False
        # Preserve hidden/advanced parameters that have no dedicated control.
        from morphology_history import EXCLUDED
        cfg={k:v for k,v in self.read_cfg(self.analyzed_mod).items() if k in EXCLUDED}
        cfg.update(params)
        cfg.update(self._morphology_values())
        cfg['engine_profiles']=dict(self.engine_profiles)
        write_section(self.analyzed_mod,'thicc.json',cfg)
        self.preview_positions=None
        self.viewer_mode.set('Current')
        self._stop_live()
        self.status.setText('Historical configuration loaded. Run Preview or Apply.')

    def preview(self):
        self.run_task("dry")

    def apply(self):
        if messagebox.askyesno("Thicc Tool", "Apply deformation to the position and vector buffers for:\n\n%s\n\n"
                               "Original buffers are backed up as .orig. Continue?" % self.mod.get()):
            self.run_task("write")

    def restore(self):
        m = self._check_mod()
        if not m:
            return
        if messagebox.askyesno("Thicc Tool", "Restore this mod's position and vector buffers from their .orig backups?"):
            self.run_task("restore", save=False)

def notify_launcher(status, **details):
    path=os.environ.get('THICC_READY_FILE')
    if not path:
        return
    try:
        target=Path(path)
        temp=target.with_suffix('.tmp')
        temp.write_text(json.dumps({'status':status, **details}),encoding='utf-8')
        os.replace(temp,target)
    except OSError:
        pass

if __name__=='__main__':
    app=QApplication(sys.argv)
    try:
        import morphology_pipeline as te
        initialize_cache()
        from source_versions import session
        version=session(publish=True,pin=True)
        window=App()
        window.say("[Version 049B] Source: "+version["application_hash"][:12]+"\n")
        # Build and embed VTK while the top-level window is not visible.
        # WA_DontShowOnScreen permits Qt to prepare the widget hierarchy without
        # mapping the main window to the desktop during the initial render.
        initial_page=window._workspace72_current
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        try:
            # Keep the native viewer visible to Qt during its existing off-screen warm-up.
            window.navigate72(1)
            window.warmup_viewer()
            window.show()
            app.processEvents()
            if window.plot is not None:
                try:
                    window.plot.render()
                    app.processEvents()
                except Exception:
                    window.say('\n[Viewer] Pre-display render warning:\n'+traceback.format_exc())
        finally:
            window.hide()
            window.navigate72(initial_page)
            window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, False)
        window.show()
        QTimer.singleShot(0, lambda: notify_launcher('ready', viewer='ready' if window.plot is not None else 'unavailable; retry in tool'))
        QTimer.singleShot(0, window.startup_auto_analysis)
        sys.exit(app.exec())
    except Exception:
        error=traceback.format_exc(); notify_launcher('error',message=error); Path(HERE,'gui_error.log').write_text(error,encoding='utf-8'); QMessageBox.critical(None,'Thicc Tool',error); sys.exit(1)
