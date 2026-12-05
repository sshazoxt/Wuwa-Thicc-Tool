"""95: read-only experimental VMD/WAV player using a reconstructed proxy rig."""
EXPERIMENT_INFO = {'description':'MMD Motion Playback — approximate FK retargeting, no physics.', 'objective':'Animate the selected mod from VMD bone tracks and WAV audio.', 'visual':'Independent interactive textured 3D player.', 'batch':False, 'writes':False, 'parameter_source':'saved', 'parameters':'Select VMD and optional WAV in the player; uses current on-disk geometry.'}
import os, struct, time, bisect
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

# MMD left-handed Y-up to WWMI Z-up, X reversed to match anatomical labels.
AXIS=np.array([[-1.,0,0],[0,0,-1],[0,1,0]])

def read_vmd(path):
    tracks={}
    with open(path,'rb') as f:
        header=f.read(30)
        if not header.startswith(b'Vocaloid Motion Data 0002'): raise ValueError('Expected VMD 0002 bone motion (not camera-only or VPD).')
        if len(f.read(20))!=20: raise ValueError('Truncated VMD header')
        raw=f.read(4)
        if len(raw)!=4: raise ValueError('Missing VMD bone count')
        n=struct.unpack('<I',raw)[0]
        if n>2_000_000 or n*111>Path(path).stat().st_size-54: raise ValueError('Invalid VMD bone count')
        for _ in range(n):
            raw=f.read(111)
            name=raw[:15].split(b'\0',1)[0].decode('cp932',errors='replace')
            frame,*vals=struct.unpack_from('<I7f',raw,15)
            p=np.asarray(vals[:3]); q=np.asarray(vals[3:]); norm=np.linalg.norm(q)
            if not np.isfinite(vals).all() or norm<1e-8: continue
            tracks.setdefault(name,{})[frame]=(p,q/norm)
    out={}
    for name,keys in tracks.items():
        frames=sorted(keys); out[name]=(frames,np.array([keys[k][0] for k in frames]),np.array([keys[k][1] for k in frames]))
    if not out: raise ValueError('No usable bone tracks in VMD')
    return out

def sample(track,frame):
    if track is None:return np.zeros(3),np.array([0.,0.,0.,1.])
    fs,p,q=track; i=bisect.bisect_right(fs,frame)
    if i==0:return p[0],q[0]
    if i==len(fs):return p[-1],q[-1]
    t=(frame-fs[i-1])/(fs[i]-fs[i-1]); a,b=q[i-1],q[i]; d=float(a@b)
    if d<0:b=-b;d=-d
    if d>.9995:r=a+(b-a)*t
    else:
        theta=np.arccos(np.clip(d,-1,1));r=(np.sin((1-t)*theta)*a+np.sin(t*theta)*b)/np.sin(theta)
    return p[i-1]*(1-t)+p[i]*t,r/np.linalg.norm(r)

def arc_point(points,fraction):
    points=np.asarray(points); d=np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
    if d[-1]<1e-6:raise ValueError('Degenerate bone branch')
    return np.array([np.interp(fraction*d[-1],d,points[:,k]) for k in range(3)])

def make_rig(region,info):
    C=info['centroid']; paths=info['paths']; pelvis=C[info['seeds']['pelvis']]; joints=[]
    def add(name,parent,p,aliases):
        joints.append((name,parent,np.asarray(p),aliases));return len(joints)-1
    root=add('center',-1,pelvis,['センター','center']); lower=add('pelvis',root,pelvis,['下半身','lower body']);
    headpath=C[paths['head']]; spine=add('spine',root,arc_point(headpath,.25),['上半身','upper body']); chest=add('chest',spine,arc_point(headpath,.52),['上半身2','upper body2']); head=add('head',chest,arc_point(headpath,.80),['頭','head']); groups={'torso':[lower,spine,chest],'head':[head]}
    for side,jp in [('l','左'),('r','右')]:
        for kind,end,parent,fracs,names,jps in [('arm','hand',chest,[.30,.55,.80],['arm','elbow','wrist'],['腕','ひじ','手首']),('leg','foot',lower,[.12,.52,.90],['leg','knee','ankle'],['足','ひざ','足首'])]:
            key=kind+'_'+side; branch=[b for b in paths[end+'_'+side] if region.get(b)==key]
            if len(branch)<2:raise ValueError('Incomplete reconstructed '+key+' branch')
            pts=C[branch]; group=[]
            for frac,name,j in zip(fracs,names,jps):
                parent=add(key+'_'+name,parent,arc_point(pts,frac),[jp+j,side+' '+name]);group.append(parent)
            groups[key]=group
    return joints,groups

