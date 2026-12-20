# Plan: CME March 2025 -> 2 Parquet files per day -> Box, one day at a time

## 1. Target: the two sample files (Feb 20)
`~/Downloads/OneDrive_1_12-18-2026/` holds what every day must look like:

| File | Rows (Feb 20) | Size | Columns |
|---|---|---|---|
| `cme_trades_<day>.parquet` | 793,305 | 18 MB | ts_recv_ns, ts_event_ns, ts_send_ns, flags, symbol, price, size, aggressor, num_orders, rpt_seq, action |
| `cme_l1_<day>.parquet` | 13,091,318 | 280 MB | ts_recv_ns, ts_event_ns, ts_send_ns, flags, symbol, bid_px_00, bid_sz_00, bid_ct_00, ask_px_00, ask_sz_00, ask_ct_00 |

- Symbols: `ES` and `NQ` only (front month), top of book only. ZSTD, pyarrow 25.0.1.
- Time span: one full UTC day (00:00 -> 24:00 UTC), same as the capture folder.

**Script that makes exactly these files: `engine/cme_direct.sh <YYYYMMDD>`** (current team method, Dec 2026).
Same file names, same columns in the same order, same compression, ES/NQ labels, prices in index points
(`--display-factor 0.01`). It reads the raw `.pcap.zst` files directly, keeps only ES + NQ in memory, and streams the CSV
through named pipes into Parquet: no temp files. Load: 8 threads, `nice 19`, idle I/O, one day at a time.

## 2. Contracts for March (roll on Mar 17, team rule in `cme_direct.sh`)
Found on the VM with `find_cme_secids.py` (first 5M packets of a 14:00 UTC file, counts and prices only):

| Days | Label | SecurityID | Channel | Typical price | Evidence |
|---|---|---|---|---|---|
| Mar 2-16 | ESH5 (March) | 5002 | 310 | 5686.00 (Mar 10) | busiest on 310; June 4916 traded 121x at 5734.75 |
| Mar 2-16 | NQH5 (March) | 42288528 | 318 | 19769.00 (Mar 10) | 42003617 at the same price with ~4x more entries = MNQ (micro); id also named as NQ in CLAUDE_team8.md |
| Mar 17-31 | ES (June) | 4916 | 310 | 5501.25 (Apr 3) | busiest on 310 in April |
| Mar 17-31 | NQ (June) | 42005804 | 318 | 18958.50 (Apr 3) | named NQM5 in the docs; 42009475 = MNQ |

`/student_work/dishant4/cme_secids.txt`:
```
ESH5=5002
NQH5=42288528
ES=4916
NQ=42005804
```

## 3. Days (31 folders in /db_pcaps/glbx_pcaps/202503*)
- 30 have data and get processed, weekends included. Mar 1 (Sat) is empty and gets skipped (logged as `no data`).
- Mar 24-28 and Mar 31 were parsed in Dec with the other method (ticks/cme_depth). They are redone in this format.
- Few trades expected on Sat/Sun (217 MB - 51 GB folders; Mar 2 starts 03:09 UTC). These are accepted.
  Weekdays (189-576 GB) must have >= 50k trades for ES and NQ, or the pipeline stops (it could be the wrong contract).
- Order: Mar 1 -> Mar 31.

## 4. Script: `engine/pipeline_parse_and_upload.py`
Loop over the days. **Only one day exists on disk at any time:**
```
for each day (skip if already in the done file):
  1. checks: no other pipeline is running (lock); cme_direct.sh checks disk + no other CME job
  2. bash engine/cme_direct.sh <day>          -> /student_work/dishant4/cme_out/cme_{trades,l1}_<day>.parquet
  3. check: both files exist, columns == the sample's, row counts + ES/NQ trade counts logged
  4. Box: subfolder <day> inside 448525405484 (created or reused), upload both files (chunked > 50 MB)
  5. verify: Box size == local size AND Box SHA-1 == local SHA-1
  6. only then delete both local files; append <day> to /student_work/dishant4/cme_box_done.txt
  7. next day
```
- **Parser fails:** the partial files are removed. The pipeline logs the last error lines and stops. Nothing is uploaded.
- **Few trades on a weekday:** the pipeline stops and asks. Files are kept for checking.
- **Upload fails:** 3 tries (1 and 2 min apart). After that the files stay on disk, the pipeline stops, and nothing is deleted.
- **Resume:** run the same command again. Days in the done file are skipped.
- **Log:** `/student_work/dishant4/pipeline.log`, counts, sizes and times only.
- Writes only to `/student_work/dishant4`. The shared `/` disk check is set to 3 GB (`MIN_ROOT_GB`; default stays 5,
  floor 2) because nothing is written there.

**Tested** (Dec 18, on April days): Apr 19 (0 rows, CME closed) and Apr 13 (ES 23,916 / NQ 19,241 trades,
626,730 L1 rows, 1.5 min for 11 GB). Both are in Box folders `20250419` / `20250413`, verified by size and SHA-1, and deleted locally.

Run:
```
cd /home/dishant4/Desktop/gitlab_repos/fin556-pcapkit
nohup python3 engine/pipeline_parse_and_upload.py --from 20250301 --to 20250331 > /student_work/dishant4/pipeline.out 2>&1 &
tail -f /student_work/dishant4/pipeline.log
```

## 5. Time and space
- About 7 GB of captures per minute (Apr 13 test): weekdays 189-576 GB -> ~30-85 min each, weekends a few minutes.
  Whole month about 20-24 h unattended.
- Output ~0.3 GB per weekday (Feb 20 sample). Peak disk use is one day's files.
- Box: ~6-10 GB for the month.

## 6. Optional proof of "exactly like the sample"
Parse Feb 20 (ESH5/NQH5) without uploading, then compare with the sample: same schema, same rows per symbol
(ES 423,387 trades / NQ 369,918), same table contents (checked by script, nothing printed). This also confirms the
H5 ids. About 1 h.
