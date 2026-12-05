"""96 — ADS Upper Hip 3-Point Constrained Profile; explicit experimental writer."""
EXPERIMENT_INFO = {
    'description': '96 - ADS Upper Hip 3-Point Constrained Profile',
    'objective': 'Edit three lateral contour points between waist and groin, with fixed anchors and a single smooth constrained curve.',
    'visual': 'Interactive ADS / Experiment 96 comparison, linked 3D cameras and contour plot',
    'batch': False, 'writes': True, 'parameter_source': 'current',
    'parameters': 'Current ADS controls, including advanced settings; three new signed P1/P2/P3 sliders at 25/50/75%; Preview and explicit Apply.'
}
import copy
import csv
import json
import os
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from _hip96_contour import (GRID, NODES, Reference, solve_pair, section_widths,
                            apply_profiles, mesh_quality, bernstein)


def capture_baseline(root, prepared, cfg):
    """Use the unmodified production pipeline and capture its actual roles/frame."""
    import thicc_edit as te
    from central_bone_axis import center_x
    data={}
    def observe(event, d):
        if event != 'before_waist':return
        faces={n:np.asarray(d['tris'](n),np.int64).copy() for n in d['DRAWS']}
        faces={n:f for n,f in faces.items() if len(f)}
        active=set(d['reference']['active']); skin=set(d['SKIN']); garments=set(d['GARMENTS'])
        refs=[n for n in d['morphology_refs'] if n in active and n in faces]
        if not refs:raise ValueError('No active anatomical Skin references; review Wardrobe and Analyze.')
        sf=np.concatenate([faces[n] for n in refs]); arm=np.asarray(d['arm_influence'],float)
        sf=sf[(arm[sf]<.01).all(1)]
        if not len(sf):raise ValueError('No arm-excluded Skin triangles')
        mobility=np.clip(np.asarray(d['allow'],float)*np.asarray(d['guard'],float),0,1)
        eligible=np.zeros(len(mobility),bool)
        for n in skin|garments:
            if n in faces:eligible[np.unique(faces[n])]=True
        mobility*=eligible
        # Include all physical draws, including alternatives, for vector updates
        # and safety; deduplicate identical vertex triples without changing winding.
        f=np.concatenate(list(faces.values())); _,idx=np.unique(np.sort(f,axis=1),axis=0,return_index=True)
        data.update(faces=faces,active=[n for n in faces if n in active],skin=skin,
                    garments=garments,reference_names=refs,skin_faces=sf,
                    physical_faces=f[np.sort(idx)],mobility=mobility,
                    axis=np.asarray(d['central_axis'],float).copy(), L=dict(d['L']))
    started=time.perf_counter()
    result=te.run(str(root),'dry',config_override=copy.deepcopy(cfg),observer=observe,prepared_geometry=prepared)
    if not isinstance(result,dict) or 'preview_positions' not in result or 'generated_vectors' not in result or not data:
        raise RuntimeError('Production ADS dry preview did not provide geometry, vectors and context')
    p=np.asarray(result['preview_positions'],dtype=np.float32); v=np.asarray(result['generated_vectors'])
    if p.shape!=prepared.positions.shape or v.shape!=(len(p),8) or v.dtype!=np.int8 or not np.isfinite(p).all():
        raise ValueError('Invalid production preview pair')
    L=data['L']; waist=float(L['waist']); groin=float(L['crotch'])
    if not np.isfinite([waist,groin]).all() or waist<=groin:raise ValueError('Invalid waist/groin landmarks')
    data.update(p=p.copy(),v=v.copy(),waist=waist,groin=groin)
    data['center']=lambda z:center_x(data['axis'],z)
    data['heights']=waist-GRID*(waist-groin)
    data['widths']=section_widths(p,data['skin_faces'],data['heights'],data['center'])
    data['refs']=None; data['reference_error']=None
    try:data['refs']=[Reference.make(GRID,data['widths'][:,i]) for i in range(2)]
    except ValueError as e:data['reference_error']=str(e)
    data['seconds']=time.perf_counter()-started
    print('[96] ADS baseline | %.3fs | waist %.4f | groin %.4f | active Skin %s' % (data['seconds'],waist,groin,data['reference_names']),flush=True)
    print('[96] Baseline nodes (+X / -X):',data['widths'][::50].round(4).tolist(),flush=True)
    if data['reference_error']:print('[96] Contour eligibility:',data['reference_error'],flush=True)
    return data


