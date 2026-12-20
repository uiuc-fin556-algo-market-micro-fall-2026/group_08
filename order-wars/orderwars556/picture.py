"""python3 picture.py [days]   -> data for the Big Picture and Close-up screens. No days = every day that is missing (Big Picture files are rebuilt together, because levels come from earlier days).
Support and resistance levels, patterns found message by message, and one-second frames of QQQ: IEX's order book with Nasdaq's trades. Levels never use later prices."""
import sys, time, glob; from engine import *
ICE=3; ICE_MIN=dict(NASDAQ=1000,NQ=20); HIDE_MIN=2000; SWEEP_GAP=100*US; SWEEP_MIN=4; GHOST_LIFE=2*S; GHOST_X=5; GHOST_MIN=1000
def icebergs(tq,q,tt,tr,least):
    """One price stays best while far more trades there than it ever showed: ICE times the largest displayed size, and at least `least`.
    Looks like an order that keeps refilling. The data cannot tell one refilling order from many traders."""
    o=[]; k=np.searchsorted(tq,tt,"left")-1
    for d,pc,sc in ((1,2,3),(-1,0,1)):                               # buyers lifting the ask, sellers hitting the bid
        p=q[:,pc]; e=np.cumsum(np.r_[True,p[1:]!=p[:-1]])-1; a=np.flatnonzero(np.r_[True,e[1:]!=e[:-1]]); M=np.maximum.reduceat(q[:,sc],a)
        j=np.flatnonzero((k>=0)&(tr[:,0]==d)); j=j[np.abs(tr[j,1]-p[k[j]])<1e-6]; ep=e[k[j]]; v=np.cumsum(tr[j,2]); st=np.flatnonzero(np.r_[True,ep[1:]!=ep[:-1]]) if len(ep) else np.zeros(0,int)
        if not len(st): continue
        tot=np.add.reduceat(tr[j,2],st); n=np.diff(np.r_[st,len(ep)]); m=M[ep[st]]; hit=np.flatnonzero((tot>=ICE*m)&(tot>=least)&(n>=5)&(m>0)&(p[a[ep[st]]]>0))
        for h in hit: z=j[st[h]+n[h]-1]; o.append([int(tt[z]),"ice",-d,float(p[a[ep[st[h]]]]),int(tot[h]),int(m[h]),int(tt[z]-tt[j[st[h]]])])
    return o                                                        # time, kind, side that is refilling (1 buyers), price, traded, most shown, length
def hidden(tt,tr):
    """Trades against orders that were never displayed: at least HIDE_MIN shares at one price, each within 10 ms of the last"""
    j=np.flatnonzero(tr[:,0]==2); t,r=tt[j],tr[j]
    if not len(t): return []
    a=np.flatnonzero(np.r_[True,(np.diff(t)>10*MS)|(r[1:,1]!=r[:-1,1])]); v=np.add.reduceat(r[:,2],a); last=np.r_[a[1:],len(t)]-1
    return [[int(t[a[i]]),"hidden",0,float(r[a[i],1]),int(v[i]),0,int(t[last[i]]-t[a[i]])] for i in np.flatnonzero(v>=HIDE_MIN)]
def sweeps(tt,tr):
    """Trades on one side, each within 100 microseconds of the last, that take at least SWEEP_MIN different prices."""
    j=np.flatnonzero(np.abs(tr[:,0])==1); t,r=tt[j],tr[j]
    if not len(t): return []
    g=np.cumsum(np.r_[True,(np.diff(t)>SWEEP_GAP)|(r[1:,0]!=r[:-1,0])])-1; a=np.flatnonzero(np.r_[True,g[1:]!=g[:-1]]); new=np.r_[True,(r[1:,1]!=r[:-1,1])|(g[1:]!=g[:-1])]; n=np.add.reduceat(new.astype(int),a); v=np.add.reduceat(r[:,2],a); hi,lo=np.maximum.reduceat(r[:,1],a),np.minimum.reduceat(r[:,1],a); last=np.r_[a[1:],len(t)]-1
    return [[int(t[a[i]]),"sweep",int(r[a[i],0]),float(hi[i] if r[a[i],0]>0 else lo[i]),int(v[i]),len(set(r[a[i]:last[i]+1,1].tolist())),int(t[last[i]]-t[a[i]])] for i in np.flatnonzero(n>=SWEEP_MIN) if len(set(r[a[i]:last[i]+1,1].tolist()))>=SWEEP_MIN]
