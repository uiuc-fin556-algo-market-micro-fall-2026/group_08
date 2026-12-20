#!/usr/bin/env python3
"""box_upload.py - upload files to an Illinois Box folder (uofi.app.box.com) through the Box API.

  python3 box_upload.py put FILE [FILE ...] [--folder 448525405484]   upload (same name already there -> new version)
  python3 box_upload.py ls [--folder ID]                               list the folder (names + sizes)
  python3 box_upload.py whoami                                         check the login works

  python3 box_upload.py login                                          one-time browser login (self-renewing)
  python3 box_upload.py refresh                                        renew the token now (optional, e.g. cron)

Login lives in the .env file in this folder (git-ignored):
  BOX_CLIENT_ID=...  BOX_CLIENT_SECRET=...      from the Box app's App Details -> Credentials
  BOX_TOKEN, BOX_TOKEN_EXPIRES, BOX_REFRESH_TOKEN  written by 'login' and kept fresh automatically
Every command renews the 60-min token when it is within 5 min of expiry (or Box says 401). The refresh token lasts
60 days and is replaced on every renewal. Only BOX_TOKEN in .env (a developer token) also works, without renewal.
No usable token -> the script stops with an error.

Files <= 50 MB go up in one request; bigger ones use Box chunked upload (SHA-1 checked per part and for the whole
file). After every upload the size on Box is compared with the local size. Exit code is non-zero if any file failed.
"""
import argparse
try: import fcntl
except ImportError: fcntl = None      # Windows
import http.server
import secrets
import urllib.parse
import base64
import hashlib
import json
import os
import sys
import time

import requests

API = "https://api.box.com/2.0"
UPLOAD = "https://upload.box.com/api/2.0"
DEFAULT_FOLDER = "448525405484"
ENV_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
SIMPLE_MAX = 50 * 1024 * 1024
TOKEN_URL = "https://api.box.com/oauth2/token"
AUTH_URL = "https://account.box.com/api/oauth2/authorize"
LOGIN_PORT = 8765                     # the Box app needs redirect URI http://localhost:8765


def read_env():
    env = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def update_env(new):
    """Set keys in .env, keeping other lines; atomic write, mode 600."""
    lines, done = [], set()
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                k = line.partition("=")[0].strip()
                if k in new:
                    line = f"{k}={new[k]}\n"
                    done.add(k)
                lines.append(line if line.endswith("\n") else line + "\n")
    lines += [f"{k}={v}\n" for k, v in new.items() if k not in done]
    tmp = ENV_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.writelines(lines)
    os.replace(tmp, ENV_FILE)


def save_tokens(tok):
    update_env({"BOX_TOKEN": tok["access_token"], "BOX_REFRESH_TOKEN": tok["refresh_token"],
                "BOX_TOKEN_EXPIRES": str(int(time.time()) + int(tok.get("expires_in", 3600)))})


def refresh_token(force=False):
    """Renew the access token with the refresh token. Locked so two jobs never spend the same refresh token."""
    with open(ENV_FILE + ".lock", "w") as lk:
        if fcntl: fcntl.flock(lk, fcntl.LOCK_EX)
        env = read_env()                              # re-read: another job may have just renewed
        if not force and env.get("BOX_TOKEN") and time.time() < float(env.get("BOX_TOKEN_EXPIRES", 0)) - 300:
            return env["BOX_TOKEN"]
        r = requests.post(TOKEN_URL, timeout=60, data={
            "grant_type": "refresh_token", "refresh_token": env["BOX_REFRESH_TOKEN"],
            "client_id": env["BOX_CLIENT_ID"], "client_secret": env["BOX_CLIENT_SECRET"]})
        if r.status_code != 200:
            sys.exit(f"error: token renewal failed (HTTP {r.status_code}); run: python3 {sys.argv[0]} login")
        save_tokens(r.json())
        return r.json()["access_token"]


def can_refresh(env):
    return all(env.get(k) for k in ("BOX_CLIENT_ID", "BOX_CLIENT_SECRET", "BOX_REFRESH_TOKEN"))


def load_token():
    env = read_env()
    if can_refresh(env):
        return refresh_token()                        # returns the current token if it is still fresh
    if env.get("BOX_TOKEN"):
        return env["BOX_TOKEN"]
    if env.get("BOX_CLIENT_ID"):
        sys.exit(f"error: no Box token yet; run: python3 {sys.argv[0]} login")
    sys.exit(f"error: no Box login in {ENV_FILE} (need BOX_CLIENT_ID + BOX_CLIENT_SECRET, then 'login')")