def calculate(base, cfg, points, *, baseline_reused):
    """Refine final ADS geometry only; validate measured contour after transfer."""
    from morphology.experimental_apply import belly_vectors
    start=time.perf_counter(); p=base['p']; v=base['v']; w0=base['widths']
    if not np.any(points):
        # Mandatory exact zero: bypass the fit and all shading recomputation.
        q=p.copy(); vectors=v.copy(); alpha=1.; reports=[]; target=w0.copy(); w=w0.copy()
        quality=mesh_quality(p,q,np.empty((0,3),int)); node_error=0.; anchor_error=0.; errors=[]
        actual_backtrack=0.; profile_error=0.
    else:
        if base['refs'] is None:raise ValueError(base['reference_error'] or 'No valid baseline contour')
        if cfg.get('surface_shading')=='Legacy':raise ValueError('Experiment 96 refinement requires Original, Adaptive or Geometric shading.')
        profiles,alpha=solve_pair(base['refs'],points)
        reports=[r.report() for r in profiles]
        q=apply_profiles(p,base['center'],base['waist'],base['groin'],profiles,base['mobility'])
        w=section_widths(q,base['skin_faces'],base['heights'],base['center'])
        target=np.column_stack([r.reference.offset+r.reference.span*(bernstein(GRID)@r.coef) for r in profiles])
        quality=mesh_quality(p,q,base['physical_faces'])
        # Quantify actual contour fidelity, not only polynomial feasibility.
        node_error=float(np.max(abs(w[::50]-np.column_stack([r['effective_nodes'] for r in reports]))))
        anchor_error=float(np.max(abs(w[[0,-1]]-w0[[0,-1]])))
        profile_error=float(np.max(abs(w-target)))
        actual_backtrack=float(np.max(np.maximum.accumulate(w,axis=0)-w))
        span=min(r.reference.span for r in profiles); tol=max(span*.005,1e-4)
        errors=[]
        outside=(p[:,2]>=base['waist'])|(p[:,2]<=base['groin'])|(base['mobility']<=0)
        if not np.array_equal(q[outside],p[outside]):errors.append('Protected or out-of-band vertices changed')
        if not np.array_equal(q[:,1:],p[:,1:]):errors.append('Y/Z changed')
        if node_error>tol:errors.append('Measured control-point error exceeds %.4f cm'%tol)
        if anchor_error>tol:errors.append('Measured anchor error exceeds %.4f cm'%tol)
        if actual_backtrack>tol:errors.append('Actual contour reverses before groin by %.4f cm'%actual_backtrack)
        if profile_error>max(2*max(r.reference.fit_error for r in profiles),.02*span):errors.append('Actual contour departs from smooth fitted target')
        if quality['collapsed'] or quality['normal_reversals'] or quality['max_edge_stretch']>3 or quality['min_edge_ratio']<.2:
            errors.append('Triangle safety proxy exceeded (collapse, normal reversal or edge distortion)')
        # This is the existing experimental frame transport used by Belly.
        # Original is an explicit production choice and leaves Vector.buf exact.
        vectors=belly_vectors(p,q,v,base['physical_faces'],cfg.get('surface_shading','Original'))
        if vectors.dtype!=np.int8 or vectors.shape!=v.shape:raise ValueError('Invalid experimental vectors')
    elapsed=time.perf_counter()-start
    report=dict(experiment=96,configuration=cfg,requested_points=list(points),effective_points=[float(x)*alpha for x in points],
                common_feasibility_scale=alpha,baseline_reused=baseline_reused,baseline_seconds=base['seconds'],
                refinement_seconds=elapsed,waist_z=base['waist'],groin_z=base['groin'],reference_names=base['reference_names'],
                profile_fit_error=base['reference_error'],profiles=reports,measured_base_nodes=w0[::50].tolist(),
                measured_final_nodes=w[::50].tolist(),measured_node_error_cm=node_error,measured_anchor_error_cm=anchor_error,
                measured_target_error_cm=profile_error,measured_backtrack_cm=actual_backtrack,quality=quality,
                changed_vertices=int(np.count_nonzero(np.any(q!=p,axis=1))),safe_to_apply=not errors,errors=errors,
                zero_identity=bool(np.array_equal(q,p) and np.array_equal(vectors,v)) if not np.any(points) else None,
                note='Triangle normal reversals are relative proxies, not a complete collision or animation test.')
    print('[96] requested',points,'effective',np.round(report['effective_points'],2).tolist(),
          '| node error %.5f | anchor error %.5f | refinement %.3fs'%(node_error,anchor_error,elapsed),flush=True)
    print('[96] Quality:',quality,'| Apply:',not errors,'|',errors,flush=True)
    return dict(p=q,v=vectors,report=report,widths=w,target=target,base=base)


