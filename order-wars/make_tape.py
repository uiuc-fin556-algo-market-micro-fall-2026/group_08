#!/usr/bin/env python3
"""Turn exchange captures into tapes the game can replay.

  python3 make_tape.py nasdaq --symbols QQQ,TQQQ   day1/*.pcap.zst
  python3 make_tape.py cme    --secids NQM5=42005804 --display-factor 0.01   glbx/*.pcap.zst
  python3 make_tape.py iex    --symbols QQQ        data_feeds_20250402_..._DEEP1.0.pcap.gz

Give one run all the files of one day, in time order. Options: --start / --end "HH:MM" New York time with --date YYYY-MM-DD, to keep only part of the day.
A capture is read as a stream and never unpacked to disk; only the small tape is written, under data/tapes/. Build the parsers first: parsers/build.sh
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone

from orderwars import tapes as T

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAM = {"nasdaq": "itch_tape", "cme": "mdp3_tape", "iex": "iex_tape"}
MIN_FREE = 5 * 1024 ** 3


def ny_second(day, hm):
    return int(datetime.strptime(f"{day} {hm}", "%Y-%m-%d %H:%M").replace(tzinfo=T.NY).timestamp())


def command(a, out):
    exe = os.path.join(HERE, "parsers", PROGRAM[a.venue])
    if not os.path.exists(exe):
        sys.exit("The parsers are not built yet: run parsers/build.sh")
    cmd = [exe, "--out", out]
    if a.venue == "cme":
        if not a.secids:
            sys.exit('CME needs --secids NAME=SecurityID, for example --secids NQM5=42005804 (the id is in CME\'s instrument file; it changes at each roll)')
        cmd += ["--secids", a.secids, "--display-factor", str(a.display_factor)]
    else:
        if not a.symbols:
            sys.exit("Give --symbols, for example --symbols QQQ,TQQQ")
        cmd += ["--symbols", a.symbols.upper()]
    if a.start or a.end:
        if not a.date:
            sys.exit("--start / --end also need --date YYYY-MM-DD")
        if a.start:
            cmd += ["--start", str(ny_second(a.date, a.start))]
        if a.end:
            cmd += ["--end", str(ny_second(a.date, a.end))]
    if a.pin:
        cmd += ["--pin", a.pin]
    return cmd


def unpacker(path):
    """The command that streams a packed file, or None when the parser can read it itself."""
    if path.endswith(".gz"):
        return ["gzip", "-dc", path]
    if path.endswith(".zst") and os.path.exists(os.path.join(HERE, "parsers", "NO_ZSTD")):
        return ["zstd", "-dcq", path]
    return None


def run(cmd, files):
    """Run the parser over the files. Returns its exit code and the numbers of its CHECK line."""
    piped, check = any(map(unpacker, files)), {}
    parser = subprocess.Popen(cmd if piped else cmd + ["--"] + files, stdin=subprocess.PIPE if piped else None, stderr=subprocess.PIPE, text=False)

    def listen():
        for line in parser.stderr:
            line = line.decode(errors="replace")
            if line.startswith("CHECK "):
                check.update((k, int(v)) for k, v in re.findall(r"(\w+)=(\d+)", line))
            else:
                sys.stderr.write(line)

    ear = threading.Thread(target=listen)
    ear.start()
    if piped:
        feed(parser, files)
    code = parser.wait()
    ear.join()
    return code, check


def feed(parser, files):
    """Packed files are unpacked into the parser's pipe, one after another."""
    for f in files:
        p = subprocess.Popen(unpacker(f) or ["cat", f], stdout=parser.stdin, stderr=subprocess.DEVNULL)
        while p.poll() is None and parser.poll() is None:
            try:
                p.wait(0.2)
            except subprocess.TimeoutExpired:
                pass
        if parser.poll() is not None:                                # the parser has all it needs (--end)
            p.kill()
            p.wait()
            break
        if p.returncode:
            parser.kill()
            parser.wait()
            sys.exit(f"could not read {f} (is the file complete?)")
    try:
        parser.stdin.close()
    except BrokenPipeError:
        pass


