"""Closed-loop longitudinal model of the car: ACC_01 request -> vehicle speed (description: ../maps/acc_flow.md, section 9).
usage: long_model.py <dir with extract.py output>    scores every drive with parameters fitted on the other drives (params.json)
       long_model.py step                            step responses, no data needed
"""
import numpy as np,glob,re,sys,json,os
DATA=sys.argv[1] if len(sys.argv)>1 else '.'

G={}
for f in glob.glob(DATA+'/*.npz'):
    r,i=re.match(r'(.*)--(\d+)\.npz',f.split('/')[-1]).groups(); G.setdefault(r,[]).append((int(i),f))
def routes(): return sorted(G)
def load(r):
    D={}; blocks=[]
    for i,f in sorted(G[r]):
        z=np.load(f)
        for k in z.files: D.setdefault(k,[]).append(z[k])
    D={k:np.concatenate(v) for k,v in D.items()}
    t0=D['ESP_01.ESP_v_Signal'][0,0]; t1=D['ESP_01.ESP_v_Signal'][-1,0]; t=np.arange(0,t1-t0,.02); o={'t':t,'t0':t0}
    for k,a in D.items():
        a=a[np.argsort(a[:,0],kind='stable')]; j=np.searchsorted(a[:,0]-t0,t,'right')-1; o[k]=a[np.clip(j,0,len(a)-1),1]
    x=D['ESP_01.ESP_v_Signal'][:,0]-t0; j=np.searchsorted(x,t,'right')-1; o['gap']=(t-x[np.clip(j,0,len(x)-1)])>.3
    return o

DT=.02; IG=np.array([0,409.,270.5,180.3,142.6,109.8,85.,68.,55.])     # turbine rpm per m/s
KR=.1354766*3.6/3.6
P0=dict(mc=2150.,kff=.1741,road=38.6,kp=24.,ki=190.,floor=60.,on=-40.,off=7.,tau_e=.30,d_e=.08,d_sp=.06,effp=.715,effn=1.23,conv=.74,roll=.17,aero=.05,M=2150.,
        fill=.35,tau_b=.1,gb=.92,kb=3.,dead=.1,tau_m=.1,dip=.2,tau_l=.13,gl=.93,tau_r=.2,credit=1.,rmax=16.,t_rel=.8,rl=.5,t_sh=.35,t_sd=.75,td=6.,up2=23.,pth=.15,slope=0.)
def prep(o):
    v=o['ESP_01.ESP_v_Signal']/3.6; t=o['t']; q={}
    q['t']=t;q['v']=v;w=np.ones(9)/9;q['a']=np.gradient(np.convolve(v,w,'same'),t)
    q['r']=o['tx.ACC_01.ACC_Sollbeschleunigung'];q['sp']=o['TSK_04.TSK_ax_Getriebe'];q['T']=o['Motor_01.MO_Mom_Fahrerwunsch'];q['D']=o['Motor_01.MO_Mom_m_ex'];q['L']=o['Motor_01.MO_Mom_Verlust']
    q['n']=o['Motor_03.MO_Drehzahl_01'];q['nt']=o['Getriebe_03.GE_Eingangsdrehz'];q['g']=o['Getriebe_03.GE_Zielgang'].astype(int);q['en']=o['TSK_02.TSK_Freig_Verzoeg_Anf']>0
    ek=[k for k in o if k.endswith('EPB_01.EPB_Freig_Verzoeg_Anf')]; q['ep']=np.max([o[k]>0 for k in ek],0) if ek else np.zeros(len(t),bool)
    q['aon']=o['tx.ACC_01.ACC_Status_ACC']>=3; q['st1']=o['TSK_04.TSK_Status_GRA_ACC_02']==1; q['lng']=o['long']>0
    x=np.zeros_like(v);x[10:]=(v[10:]-v[:-10])/.2;y=np.zeros_like(v)
    for i in range(1,len(v)): y[i]=y[i-1]+DT/(.3+DT)*(x[i]-y[i-1])
    q['am']=y; drv=(o['ESP_05.ESP_Bremsdruck']>3)|((o['brk']>0)&~q['ep'])|(o['gas']>0)|o['gap']
    q['act']=(o['TSK_04.TSK_Status_GRA_ACC_02']==1)&~drv&(q['D']<900)&(q['T']<900); q['act2']=~drv&(q['D']<900)&(q['T']<900)&q['lng']&(q['st1']|(q['ep']&~q['aon'])|(q['aon']&(np.convolve(q['st1'],np.ones(15),'same')>0))); q['pitch']=np.nan_to_num(o.get('pitch',0*v)); q['ps']=np.convolve(q['pitch'],np.ones(25)/25,'same')
    vz=o['ESP_05.ESP_Verz_EPB_aktiv']>0; q['act2']&=~((np.convolve(q['ep'],np.ones(35))[:len(vz)]>=35)&~vz)  # not after the ESP has released (hold limit)
    return q
