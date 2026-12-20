"""python3 build.py 20250407 20250410 ...   -> day summary plus a one-second clip of each big moment, so the page also opens without the server."""
import sys, time, glob, os, json; from engine import *
def manifest():
    d=sorted(os.path.basename(f)[4:12] for f in glob.glob(HERE+"/data/day_*.js")); open(HERE+"/data/days.js","w").write("window.DAYS="+json.dumps(d)+";\n"); return d
if __name__=="__main__":
    for day in sys.argv[1:]:
        t=time.time()
        if not has("nasdaq",day): print(day,"has no Nasdaq file; skipped"); continue
        o=clean(day_summary(day)); sc=[[str(ns(day,"09:30:00")),"09:30:00.000","Opening bell"]]+o["scenes"]; o["scenes"]=sc; size=js(f"day_{day}","DAY",day,o)
        for a,_,_ in sc: size+=js(f"clip_{day}_{a}","CLIP",a,window(day,int(a)-(20*MS if a!=sc[0][0] else 0),S//2))
        print(day,f"vol {o['vol']:.2f}% bursts {o.get('bursts')} react {o.get('react_ms')} scenes {len(sc)} {size/1e6:.1f} MB {time.time()-t:.0f} s",flush=True)
    print("days ready:",manifest())
