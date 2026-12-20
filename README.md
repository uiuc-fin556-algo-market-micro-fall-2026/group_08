# Price Discovery Between Nasdaq-100 Futures and ETFs

**FIN 556 Algorithmic Market Microstructure, Fall 2026, Group 8**
Dishant Sarvaiya, Siddharth Verma, Pradeep Gandhe
Professor David Lariviere, University of Illinois Urbana-Champaign

| Deliverable | File |
|---|---|
| Final report (55 pages) | [fin556_fall2026_grp08_final_report.pdf](report/fin556_fall2026_grp08_final_report.pdf) |
| Presentation (11 slides) | [fin556_fall2026_grp08_final_presentation.pptx](presentation/fin556_fall2026_grp08_final_presentation.pptx) |

## The project

When Nasdaq-100 futures (NQ, traded near Chicago) jump, how fast and in what order do the related ETFs and stocks in New Jersey follow?

We define a **burst** as an NQ move of at least 2.5 points within 5 milliseconds. Using CME, Nasdaq and IEX exchange feeds with nanosecond timestamps, we find **47,479 bursts on 58 trading days** (February 3 to April 30, 2025). After each one we follow QQQ, TQQQ, SQQQ, NVDA, NVDL, TSLA and TSLL for 250 milliseconds and compare the result with random times.

This is a study of prices and quotes. None of the results are trading profits.

## Main findings

