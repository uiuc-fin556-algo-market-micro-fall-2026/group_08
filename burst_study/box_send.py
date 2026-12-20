#!/usr/bin/env python3
"""box_send.py - upload finished days to one Box folder. Upload only.

  python3 box_send.py login                                  one time: approve the app in the browser
  python3 box_send.py login-paste                            same, with a browser on another computer
  python3 box_send.py test                                   upload one empty text file
  python3 box_send.py check                                  show what would be uploaded, send nothing
  python3 box_send.py send --days 20250303                   upload chosen days
  python3 box_send.py send --from 2025-03-03 --to 2025-03-07

box_results/<day>/ goes to <Box folder>/<day>/. It never deletes, moves, renames or overwrites anything on Box:
same file already there -> skipped; same name but different content -> reported and left alone.
Uses its own Box app: BOX_CLIENT_ID and BOX_CLIENT_SECRET in burst/.env.upload (never in chat or git).
The app needs the redirect URI http://localhost:8765/callback"""
import argparse, datetime as dt, glob, hashlib, http.server, json, os, re, secrets, sys, time, urllib.parse, webbrowser

import box_pipeline as p, worklog

bu = p.bu
bu.ENV_FILE = os.path.join(p.HERE, ".env.upload")       # separate login: not the download app's .env
FOLDER = "448977465034"
REDIRECT = "http://localhost:8765/callback"             # must be exactly the Redirect URI set in the Box app


class UploadOnly(bu.Box):
    """Refuses every Box request except: look, create a folder, upload a NEW file."""
    def req(self, method, url, **kw):
        new = {("POST", f"{bu.API}/folders"), ("POST", f"{bu.UPLOAD}/files/content"), ("POST", f"{bu.UPLOAD}/files/upload_sessions")}
        part = re.fullmatch(re.escape(bu.UPLOAD) + r"/files/upload_sessions/\w+(/commit)?", url) and method in ("PUT", "POST")   # parts of a new big file
        if method != "GET" and (method, url) not in new and not part:
            raise RuntimeError(f"blocked: {method} is not allowed by box_send.py")
        return super().req(method, url, **kw)


def sha1(path):
    with open(path, "rb") as f: return hashlib.sha1(f.read()).hexdigest()


def send_day(box, day, there, dry):
    files = sorted(glob.glob(f"{p.OUT}/{day}/*_{day}.csv")); bad = 0
    hit = there.get(day); has = {i["name"]: i for i in p.items(box, hit["id"])} if hit else {}
    fid = hit["id"] if hit else None
    for f in files:
        n = os.path.basename(f); h = sha1(f); size = os.path.getsize(f)
        if n in has:
            same = has[n].get("sha1") == h; bad += not same
            print(f"  {day}/{n}: " + ("already on Box" if same else "DIFFERENT file with this name on Box, left alone")); continue
        if dry: print(f"  {day}/{n}: would upload {bu.human(size)}"); continue
        if fid is None:
            r = box.req("POST", f"{bu.API}/folders", json={"name": day, "parent": {"id": FOLDER}}); bu.check(r, "create day folder"); fid = r.json()["id"]
        if size > bu.SIMPLE_MAX: e = box.chunked_upload(f, n, fid, None)      # over 50 MB: sent in parts
        else:
            with open(f, "rb") as fh: data = fh.read()
            r = box.req("POST", f"{bu.UPLOAD}/files/content", files=[("attributes", (None, json.dumps({"name": n, "parent": {"id": fid}}))), ("file", (n, data))])
            bu.check(r, "upload"); e = r.json()["entries"][0]
        ok = e["sha1"] == h and int(e["size"]) == size; bad += not ok
        m = f"{day}/{n}: " + (f"uploaded {bu.human(size)}, size and SHA-1 ok" if ok else "UPLOADED BUT CHECK FAILED"); print("  " + m); worklog.note("    Box upload " + m)
    return bad


def auth_link():
    env = bu.read_env(); state = secrets.token_urlsafe(16)
    if not (env.get("BOX_CLIENT_ID") and env.get("BOX_CLIENT_SECRET")): sys.exit(f"fill in {bu.ENV_FILE} first")
    return bu.AUTH_URL + "?" + urllib.parse.urlencode({"response_type": "code", "client_id": env["BOX_CLIENT_ID"], "redirect_uri": REDIRECT, "state": state}), state


