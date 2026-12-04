"""072: observational timings only; no rendering or scheduling changes."""
import time
import sys
from contextlib import contextmanager
from PySide6.QtCore import QObject, QEvent, QTimer

clock = time.monotonic

class Probe(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host=host; self.seq=0; self.active=None; self.observers=[]; self.watched=[]
        self.last=clock(); self.timer=QTimer(self); self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick); self.timer.start()

    def log(self, text):
        self.host.say('[Viewer 072] '+text+'\n')

    def tick(self):
        now=clock(); gap=now-self.last; self.last=now
        if gap>=.35:
            self.log('Qt event-loop gap %.3f s | request=%s'%(gap,self.seq))

    def begin(self, label):
        self.seq+=1
        self.active={'id':self.seq,'start':clock(),'label':label,'events':[], 'renders':[], 'stack':[], 'paint':{}, 'modules':set(sys.modules)}
        return self.active

    def attach(self, plot):
        if not self.observers:
            rw=getattr(plot,'ren_win',None)
            if rw is not None:
                for event,cb in [('StartEvent',self.render_start),('EndEvent',self.render_end)]:
                    self.observers.append((rw,rw.AddObserver(event,cb)))
        for obj,label in [(plot,'plot'),(getattr(plot,'interactor',None),'interactor'),(self.host.viewhost,'viewhost'),(getattr(self.host.tree,'viewport',lambda:None)(),'wardrobe')]:
            if isinstance(obj,QObject) and not any(obj is x for x in self.watched):
                obj.installEventFilter(self); self.watched.append(obj); obj.setProperty('_probe072_label',label)

    def render_start(self,*args):
        p=self.active
        if p is not None:p['stack'].append(clock())

    def render_end(self,*args):
        p=self.active
        if p is not None and p['stack']:
            t=p['stack'].pop(); p['renders'].append((t-p['start'],clock()-t))

    def eventFilter(self,obj,event):
        p=self.active
        if p is not None and event.type()==QEvent.Type.Paint:
            label=obj.property('_probe072_label') or 'widget'
            if label not in p['paint']:
                p['paint'][label]=[clock()-p['start'],None]
                QTimer.singleShot(0,lambda p=p,label=label:self.paint_return(p,label))
        return False

    def paint_return(self,p,label):
        p['paint'][label][1]=clock()-p['start']

    def finish(self,p,ok):
        p['returned']=clock()-p['start']; p['ok']=ok
        # Observation only: no delay is inserted into the viewer operation.
        QTimer.singleShot(1000,lambda:self.report(p))

    def report(self,p):
        if self.active is p:self.active=None
        self.log('REQUEST #%d %s | return %.3f s | success=%s'%(p['id'],p['label'],p['returned'],p['ok']))
        for name,start,duration in p['events']:
            self.log('#%d %s | +%.3f s | %.3f s'%(p['id'],name,start,duration))
        for i,(start,duration) in enumerate(p['renders'],1):
            self.log('#%d VTK render %d | +%.3f s | %.3f s'%(p['id'],i,start,duration))
        for name,(entry,returned) in p['paint'].items():
            self.log('#%d Qt Paint %s | entry +%.3f s | next event turn %s'%(p['id'],name,entry,'unobserved' if returned is None else '+%.3f s'%returned))
        if not p['renders']:self.log('#%d No VTK render events observed'%p['id'])
        if not p['paint']:self.log('#%d No Qt paint observed'%p['id'])
        modules=sorted(set(sys.modules)-p['modules'])
        self.log('#%d Newly imported modules (%d): %s'%(p['id'],len(modules),', '.join(modules[:40])))
        self.log('[Patch 072] First-View Freeze Diagnostics completed | request #%d'%p['id'])

@contextmanager
def stage(p,name):
    if p is None:
        yield; return
    t=clock()
    try:yield
    finally:p['events'].append((name,t-p['start'],clock()-t))

def call(p,name,fn,*args,**kwargs):
    with stage(p,name):return fn(*args,**kwargs)

def get_probe(host):
    p=getattr(host,'_viewer_probe072',None)
    if p is None:p=host._viewer_probe072=Probe(host)
    return p