def force(D,L,v,g,nt,n,p,ig=None):
    F=(D-L)*(IG[g] if ig is None else ig)*2*np.pi/60/p['M']; sr=np.clip(nt/np.maximum(n,1),0,1.1)
    return np.where(F>0,p['effp']*F*(1+p['conv']/p['effp']*np.clip(.9-sr,0,.9)),p['effn']*F)
def rpm(D,nt,g):  # converter: pump torque rises with n^2 and slip; locked from 3rd gear
    T=np.maximum(D,8.); n=np.maximum(np.sqrt((nt*.93)**2+T*SL),620.); return np.where(g>=3,np.maximum(nt,620.),np.maximum(n,nt*.99))
SL=9000.
def disturbance(q,p):
    n=np.maximum(q['n'],600); m=force(q['D'],q['L'],q['v'],q['g'],q['nt'],n,p)-p['roll']-p['aero']*q['v']**2/1000
    br=np.convolve(q['en']|q['ep'],np.ones(31))[:len(e_:=q['a'])]>.5; ok=~br&(q['v']>1)&(q['D']<900); e=e_-m; d=np.zeros(len(e)); y=0.
    for i in range(1,len(e)):
        if ok[i-6 if i>6 else 0]: y+=DT/(1.+DT)*(np.clip(e[i-6 if i>6 else 0],-1,1)-y)
        else: y*=1-DT/8.
        d[i]=y
    return d
