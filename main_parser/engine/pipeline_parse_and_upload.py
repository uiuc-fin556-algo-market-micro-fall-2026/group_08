#!/usr/bin/env python3
"""pipeline_parse_and_upload.py - CME days -> cme_trades_<day> + cme_l1_<day> Parquet -> Box.

  python3 pipeline_parse_and_upload.py process_days 3                   3 days at a time, Mar 1-31 (default range)
  python3 pipeline_parse_and_upload.py process_days 3 --from 20250301 --to 20250331
  python3 pipeline_parse_and_upload.py process_days 1 --days 20250310,20250311

Each of the N workers repeatedly claims the next day that is not done, not failed and not being worked on, then:
cme_direct.sh <day> writes both files to /student_work/$USER/cme_out -> check them -> upload to Box subfolder <day>
-> verify size + SHA-1 on Box -> delete the local files -> record the day as done -> claim the next day.
Calling process_days again (even while one is running) only adds workers: a day is never processed twice.

State (in /student_work/$USER):
  cme_box_done.txt     days uploaded + verified        cme_box_failed.txt  days that stopped (skipped until retried)
  cme_claims/<day>     day in progress (worker pid)    cme_claims/STOP     a worker hit a problem: others finish their
                                                                           day, then stop. Cleared by process_days.
A day whose claim belongs to a dead process is cleaned (its partial files deleted) and redone.
Logs counts, sizes and times only (licensed data: never rows). See plan.md.
"""
import argparse
import datetime as dt
import fcntl
import os
import subprocess
import sys
import time

import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import box_upload  # noqa: E402

USER = os.environ.get("USER") or os.getlogin()
W = f"/student_work/{USER}"
OUT = f"{W}/cme_out"
RAW = "/db_pcaps/glbx_pcaps"
STATE = f"{W}/cme_box_done.txt"
FAILED = f"{W}/cme_box_failed.txt"
CLAIMS = f"{W}/cme_claims"
STOPFLAG = f"{CLAIMS}/STOP"
LOG = f"{W}/pipeline.log"
SECIDS = f"{W}/cme_secids.txt"
MAX_WORKERS = 4
LOW_OK = {"20250404", "20250418"}      # partial capture / Good Friday: few trades expected (weekends too)
COLS = {
    "cme_trades_": ["ts_recv_ns", "ts_event_ns", "ts_send_ns", "flags", "symbol", "price", "size", "aggressor",
                    "num_orders", "rpt_seq", "action"],
    "cme_l1_": ["ts_recv_ns", "ts_event_ns", "ts_send_ns", "flags", "symbol", "bid_px_00", "bid_sz_00", "bid_ct_00",
                "ask_px_00", "ask_sz_00", "ask_ct_00"],
}
WID = "main"


class DayFailed(Exception):
    pass


def log(msg):
    line = f"{dt.datetime.now():%m-%d %H:%M:%S} [{WID}] {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def gb(n):
    return f"{n / 1e9:.2f} GB"


def read_set(path):
    return set(open(path).read().split()) if os.path.exists(path) else set()


def append(path, day):
    with open(path, "a") as f:
        f.write(day + "\n")


def day_list(a):
    if a.days:
        days = [d.strip() for d in a.days.split(",") if d.strip()]
    else:
        d0, d1 = (dt.datetime.strptime(x, "%Y%m%d") for x in (a.date_from, a.date_to))
        days = [(d0 + dt.timedelta(n)).strftime("%Y%m%d") for n in range((d1 - d0).days + 1)]
    for d in days:
        dt.datetime.strptime(d, "%Y%m%d")
    return days


def has_data(day):
    raw = f"{RAW}/{day}"
    return os.path.isdir(raw) and any(f.endswith(".pcap.zst") for f in os.listdir(raw))


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def day_files(day):
    return [f for f in os.listdir(OUT) if f"_{day}" in f or f".p_{day}" in f or f"{day}.parquet" in f]


