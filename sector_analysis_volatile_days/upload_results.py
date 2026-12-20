"""Copy the PDF, figures, summary tables and sector list to a new Box folder. Only creates; never overwrites, moves or deletes."""
import sys; sys.dont_write_bytecode = True
import glob, json, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "burst_study")]
from modules import series as S
import worklog; worklog.note = lambda *a, **k: None                    # the project's work log stays unchanged
import box_send as b

NAME = "Sector Analysis on Volatile Days"
files = [("", f"{HERE}/output/sector_deepdive.pdf")] + [("figures", f) for f in sorted(glob.glob(f"{HERE}/output/figures/*.png"))] \
    + [("tables", f) for f in sorted(glob.glob(f"{HERE}/output/tables/*.csv"))] + [("config", f"{HERE}/config/sectors.csv")]
assert all(f.endswith((".pdf", ".png", ".csv")) and os.path.getsize(f) < b.bu.SIMPLE_MAX for _, f in files)
S.upload_login(); box = b.UploadOnly()
if any(i["name"].strip().lower() == NAME.lower() for i in b.p.items(box, b.FOLDER)): sys.exit("STOP: the subfolder already exists")
print("files to copy:", len(files))
if "--send" not in sys.argv: sys.exit("check only, nothing sent")


def folder(name, parent):
    r = box.req("POST", f"{b.bu.API}/folders", json={"name": name, "parent": {"id": parent}}); b.bu.check(r, f"create folder {name}"); return r.json()["id"]


ids = {"": folder(NAME, b.FOLDER)}
for sub, f in files:
    if sub not in ids: ids[sub] = folder(sub, ids[""])
    n = os.path.basename(f)
    with open(f, "rb") as h: data = h.read()
    r = box.req("POST", f"{b.bu.UPLOAD}/files/content", files=[("attributes", (None, json.dumps({"name": n, "parent": {"id": ids[sub]}}))), ("file", (n, data))])
    b.bu.check(r, f"upload {n}")
bad = 0; seen = 0
for sub, i in ids.items():                                             # list what is on Box now and compare with the local files
    local = {os.path.basename(f): b.sha1(f) for s, f in files if s == sub}
    there = {x["name"]: x.get("sha1") for x in b.p.items(box, i) if x["type"] == "file"}
    bad += local != there; seen += len(there)
    print(f"{sub or NAME} (id {i}):", ", ".join(sorted(there)))
print("files on Box:", seen, "| all SHA-1 equal to local:", not bad)