def run(q,i0,N,p,req=None,dist=None,gear=False,slope=0.):
    B=len(i0); v=q['v'][i0].copy();g=np.maximum(q['g'][i0],1).copy();D=q['D'][i0].copy();L=q['L'][i0].copy();n=np.maximum(q['n'][i0],600.);am=q['am'][i0].copy();sp=q['sp'][i0].copy()
    en=q['en'][i0].copy();dd=q['d'][i0] if dist is None else dist
    hist=[q['v'][np.maximum(i0-10+k,0)] for k in range(11)]
    kd=int(p['d_e']/DT);tq=[q['T'][np.maximum(i0-kd+k,0)] for k in range(kd+1)]
    vk=np.maximum(v*3.6,1.); rat=np.minimum(KR*n/vk,p['rmax']); c98=np.where(en,-L*rat/2-p['floor'],(q['T'][i0]-L)*rat/2); ff=p['kff']*p['mc']*sp+p['road']; I=c98-ff-p['kp']*(sp-am)
    brk0=en|q['ep'][i0]; ac=force(D,L,v,g,q['nt'][i0],n,p)-p['roll']-p['aero']*v*v/1000+dd; ab=np.where(brk0,np.minimum(q['a'][i0]-ac,0),0.); tf=np.where(brk0,9.,0.); ub=ab.copy(); am2=q['a'][i0].copy(); epo=q['ep'][i0].copy()
    V=np.empty((N+1,B));V[0]=v; O={k:np.empty((N,B)) for k in('c98','en','ab','D','T','I','g','sp','am','n')}; ds=int(p['d_sp']/DT); ig=np.maximum(q['nt'][i0]/np.maximum(v,1.),0); ig=np.where((v>2)&(ig>50),ig,IG[g]); tr=np.full(B,p['t_rel']); ks=int(p['t_sd']/DT); gq=[np.maximum(q['g'][np.maximum(i0-ks+j,0)],1) for j in range(ks+1)]; hold=v<.05; dd=dd.copy(); kdec=1-DT/p['td']
    for k in range(N):
        r=(q['r'][np.maximum(i0+k-ds,0)] if req is None else req[max(k-ds,0)]); sp=sp+np.clip(r-sp,-5*DT,5*DT)
        gq.append(g); gx=gq[-1-ks]; ig=ig+DT/(p['t_sh']/1.6+DT)*(IG[gx]-ig); dd=dd*kdec; ds_=-9.81*slope*(q['ps'][i0+k]-q['ps'][i0]) if slope else 0.; nt=ig*v; vk=np.maximum(v*3.6,1.); rat=np.minimum(KR*n/vk,p['rmax']); L=np.interp(n,[600,850,1100,1600,2350],[49,45,41,36,37]); drag=-L*rat/2
        x=(hist[-1]-hist[0])/.2; am=am+DT/(.3+DT)*(x-am); e=sp-am; ff=p['kff']*p['mc']*sp+p['road']; P=p['kp']*e; lo=drag-p['floor']
        I=I+p['ki']*e*DT; pf=en&(ab<-p['pth'])&(v*3.6>15.); hi=np.where(pf,p['credit']*drag+p['off']-.01,8000.); I=np.minimum(np.maximum(I,lo-ff-P),hi-ff-P); c98=ff+P+I; rest=c98-p['credit']*drag; en=np.where(rest<p['on'],True,np.where(rest>p['off'],False,en))
        off_=~(q['aon'][np.maximum(i0+k-3,0)] if req is None else np.ones(B,bool)); cr=np.interp(n,[650,750,850,1050,1400,1900],[30,13,8,7,-15,-35]); c98=np.where(off_,cr*rat/2,c98); I=np.where(off_,c98-ff-P,I); en=en&~off_
        T=np.maximum(2*c98/rat+L,0.); tq.append(T); D=D+DT/(p['tau_e']+DT)*(tq[-1-kd]-D)
        n=rpm(D,nt,gx); ac=force(D,L,v,g,nt,n,p,ig)-p['roll']*np.minimum(v/.3,1)-p['aero']*v*v/1000+dd+ds_
        ep=(v*3.6<=20.)&(r<0); tsk=en&(v*3.6>15.)&~ep; on=ep|tsk; tf=np.where(on,tf+DT,0.)
        am2=am2+DT/(p['tau_m']+DT)*(ac+ab-am2); er=am2-sp                     # ESP: measured minus requested, >0 = brakes too weak
        ed=np.where(er>p['dead'],er-p['dead'],np.where(er<0,er,0.)); ub=np.where(tsk&(tf>p['fill']),np.minimum(ub-p['kb']*ed*DT,0.),ub)  # TSK_02: integral only
        new=ep&~epo&(ab<-.5); ab=np.where(new,ab*(1-p['dip']),ab); epo=ep
        ub=np.where(ep,ub+DT/(p['tau_l']+DT)*(np.minimum(p['gl']*sp-ac,0.)-ub),np.where(on,ub,ub*(1-DT/(p['tau_r']+DT)))); ub=np.where(new,ab,ub)
        tau=np.where(ep,.04,np.where(on,p['tau_b'],.04)); tgt=ub
        abo=ab; ab=ab+DT/(tau+DT)*(tgt-ab); ab=np.where(ep,np.maximum(ab,abo-p['rl']*DT),ab);  # EPB_01: slow pump map limits the build-up
        tr=np.where((v<.05)&(r<0),p['t_rel'],np.maximum(tr-DT,0.)); hold=np.where(v<.05,(tr>0)&(hold|(r<0)),False); v=np.where(hold,0.,np.maximum(v+DT*(ac+ab),0.)); hist.append(v);hist.pop(0)
        vk=v*3.6; g=np.where((g==5)&(vk<33),4,np.where((g==4)&(vk<25),3,np.where((g==3)&(vk<17),2,g))); g=np.where((g==1)&(vk>14.5),2,np.where((g==2)&(vk>p['up2'])&((T-L>40)|(vk>28))&(ab>-.1),3,np.where((g==3)&(vk>33),4,np.where((g==4)&(vk>41),5,g))))
        if gear: g=np.maximum(q['g'][i0+k+1],1)
        V[k+1]=v
        for a_,b_ in(('c98',c98),('en',en),('ab',ab),('D',D),('T',T),('I',I),('g',g),('sp',sp),('am',am),('n',n)): O[a_][k]=b_
    return V,O
H=(1,2,3,5,8)
def windows(q,h,step=.5,key='act'):
    N=int(h/DT); c=np.cumsum(np.r_[0,q[key]]); i=np.arange(50,len(q['t'])-N-2,int(step/DT)); return i[(c[i+N+1]-c[i-25])==N+26]
