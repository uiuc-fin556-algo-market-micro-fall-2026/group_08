# Order Wars 556

Group 8's order-book replayer for CME, Nasdaq and IEX. Pick any day and any moment, and watch every exchange message at its real nanosecond timestamp. Plug in a strategy and its signals appear on the replay.

**New here?** Read the two-page [walkthrough](WALKTHROUGH.pdf): every screen, every date, and how to add a strategy. The [results page](results/README.md) shows the main charts right here on GitHub.

## See the results (nothing to run)
1. Download this repository: green **Code** button, then **Download ZIP**. Unzip it.
2. Open `orderwars556/index.html` in a browser.

You get the finished numbers for every trading day, February 3 to April 30, 2025: Compare days, Day X-ray, Speed Test, Correlations, Campaign and Ripple. `results/daily_statistics.csv` has the daily table for Excel.

The replays and games in this copy use a **simulated** day, because exchange data cannot be posted here. The real replays of every day go to our team as one zip on Illinois Box. It opens the same way: unzip, then open `index.html`.

## Rebuild it from the raw files (optional)
1. `pip install numpy pyarrow pandas`
2. Open `config.py` and set `DATA` and the file names to where your parquet files are.
3. `python3 serve.py` opens the game with real replays. Any day opens on first use, in about a minute.
4. Optional: `bash build_all.sh` prepares every day in advance. `python3 corr.py` prepares the correlation heatmaps, and `python3 xray.py` the X-ray and Speed Test.

`python3 publish.py` and then `python3 report.py` refresh `results/`. `python3 rank_days.py` lists your days from most to least volatile.

## Add your strategy
Copy `strategies/demo_nq_jump.py`, change `on_message`, then run:

    python3 run_strategy.py strategies/my_strategy.py 20250407

Your code gets one message at a time, in the order a trader in New Jersey would see them. CME messages arrive 4.5 ms late (`CME_TO_NJ_MS` in `config.py`), so a strategy cannot see the future by accident. Return a signal like this:

    return Signal("BUY", "QQQ", "why")        # BUY, SELL, EXIT

**Not using Python?** Write `signals/<day>__<name>.csv` from any program, including Strategy Studio, and the game shows it:

    ts_ns,side,symbol,price,note,until_ns
    1744035255123456789,BUY,QQQ,500.00,NQ jumped,
    1744035255123456789,PULL_ASK,QQQ,,Price about to rise,1744035255138456789

`ts_ns` is nanoseconds since 1970 in UTC. `PULL_BID` and `PULL_ASK` last until `until_ns`.

| Included | What it is |
|---|---|
| `demo_nq_jump.py` | An example to copy. Not our strategy, and not tested for profit. |
| `quote_shield.py` | Our team's quote-pulling rules. Shared inside the team only, so it is not in the public repo. |

## Screens
| Group | Screen | Shows |
|---|---|---|
| Watch | Replay | Every message on three exchanges, the message tape, the trip from Chicago to New Jersey, and strategy signals |
| | Book Map | The IEX order book as a heatmap over time, with Nasdaq's bid and ask, NQ and trades on top |
| Play | Adverse Selection | You are the market maker. Pull your quote before you are hit at an old price, and compare with a strategy and with D_ant bot, who always takes the bad trades |
| | Read the Book | A frozen order book. Call the next price move, and see if you beat two simple rules |
| Measure | Compare days | Descriptive statistics for any days, side by side |
| | Day X-ray | Six charts: message gaps, price lifetimes, book imbalance, spreads, volatility by time scale, buying pressure. Compare any two days |
| | Speed Test | How long QQQ's old price survives after NQ jumps, for any reaction time |
| | Correlations | Heatmaps of what moves together, and who moves before or after NQ |

Keys on Replay: space plays, and the arrow keys step one message.

## What the files can show
CME and Nasdaq files hold the best price only; IEX has the full set of price levels, and we draw five. NQ bursts follow our report: 2.5 points within 5 ms.

## Data rule
Exchange data is licensed for UIUC coursework. `results/` holds finished numbers only: daily totals, averages, shares and correlations, plus half-hour averages of activity. `data/` and `signals/` hold real prices and messages, so git ignores them: **share them only through Illinois Box or OneDrive, never here.** That includes screenshots and screen recordings of real days. The `demo/` folder is random numbers from `demo_day.py` and is safe to publish.

Art: Kenney Tiny Battle (CC0), see `art/licenses`.