def finish(address, state):
    """Turn the address Box redirected to into a saved login."""
    a = urllib.parse.parse_qs(urllib.parse.urlparse(address).query); env = bu.read_env()
    if "code" not in a: return "no code in that address: " + a.get("error_description", a.get("error", ["copy the full address"]))[0]
    if a.get("state", [""])[0] != state: return "that address is from an older link: use the newest link"
    r = bu.requests.post(bu.TOKEN_URL, timeout=60, data={"grant_type": "authorization_code", "code": a["code"][0], "redirect_uri": REDIRECT,
                                                         "client_id": env["BOX_CLIENT_ID"], "client_secret": env["BOX_CLIENT_SECRET"]})
    if r.status_code != 200: return f"login failed: {r.json().get('error_description', r.status_code)}"
    bu.save_tokens(r.json()); return None


def login(minutes=20):
    """Browser on THIS machine: opens it and waits for Box to come back."""
    url, state = auth_link(); got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if urllib.parse.urlparse(self.path).path != "/callback": self.send_error(404); return
            got["err"] = finish(self.path, state); got["done"] = got["err"] is None
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers()
            self.wfile.write(("Box login saved. You can close this tab." if got["done"] else got["err"]).encode())
        def log_message(self, *x): pass

    srv = http.server.HTTPServer(("127.0.0.1", 8765), H); srv.timeout = 5; end = time.time() + 60 * minutes
    print(f"Opening Firefox on this machine (waiting {minutes} min). If it does not open, use this link here:\n\n  {url}\n", flush=True)
    try: webbrowser.open(url)
    except Exception: pass
    while time.time() < end and not got.get("done"):
        srv.handle_request()
        if got.get("err"): print(got.pop("err"), flush=True)
    srv.server_close()
    if not got.get("done"): sys.exit("login timed out")
    print("login saved")


def login_paste():
    """Browser on ANOTHER computer: approve there, then paste the address of the page that fails to load."""
    url, state = auth_link()
    print("1. Open this link in a browser on any computer and click Grant access:\n\n  " + url)
    print("\n2. The next page will say it cannot connect to localhost. That is expected.\n"
          "3. Copy the WHOLE address of that page from the address bar and paste it here. Be quick: it expires in about 30 seconds.\n")
    err = finish(input("Address: ").strip(), state)
    if err: sys.exit(err)
    print("login saved")


def send_test(box):
    """Upload one new empty text file to the results folder."""
    n = f"box_test_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
    r = box.req("POST", f"{bu.UPLOAD}/files/content", files=[("attributes", (None, json.dumps({"name": n, "parent": {"id": FOLDER}}))), ("file", (n, b""))])
    bu.check(r, "upload"); e = r.json()["entries"][0]; m = f"test file {e['name']} uploaded ({e['size']} bytes)"; print(m); worklog.note("    Box " + m)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["login", "login-paste", "test", "check", "send"]); ap.add_argument("--days", type=lambda x: [p.parse_day(d) for d in x.split(",") if d])
    ap.add_argument("--from", dest="start", type=p.parse_day); ap.add_argument("--to", dest="end", type=p.parse_day)
    a = ap.parse_args(); asked = p.pick_days(a); worklog.note()
    if a.cmd == "login": return login()
    if a.cmd == "login-paste": return login_paste()
    if a.cmd == "test": return send_test(UploadOnly())
    if a.cmd == "send" and asked is None: sys.exit("say which days: --days or --from/--to")
    done = sorted(d for d in os.listdir(p.OUT) if re.fullmatch(r"\d{8}", d)); days = [d for d in done if asked is None or d in asked]
    if not days: sys.exit("no finished days in that range")
    box = UploadOnly(); r = box.req("GET", f"{bu.API}/folders/{FOLDER}", params={"fields": "name"}); bu.check(r, "open Box folder")
    print(f"Box folder: {r.json()['name']}"); there = {i["name"]: i for i in p.items(box, FOLDER) if i["type"] == "folder"}
    bad = sum(send_day(box, d, there, a.cmd == "check") for d in days)
    print(f"{len(days)} days, {bad} problems"); sys.exit(bool(bad))


if __name__ == "__main__": main()
