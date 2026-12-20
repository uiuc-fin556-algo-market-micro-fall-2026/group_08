"""python3 serve.py   -> opens the game at http://localhost:8556 with every day and every moment available."""
import json, sys, threading, urllib.parse as U, webbrowser; from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from engine import *; from config import PORT; import run_strategy
LOCK=threading.Lock()
class H(SimpleHTTPRequestHandler):
    def __init__(s,*a,**k): super().__init__(*a,directory=HERE,**k)
    def log_message(s,*a): pass
    def end_headers(s): s.send_header("Cache-Control","no-store"); super().end_headers()
    def do_GET(s):
        u=U.urlparse(s.path); q={k:v[0] for k,v in U.parse_qs(u.query).items()}
        if not u.path.startswith("/api/"): return super().do_GET()
        try:
            day=q.get("day",""); 
            if u.path!="/api/days" and not(re.fullmatch(r"\d{8}",day) and has("nasdaq",day)): raise ValueError("No Nasdaq file for that day")
            with LOCK:
                if u.path=="/api/days": o=[dict(day=d,cme=has("cme_quotes",d),iex=has("iex_levels",d)) for d in all_days()]
                elif u.path=="/api/day": f=f"{HERE}/data/day_{day}.js"; o=make(day) if not os.path.exists(f) else json.loads((x:=open(f).read())[x.index("]=")+2:-2])
                elif u.path=="/api/symbols": x=ns(day,"10:00"); o=sorted(set(rd("nasdaq",day,["symbol"],(T>=x)&(T<x+60*S))["symbol"].to_pylist()))
                elif u.path=="/api/corr": import corr; o=clean(corr.corr_day(day)); js(f"corr_{day}","CORR",day,o); corr.manifest()
                elif u.path=="/api/xray": import xray; o=xray.xray_day(day); js(f"xray_{day}","XRAY",day,o); xray.manifest()
                elif u.path=="/api/window":
                    sym=q.get("sym","QQQ"); t=int(q["ns"]) if "ns" in q else ns(day,q["at"]); dur=min(5*S,max(MS,int(float(q.get("ms","500"))*MS)))
                    if not re.fullmatch(r"[A-Z]{1,5}",sym): raise ValueError("Unknown symbol")
                    o=window(day,t,dur,sym)
                elif u.path=="/api/signals": run_strategy.publish(day); x=open(f"{HERE}/data/signals_{day}.js").read(); o=json.loads(x[x.index("]=")+2:-2])
                else: raise ValueError("Unknown request")
            b=json.dumps(clean(o),separators=(",",":")).encode(); s.send_response(200)
        except Exception as e: b=json.dumps(dict(error=str(e))).encode(); s.send_response(400)
        s.send_header("Content-Type","application/json"); s.send_header("Content-Length",str(len(b))); s.end_headers(); s.wfile.write(b)
def make(day):
    o=clean(day_summary(day)); o["scenes"]=[[str(ns(day,"09:30:00")),"09:30:00.000","Opening bell"]]+o["scenes"]; js(f"day_{day}","DAY",day,o); import build; build.manifest(); return o
if __name__=="__main__":
    sv=ThreadingHTTPServer(("127.0.0.1",PORT),H); print(f"Order Wars 556: http://localhost:{PORT}   (Ctrl+C to stop)",flush=True)
    if "--no-open" not in sys.argv: webbrowser.open(f"http://localhost:{PORT}")
    sv.serve_forever()
