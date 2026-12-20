# Order Wars

An order book replay that looks like a battle. Buyers stand on the left, sellers on the right, and the front line is the price. Every soldier is resting size from a recorded book; sweeps fly in as helicopters, pulled orders vanish as ghosts, refills show up as icebergs. Around it sit a normal price ladder, a size heat map, volume at price and a map of nearby levels.

It replays recorded **CME**, **Nasdaq** and **IEX** days. It is a study tool: there is no live feed, no account and no way to place an order.

## Order Wars 556: every message, and the results for every day

The [orderwars556](orderwars556) folder is the FIN 556 Group 8 version. It replays CME, Nasdaq and IEX message by message at nanosecond time, and holds finished statistics for each trading day. **Nothing to run:** choose **Code**, then **Download ZIP**, unzip, and open `orderwars556/index.html`.

The rest of this page is about the original replay, which shows one picture per second.

## Play in one minute

You need Python 3.9 or newer. Nothing to install.

```bash
python3 play.py
```

It opens http://127.0.0.1:8812. On the first run it writes a small **invented** demo (`SPARK` and `ROCKET`), so you can look around without any market data. The demo is labelled as invented on screen. The first load needs internet, because the page fetches the Phaser game library from a CDN.

Pick a name, pick a day, press play, choose 1x to 30x. "How to read the battle" explains every figure, and "3D view" shows the same book in 3D.

On Windows, use WSL for the parsers (and `tzdata` from pip if you run the game in plain Windows Python).

## Use your own captures

**1. Build the parsers** (needs `g++` or clang and, to read `.zst` directly, libzstd):

```bash
bash parsers/build.sh
```

**2. Turn a day of captures into a tape.** Give one command all the files of that day, in time order:

```bash
python3 make_tape.py nasdaq --symbols QQQ,TQQQ path/to/day/*.pcap.zst
```

```bash
python3 make_tape.py cme --secids NQM5=42005804 --display-factor 0.01 path/to/day/*.pcap.zst
```

```bash
python3 make_tape.py iex --symbols QQQ path/to/DEEP1.0.pcap.gz
```

**3. Play:** `python3 play.py`. New tapes appear under the venue's name.

| | Feed | Capture format | What to know |
|---|---|---|---|
| `nasdaq` | TotalView-ITCH 5.0 over MoldUDP64 | pcap | The files must start by 04:00 New York time with nothing missing |
| `cme` | MDP 3.0 (Globex), book by price | pcap | Pick contracts by SecurityID |
| `iex` | DEEP 1.0 | pcap or pcapng | One whole-day file; IEX does not publish order counts |

Useful options: `--date 2025-04-02 --start 09:30 --end 11:00` keeps part of the day (New York time; the files still have to start at the beginning). `--pin 2,3,4` pins the three threads to cores on Linux.

- **Missing messages.** Nasdaq and IEX send changes only. If a stretch is missing, dead orders stay in the book, so `make_tape.py` refuses to write that tape and says what is missing. `--allow-gaps` overrides it, at your own risk. CME has no such check here: its book repairs itself as levels update, so treat the first moments of a capture, or after a hole, with care.
- **CME SecurityID.** It is in CME's instrument definitions (secdef) and changes with every contract. `NQM5=42005804` is the June 2025 Nasdaq-100 future. `--display-factor` is what raw prices are multiplied by: 0.01 for the equity-index futures; look it up for anything else.
- **Days** are New York calendar dates, for CME too, so a Globex evening session is split at midnight.

## What is in a tape

`data/tapes/<VENUE>/<date>/<SYMBOL>.csv`, one row for each second in which something changed:

`ts, symbol, ltp, volume, tbq, tsq, bp1, bq1, bo1 ... bp5, bq5, bo5, ap1, aq1, ao1 ... ap5, aq5, ao5`

That is the time (Unix seconds), last price, volume so far, total resting buy and sell size, then price, size and number of orders for five levels a side. "Total resting" means all displayed size within 1% of the best price on Nasdaq and IEX, and the ten published levels on CME. Any other source works too if you write this format.

## Read it with care

- One snapshot a second. Anything faster than that is not visible, so this is not a latency or queue-position tool.
- Each venue is only its own book. Nasdaq's QQQ is not the whole market's QQQ, and the same goes for its volume.
- Whether a trade was a buy or a sell is **estimated** from the price and the book.
- Icebergs, pulled orders and sweeps are **guesses** from one-second changes in the book. "Minefields" are assumed stop levels: nobody can see real stops.
- The carry-over banner, morale and the momentum cone are game rules. They are untested and are not forecasts. Nothing here is investment advice.

## Keep exchange data out of git

Exchange captures, and tapes made from them, are licensed. `.gitignore` blocks `data/`, captures and CSV files, and a test checks that none are tracked. Please keep it that way, and share code, not data.

## What is where

| | |
|---|---|
| `play.py` | starts the game (`--port`, `--no-browser`) |
| `make_tape.py` | captures to tapes |
| `parsers/` | three C++ parsers: reader, parser and writer on separate threads |
| `orderwars/` | the local server, tape reading, pattern detection, demo maker (Python standard library only) |
| `web/` | the game page |
| `art/` | the CC0 art the sprites come from |
| `tests/` | `python3 -m unittest discover tests` (uses invented data only) |

The server listens on 127.0.0.1 only and refuses requests from other sites. Set `ORDERWARS_DATA` to keep tapes in another folder.

## Credits

Pixel art and 3D models: [Kenney](https://kenney.nl) and [0x72](https://0x72.itch.io), both CC0. Game library: [Phaser 3](https://phaser.io), MIT.