def holes(venue, check):
    """What is missing from the capture, in words, or "". Nasdaq and IEX send changes only, so one lost stretch leaves dead orders in the book for the rest of the day."""
    why = []
    if check.get("lost"):
        why.append(f"{check['lost']:,} messages are missing from the middle")
    if check.get("before_first"):
        why.append(f"the first {check['before_first']:,} messages of the day are missing")
    if venue == "nasdaq" and check.get("first_second"):
        t = datetime.fromtimestamp(check["first_second"], timezone.utc).astimezone(T.NY)
        if t.hour * 3600 + t.minute * 60 + t.second > 4 * 3600 + 1:
            why.append(f"it starts at {t:%H:%M:%S} New York time, after the 04:00 open of the order book")
    return " and ".join(why)


def file_away(venue, path):
    """Split the parser's output into one tape a symbol a day. An existing tape of the same day is replaced."""
    files, counts = {}, {}
    try:
        with open(path) as f:
            head = f.readline()
            for line in f:
                ts, sym, _ = line.split(",", 2)
                at = (sym, T.day_of(int(ts)))
                if at not in files:
                    if not T.good_key(f"{venue}:{sym}"):
                        sys.exit(f"cannot use the symbol name {sym!r}")
                    folder = T.folder(venue, at[1])
                    os.makedirs(folder, exist_ok=True)
                    files[at] = open(os.path.join(folder, sym + ".csv.part"), "w")
                    files[at].write(head)
                    counts[at] = 0
                files[at].write(line)
                counts[at] += 1
    finally:
        for f in files.values():
            f.close()
    for (sym, day), f in files.items():
        os.replace(f.name, f.name[:-5])
        old = f.name[:-5] + ".gz"
        if os.path.exists(old):
            os.remove(old)
    return counts


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("venue", choices=sorted(PROGRAM))
    p.add_argument("files", nargs="+")
    p.add_argument("--symbols")
    p.add_argument("--secids")
    p.add_argument("--display-factor", type=float, default=0.01, help="CME: what raw prices are multiplied by (0.01 for the equity-index futures)")
    p.add_argument("--date")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--pin", help="CPU cores for the reader, parser and writer threads, for example 2,3,4 (Linux)")
    p.add_argument("--allow-gaps", action="store_true", help="Nasdaq, IEX: write the tape even when messages are missing (its order book will be wrong)")
    a = p.parse_args()
    missing = [f for f in a.files if not os.path.isfile(f)]
    if missing:
        sys.exit(f"no such file: {missing[0]}")
    os.makedirs(T.DATA, exist_ok=True)
    if shutil.disk_usage(T.DATA).free < MIN_FREE:
        sys.exit("under 5 GB free on this disk: not starting")
    with tempfile.TemporaryDirectory(dir=T.DATA) as tmp:
        out = os.path.join(tmp, "out.csv")
        code, check = run(command(a, out), a.files)
        if code:
            sys.exit(f"the parser stopped with code {code}")
        why = holes(a.venue, check)
        if why and not a.allow_gaps:
            sys.exit(f"No tape written: {why}. The order book would be wrong. Give every file of the day from its start, in time order (or add --allow-gaps to accept a wrong book).")
        if why:
            print(f"WARNING: {why}: do not trust this tape's order book.")
        counts = file_away(a.venue.upper(), out)
    if not counts:
        sys.exit("No snapshots: check the symbol or SecurityID, the feed and the time window.")
    for (sym, day), n in sorted(counts.items()):
        s = T.summary(f"{a.venue.upper()}:{sym}", day)               # worked out now, so the page opens quickly
        print(f"{a.venue.upper()}:{sym}  {day}  {n:,} snapshots, {T.cover(s)}" if s else f"{a.venue.upper()}:{sym}  {day}  {n:,} snapshots, but no trade in them: nothing to replay")
    print("Open the game with: python3 play.py")


if __name__ == "__main__":
    main()