def claim_next(days):
    """Atomically pick the next day to work on (None = nothing left for this worker)."""
    with open(f"{CLAIMS}/.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if os.path.exists(STOPFLAG):
            return None
        done, failed = read_set(STATE), read_set(FAILED)
        for day in days:
            if day in done or day in failed or os.path.exists(f"{CLAIMS}/{day}.skip"):
                continue
            cf = f"{CLAIMS}/{day}"
            if os.path.exists(cf):
                try:
                    pid = int(open(cf).read().split()[0])
                except (ValueError, IndexError):
                    pid = -1
                if alive(pid):
                    continue
                log(f"{day} claim of dead process {pid} found: redoing the day")
            if not has_data(day):
                open(f"{CLAIMS}/{day}.skip", "w").close()
                log(f"{day} skipped (no data on the VM)")
                continue
            for f in day_files(day):                   # leftovers of a killed run may look complete: never reuse
                os.remove(os.path.join(OUT, f))
            with open(cf, "w") as f:
                f.write(f"{os.getpid()} {WID}\n")
            return day
    return None


def release(day):
    try:
        os.remove(f"{CLAIMS}/{day}")
    except FileNotFoundError:
        pass


def low_trades_ok(day):
    return day in LOW_OK or dt.datetime.strptime(day, "%Y%m%d").weekday() >= 5


def parse(day, a):
    t0 = time.time()
    env = dict(os.environ, MIN_ROOT_GB=str(a.min_root_gb), CME_THREADS=str(max(1, min(32, a.threads))),
               CME_OUT_CAP_GB=str(3 * MAX_WORKERS))
    p = subprocess.run(["bash", f"{HERE}/cme_direct.sh", day], env=env, capture_output=True, text=True)
    lines = [l for l in (p.stdout + p.stderr).splitlines() if l.strip()]
    for l in lines:
        if "trades per symbol" in l or "SUSPECT" in l or "STOP" in l or "FAILED" in l:
            log(f"{day} cme_direct: {l.split(' ', 2)[-1] if l[:2].isdigit() else l}")
    paths = [f"{OUT}/{pre}{day}.parquet" for pre in COLS]
    if not all(os.path.exists(x) for x in paths):
        raise DayFailed(f"{day} parse failed (rc={p.returncode}); last lines:\n  " + "\n  ".join(lines[-5:]))
    note = ""
    if p.returncode != 0:
        if any("SUSPECT" in l for l in lines) and low_trades_ok(day):
            note = " (few trades: weekend/holiday/partial day, expected)"
        else:
            raise DayFailed(f"{day} cme_direct rc={p.returncode} on a normal weekday - check contract ids; "
                            f"files kept in {OUT}")
    for x, cols in zip(paths, COLS.values()):
        if pq.ParquetFile(x).schema_arrow.names != cols:
            raise DayFailed(f"{day} {os.path.basename(x)} columns differ from the sample format")
    rows = {os.path.basename(x).split("_2")[0]: pq.ParquetFile(x).metadata.num_rows for x in paths}
    log(f"{day} parsed in {(time.time() - t0) / 60:.0f} min: rows {rows}, "
        f"{gb(sum(os.path.getsize(x) for x in paths))}{note}")
    return paths


def upload(box, parent, day, paths):
    t0 = time.time()
    folder = box.ensure_folder(parent, day)
    for x in paths:
        for attempt in range(1, 4):
            try:
                e = box.put(x, folder)
                log(f"{day} uploaded {os.path.basename(x)} {gb(int(e['size']))} "
                    f"(size ok, sha1 {'ok' if e.get('sha1_ok') else 'not given by Box'})")
                break
            except Exception as ex:
                log(f"{day} upload try {attempt}/3 failed for {os.path.basename(x)}: {ex}")
                if attempt == 3:
                    raise DayFailed(f"{day} upload failed 3 times; files kept in {OUT}")
                time.sleep(60 * attempt)
    log(f"{day} Box folder {day} (id {folder}) done in {(time.time() - t0) / 60:.1f} min")


def days_left(days):
    finished = read_set(STATE) | read_set(FAILED)
    return len([d for d in days if d not in finished and not os.path.exists(f"{CLAIMS}/{d}.skip")])


def worker(a):
    days = day_list(a)
    box = box_upload.Box()
    n_ok = 0
    while True:
        day = claim_next(days)
        if day is None:
            break
        log(f"{day} start")
        try:
            paths = parse(day, a)
            upload(box, a.folder, day, paths)
            for x in paths:
                os.remove(x)
            append(STATE, day)
            n_ok += 1
            log(f"{day} DONE: local files deleted; {days_left(days)} days not finished yet")
        except DayFailed as ex:
            append(FAILED, day)
            with open(STOPFLAG, "w") as f:
                f.write(f"{day} {WID}\n")
            log(f"STOP: {ex}\n  -> {day} marked failed; other workers finish their day and stop. "
                f"Fix, then: process_days N --retry-failed")
            release(day)
            sys.exit(1)
        release(day)
    log(f"worker finished: {n_ok} days uploaded")


def main():
    global WID
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="process_days", choices=["process_days", "worker"])
    ap.add_argument("n", nargs="?", type=int, default=1, help="days at the same time (process_days), max 4")
    ap.add_argument("--from", dest="date_from", default="20250301")
    ap.add_argument("--to", dest="date_to", default="20250331")
    ap.add_argument("--days", default="", help="comma list instead of --from/--to")
    ap.add_argument("--folder", default=box_upload.DEFAULT_FOLDER, help="Box parent folder id")
    ap.add_argument("--threads", type=int, default=8, help="parser threads per day (default 8, max 32)")
    ap.add_argument("--min-root-gb", type=float, default=3, help="free GB required on the shared / disk")
    ap.add_argument("--retry-failed", action="store_true", help="forget cme_box_failed.txt before starting")
    ap.add_argument("--id", default="w1", help=argparse.SUPPRESS)
    a = ap.parse_args()

    if not os.path.isdir(W) or not os.access(W, os.W_OK):
        sys.exit(f"STOP: {W} missing or not writable")
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CLAIMS, exist_ok=True)
    sec = "\n" + (open(SECIDS).read() if os.path.exists(SECIDS) else "")
    if "\nES=" not in sec or "\nNQ=" not in sec:
        sys.exit(f"STOP: {SECIDS} needs ES= and NQ= lines")

    if a.cmd == "worker":
        WID = a.id
        return worker(a)

    n = max(1, min(MAX_WORKERS, a.n))
    if a.n > MAX_WORKERS:
        print(f"capped at {MAX_WORKERS} days at a time (shared VM)")
    if a.retry_failed and os.path.exists(FAILED):
        os.remove(FAILED)
    if os.path.exists(STOPFLAG):
        os.remove(STOPFLAG)
    days = day_list(a)
    done, failed = read_set(STATE), read_set(FAILED)
    log(f"process_days {n}: {len(days)} days in range, {len([d for d in days if d in done])} done, "
        f"{len([d for d in days if d in failed])} failed (skipped), {a.threads} threads each, Box parent {a.folder}")
    base = ["worker", "--from", a.date_from, "--to", a.date_to, "--folder", a.folder,
            "--threads", str(a.threads), "--min-root-gb", str(a.min_root_gb)] + (["--days", a.days] if a.days else [])
    tag = dt.datetime.now().strftime("%H%M%S")
    procs = []
    for i in range(n):
        procs.append(subprocess.Popen([sys.executable, os.path.abspath(__file__)] + base + ["--id", f"w{tag}-{i + 1}"]))
        time.sleep(5)                                   # staggered starts: claims are atomic anyway
    rcs = [p.wait() for p in procs]
    used = sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT))
    log(f"process_days finished: worker exit codes {rcs}; done {len(read_set(STATE) & set(days))}/{len(days)}. "
        f"cleaned: {OUT} holds {gb(used)}")
    sys.exit(0 if all(r == 0 for r in rcs) else 1)


if __name__ == "__main__":
    main()
