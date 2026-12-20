"""python3 demo_day.py  -> writes demo/, a SIMULATED trading day that is safe to publish. It reads no market data at all:
prices, sizes and times come from a random number generator with round, hand-picked settings."""
import json, os, random, math
R=random.Random(556); MS=10**6; S=10**9; D="00000000"; HERE=os.path.dirname(os.path.abspath(__file__)); OPEN=34200*S
for f in os.listdir(HERE+"/demo") if os.path.isdir(HERE+"/demo") else []: os.remove(f"{HERE}/demo/{f}")     # start clean
def put(name,var,key,o): os.makedirs(HERE+"/demo",exist_ok=True); open(f"{HERE}/demo/{name}.js","w").write(f"// Simulated. Contains no exchange data.\nwindow.{var}=window.{var}||{{}};window.{var}[{json.dumps(key)}]="+json.dumps(o,separators=(",",":"))+";\n")
tod=lambda n:f"{n//S//3600:02d}:{n//S//60%60:02d}:{n//S%60:02d}.{n%S//MS:03d}"
def clip(off,d,pts):
    """half a second; a jump of `pts` NQ points near 20 ms if d is not 0"""
    ev=[]; nq=20000.; q=500.; ie=500.; tick=.25
    def quote(ch,t,m,step,size): b=math.floor(m/step)*step; return [t,ch,0,round(b,2),R.randint(1,size)*(1 if ch<2 else 20),round(b+step,2),R.randint(1,size)*(1 if ch<2 else 20)]
    st={"0":quote(0,0,nq,.5,6)[3:],"1":quote(1,0,5000.,.25,60)[3:],"2":quote(2,0,q,.02,20)[3:],"3":[[[round(499.99-i*.01,2),R.randint(1,5)*100] for i in range(6)],[[round(500.01+i*.01,2),R.randint(1,5)*100] for i in range(6)]]}
    path=[(0,0.)]; t=0; x=0.
    while t<S//2: t+=int(R.expovariate(1/6e6)); x+=R.choice((-.25,.25)); path.append((t,x))
    if d: path=[p for p in path if p[0]<18*MS]+[(18*MS+i*700_000,path[0][1]+d*pts*(i+1)/4) for i in range(4)]+[(a,v*.4+d*pts*(1+.3*min(1,a/(80*MS)))) for a,v in path if a>=22*MS]
    at=lambda t:next((v for a,v in reversed(path) if a<=t),0.)
    for a,v in path: ev.append(quote(0,a,nq+v,.5,6)); ev.append(quote(1,a+R.randint(1000,90000),5000+v/4,.25,60))
    c1=round(500+d*pts/40,2)
    if d:                                             # the IEX book moves to the new price just after the jump
        for i in range(1,7):
            for g in (1,-1): ev.append([23*MS+i*60_000,3,3,g,round(500-g*i*.01,2),0]); ev.append([24*MS+i*90_000,3,3,g,round(c1-g*i*.01,2),R.randint(1,5)*100])
        ev.append([23*MS,3,3,1,499.99,0]); ev.append([23*MS,3,3,-1,500.01,0])
    t=0
    while t<S//2:
        t+=int(R.expovariate(1/9e5)); c=R.random(); lag=at(t-int(4.3*MS))/40; ev.append(quote(0,t,nq+at(t),.5,6) if c<.45 else quote(2,t,q+lag,.02,20) if c<.9 else (lambda g:[t,3,3,g,round((c1 if t>24*MS else 500)-g*R.randint(1,6)*.01,2),R.randint(1,5)*100])(R.choice((1,-1))))
    hot=[R.gauss(21,2)*MS for _ in range(14)] if d else []
    for t in [R.random()*S/2 for _ in range(26)]+hot:
        t=int(t); s=(d if t in map(int,hot) else R.choice((1,-1))); ev.append([t,0,s,round(nq+at(t)+s*.25,2),R.randint(1,6)])
    for t in [R.random()*S/2 for _ in range(22)]+([R.gauss(23.6,1.2)*MS for _ in range(12)] if d else []):
        t=int(t); s=d if d and 21*MS<t<27*MS else R.choice((1,-1)); ev.append([t,2,2 if R.random()<.2 else s,round(q+at(t-int(4.3*MS))/40+s*.01,2),R.choice((10,50,100,100,200,400))])
    ev=[e for e in sorted(ev,key=lambda e:(e[0],e[2]==0)) if 0<=e[0]<S//2]; return dict(day=D,sym="QQQ",t0=str(off),t0_text=tod(off),off=off,dur=S//2,cut=False,state=st,ev=ev)
scenes=[[str(OPEN),"09:30:00.000","Opening bell"]]; put(f"clip_{D}_{OPEN}","CLIP",str(OPEN),clip(OPEN,0,0)); rows=[]
for i,(h,m) in enumerate(((10,5),(11,20),(12,45),(13,30),(14,40),(15,35))):
    t=(h*3600+m*60+R.randint(0,50))*S+R.randint(0,S-1); d=R.choice((1,-1)); z=R.choice((3,4,5,6)); scenes.append([str(t),tod(t),f"NQ {'up' if d>0 else 'down'} {z} points"]); put(f"clip_{D}_{t}","CLIP",str(t),clip(t-20*MS,d,z)); rows.append([t+int(4.5*MS),15*MS,2*d,0,0 if d>0 else 1,None]); sig=rows
n=390; u=lambda i:1.8-1.3*math.sin(math.pi*i/(n-1)); w=0.; mid=[]
for i in range(n): w+=R.gauss(0,6); mid.append(round(20000+w,2))
z=lambda base,s=.25:[round(base*u(i)*R.uniform(1-s,1+s),3) for i in range(n)]
mn=dict(NQ_msg=[int(v) for v in z(9000)],NASDAQ_msg=[int(v) for v in z(5000)],IEX_msg=[int(v) for v in z(4000)],NQ_mid=mid,NASDAQ_mid=[round(v/40,2) for v in mid],NQ_spr=z(.25),NASDAQ_spr=z(.4))
for k,c in (("NQ",180),("NASDAQ",90000)): mn[k+"_flow"]=[int(c*((mid[i]-mid[i-1] if i else 0)/6+R.gauss(0,1.2))) for i in range(n)]
st=lambda k,**a:dict(messages=sum(mn[k+"_msg"]),**a)
put(f"day_{D}","DAY",D,dict(day=D,sym="QQQ",min=mn,bursts=120,burst_min=[R.choice((0,0,1,0,0,0)) for _ in range(n)],react_ms=4.3,vol=1.0,range=1.5,move=round(100*(mid[-1]/mid[0]-1),2),scenes=scenes,stats=dict(NQ=st("NQ",peak_ms=60,spread_bps=.25,touch=3,per_trade=20),NASDAQ=st("NASDAQ",peak_ms=60,spread_bps=.4,touch=200,per_trade=40),IEX=st("IEX",peak_ms=20,per_trade=400))))
put(f"signals_{D}","SIGNALS",D,dict(quote_shield=dict(syms=["QQQ"],notes=["Price about to rise","Price about to fall"],rows=sorted(sig)))); 
# ---- a simulated day of messages, measured by the same code as real days (xstats.py)
import numpy as np, xstats
G=np.random.default_rng(556); LO,HI=OPEN,OPEN+23400*S; N=600_000
def times(n): g=np.exp(G.normal(0,2.2,n)); t=np.cumsum(g); return (LO-30*S+t/t[-1]*(HI-LO+29*S)).astype(np.int64)
BT=np.sort(G.integers(LO+60*S,HI-60*S,120)); BD=G.choice((-1,1),120); near=lambda k:(BT[:,None]+G.integers(-20*MS,130*MS,(120,k))).ravel()
tn=np.sort(np.r_[times(N),near(700)]); N=len(tn); chg=G.random(N)<.3; stp=np.where(chg,G.choice((-.25,.25),N),0.)
bid_n=20000+np.cumsum(stp)*.5; jump=np.zeros(N)
for a,d in zip(BT,BD): jump+=d*3.*np.clip((tn-a)/(2*MS),0,1)
bid_n=np.round((bid_n+jump)*4)/4; nx=np.sign(np.r_[bid_n[1:]-bid_n[:-1],0]); w_=np.clip(.5+.12*nx+G.normal(0,.18,N),.05,.95); tot=G.integers(4,16,N); bz=np.maximum(1,np.round(w_*tot)); qn=np.column_stack([bid_n,bz,bid_n+G.choice((.25,.5,.75),N,p=(.2,.6,.2)),np.maximum(1,tot-bz)])
tq=np.sort(np.r_[times(N//2),near(500)]); m=len(tq); bq=np.round((bid_n[np.maximum(np.searchsorted(tn,tq-G.normal(4.6*MS,.5*MS,m).astype(np.int64))-1,0)]/40)*100)/100; nx=np.sign(np.r_[bq[1:]-bq[:-1],0]); w_=np.clip(.5+.12*nx+G.normal(0,.2,m),.03,.97); tot=G.integers(4,30,m)*20; bz=np.maximum(20,np.round(w_*tot)); qq=np.column_stack([bq,bz,bq+G.choice((.01,.02,.03),m,p=(.3,.5,.2)),np.maximum(20,tot-bz)])
x=xstats.xray(D,dict(NQ=(tn,xstats.book(tn,qn)),NASDAQ=(tq,xstats.book(tq,qq)),IEX=(times(N//3),None)),[(int(a+1.7*MS),int(d),3.) for a,d in zip(BT,BD)],LO,HI); put(f"xray_{D}","XRAY",D,json.loads(json.dumps(x)))
print("demo/ written:",len(os.listdir(HERE+"/demo")),"files")