def score(qs,p,show='',H=H,step=.5,**kw):
    out={}
    for h in H:
        E=[];Z=[];K=[];W=[]
        for q in qs:
            i=windows(q,h,step)
            if not len(i): continue
            N=int(h/DT); V,_=run(q,i,N,p,**kw); tr=q['v'][i+N]; E.append(V[-1]-tr); K.append(q['v'][i]-tr); W.append(np.array([max(q['v'][j]+q['r'][j:j+N].sum()*DT,0) for j in i])-tr)
        f=lambda x:np.sqrt((np.concatenate(x)**2).mean())*3.6; out[h]=(f(E),f(W),f(K),sum(map(len,E)),np.concatenate(E).mean()*3.6,np.percentile(abs(np.concatenate(E)),90)*3.6)
        if show: print('%s %ds: model rms %.2f km/h (bias %+.2f, 90%% within %.2f) | car follows request exactly %.2f | constant speed %.2f | n %d'%(show,h,out[h][0],out[h][4],out[h][5],out[h][1],out[h][2],out[h][3]))
    return out
def get(names,p=P0):
    qs=[]
    for r in names:
        q=prep(load(next(k for k in G if k.startswith(r)))); q['d']=disturbance(q,p); q['name']=r; qs.append(q)
    return qs
FOLD=[['000003f8'],['000003df'],['00000030','00000354','00000355','00000356','00000364'],['000003e0','000003e3','000003ef']]
PARAMS=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'params.json')))
def evaluate():
    qs=[(PARAMS['folds'][f],get([r],PARAMS['folds'][f])[0]) for f,F in enumerate(FOLD) for r in F]
    for h in H:
        E=[];X=[];N=int(h/DT)
        for p,q in qs:
            i=windows(q,h,.5,'act2')
            if len(i): E.append(run(q,i,N,p)[0][-1]-q['v'][i+N]); X.append(np.array([max(q['v'][j]+q['r'][j:j+N].sum()*DT,0) for j in i])-q['v'][i+N])
        e=np.concatenate(E)*3.6;x=np.concatenate(X)*3.6; print('%d s ahead: rms %.2f km/h, median %.2f, 90%% within %.2f | car follows request exactly: rms %.2f | n %d'%(h,np.sqrt((e**2).mean()),np.median(abs(e)),np.percentile(abs(e),90),np.sqrt((x**2).mean()),len(e)))
def step(v0,r1,T=6.,r0=0.):
    """steady at v0 km/h with request r0, then request r1"""
    p=PARAMS['mean']; g=2 if v0<25 else 3 if v0<33 else 4 if v0<41 else 5; v=v0/3.6; nt=IG[g]*v; F=(p['roll']+p['aero']*v*v/1000+r0)/p['effp']; D=40+F*p['M']/(IG[g]*2*np.pi/60)
    q={k:np.full(200,x,float) for k,x in dict(v=v,D=D,T=D,L=40.,n=max(nt*1.02,900),nt=nt,am=r0,sp=r0,a=r0,d=0.,r=r0).items()}; q['g']=np.full(200,g); q['en']=q['ep']=np.zeros(200,bool); q['aon']=np.ones(200,bool)
    n=int(T/DT); V,O=run(q,np.array([100]),n,p,req=np.full(n,r1)); a=np.gradient(V[:,0],DT); a=np.convolve(np.r_[a[:1].repeat(2),a,a[-1:].repeat(2)],np.ones(5)/5,'valid'); return V[:,0]*3.6,a,O
if __name__=='__main__':
    if DATA=='step':
        for v0,r1 in ((50,-.3),(50,-.6),(50,-1.),(50,-2.),(38,-2.),(30,.5),(40,1.)):
            V,a,O=step(v0,r1); f=lambda x:next((k*DT for k in range(len(a)) if a[k]/r1>=x),None); en=np.where(O['en'][:,0]>0)[0]
            print('from %d km/h, request %+.1f: brake call %s s, 50%% of it after %s s, 80%% after %s s; mean over 1st s %+.2f, 2nd s %+.2f, 3rd-4th s %+.2f'%(v0,r1,round(en[0]*DT,2) if len(en) else None,f(.5) and round(f(.5),2),f(.8) and round(f(.8),2),a[:50].mean(),a[50:100].mean(),a[100:200].mean()))
    else: evaluate()
