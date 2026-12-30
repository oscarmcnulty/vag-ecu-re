"""rlog -> npz of the signals the model needs: extract.py <rlog.zst> <route>--<segment>.npz  (openpilot + opendbc on PYTHONPATH)"""
import sys,numpy as np
from openpilot.tools.lib.logreader import LogReader
from opendbc.can.dbc import DBC
D=DBC('vw_mlb'); f,out=sys.argv[1:3]
W=('Motor_01','Motor_02','Motor_03','Motor_04','Getriebe_01','Getriebe_02','Getriebe_03','ESP_01','ESP_02','ESP_03','ESP_05','TSK_02','TSK_04','TSK_01','ACC_01','EPB_01','ACC_05')
M={a:(m.name,[(n,s) for n,s in m.sigs.items() if n not in('CHECKSUM','COUNTER')]) for a,m in D.msgs.items() if m.name in W}
R={}
def put(k,t,v): R.setdefault(k,[]).append((t,v))
def dec(pre,a,dat,t):
    v=int.from_bytes(dat,'little'); nm,ss=M[a]
    for n,s in ss:
        q=(v>>s.lsb)&((1<<s.size)-1)
        if s.is_signed and q>>(s.size-1): q-=1<<s.size
        put(pre+nm+'.'+n,t,q*s.factor+s.offset)
for m in LogReader(f):
    w=m.which(); t=m.logMonoTime*1e-9
    if w=='can':
        for c in m.can:
            if c.address in M and c.src==1 and M[c.address][0]!='EPB_01' and M[c.address][0]!='ACC_01' : dec('',c.address,c.dat,t)
            elif c.address in M and M[c.address][0] in('ACC_01','EPB_01') and c.src in(0,1,2): dec('s%d.'%c.src,c.address,c.dat,t)
    elif w=='sendcan':
        for c in m.sendcan:
            if c.address in M: dec('tx.',c.address,c.dat,t)
    elif w=='carState':
        c=m.carState; put('v',t,c.vEgo);put('gas',t,c.gasPressed);put('brk',t,c.brakePressed);put('en',t,c.cruiseState.enabled)
    elif w=='carControl':
        o=m.carControl.orientationNED
        if len(o)==3: put('pitch',t,o[1])
        put('cmd',t,m.carControl.actuators.accel); put('long',t,m.carControl.longActive)
    elif w=='livePose': 
        put('lp_pitch',t,m.livePose.orientationNED.y)
np.savez(out,**{k:np.array(v,dtype=np.float64) for k,v in R.items()}); print(out,len(R))