| Question | Answer | Report |
|---|---|---|
| Does NQ lead? | Yes. QQQ first reacts after 3.5 ms (median), against 50 ms at random times. | 5.3, 5.5 |
| How much of the move follows? | About 90% of each index ETF's stated leverage within 100 ms: 0.90 for QQQ, 2.74 for TQQQ, -2.75 for SQQQ. | 5.4 |
| Is the order fixed? | No, but there is a clear tendency (Kendall's W = 0.52). QQQ is first in 50% of bursts. | 5.7 |
| Are bursts linked to news? | The 10:00 minute, when many economic releases come out, holds 8.3% of a day's bursts. | 6 |
| Which sectors react first? | Semiconductors and hardware, mainly because they are quoted most. Quote activity explains 76% of the differences between 99 stocks. | 7 |
| Are iceberg orders involved? | Iceberg-like fills are 4.2 times as frequent as expected in the first 100 ms. This rests on three days, so it is suggestive only. | 8 |
| Can the signal protect a market maker? | Yes. Pulling only the side at risk for 15 ms improves 100 ms markouts on 85% to 97% of days. | 9.1 |
| Can it warn of stress early? | No. The fragility index (MPFI) describes current stress but does not forecast volatility. | 9.2 |

## How it fits together

```
raw CME, Nasdaq and IEX captures
        |
   main_parser/                       raw messages to Parquet tables
        |
   burst_study/                       finds bursts, measures reactions (2 small files per day)
        |
        +-- sector_analysis_volatile_days/    99 more stocks on six volatile and normal days
        +-- iceberg_orders/                   iceberg-like fills around bursts
        +-- plumbing.py                       market fragility index (MPFI)

   plot_shield_report.py              charts for the stale-quote shield
   order-wars/                        order-book replayer, used to inspect the data by eye
```

| Folder or file | What it does | More |
|---|---|---|
| `main_parser/` | pcapkit: multithreaded C++ and Python parsers for the three feeds | [README](main_parser/README.md) |
| `burst_study/` | Main event study: download, burst detection, reactions, charts and the work log | below |
| `sector_analysis_volatile_days/` | Sector extension (report Section 7) | below |
| `iceberg_orders/` | Iceberg extension (Section 8) | below |
| `plumbing.py` | Market Plumbing Fragility Index (Section 9.2) | below |
| `plot_shield_report.py` | Charts for the stale-quote shield (Section 9.1) | below |
| `order-wars/` | Order Wars replayer and the Order Wars 556 nanosecond version (Section 3.4) | [README](order-wars/README.md), [556](order-wars/orderwars556/README.md) |
| `report/` | Final report, its figures and the script for the core study | |
| `presentation/` | Final slides | |

## Try it without any data

**Order Wars 556:** download this repository as a ZIP, unzip it and open `order-wars/orderwars556/index.html` in a browser. The statistics cover the real trading days; the replays use a simulated day, because exchange data cannot be shared.

**Original Order Wars:** `python3 order-wars/play.py` opens the battlefield replay with an invented demo book.

## Run the study

Run every command from the main folder. You need Python 3.10 or newer.

    pip install -r requirements.txt

**1. Get the results files.** Download `FIN_556_Results` from Illinois Box and put its day folders in `box_results/`. To rebuild them from the parsed feeds instead, see "Rebuild the daily files" below.

**2. Run an analysis.**

    python burst_study/burst_delay.py --from 20250303 --to 20250314            # reaction delay of each symbol
    python burst_study/box_summary.py --from 20250303 --to 20250314            # average moves
    python sector_analysis_volatile_days/sector_deepdive.py --confirmed        # sector extension (downloads Nasdaq files from Box)
    python iceberg_orders/iceberg_test.py                                      # iceberg extension (needs the Feb 12-14 tick files, not included)
    python plumbing.py --data-dir box_results --bucket-min 15 --out-dir plumbing_results_15m    # fragility index

`plot_shield_report.py` draws its charts from `shield_results/`, the output of the shield backtest (`shield.py`). Neither is included in this repository.

`report/build_report.py` rebuilds the figures, tables and text of the core study. The final PDF was completed in LaTeX and adds the Order Wars and Applications sections. The script saves under the same PDF name, so keep a copy of the final report before running it.

<details>
<summary><b>Rebuild the daily files</b> (needs access to the course data on Box)</summary>

1. Allow about 10 GB of free disk and 16 GB of memory. A C++ compiler (`g++`) is optional and speeds up IEX.
2. Copy `.env.example` to `.env` (download app) and to `.env.upload` (upload app), and fill in each app's client ID and secret. Use one computer per login, because Box tokens renew themselves.
3. Log in once for each app:

       python burst_study/box_upload.py login        # redirect URI http://localhost:8765
       python burst_study/box_send.py login          # redirect URI http://localhost:8765/callback

4. Run:

       python burst_study/box_pipeline.py list                                    # dates with CME, IEX and Nasdaq
       python burst_study/box_pipeline.py run --days 20250303                     # one day
       python burst_study/box_pipeline.py run --from 2025-03-03 --to 2025-03-14   # a date range
       python burst_study/burst_view.py --day 20250303 --time 09:49:32 --show     # exact quotes around one burst
       python burst_study/box_send.py check --days 20250303                       # preview an upload
       python burst_study/box_send.py send --days 20250303                        # upload (never deletes or replaces)

Each day is downloaded, checked (size and SHA-1), processed and saved, and the raw files are then removed. Finished days are skipped; `--redo` repeats them.

</details>

<details>
<summary><b>What is in the daily files</b></summary>

- `bursts_<day>.csv`: one row per event, with time, direction, NQ move in points, and quiet or busy market.
- `reactions_<day>.csv`: one row per event, venue (XNAS, IEXG, XCME) and symbol.
  - `price_before`, `move_0ms` to `move_250ms`: price change in dollars (NQ in points).
  - `first_move_ms`: first price change in the direction NQ implies (opposite for SQQQ). `first_trade_ms`: first trade.
  - `buys_`, `sells_`, `trades_`, `buyvol_`, `sellvol_`: trades from 100 ms before the burst to 100 ms after it.
  - `act_-20` to `act_39`: quote updates and trades in each 1 ms step.

Column `set`: `fixed` means NQ moved at least 2.5 points in 5 ms; `vol` uses a threshold scaled by the previous day's volatility (`K_vol`); `random` marks comparison times without a burst.

IEX quotes wider than 20 bps are ignored. Nasdaq does not publish the side of trades against hidden orders and IEX publishes no side, so for those we compare the trade price with the mid-price.

</details>

## Data

- **The exchange data is licensed and is not in this repository.** Never commit captures, tick data, `.env` or `.env.upload`. Result files are on Illinois Box.
- **Missing days:** April 4 (the CME recording stops before the open), April 8 and April 9 (empty CME folders). We leave them out and do not fill them in. Because they fall in the April selloff, its most volatile part is only partly covered.
- **Sample sizes differ by section:** the main study uses 58 days. The shield uses 59, because April 4 has full Nasdaq data. Order Wars 556 lists all 61 trading days.

## Contributions

| Member | Work |
|---|---|
| **Dishant Sarvaiya** | Parser and CME data: parsing of the CME futures captures, and the pipeline that runs several days in parallel, checks the files and uploads them to Box (`main_parser/engine/pipeline_parse_and_upload.py`). NQ burst event study: burst detection, reaction measurement, Box pipeline and validation (`burst_study/`). Sector analysis (`sector_analysis_volatile_days/`) and iceberg test (`iceberg_orders/`). Core report and its build script (`report/`). |
| **Siddharth Verma** | Parser: the pcapkit toolkit for CME, Nasdaq and IEX (`main_parser/`). Order Wars and Order Wars 556: replayer, games and daily statistics (`order-wars/`). |
| **Pradeep Gandhe** | Applications: the defensive stale-quote shield (`plot_shield_report.py`) and the Market Plumbing Fragility Index (`plumbing.py`). |
| **All members** | Research question, final report and presentation. |

Order Wars art is by [Kenney](https://kenney.nl) and [0x72](https://0x72.itch.io) (CC0). References and data sources are listed in the final report.
