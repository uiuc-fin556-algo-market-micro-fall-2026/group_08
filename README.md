# NQ burst study

After a sharp NQ move (a "burst"), how fast and in what order do QQQ, TQQQ, SQQQ, NVDA, NVDL, TSLA and TSLL react?
Price study only: no trading costs, no profit.

**Final report (FIN 556, Fall 2026, Group 8): [PDF](report/fin556_fall2026_grp08_final_report.pdf)**
Dishant Sarvaiya, Siddharth Verma, Pradeep Gandhe. 58 trading days, February 3 to April 30, 2025.

**Never commit** `.env`, `.env.upload`, or any exchange data. The data is licensed: keep it on your computer and Illinois Box.

## Folders

| Folder | Content |
|---|---|
| `report/` | Final report (PDF), its figures and the script that builds them |
| `main_parser/` | Parser that turns the raw exchange files into tables ([pcapkit](main_parser/README.md), also at github.com/vermasidd1502/fin556-pcapkit) |
| `burst_study/` | Main study: download from Box, burst detection, reactions, charts, work log |
| `sector_analysis_volatile_days/` | Extension 1: 99 further stocks on six days (report Section 7) |
| `iceberg_orders/` | Extension 2: iceberg-like fills around bursts (report Section 8) |

Result files (daily files, sector tables, iceberg totals) are not in this repository. The scripts create them on your computer.
To use the finished daily files, download `FIN_556_Results` from Box and save its day folders in `box_results/`.

Run all commands from the main folder.

## Set up on your own computer (Windows, Mac or Linux)

1. Python 3.10 or newer, about 10 GB free disk, 16 GB memory recommended.
2. Clone this repository, open this folder in a terminal and run `pip install -r requirements.txt`
3. Optional: a C++ compiler (`g++`). Without one the script uses a slower Python version for IEX.
4. Copy `.env.example` to `.env` (download app) and to `.env.upload` (upload app). Type in each app's client ID and secret.
   Do not copy the filled-in files from the lab VM: Box login tokens renew themselves, and two computers sharing one login break each other.
5. Log in once for each app. The browser opens or a link is printed:

        python burst_study/box_upload.py login        # download app, redirect URI http://localhost:8765
        python burst_study/box_send.py login          # upload app,   redirect URI http://localhost:8765/callback

## Run

    python burst_study/box_pipeline.py list                                    # dates with CME + IEX + Nasdaq
    python burst_study/box_pipeline.py run --days 20250303                     # one day
    python burst_study/box_pipeline.py run --from 2025-03-03 --to 2025-03-14   # a date range
    python burst_study/box_summary.py --from 20250303 --to 20250314            # average moves (add --vol for the volatility bursts)
    python burst_study/burst_delay.py --from 20250303 --to 20250314            # delay of each symbol, table + chart
    python burst_study/burst_view.py --day 20250303 --time 09:49:32 --show     # exact quotes around one burst
    python burst_study/box_send.py check --days 20250303                       # preview the upload
    python burst_study/box_send.py send --days 20250303                        # upload to FIN_556_Results (never deletes or replaces)

Each day: download from Box `FIN556_CME` (size + SHA-1 checked) -> find bursts -> measure reactions -> save 2 files -> delete the
raw files. Finished days are skipped; `--redo` repeats them. Use one computer at a time for a given day.

## Output: 2 files per day in `box_results/<day>/`

- `bursts_<day>.csv`: one row per event: time, direction, NQ move in points, quiet or busy
- `reactions_<day>.csv`: one row per event x venue (XNAS, IEXG, XCME) x symbol
  - `price_before`, `move_0ms` ... `move_250ms`: real price change in $ (NQ: points). Negative = the price fell
  - `first_move_ms`: first price change in the direction NQ implies (SQQQ: opposite); `first_trade_ms`: first trade
  - `buys_`, `sells_`, `trades_`, `buyvol_`, `sellvol_`: trades in -100 to 0, 0-5, 5-10, 10-50 and 50-100 ms
  - `act_-20` ... `act_39`: quote updates + trades in each 1 ms step

Column `set`: `fixed` = NQ moved at least 2.5 points in 5 ms; `vol` = at least K_vol points, set by the previous day;
`random` = times without a burst, for comparison.

`K_vol = 2.5 x (NQ volatility on the previous day / NQ volatility on 12-14 Feb)`, rounded to 0.25, minimum 1. If the previous day has no
complete CME file, the last complete day before it is used (`prev_day` in `days.csv`).

Notes
- IEX quotes wider than 20 bps are ignored (`--iex-max-width`), because IEX is often thin.
- Nasdaq does not publish the real side of trades against hidden orders (`kind` P), and IEX publishes no side. For those, the side comes from
  the trade price compared with the mid-price; at the mid it is unknown (counted in `trades_` only).

## Extensions and final report

    python sector_analysis_volatile_days/sector_deepdive.py --confirmed   # sector analysis; tables are saved in its output/ folder
    python iceberg_orders/iceberg_test.py    # iceberg test, needs the Feb 12-14 tick files; totals are saved in iceberg_results/
    python report/build_report.py            # figures/, the PDF, FINAL_REPORT.md and FINAL_REPORT.tex

`build_report.py` reads the daily files in `box_results/<day>/`. They are about 300 MB and come from licensed data, so they are on Illinois Box
(folder `FIN_556_Results`) and not in this repository. Days without usable CME data: April 4
(the recording stops before the open), April 8 and April 9 (empty folders).

Other files in `burst_study/`: `run_parallel.py` runs many days with parallel downloads. `WORK_LOG.txt` = notes and run log.
