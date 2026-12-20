#!/usr/bin/env python3
"""run_parallel.py - run box_pipeline.py in two batches, downloading several days at once.

  python run_parallel.py                 batch 1 (first 30 ready dates), then batch 2 (all the others) right after it
  python run_parallel.py --batch 1       only the first 30
  python run_parallel.py --batch 2       only the others
  options: --first 30   --parallel 3

Only the downloads run in parallel. The analysis and the result files stay one day at a time, in date order, so
the results are the same as with box_pipeline.py. Finished days are skipped: after a stop, run the same command again.
A silent connection is dropped after 60 s, and a batch that stops is restarted (at most 8 tries).
Box is only read. Raw files are deleted from this computer after each day.
"""
import argparse, os, runpy, shutil, signal, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
TRIES = 8
INCOMPLETE = {"20250404"}      # its CME files stop at 06:09 New York time, before the market opens


def worker(batch, first, n):
    """One try at one batch, in its own process."""
    import pandas as pd, requests
    import box_pipeline as p, worklog
    send = requests.Session.request

    def request(self, method, url, **kw):
        if kw.get("timeout") == 600: kw["timeout"] = (30, 60)
        return send(self, method, url, **kw)
    requests.Session.request = request

    pre = os.path.join(p.TMP, "prefetch"); shutil.rmtree(pre, ignore_errors=True)
    one_file, full_catalog = p.download, p.catalog
    cat = full_catalog(p.bu.Box()); ready = [d for d in sorted(cat) if d not in INCOMPLETE and all(k in cat[d] for k in p.NEED)]
    days = ready[:first] if batch == 1 else ready[first:]
    if not days: sys.exit("no days in this batch")
    f = os.path.join(p.OUT, "days.csv"); done = set(pd.read_csv(f, dtype={"day": str}).day) if os.path.exists(f) else set()
    todo = [d for d in days if d not in done]
    p.log(f"BATCH {batch}: {len(days)} days, {days[0]} to {days[-1]}, {len(todo)} left, {n} downloads at once")
    pool, jobs, mine = ThreadPoolExecutor(n), {}, threading.local()

    def fetch(day):
        if not hasattr(mine, "box"): mine.box = p.bu.Box()
        d = os.path.join(pre, day); os.makedirs(d, exist_ok=True)
        for k in p.NEED: one_file(mine.box, cat[day][k], os.path.join(d, k))      # size + SHA-1 checked

    def download(box, file, path):
        day, kind = os.path.basename(os.path.dirname(path)), os.path.basename(path)
        if day not in todo or kind not in p.NEED: return one_file(box, file, path)
        i = todo.index(day)
        for d in todo[i:i + n]:
            if d not in jobs: jobs[d] = pool.submit(fetch, d)
        try: jobs[day].result(); os.replace(os.path.join(pre, day, kind), path)
        except (Exception, SystemExit) as e:
            p.log(f"  {day} {kind}: parallel download failed ({type(e).__name__}), downloading it again"); one_file(box, file, path)
        if kind == p.NEED[-1]: shutil.rmtree(os.path.join(pre, day), ignore_errors=True)

    p.catalog, p.download = (lambda box: cat), download
    sys.argv = [os.path.join(HERE, "box_pipeline.py"), "run", "--days", ",".join(days)]; code = 1
    try: worklog.note(f"run_parallel.py: batch {batch}, {days[0]} to {days[-1]}"); p.main()
    except SystemExit as e: code = e.code if isinstance(e.code, int) else int(bool(e.code))
    finally: shutil.rmtree(pre, ignore_errors=True)
    sys.stdout.flush(); sys.stderr.flush(); os._exit(code)                        # do not wait for leftover downloads


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", type=int, choices=[1, 2]); ap.add_argument("--first", type=int, default=30)
    ap.add_argument("--parallel", type=int, default=3); ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.worker: return worker(a.batch, a.first, a.parallel)
    lock = open(os.path.join(os.path.dirname(HERE), "tmp_box.lock.log"), "w")                      # *.log is git-ignored
    try:
        import fcntl; fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError: pass
    except BlockingIOError: sys.exit("run_parallel.py is already running")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    if sys.platform == "darwin": subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])   # no idle sleep while this runs
    bad = []
    for batch in [a.batch] if a.batch else [1, 2]:
        for n in range(1, TRIES + 1):
            print(f"=== batch {batch}, try {n}, {time.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)
            c = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "--worker", "--batch", str(batch),
                                  "--first", str(a.first), "--parallel", str(a.parallel)])
            try: code = c.wait()
            finally:
                if c.poll() is None: c.terminate(); c.wait()
            if code == 0: break
            time.sleep(30)
        else: bad.append(batch)
    print("all batches finished" if not bad else f"batches with unfinished days: {bad}"); sys.exit(bool(bad))


if __name__ == "__main__": main()