def save_report(out, generation, result):
    report=result['report']; base=result['base']; out.mkdir(parents=True,exist_ok=True)
    stem='preview_%04d'%generation
    (out/(stem+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    (out/'latest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    with (out/(stem+'_contour.csv')).open('w',newline='',encoding='utf-8') as f:
        writer=csv.writer(f); writer.writerow(['t','z','ads_positive_x','ads_negative_x','target_positive_x','target_negative_x','measured_positive_x','measured_negative_x'])
        writer.writerows(np.column_stack([GRID,base['heights'],base['widths'],result['target'],result['widths']]))


def main():
    os.environ.setdefault('QT_API','pyside6')
    from PySide6.QtCore import Qt,QTimer,QUrl,QRectF
    from PySide6.QtGui import QPainter,QPen,QColor,QPainterPath,QDesktopServices
    from PySide6.QtWidgets import (QApplication,QDialog,QHBoxLayout,QVBoxLayout,QFormLayout,QWidget,QDoubleSpinBox,QSlider,
        QPushButton,QCheckBox,QLabel,QComboBox,QMessageBox,QScrollArea,QGroupBox,QSplitter)
    import pyvista as pv
    from pyvistaqt import QtInteractor
    import thicc_edit as te
    from morphology.engine import PreparedGeometry
    from morphology.experimental_apply import snapshot,write_buffers
    from morphology.belly import LIMITS,basic_parameters
    from experiment_worker import prepare_snapshot,signature
    from datetime import datetime
    app=QApplication.instance() or QApplication([])
    live_path=os.environ.get('THICC_LIVE_CONFIG')
    if os.environ.get('THICC_EXPERIMENT_SNAPSHOT') or not live_path or not os.environ.get('THICC_APPLIED_MARKER'):
        raise RuntimeError('Experiment 96 requires the writer-enabled Experiment Workspace. Use Run selected, not Run automated. Install its matching experiment_workspace.py.')
    mod=Path(os.environ['THICC_MOD_DIR']).resolve(); cfg=json.loads(Path(live_path).read_text(encoding='utf-8'))
    if cfg.get('morphology_engine')!='Direct Section':raise RuntimeError('Select ADS in Morphology and Analyze before launching experiment 96.')
    expected=snapshot(mod); expected_sig=signature(mod)
    out=Path(__file__).resolve().parent.parent/'experiment_results'/('96_upper_hip_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    out.mkdir(parents=True,exist_ok=True); print('[96] Results:',out,flush=True)

    class ContourPlot(QWidget):
        def __init__(self):super().__init__();self.data=None;self.setMinimumHeight(200)
        def set_result(self,r):self.data=r;self.update()
        def paintEvent(self,event):
            painter=QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing);painter.fillRect(self.rect(),QColor('#1b222d'))
            if self.data is None:
                painter.setPen(QColor('#bdc9d9'));painter.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Preview to measure the upper hip');return
            r=self.data; b=r['base']['widths']; w=r['widths']; target=r['target']; W=self.width(); H=self.height(); center=W*.5
            scale=(W*.5-18)/max(float(max(b.max(),w.max(),target.max())),1.)
            top=24.; span=max(20.,H-48.)
            for i,t in enumerate(NODES):
                y=top+t*span;painter.setPen(QPen(QColor('#465362'),1,Qt.PenStyle.DashLine));painter.drawLine(6,round(y),W-6,round(y))
                painter.setPen(QColor('#c1ccd8'));painter.drawText(QRectF(center-45,y-19,90,18),Qt.AlignmentFlag.AlignCenter,['Waist','P1 25%','P2 50%','P3 75%','Groin'][i])
            for rows,color,style,width in [(b,'#8291a4',Qt.PenStyle.DashLine,1.5),(target,'#70b6e8',Qt.PenStyle.DotLine,1.5),(w,'#e67570',Qt.PenStyle.SolidLine,2.4)]:
                painter.setPen(QPen(QColor(color),width,style))
                for j,sign in enumerate((1,-1)):
                    path=QPainterPath();path.moveTo(center+sign*rows[0,j]*scale,top)
                    for t,x in zip(GRID[1:],rows[1:,j]):path.lineTo(center+sign*x*scale,top+t*span)
                    painter.drawPath(path)
            for i,t in enumerate(NODES):
                painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor('#55bb91' if i in (0,4) else '#70b6e8'))
                for j,sign in enumerate((1,-1)):
                    x=center+sign*w[i*50,j]*scale;y=top+t*span;painter.drawEllipse(QRectF(x-3.4,y-3.4,6.8,6.8))

    with tempfile.TemporaryDirectory(prefix='thicc96-') as tmp, ThreadPoolExecutor(max_workers=1) as pool:
        private=Path(tmp)/'model';prepare_snapshot(mod,private)
        if snapshot(mod)!=expected or signature(mod)!=expected_sig:raise RuntimeError('Mod changed while preparing experiment.')
        prepared=PreparedGeometry(private)
        dialog=QDialog();dialog.setWindowTitle('96 | ADS Upper Hip 3-Point Constrained Profile');dialog.resize(1500,900)
        outer=QHBoxLayout(dialog); split=QSplitter(Qt.Orientation.Horizontal);outer.addWidget(split)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setMinimumWidth(400);split.addWidget(scroll)
        pane=QWidget();scroll.setWidget(pane);panel=QVBoxLayout(pane)
        heading=QLabel('ADS — Experimental upper hip contour');heading.setStyleSheet('font-weight: bold; font-size: 15px');panel.addWidget(heading)
        note=QLabel('Current Morphology settings are copied at launch. Green anchors are fixed; the blue points control actual lateral distances. Infeasible combinations are reduced together and reported.');note.setWordWrap(True);panel.addWidget(note)
        form=QFormLayout();panel.addLayout(form);controls={};watch=[]
        def slider(layout,key,label,lo,hi,value,dec=2):
            row=QWidget();line=QHBoxLayout(row);line.setContentsMargins(0,0,0,0)
            factor=10**dec;sl=QSlider(Qt.Orientation.Horizontal);sl.setRange(round(lo*factor),round(hi*factor));sp=QDoubleSpinBox();sp.setRange(lo,hi);sp.setDecimals(dec);sp.setSingleStep(1 if dec==0 else .05 if dec==2 else .01);sp.setValue(float(value));sl.setValue(round(sp.value()*factor));sp.setFixedWidth(85)
            sl.valueChanged.connect(lambda n,w=sp,k=factor:w.setValue(n/k));sp.valueChanged.connect(lambda n,w=sl,k=factor:w.setValue(round(n*k)))
            line.addWidget(sl,1);line.addWidget(sp);layout.addRow(label,row);controls[key]=sp;watch.append(sp);return sp
        def check(layout,label,value):
            w=QCheckBox(label);w.setChecked(bool(value));layout.addRow(w);watch.append(w);return w
        def combo(layout,label,items,current):
            w=QComboBox();w.addItems(list(items));w.setCurrentText(str(current));layout.addRow(label,w);watch.append(w);return w
        preset=combo(form,'Base shape',te.PRESETS,cfg.get('preset','pear'));amounts={**te.PRESETS[preset.currentText()],**cfg.get('amounts',{})};depth=cfg.get('direct_depth',{})
        slider(form,'butt','Glutes',0,2,amounts['butt'])
        hips=QGroupBox('Hips');hf=QFormLayout(hips);panel.addWidget(hips)
        slider(hf,'hips','Width (X)',0,5,amounts['hips']);slider(hf,'hips_y','Depth (Y)',0,5,depth.get('hips',amounts['hips']))
        for i,level in enumerate((25,50,75),1):slider(hf,'p%d'%i,'P%d · %d%% height'%(i,level),-100,100,0,0)
        effective=QLabel('Effective P1 / P2 / P3: 0 / 0 / 0');effective.setWordWrap(True);hf.addRow(effective)
        contour_view=ContourPlot();hf.addRow(contour_view)
        legend=QLabel('Gray: ADS · Blue: smooth target · Red: measured mesh');legend.setWordWrap(True);hf.addRow(legend)
        reset=QPushButton('Reset P1 / P2 / P3');hf.addRow(reset)
        legs=QGroupBox('Legs');lf=QFormLayout(legs);panel.addWidget(legs)
        slider(lf,'thighs','Thighs Width (X)',0,2,amounts['thighs']);slider(lf,'thighs_y','Thighs Depth (Y)',0,2,depth.get('thighs',amounts['thighs']));slider(lf,'calves','Calves',0,2,amounts['calves'])
        abdomen=QGroupBox('Abdomen');af=QFormLayout(abdomen);panel.addWidget(abdomen);belly=cfg.get('belly_morphology',{});amount=belly.get('amount',0.)
        slider(af,'belly','Belly',0,1,amount);belly_adv=check(af,'Advanced belly',belly.get('advanced',False))
        belly_panel=QWidget();bf=QFormLayout(belly_panel);bf.setContentsMargins(0,0,0,0);af.addRow(belly_panel)
        for k,(lo,hi) in LIMITS.items():slider(bf,'belly_'+k,k.title(),lo,hi,belly.get(k,basic_parameters(amount)[k]),3)
        belly_panel.setVisible(belly_adv.isChecked());controls['belly'].setEnabled(not belly_adv.isChecked())
        def belly_mode(on):
            if on:
                for k,v in basic_parameters(controls['belly'].value()).items():controls['belly_'+k].setValue(v)
            belly_panel.setVisible(on);controls['belly'].setEnabled(not on)
        belly_adv.toggled.connect(belly_mode)
        advanced=QGroupBox('Advanced morphology settings (ADS)');panel.addWidget(advanced);av=QFormLayout(advanced)
        direction=check(av,'Directional expansion',cfg.get('directional_enabled',False))
        direction_panel=QWidget();df=QFormLayout(direction_panel);df.setContentsMargins(0,0,0,0);av.addRow(direction_panel)
        for k,label in [('butt','Glutes'),('hips','Hips'),('thighs','Thighs'),('calves','Calves')]:
            values=cfg.get('directional_values',{}).get(k,[1,1]);slider(df,'dir_'+k+'_x',label+' X',0,2,values[0]);slider(df,'dir_'+k+'_y',label+' Y',0,2,values[1])
        direction_panel.setVisible(direction.isChecked());direction.toggled.connect(direction_panel.setVisible)
        flags={k:check(av,label,cfg.get(k,default)) for k,label,default in [
            ('advanced_arm_protection','Advanced arm protection',False),('advanced_clothing','Advanced clothing adaptation',False),
            ('inner_fill','Fill inner thigh gap',False),('virtual_inguinal','Morphological groin fold',True),('surface_rounding','Thigh rounding',True),
            ('displacement_smoothing','Taubin displacement smoothing',False)]}
        bounce=combo(av,'Bounce',['normal','soft','medium','extra'],cfg.get('bounce','normal'));bounce.setEnabled(False)
        shading=combo(av,'Surface shading',['Original','Adaptive','Legacy','Geometric'],cfg.get('surface_shading','Original'))
        field=combo(av,'Deformation field',['Legacy','Continuous'],cfg.get('deformation_field','Legacy'))
        reg=cfg.get('final_regularization',{});reg_on=check(av,'Final morphological regularization',reg.get('enabled',False))
        slider(av,'reg_strength','Strength',0,1,reg.get('strength',.35));slider(av,'reg_tolerance','Noise tolerance',0,1,reg.get('tolerance',.20))
        legacy_note=QLabel('Legacy coupled/relative hip controls are not applicable to ADS. Other launch settings and Wardrobe roles remain unchanged.');legacy_note.setWordWrap(True);av.addRow(legacy_note)
        panel.addStretch()
        # Fixed action bar on the right: remains visible when controls scroll.
        right=QWidget();split.addWidget(right);rv=QVBoxLayout(right);rv.setContentsMargins(0,0,0,0)
        actions=QHBoxLayout();rv.addLayout(actions);preview=QPushButton('Preview (no buffer writes)');apply=QPushButton('Apply to mod');restore=QPushButton('Restore original');close=QPushButton('Close')
        for b in (preview,apply,restore,close):actions.addWidget(b)
        apply.setEnabled(False);apply.setStyleSheet('font-weight: bold; padding: 5px;')
        status=QLabel('Ready');status.setWordWrap(True);rv.addWidget(status)
        viewrow=QHBoxLayout();rv.addLayout(viewrow);skin=QCheckBox('Skin only');skin.setChecked(True);wire=QCheckBox('Wireframe');viewrow.addWidget(skin);viewrow.addWidget(wire)
        plot=QtInteractor(parent=right,shape=(1,2),auto_update=False);rv.addWidget(plot.interactor,1)
        plot.enable_custom_trackball_style(left='rotate',middle='pan',right='pan')
        split.setSizes([440,1060])
        state=dict(generation=0,done=-1,result=None,future=None,baseline=None,key=None,closing=False,rendered=False,mesh_count=0)
        def current():
            c=copy.deepcopy(cfg);c['preset']=preset.currentText();c['morphology_engine']='Direct Section';c['amounts']={k:controls[k].value() for k in ('butt','hips','thighs','calves')};c['direct_depth']={k:controls[k+'_y'].value() for k in ('hips','thighs')}
            a=controls['belly'].value();bp={k:controls['belly_'+k].value() for k in LIMITS} if belly_adv.isChecked() else basic_parameters(a)
            c['belly_morphology']=dict(amount=a,advanced=belly_adv.isChecked(),**bp)
            c.update({k:w.isChecked() for k,w in flags.items()});c['bounce']=bounce.currentText();c['surface_shading']=shading.currentText();c['deformation_field']=field.currentText()
            c['directional_enabled']=direction.isChecked();c['directional_values']={k:[controls['dir_'+k+'_'+axis].value() for axis in ('x','y')] for k in ('butt','hips','thighs','calves')};c['directional_expansion']=c['directional_values'] if direction.isChecked() else {}
            c['final_regularization']=dict(enabled=reg_on.isChecked(),strength=controls['reg_strength'].value(),tolerance=controls['reg_tolerance'].value())
            return c,[int(controls['p%d'%i].value()) for i in (1,2,3)]
        def on_preset(name):
            for k,v in te.PRESETS[name].items():
                if k in controls:controls[k].setValue(v)
                if k+'_y' in controls:controls[k+'_y'].setValue(v)
        preset.currentTextChanged.connect(on_preset)
        def changed(*_):
            state['generation']+=1;apply.setEnabled(False);status.setText('Settings changed — Preview required')
        for w in watch:
            if isinstance(w,QDoubleSpinBox):w.valueChanged.connect(changed)
            elif isinstance(w,QCheckBox):w.toggled.connect(changed)
            elif isinstance(w,QComboBox):w.currentTextChanged.connect(changed)
        reset.clicked.connect(lambda:[controls['p%d'%i].setValue(0) for i in (1,2,3)])
        def work(g,c,points):
            key=json.dumps(c,sort_keys=True,separators=(',',':'),allow_nan=False)
            reused=state['baseline'] is not None and state['key']==key
            if not reused:state['baseline']=capture_baseline(private,prepared,c);state['key']=key
            result=calculate(state['baseline'],c,points,baseline_reused=reused);save_report(out,g,result)
            return g,result
        def camera(direction):
            r=state['result']
            if r is None:return
            b=r['base'];names=[n for n in b['active'] if n in b['faces'] and (not skin.isChecked() or n in b['skin'])]
            if not names:return
            ids=np.unique(np.concatenate([b['faces'][n].ravel() for n in names]));p=b['p'][ids];mid=(p.min(0)+p.max(0))/2;extent=max(float(np.ptp(p,axis=0).max()),1.)
            d=np.asarray(direction,float);d/=np.linalg.norm(d)
            plot.subplot(0,1);plot.camera_position=[mid+d*extent*3,mid,(0,0,1)];plot.camera.parallel_scale=extent*.58;plot.renderer.reset_camera_clipping_range();plot.render()
        def rebuild(*_):
            r=state['result']
            if r is None:return
            b=r['base'];names=[n for n in b['active'] if n in b['faces'] and (not skin.isChecked() or n in b['skin'])]
            if not names:raise RuntimeError('No active geometry for viewer')
            plot.subplot(0,1);old=plot.camera_position if state['rendered'] else None;oldscale=plot.camera.parallel_scale if old else None
            plot.clear()
            for col,label,p in [(0,'ADS — baseline',b['p']),(1,'96 — constrained profile',r['p'])]:
                plot.subplot(0,col);plot.set_background('#202733');plot.enable_parallel_projection()
                for role,subset,color in [('Skin',[n for n in names if n in b['skin']],'#b2c7de'),('Clothing',[n for n in names if n in b['garments']],'#a6b69d'),('Frozen',[n for n in names if n not in b['skin']|b['garments']],'#9698a6')]:
                    if not subset:continue
                    f=np.concatenate([b['faces'][n] for n in subset]);ids=np.unique(f);cells=np.column_stack([np.full(len(f),3),np.searchsorted(ids,f)]).ravel();mesh=pv.PolyData(p[ids].copy(),cells)
                    plot.add_mesh(mesh,color=color,style='wireframe' if wire.isChecked() else 'surface',smooth_shading=False,reset_camera=False)
                plot.add_text(label,font_size=11,color='white')
            plot.link_views();state['rendered']=True
            if old is not None:
                plot.subplot(0,1);plot.camera_position=old;plot.camera.parallel_scale=oldscale;plot.renderer.reset_camera_clipping_range();plot.render()
            else:camera((0,1,0))
        def render_safe(*_):
            try:rebuild()
            except Exception as e:apply.setEnabled(False);status.setText('Viewer error: '+str(e));traceback.print_exc()
        def refresh():
            if state['future'] is not None:return
            c,points=current();state['done']=-1;apply.setEnabled(False);preview.setEnabled(False);restore.setEnabled(False);status.setText('Working — generating private ADS baseline / contour…')
            state['future']=pool.submit(work,state['generation'],c,points);timer.start()
        def poll():
            f=state['future']
            if f is None or not f.done():return
            timer.stop();state['future']=None;preview.setEnabled(True);restore.setEnabled(True)
            try:
                g,r=f.result()
                if g!=state['generation']:
                    status.setText('Settings changed during Preview — Preview again');return
                state.update(done=g,result=r);contour_view.set_result(r);rebuild();rep=r['report'];a=rep['common_feasibility_scale'];eff=rep['effective_points']
                effective.setText('Effective P1 / P2 / P3: '+' / '.join('%+.1f%%'%x for x in eff)+('  (limited to %.1f%% of request)'%(a*100) if a<.999 else ''))
                msg=('Ready' if rep['safe_to_apply'] else 'Preview only — Apply blocked')+(' | baseline reused' if rep['baseline_reused'] else ' | ADS %.2fs'%rep['baseline_seconds'])+' | refine %.3fs | node error %.4f cm'%(rep['refinement_seconds'],rep['measured_node_error_cm'])
                if rep['errors']:msg+=' | '+'; '.join(rep['errors'])
                if rep['profile_fit_error']:msg+=' | '+rep['profile_fit_error']
                status.setText(msg);apply.setEnabled(rep['safe_to_apply'])
            except Exception as e:status.setText('Error: '+str(e));apply.setEnabled(False);traceback.print_exc()
        timer=QTimer(dialog);timer.setInterval(75);timer.timeout.connect(poll)
        preview.clicked.connect(refresh);skin.toggled.connect(render_safe);wire.toggled.connect(render_safe)
        for label,d in [('Front',(0,1,0)),('Back',(0,-1,0)),('Side',(1,0,0)),('Perspective',(1,-2,.5))]:
            b=QPushButton(label);b.clicked.connect(lambda checked=False,d=d:camera(d));viewrow.addWidget(b)
        def screenshot():
            if state['result'] is None:return
            path=out/('96_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.png');plot.screenshot(str(path),scale=2);print('[96] Screenshot:',path,flush=True)
        shot=QPushButton('Screenshot');shot.clicked.connect(screenshot);viewrow.addWidget(shot)
        result_folder=QPushButton('Open results');result_folder.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(out))));viewrow.addWidget(result_folder)
        def mark(action):
            Path(os.environ['THICC_APPLIED_MARKER']).write_text(json.dumps({'experiment':96,'action':action}),encoding='utf-8')
        def check_source():
            if signature(mod)!=expected_sig or snapshot(mod)!=expected:raise RuntimeError('Mod buffers, INI or saved settings changed outside the experiment. Close and reopen it.')
        def commit():
            nonlocal expected,expected_sig
            r=state['result']
            if state['future'] is not None or state['done']!=state['generation'] or r is None or not r['report']['safe_to_apply']:return
            if QMessageBox.question(dialog,'Apply Experiment 96',f'Write exactly the displayed experimental Position/Vector buffers to:\n{mod}\nClose the game first. Original backups are preserved. Continue?')!=QMessageBox.StandardButton.Yes:return
            try:
                check_source();expected=write_buffers(mod,expected,r['p'],r['v']);expected_sig=signature(mod);mark('apply');status.setText('Applied — original backups preserved.');print('[96] APPLIED | effective points:',r['report']['effective_points'],flush=True)
            except Exception as e:apply.setEnabled(False);QMessageBox.critical(dialog,'Apply failed',str(e));traceback.print_exc()
        def restore_original():
            nonlocal expected,expected_sig
            if state['future'] is not None:return
            if not expected.get('Position.buf.orig') or not expected.get('Vector.buf.orig'):
                QMessageBox.information(dialog,'Restore','No original backup pair exists.');return
            if QMessageBox.question(dialog,'Restore original',f'Restore original buffers in {mod}? Close the game first.')!=QMessageBox.StandardButton.Yes:return
            try:
                check_source();mesh=mod/'Meshes';p=np.fromfile(mesh/'Position.buf.orig','<f4').reshape(-1,3);v=np.fromfile(mesh/'Vector.buf.orig',np.int8).reshape(-1,8)
                expected=write_buffers(mod,expected,p,v);expected_sig=signature(mod);mark('restore');apply.setEnabled(False);state['done']=-1;status.setText('Original restored — Preview required');print('[96] RESTORED ORIGINAL',flush=True)
            except Exception as e:QMessageBox.critical(dialog,'Restore failed',str(e));traceback.print_exc()
        apply.clicked.connect(commit);restore.clicked.connect(restore_original)
        close.clicked.connect(dialog.accept)
        try:QTimer.singleShot(0,refresh);dialog.exec()
        finally:
            timer.stop();pool.shutdown(wait=True,cancel_futures=True);plot.close()


if __name__=='__main__':
    main();print('===== EXPERIMENT 96 - ADS UPPER HIP 3-POINT CONSTRAINED PROFILE COMPLETED =====',flush=True)
