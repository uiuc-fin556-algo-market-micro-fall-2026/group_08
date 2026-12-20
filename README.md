# Price Discovery Between Nasdaq-100 Futures and ETFs: Evidence from Price Bursts

**FIN 556 Algorithmic Market Microstructure, Fall 2026**<br>
Gies College of Business, University of Illinois Urbana-Champaign

**Group 8:** Dishant Sarvaiya, Siddharth Verma, Pradeep Gandhe<br>
**Professor:** David Lariviere

### Deliverables

- [Final Report](report/fin556_fall2026_grp08_final_report.pdf)
- [Final Presentation](presentation/fin556_fall2026_grp08_final_presentation.pdf)

### Contents

1. [Overview](#1-overview)
2. [Key Findings](#2-key-findings)
3. [Data](#3-data)
4. [Methodology](#4-methodology)
5. [Repository Structure](#5-repository-structure)
6. [Replication](#6-replication)
7. [Contributions](#7-contributions)

## 1. Overview

This study measures how quickly, and in what order, Nasdaq-100 related securities respond to sudden price moves in the E-mini Nasdaq-100 futures contract (NQ). Using exchange feeds from CME, Nasdaq and IEX with nanosecond timestamps, we identify 47,479 price bursts on 58 trading days between February 3 and April 30, 2025, and follow seven securities for 250 milliseconds after each one.

Two extensions examine sector responses and iceberg orders. Two applications use the results to protect passive quotes and to monitor market stress.

The study measures quotes and markouts. None of the results should be read as trading profits.

## 2. Key Findings

| Topic | Finding | Report section |
|---|---|---|
| Price leadership | NQ leads. QQQ first reacts after 3.5 ms (median), compared with 50 ms at random times. | 5.3, 5.5 |
| Pass-through | Index ETFs reflect about 90% of their stated leverage within 100 ms: 0.90 for QQQ, 2.74 for TQQQ and -2.75 for SQQQ. | 5.4 |
| Order of reactions | The order is a tendency and not a fixed sequence (Kendall's W = 0.52). QQQ reacts first in 50% of bursts. | 5.7 |
| News | The 10:00 minute, when many economic indicators are released, contains 8.3% of an average day's bursts. | 6 |
| Sectors | Semiconductors and hardware respond first, mainly because of high quote activity, which explains 76% of the differences across 99 stocks. | 7 |
| Iceberg orders | Iceberg-like fills are 4.2 times as frequent as expected in the first 100 ms. The evidence is suggestive and based on three days. | 8 |
| Stale-quote shield | Pulling only the endangered quote for 15 ms improves 100 ms markouts on 85% to 97% of days. | 9.1 |
| Fragility index (MPFI) | The index diagnoses current stress but gives no early warning of volatility. | 9.2 |

## 3. Data

| Source | Feed | Use |
|---|---|---|
| CME Group | MDP 3.0 | NQ futures, used to define the bursts |
| Nasdaq | TotalView-ITCH | ETF and stock quotes and trades |
| IEX | DEEP | Second venue for the same securities |

**Securities:** QQQ, TQQQ, SQQQ, NVDA, NVDL, TSLA and TSLL. The sector extension adds 99 Nasdaq stocks on six days.

**Coverage:** 58 of 61 trading days. April 4, 8 and 9 have no usable CME recording and are excluded without interpolation, so the most volatile part of the April selloff is only partly represented. The shield is tested on 59 days, because April 4 has complete Nasdaq data.

**Licensing:** the exchange data is licensed and is not included in this repository. Result files are stored on Illinois Box. Never commit market data, `.env` or `.env.upload`.

## 4. Methodology

1. **Burst detection.** A burst is an NQ mid-price move of at least 2.5 index points within 5 milliseconds. Triggers in the same direction within 100 milliseconds form one burst.
2. **Response measurement.** For each security we record the price change over 250 milliseconds, the first reaction and the order flow around the burst.
3. **Control sample.** The same measurements are repeated at randomly selected times.
4. **Inference.** Statistics are calculated by day and then averaged. In the main study, regressions weight each day equally and cluster standard errors by day.

## 5. Repository Structure

| Component | Location | Description | Report section |
|---|---|---|---|
| Feed parsers | [`main_parser/`](main_parser/README.md) | Converts raw CME, Nasdaq and IEX captures into Parquet tables | 3.2 |
| Order Wars | [`order-wars/`](order-wars/README.md) | Interactive order-book replay and the [nanosecond version](order-wars/orderwars556/README.md) | 3.4 |
| Event study | `burst_study/` | Burst detection, reaction measurement, charts and work log | 4 to 6 |
| Sector analysis | `sector_analysis_volatile_days/` | Responses of 99 stocks by sector and market regime | 7 |
| Iceberg test | `iceberg_orders/` | Iceberg-like fills around bursts | 8 |
| Stale-quote shield | `shield.py`, `plot_shield_report.py` | Shield backtest and its charts | 9.1 |
| Fragility index | `plumbing.py` | Market Plumbing Fragility Index (MPFI) | 9.2 |
| Report | `report/` | Final report, figures and the build script for the core study | |
| Presentation | `presentation/` | Final presentation | |

## 6. Replication

### 6.1 Setup

Python 3.10 or newer is required. Run all commands from the main folder.

    pip install -r requirements.txt

Download `FIN_556_Results` from Illinois Box and place its day folders in `box_results/`.

### 6.2 Analysis

| Step | Command |
|---|---|
| Average price response | `python burst_study/box_summary.py --from 20250303 --to 20250314` |
| Reaction delay by symbol | `python burst_study/burst_delay.py --from 20250303 --to 20250314` |
| Sector analysis | `python sector_analysis_volatile_days/sector_deepdive.py --confirmed` |
| Iceberg test | `python iceberg_orders/iceberg_test.py` |
| Stale-quote shield | `python shield.py --all`, then `python plot_shield_report.py` |
| Fragility index | `python plumbing.py --data-dir box_results --bucket-min 15 --out-dir plumbing_results_15m` |
| Core report | `python report/build_report.py` |

Notes:
- The sector analysis downloads CME and Nasdaq files from Box. The iceberg test needs the February 12 to 14 tick files, which are not included.
- `shield.py` downloads the CME and Nasdaq files of each day from Box and saves its output in `shield_results/`, which is not included. For a shorter run use `--from 2025-03-03 --to 2025-03-07`.
- `build_report.py` rebuilds the core study. The final report was completed in LaTeX and adds the Order Wars and Applications sections. The script saves under the same file name, so keep a copy of the final report before running it.

### 6.3 Interactive demonstration

No market data is needed.

- **Order Wars 556:** download and unzip this repository, then open `order-wars/orderwars556/index.html` in a browser. Statistics cover the actual trading days; the replays use a simulated day.
- **Order Wars:** run `python3 order-wars/play.py`, which uses a simulated order book.

### 6.4 Further detail

<details>
<summary><b>Rebuilding the daily files</b> (needs access to the course data on Box)</summary>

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
<summary><b>Contents of the daily files</b></summary>

- `bursts_<day>.csv`: one row per event, with time, direction, NQ move in points, and quiet or busy market.
- `reactions_<day>.csv`: one row per event, venue (XNAS, IEXG, XCME) and symbol.
  - `price_before`, `move_0ms` to `move_250ms`: price change in dollars (NQ in points).
  - `first_move_ms`: first price change in the direction NQ implies (opposite for SQQQ). `first_trade_ms`: first trade.
  - `buys_`, `sells_`, `trades_`, `buyvol_`, `sellvol_`: trades from 100 ms before the burst to 100 ms after it.
  - `act_-20` to `act_39`: quote updates and trades in each 1 ms step.

Column `set`: `fixed` means NQ moved at least 2.5 points in 5 ms; `vol` uses a threshold scaled by the previous day's volatility (`K_vol`); `random` marks comparison times without a burst.

IEX quotes wider than 20 bps are ignored. Nasdaq does not publish the side of trades against hidden orders and IEX publishes no side, so for those we compare the trade price with the mid-price.

</details>

## 7. Contributions

**Dishant Sarvaiya**
- Parser and CME data: parsing of the CME futures captures, and the pipeline that processes days in parallel, checks the files and uploads them to Box
- NQ burst event study: burst detection, reaction measurement and validation
- Sector analysis and iceberg order test
- Core report and its build script

**Siddharth Verma**
- Parser: the pcapkit toolkit for CME, Nasdaq and IEX
- Order Wars and Order Wars 556: order-book replay, interactive modules and daily statistics

**Pradeep Gandhe**
- Defensive stale-quote shield
- Market Plumbing Fragility Index (MPFI)

**All members**
- Research question, final report and final presentation

---

References and data sources are listed in the final report. Order Wars artwork: [Kenney](https://kenney.nl) and [0x72](https://0x72.itch.io) (CC0).