def cmd_login():
    env = read_env()
    if not (env.get("BOX_CLIENT_ID") and env.get("BOX_CLIENT_SECRET")):
        sys.exit(f"error: put BOX_CLIENT_ID and BOX_CLIENT_SECRET in {ENV_FILE} first")
    redirect = f"http://localhost:{LOGIN_PORT}"
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({"response_type": "code", "client_id": env["BOX_CLIENT_ID"],
                                                   "redirect_uri": redirect, "state": state})
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            ok = q.get("state", [""])[0] == state and "code" in q
            if ok:
                got["code"] = q["code"][0]
            else:
                got["error"] = q.get("error_description", q.get("error", ["bad state or no code"]))[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Box login received. You can close this tab." if ok else b"Box login failed.")

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", LOGIN_PORT), H)
    srv.timeout = 300
    print("Open this link in a browser on this computer and click 'Grant access to Box' (waiting 5 min):\n")
    print("  " + url + "\n", flush=True)
    srv.handle_request()
    srv.server_close()
    if "code" not in got:
        sys.exit("login failed: " + got.get("error", "timed out"))
    r = requests.post(TOKEN_URL, timeout=60, data={"grant_type": "authorization_code", "code": got["code"],
                                                   "client_id": env["BOX_CLIENT_ID"],
                                                   "client_secret": env["BOX_CLIENT_SECRET"],
                                                   "redirect_uri": redirect})
    if r.status_code != 200:
        sys.exit(f"login failed: HTTP {r.status_code}: {r.text[:200]}")
    save_tokens(r.json())
    print(f"login saved to {ENV_FILE}")


class Box:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers["Authorization"] = "Bearer " + load_token()
        self.last_check = time.time()

    def req(self, method, url, **kw):
        if time.time() - self.last_check > 60 and can_refresh(read_env()):   # long jobs: renew before expiry
            self.s.headers["Authorization"] = "Bearer " + refresh_token()
            self.last_check = time.time()
        renewed = False
        for attempt in range(6):
            r = self.s.request(method, url, timeout=600, **kw)
            if r.status_code == 401:
                if not renewed and can_refresh(read_env()):
                    self.s.headers["Authorization"] = "Bearer " + refresh_token(force=True)
                    renewed = True
                    continue
                sys.exit(f"error: Box rejected the token in {ENV_FILE}; run: python3 {sys.argv[0]} login")
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(int(r.headers.get("Retry-After", 2 ** attempt)))
                continue
            return r
        return r

    def folder_items(self, folder):
        items, offset = [], 0
        while True:
            r = self.req("GET", f"{API}/folders/{folder}/items",
                         params={"fields": "id,type,name,size", "limit": 1000, "offset": offset})
            check(r, "list folder")
            j = r.json()
            items += j["entries"]
            offset += len(j["entries"])
            if offset >= j["total_count"] or not j["entries"]:
                return items

    def existing_file_id(self, folder, name):
        for it in self.folder_items(folder):
            if it["type"] == "file" and it["name"] == name:
                return it["id"]
        return None

    def simple_upload(self, path, name, folder, file_id):
        url = f"{UPLOAD}/files/{file_id}/content" if file_id else f"{UPLOAD}/files/content"
        attrs = {"name": name} if file_id else {"name": name, "parent": {"id": folder}}
        with open(path, "rb") as f:
            data = f.read()                           # <= 50 MB; bytes (not a handle) so a retry resends it all
        # 'attributes' must come before 'file' in the multipart body
        r = self.req("POST", url, files=[("attributes", (None, json.dumps(attrs))), ("file", (name, data))])
        if r.status_code == 409 and not file_id:      # name taken: upload as a new version of that file
            fid = r.json().get("context_info", {}).get("conflicts", {}).get("id")
            if fid:
                return self.simple_upload(path, name, folder, fid)
        check(r, "upload")
        return r.json()["entries"][0]

    def chunked_upload(self, path, name, folder, file_id):
        size = os.path.getsize(path)
        if file_id:
            r = self.req("POST", f"{UPLOAD}/files/{file_id}/upload_sessions", json={"file_size": size, "file_name": name})
        else:
            r = self.req("POST", f"{UPLOAD}/files/upload_sessions",
                         json={"folder_id": folder, "file_size": size, "file_name": name})
            if r.status_code == 409:
                fid = r.json().get("context_info", {}).get("conflicts", {}).get("id")
                if fid:
                    return self.chunked_upload(path, name, folder, fid)
        check(r, "start upload session")
        sess = r.json()
        sid, psize = sess["id"], sess["part_size"]
        whole, parts, off = hashlib.sha1(), [], 0
        with open(path, "rb") as f:
            while off < size:
                chunk = f.read(psize)
                whole.update(chunk)
                end = off + len(chunk) - 1
                r = self.req("PUT", f"{UPLOAD}/files/upload_sessions/{sid}", data=chunk, headers={
                    "Content-Type": "application/octet-stream",
                    "Content-Range": f"bytes {off}-{end}/{size}",
                    "Digest": "sha=" + base64.b64encode(hashlib.sha1(chunk).digest()).decode()})
                check(r, f"upload part at byte {off}")
                parts.append(r.json()["part"])
                off = end + 1
                print(f"  {name}: {off * 100 // size}%", file=sys.stderr, flush=True)
        digest = {"Digest": "sha=" + base64.b64encode(whole.digest()).decode()}
        for _ in range(30):
            r = self.req("POST", f"{UPLOAD}/files/upload_sessions/{sid}/commit", json={"parts": parts}, headers=digest)
            if r.status_code == 202:                 # Box still assembling the parts
                time.sleep(int(r.headers.get("Retry-After", 5)))
                continue
            break
        check(r, "commit upload")
        return r.json()["entries"][0]

    def ensure_folder(self, parent, name):
        """Id of subfolder <name> inside <parent>; created if missing."""
        r = self.req("POST", f"{API}/folders", json={"name": name, "parent": {"id": parent}})
        if r.status_code == 409:
            c = r.json().get("context_info", {}).get("conflicts", [])
            c = c[0] if isinstance(c, list) and c else c
            if c and c.get("type") == "folder":
                return c["id"]
        check(r, f"create folder {name}")
        return r.json()["id"]

    def put(self, path, folder):
        name = os.path.basename(path)
        size = os.path.getsize(path)
        if size > SIMPLE_MAX:
            fid = self.existing_file_id(folder, name)
            entry = self.chunked_upload(path, name, folder, fid)
        else:
            entry = self.simple_upload(path, name, folder, None)
        if int(entry.get("size", -1)) != size:
            raise RuntimeError(f"size mismatch: local {size}, Box {entry.get('size')}")
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for blk in iter(lambda: f.read(1 << 24), b""):
                h.update(blk)
        if entry.get("sha1") and entry["sha1"] != h.hexdigest():
            raise RuntimeError("SHA-1 mismatch between local file and Box")
        entry["sha1_ok"] = bool(entry.get("sha1"))
        return entry


def check(r, what):
    if r.status_code >= 300:
        try:
            msg = r.json().get("message") or r.text[:300]
        except ValueError:
            msg = r.text[:300]
        raise RuntimeError(f"{what} failed: HTTP {r.status_code}: {msg}")


def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.1f} {u}" if u != "B" else f"{n} B"
        n /= 1024


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("put", help="upload files")
    p.add_argument("files", nargs="+")
    p.add_argument("--folder", default=DEFAULT_FOLDER, help=f"Box folder id (default {DEFAULT_FOLDER})")
    p = sub.add_parser("ls", help="list folder")
    p.add_argument("--folder", default=DEFAULT_FOLDER)
    sub.add_parser("whoami", help="check login")
    sub.add_parser("login", help="one-time browser login; saves a self-renewing token in .env")
    sub.add_parser("refresh", help="renew the token now")
    a = ap.parse_args()

    if a.cmd == "login":
        return cmd_login()
    if a.cmd == "refresh":
        if not can_refresh(read_env()):
            sys.exit("error: nothing to renew; run login first")
        refresh_token(force=True)
        return print("token renewed")

    box = Box()
    if a.cmd == "whoami":
        r = box.req("GET", f"{API}/users/me", params={"fields": "name,login"})
        check(r, "whoami")
        print("logged in as", r.json().get("name"))
    elif a.cmd == "ls":
        for it in box.folder_items(a.folder):
            print(f"{it['type']:6} {human(it.get('size', 0)):>10}  {it['name']}")
    elif a.cmd == "put":
        bad = 0
        for path in a.files:
            if not os.path.isfile(path):
                print(f"FAIL {path}: not a file")
                bad += 1
                continue
            try:
                e = box.put(path, a.folder)
                print(f"OK   {e['name']}  {human(int(e['size']))}  (Box file id {e['id']})")
            except Exception as ex:  # report and keep going with the other files
                print(f"FAIL {path}: {ex}")
                bad += 1
        print(f"{len(a.files) - bad}/{len(a.files)} uploaded to folder {a.folder}")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
