# NQ burst study

After a sharp NQ move (a "burst"), how fast and in what order do QQQ, TQQQ, SQQQ, NVDA, NVDL, TSLA and TSLL react?
Price study only: no trading costs, no profit.

**Never commit** `.env`, `.env.upload`, or any exchange data. The data is licensed: keep it on your computer and Illinois Box.

## Set up on your own computer (Windows, Mac or Linux)

1. Python 3.10 or newer, about 10 GB free disk, 16 GB memory recommended.
2. `git clone https://github.com/dishant9988/burst.git`, then `cd burst` and `pip install -r requirements.txt`
3. Optional: a C++ compiler (`g++`). Without one the script uses a slower Python version for IEX.
4. Copy `.env.example` to `.env` (download app) and to `.env.upload` (upload app). Type in each app's client ID and secret.
   Do not copy the filled-in files from the lab VM: Box login tokens renew themselves, and two computers sharing one login break each other.
5. Log in once for each app. The browser opens or a link is printed:

        python box_upload.py login        # download app, redirect URI http://localhost:8765
        python box_send.py login          # upload app,   redirect URI http://localhost:8765/callback

## Run

All commands for daily runs are in `command.md`. The main ones:

    python box_pipeline.py list                                    # dates with CME + IEX + Nasdaq
    python box_pipeline.py run --days 20250303                     # one day
    python box_pipeline.py run --from 2025-03-03 --to 2025-03-14   # a date range
    python box_summary.py --from 20250303 --to 20250314            # average moves (add --vol for the volatility bursts)
    python burst_delay.py --from 20250303 --to 20250314            # delay of each symbol, table + chart
    python burst_view.py --day 20250303 --time 09:49:32 --show     # exact quotes around one burst
    python box_send.py check --days 20250303                       # preview the upload
    python box_send.py send --days 20250303                        # upload to FIN_556_Results (never deletes or replaces)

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

Other files: `study.py` and `build_report.py` made the first PDF from older local files (12-14 Feb). `WORK_LOG.txt` = notes for the report.