def ghosts(ti,iv,tx,xv,mid,typ):
    """A large IEX level near the price that appears and is gone within two seconds, with no IEX trade at that price."""
    o=[]
    if not len(ti): return o
    key=np.round(iv[:,1]*100).astype(np.int64)*2+(iv[:,0]>0); s=np.lexsort((np.arange(len(ti)),key)); k,t,z=key[s],ti[s],iv[s,2]; big=z>=max(GHOST_MIN,GHOST_X*typ)
    for i in np.flatnonzero(big[:-1]&(k[1:]==k[:-1])&(z[1:]<=.2*z[:-1])):
        b=i
        while b>0 and k[b-1]==k[i] and big[b-1]: b-=1
        p=(k[i]>>1)/100; m=mid(t[i+1])
        if t[i+1]-t[b]>GHOST_LIFE or not abs(p/m-1)<.0005: continue
        x=np.searchsorted(tx,[t[b],t[i+1]+MS]); 
        if (np.abs(xv[x[0]:x[1],0]-p)<1e-6).any(): continue
        o.append([int(t[i+1]),"ghost",1 if k[i]&1 else -1,float(p),int(z[i]),int(typ),int(t[i+1]-t[b])])
    return o
def top_levels(ti,iv,G,side,mid,n=5):
    """IEX at each grid time: the n best levels [cents, shares], all size within 1%, and the largest level 2 cents to half a percent away [cents, shares]"""
    w=iv[:,0]==side; t,p,z=ti[w],np.round(iv[w,1]*100).astype(np.int64),iv[w,2]; P,Q=np.zeros((len(G),n),np.int64),np.zeros((len(G),n),np.int64); tot=np.zeros(len(G),np.int64); far=np.zeros((len(G),2),np.int64); c=np.round(mid*100).astype(np.int64)
    a,b=int(c.min()*.99)-1,int(c.max()*1.01)+1; k=(p>=a)&(p<=b); t,p,z=t[k],p[k],z[k]
    if not len(t): return P,Q,tot,far
    s=np.lexsort((np.arange(len(t)),p)); t,p,z=t[s],p[s],z[s]; A=np.zeros((b-a+1,len(G)),np.int32); st=np.flatnonzero(np.r_[True,p[1:]!=p[:-1]])
    for i,e in zip(st,np.r_[st[1:],len(p)]): x=np.searchsorted(t[i:e],G,"right")-1; A[p[i]-a]=np.where(x>=0,z[i:e][np.maximum(x,0)],0)
    A=A.T.copy()
    for j in range(len(G)):
        r=A[j]; g=np.flatnonzero(r[max(0,int(c[j]*.99)-a):int(c[j]*1.01)-a+1])+max(0,int(c[j]*.99)-a); g=g[g<=c[j]-a+30] if side>0 else g[g>=c[j]-a-30]
        if not len(g): continue
        tot[j]=r[g].sum(); h=(g[::-1] if side>0 else g)[:n]; P[j,:len(h)]=h+a; Q[j,:len(h)]=r[h]; d=np.abs(g+a-c[j]); f=g[(d>=2)&(d<=c[j]*.005)]
        if len(f): u=f[r[f].argmax()]; far[j]=(u+a,r[u])
    return P,Q,tot,far