def bind_proxy(P,bi,bw,region,info,joints,groups):
    # Global WWMI bone IDs are mapped to a small inferred FK rig. Unlabelled
    # accessory bones inherit the closest anatomical centroid, not physics.
    C=info['centroid']; known=np.array(sorted(region)); from scipy.spatial import cKDTree
    if not len(known):raise ValueError('No anatomical bone labels')
    tree=cKDTree(C[known]); n=int(bi.max())+1; lut=np.zeros(n,dtype=np.int32)
    for b in np.unique(bi[bw>0]):
        if b in region: pos=C[b]; lab=region[b]
        else:
            mask=bi==b; rows,cols=np.nonzero(mask & (bw>0)); weights=bw[rows,cols];pos=np.average(P[rows],axis=0,weights=weights);lab=region[int(known[tree.query(pos)[1]])]
        opts=groups.get(lab,[0]); lut[b]=min(opts,key=lambda k:np.linalg.norm(joints[k][2]-pos))
    # Collapse up to eight source influences into dense proxy weights once.
    W=np.zeros((len(P),len(joints)),np.float32)
    for k in range(bi.shape[1]):np.add.at(W,(np.arange(len(P)),lut[bi[:,k]]),bw[:,k])
    total=W.sum(1); W[total<=0,0]=1; W/=W.sum(1)[:,None]
    return W

def matrices(joints,tracks,frame,scale):
    R=[]; T=[]; pivots=[]
    for name,parent,p,aliases in joints:
        track=next((tracks[a] for a in aliases if a in tracks),None); trans,q=sample(track,frame)
        r=AXIS@Rotation.from_quat(q).as_matrix()@AXIS.T
        # Translation is supported for center only; limb translation is not FK.
        local=AXIS@trans*scale if parent<0 else np.zeros(3)
        if parent<0: rr=r; pivot=p+local
        else:rr=R[parent]@r; pivot=pivots[parent]+R[parent]@(p-joints[parent][2])
        R.append(rr);pivots.append(pivot);T.append(pivot-rr@p)
    return np.asarray(R,np.float32),np.asarray(T,np.float32)

def skin(P,groups,R,T):
    out=np.zeros_like(P,dtype=np.float32)
    for k,(idx,w) in enumerate(groups):
        if len(idx):out[idx]+=((P[idx]@R[k].T+T[k])*w[:,None])
    return out

