"""The only file a teammate has to edit. {day} is YYYYMMDD."""
import os
DATA = os.environ.get("FIN556_DATA", os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
FILES = dict(
    cme_quotes = DATA + "/cme_local/cme_l1_{day}.parquet",
    cme_trades = DATA + "/cme_local/cme_trades_{day}.parquet",
    nasdaq     = DATA + "/pull_local/stage/ticks_{day}.parquet",
    iex_levels = DATA + "/iex_local/iex_levels_{day}.parquet",
    iex_ticks  = DATA + "/iex_local/ticks_{day}.parquet",
)
CME_TO_NJ_MS = 4.5      # when a trader in New Jersey can act on a Chicago message (light alone needs 3.9 ms)
PORT = 8556
# symbols on the Correlations screen; change freely
CORR = "NQ ES QQQ TQQQ SQQQ NVDA AAPL MSFT AMZN META GOOGL TSLA AVGO AMD PLTR COIN MSTR COST PEP NVDL TSLL".split()