def levels(G,mid,step):
    """Turning points and the opening range, each with the first moment it could be known"""
    n=len(G); per=int(60*S//step); lv=[["Open",mid[0],0],["First 30 min high",mid[:30*per].max(),30*per],["First 30 min low",mid[:30*per].min(),30*per]]; w=10*per; m=mid[::per]; W=10
    for i in range(W,len(m)-W):                                      # a turning point counts only after 10 more minutes confirm it
        s=m[i-W:i+W+1]
        for hi,name in ((True,"down"),(False,"up")):
            if (int(s.argmax()) if hi else int(s.argmin()))!=W: continue
            if (m[i]-s.min() if hi else s.max()-m[i])<.0015*m[i]: continue
            z=mid[max(0,(i-1)*per):(i+1)*per]; lv.append([f"Turned {name} {hms(int(G[i*per]),0)[:5]}",z.max() if hi else z.min(),(i+W+1)*per])
    return lv
def patterns(lo,hi,Q,I,N,typ,G,mid):
    """every pattern of the day: [ns after the open, kind, side (1 buyers, -1 sellers), price, size, shown or prices taken, length ns, venue]"""
    tq,q,tt,tr=Q; ti,iv,tx,xv=I; k=(tq>=lo)&(tq<hi); r=(tt>=lo)&(tt<hi); tt,tr=tt[r],tr[r]; z=(ti>=lo)&(ti<hi); at=lambda t:mid[min(len(G)-1,max(0,int((t-lo)//S)-1))]
    ev=[e+["Nasdaq"] for e in icebergs(tq[k],q[k],tt,tr,ICE_MIN["NASDAQ"])+sweeps(tt,tr)+hidden(tt,tr)]+[e+["IEX"] for e in ghosts(ti[z],iv[z],tx,xv,at,typ)]
    f=np.minimum((tt-lo)//(5*S),4679).astype(int); sg=np.bincount(f,minlength=4680,weights=tr[:,2]*np.where(np.abs(tr[:,0])==1,tr[:,0],0)); c=np.cumsum(np.r_[0,sg]); s6=c[6:]-c[:-6]; m5=mid[4::5]; last=-99     # absorption: 30 one-sided seconds that do not move the price
    for i in range(174,len(s6)):
        j=i+5
        if j-last>=12 and abs(s6[i])>=np.quantile(np.abs(s6[max(0,i-720):i]),.97) and np.sign(s6[i])*(m5[j]-m5[j-6])<=0: ev.append([int(lo+(j+1)*5*S),"absorb",-int(np.sign(s6[i])),float(m5[j]),int(abs(s6[i])),0,30*S,"Nasdaq"]); last=j
    if N: a,b,c_,d_=N; g=(b[:,0]>0)&(b[:,2]>b[:,0])&(a>=lo)&(a<hi); r=(c_>=lo)&(c_<hi); ev+=[e+["NQ"] for e in icebergs(a[g],b[g],c_[r],d_[r],ICE_MIN["NQ"])+sweeps(c_[r],d_[r])]
    return sorted(([e[0]-lo]+e[1:3]+[round(e[3],3)]+e[4:] for e in ev),key=lambda e:e[0])
def count(ev):
    o={}
    for e in ev: o[e[7]+" "+e[1]]=o.get(e[7]+" "+e[1],0)+1
    return o
def largest(ev,n=60):
    """the n largest of each kind and venue, in time order"""
    o=[]
    for key in count(ev): o+=sorted([e for e in ev if e[7]+" "+e[1]==key],key=lambda e:-(e[4]/max(1,e[5]) if e[1]=="ice" else e[4]))[:n]
    return sorted(o,key=lambda e:e[0])
def frames(lo,hi,Q,I,step=S):
    """one-second frames: last Nasdaq trade, Nasdaq volume so far, five IEX levels a side, size within 1%, largest far order"""
    tq,q,tt,tr=Q; G=np.arange(lo+step,hi+1,step); k=(q[:,0]>0)&(q[:,2]>q[:,0]); tq,q=tq[k],q[k]; x=np.maximum(np.searchsorted(tq,G-1,"right")-1,0); mid=(q[x,0]+q[x,2])/2; r=tt>=lo; tt,tr=tt[r],tr[r]; y=np.searchsorted(tt,G-1,"right")-1; ltp=np.where(y>=0,tr[np.maximum(y,0),1],mid) if len(tt) else mid; cum=np.cumsum(tr[:,2]); vol=np.where(y>=0,cum[np.maximum(y,0)],0).astype(np.int64)
    return G,mid,ltp,vol,top_levels(I[0],I[1],G,1,mid),top_levels(I[0],I[1],G,-1,mid)
def split(t,r): q=r[:,1]==0; z=r[~q]; return t[q],r[q,2:6],t[~q],np.column_stack([z[:,1],z[:,2],z[:,3]])
def pack(o):
    """numbers as differences from the row before, which keeps the files small"""
    d=lambda a:[int(a[0])]+np.diff(a).astype(int).tolist(); G,mid,ltp,vol,B,A=o; sd=lambda X:dict(best=d(X[0][:,0]),gap=[np.where(X[0][:,i]>0,np.abs(X[0][:,i]-X[0][:,i-1]),0).astype(int).tolist() for i in range(1,5)],size=[X[1][:,i].tolist() for i in range(5)],near=(X[2]//100).tolist(),wall=X[3][::5].tolist())
    return dict(t0=int(G[0]//S),n=len(G),ltp=d(np.round(ltp*100).astype(np.int64)),vol=d(vol),b=sd(B),a=sd(A))
def front(lo,hi,tq,q,tt,tr,step=250*MS):
    """Arena 2: Nasdaq's best bid and ask four times a second, and the shares bought, sold and traded against hidden orders in between"""
    G=np.arange(lo+step,hi+1,step); k=(q[:,0]>0)&(q[:,2]>q[:,0]); tq,q=tq[k],q[k]; x=np.maximum(np.searchsorted(tq,G-1,"right")-1,0); b=np.round(q[x,0]*100).astype(np.int64); r=(tt>=lo)&(tt<hi); i=((tt[r]-lo)//step).astype(int); v=tr[r]; n=lambda s:np.bincount(i[v[:,0]==s],weights=v[v[:,0]==s,2],minlength=len(G)).astype(np.int64).tolist()
    return dict(t0=lo/S,step=step/S,n=len(G),bid=[int(b[0])]+np.diff(b).tolist(),gap=(np.round(q[x,2]*100).astype(np.int64)-b).tolist(),bs=q[x,1].astype(np.int64).tolist(),az=q[x,3].astype(np.int64).tolist(),buy=n(1),sell=n(-1),hid=n(2))
def front_day(day,sym="QQQ"):
    lo,hi=ns(day,"09:30:00"),ns(day,"16:00:00"); t,r=messages(day,lo-60*S,hi,sym,("NASDAQ",)); js(f"front_{day}","FRONT",f"{day[:4]}-{day[4:6]}-{day[6:]}",front(lo,hi,*split(t,r))); return day
def load_day(day,sym="QQQ"):
    lo,hi=ns(day,"09:30:00"),ns(day,"16:00:00"); t,r=messages(day,lo-60*S,hi,sym,("NASDAQ",)); Q=split(t,r); t,r=messages(day,ns(day,"08:00:00"),hi,sym,("IEX",)); k=r[:,1]==3; I=(t[k],r[k,2:5],t[~k],r[~k,2:4]); t,r=messages(day,lo-60*S,hi,sym,("NQ",)); return lo,hi,Q,I,split(t,r) if len(t) else None
def scenes(ev,lo,n=4):
    """the clearest example of each pattern, saved as one-second clips for the Close-up"""
    o=[]; nice=dict(ice="Iceberg-like refill",sweep="Sweep",ghost="Vanishing wall",hidden="Large hidden order",absorb="Absorption"); rank=lambda e:-(min(e[4]/max(1,e[5]),30)*e[4]**.5/(1+e[6]/S) if e[1]=="ice" else e[4])
    for v,k in (("NQ","ice"),("Nasdaq","hidden"),("Nasdaq","sweep"),("IEX","ghost"),("Nasdaq","ice"),("NQ","sweep")):
        l=sorted([e for e in ev if e[7]==v and e[1]==k and e[6]<.8*S],key=rank)
        if l: e=l[0]; a=lo+e[0]-int(min(.8*S,e[6]+.1*S)); o.append([str(a),hms(a),f"{nice[k]}, {v}"])
    return sorted(o[:n])
def one(day,out):
    """the slow part of one day: frames and patterns -> a working file, and the Close-up's list and clips"""
    t0=time.time(); lo,hi,Q,I,N=load_day(day); f=frames(lo,hi,Q,I); z=np.r_[f[4][1].ravel(),f[5][1].ravel()]; typ=float(np.median(z[z>0])) if (z>0).any() else 100.; ev=patterns(lo,hi,Q,I,N,typ,f[0],f[1]); big=largest(ev); sc=scenes(ev,lo)
    for a,_,_ in sc: js(f"clip_{day}_{a}","CLIP",a,window(day,int(a),S))
    js(f"pic_{day}","PIC",day,clean(dict(day=day,count=count(ev),typ=round(typ),events=big,scenes=sc))); json.dump(clean(dict(frames=pack(f),events=big,typ=typ,levels=[[a,round(float(p),2),int(f[0][min(i,len(f[0])-1)]//S)] for a,p,i in levels(f[0],f[1],S)])),open(f"{out}/{day}.json","w")); print(day,count(ev),[x[2] for x in sc],f"{time.time()-t0:.0f} s",flush=True)
def manifest(): d=sorted(os.path.basename(f)[4:12] for f in glob.glob(HERE+"/data/pic_*.js")); open(HERE+"/data/picdays.js","w").write("window.PICDAYS="+json.dumps(d)+";\n"); return d
if __name__=="__main__":
    import bigpicture_files as BF
    BF.main(sys.argv[1:])