def main():
    import thicc_edit as te
    from viewer_full_body import reconstruct_viewer
    from viewer3d import geometry,apply_view_textures,TextureCache,load_positions
    from skeleton import label_bones
    from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,QFileDialog,QSlider,QMessageBox,QCheckBox
    from PySide6.QtCore import Qt,QTimer,QUrl
    from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
    from pyvistaqt import QtInteractor
    import pyvista as pv
    mod=Path(os.environ.get('THICC_MOD_DIR','')); ini=Path(os.environ.get('THICC_INI',''))
    if not ini.is_file() or not (mod/'Meshes'/'Position.buf').is_file():raise ValueError('Select a valid mod first')
    if os.environ.get('THICC_EXPERIMENT_MODE')=='batch':raise ValueError('Interactive only')
    app=QApplication.instance() or QApplication([])
    vmd,_=QFileDialog.getOpenFileName(None,'Select MMD motion','','VMD motion (*.vmd)')
    if not vmd:print('[95] Cancelled: no VMD selected',flush=True);return
    wav,_=QFileDialog.getOpenFileName(None,'Select WAV audio (Cancel for silent playback)',str(Path(vmd).parent),'WAV audio (*.wav)')
    tracks=read_vmd(vmd); last=max(t[0][-1] for t in tracks.values()); duration=max(last/30,1/30)
    meta={}; te.parse_draws(str(ini),metadata=meta); ref=reconstruct_viewer(str(ini),meta); names=ref['active']
    if not names:raise ValueError('No resolved Full Body draws')
    P=load_positions(mod/'Meshes'/'Position.buf').astype(np.float32); rest=load_positions(mod/'Meshes'/'Position.buf.orig') if (mod/'Meshes'/'Position.buf.orig').is_file() else P
    bi,bw=te.load_bones(str(mod/'Meshes'),len(P)); vg=mod/'Meshes'/'BlendRemapVertexVG.buf'
    if not vg.is_file() or vg.stat().st_size!=bi.size*2:raise ValueError('95 requires verified-size global BlendRemapVertexVG IDs; local bone IDs are not supported.')
    data=geometry(str(mod),str(ini),names,include_ids=True)
    # Prefer named body/face, otherwise largest Component 3 draw plus face.
    body=[x for x in data if int(meta[x[0]]['component'])>=3 and 'body' in x[0].lower() and not any(z in x[0].lower() for z in ('cloth','dress','glove','boot'))]
    if not body:
        candidates=[x for x in data if int(meta[x[0]]['component'])==3]
        if not candidates:raise ValueError('No anatomical body candidate')
        body=[max(candidates,key=lambda x:len(x[4]))]
    anatomy=body+[x for x in data if int(meta[x[0]]['component'])==2]; mask=np.zeros(len(P),bool); tris=[]
    for _,_,faces,_,ids in anatomy:mask[ids]=True;tris.append(ids[faces])
    H=float(np.ptp(rest[mask,2])); region,info=label_bones(rest,bi,bw,float(rest[mask,2].max()),vertex_mask=mask,triangles=np.concatenate(tris))
    joints,groups=make_rig(region,info); W=bind_proxy(rest,bi,bw,region,info,joints,groups)
    sparse=[(idx:=np.flatnonzero(W[:,k]>0),W[idx,k].copy()) for k in range(W.shape[1])];del W
    mapped=[(j[0],next((a for a in j[3] if a in tracks),None)) for j in joints];print('[95] FK mapping:',mapped,flush=True)
    if not any(a for _,a in mapped):raise ValueError('No supported VMD bone tracks (Japanese standard names expected)')
    print('[95] Anatomy candidates:',[x[0] for x in anatomy], '| duration',duration,'| global bones',len(np.unique(bi)),flush=True)
    win=QWidget();win.setWindowTitle('Experiment 95 — MMD Motion Playback (approximate FK)');win.resize(1050,850); layout=QVBoxLayout(win)
    plot=QtInteractor(win);layout.addWidget(plot.interactor,1);plot.set_background('#202733');parts=[]
    for i,(name,p,faces,_,ids) in enumerate(data):
        m=pv.PolyData(p.copy(),np.column_stack((np.full(len(faces),3),faces)).ravel());color=['#b7c9dd','#e6af85','#8dcbb5','#c4a7e7'][i%4];actor=plot.add_mesh(m,copy_mesh=False,color=color);parts.append((name,ids,m,actor,color))
    plot.view_isometric();plot.reset_camera();plot.add_axes()
    # The worker snapshot does not copy Textures. Read original source only for texture display.
    src=Path(os.environ.get('THICC_EXPERIMENT_SOURCE_MOD',str(mod)));source_ini=src/ini.name
    cache=TextureCache(); row=QHBoxLayout();layout.addLayout(row); textures=QPushButton('Load textures');row.addWidget(textures)
    textures.clicked.connect(lambda: (apply_view_textures(str(src),str(source_ini),parts,cache,lambda s:print(s,flush=True)),plot.render()))
    play=QPushButton('Play'); stop=QPushButton('Reset'); row.addWidget(play);row.addWidget(stop); loop=QCheckBox('Loop');row.addWidget(loop); status=QLabel('Ready');layout.addWidget(status); seek=QSlider(Qt.Orientation.Horizontal);seek.setRange(0,round(duration*1000));layout.addWidget(seek)
    audio=QAudioOutput();player=QMediaPlayer();player.setAudioOutput(audio);audio.setVolume(.7)
    if wav:player.setSource(QUrl.fromLocalFile(str(Path(wav).resolve())))
    state={'playing':False,'t':0.,'start':0.,'last':-1.,'audio':bool(wav)}; timer=QTimer(win);timer.setInterval(33)
    def pose(t):
        R,T=matrices(joints,tracks,t*30,H/16.);q=skin(P,sparse,R,T)
        for _,ids,m,_,_ in parts:m.points=q[ids]
        plot.render();status.setText(f'{t:.2f} / {duration:.2f} s — approximate FK; no IK or physics')
    def set_time(t):
        state['t']=min(duration,max(0,t));state['start']=time.monotonic()-state['t'];seek.blockSignals(True);seek.setValue(round(state['t']*1000));seek.blockSignals(False);pose(state['t'])
    def pause():
        state['playing']=False;timer.stop();player.pause();play.setText('Play')
    def toggle():
        if state['playing']:pause();return
        if state['t']>=duration:set_time(0)
        state['playing']=True;state['start']=time.monotonic()-state['t'];play.setText('Pause')
        if state['audio']:player.setPosition(round(state['t']*1000));player.play()
        timer.start()
    def tick():
        t=time.monotonic()-state['start']
        if state['audio'] and player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:t=player.position()/1000
        if t>=duration:
            if loop.isChecked():set_time(0);player.setPosition(0);return
            pause();set_time(duration);return
        set_time(t)
    def reset():pause();player.setPosition(0);set_time(0)
    def scrub(v):player.setPosition(v);set_time(v/1000)
    def error(*args):state['audio']=False;state['start']=time.monotonic()-state['t'];print('[95] Audio error:',player.errorString(),flush=True)
    player.errorOccurred.connect(error);timer.timeout.connect(tick);play.clicked.connect(toggle);stop.clicked.connect(reset);seek.sliderMoved.connect(scrub)
    win.show();pose(0);app.exec();timer.stop();player.stop();plot.close();print('[Experiment 95] MMD Motion Playback completed.',flush=True)

if __name__=='__main__':main()
