"""Days, regimes and the stock universe. Writes config/sectors.csv and checks that every name has usable quotes on every day."""
import os
import numpy as np, pandas as pd
from . import series as S

DAYS = {"20250403": "bear", "20250410": "bear", "20250411": "bull", "20250422": "bull", "20250214": "normal", "20250218": "normal"}
REGIMES = ("bear", "bull", "normal"); BETA_DAYS = ("20250214", "20250218"); DROPPED = "20250423"   # fell during trading hours after a gap-up open
SECTORS = {
    "Semis_Hardware": "AVGO AMD INTC MU LRCX MRVL MCHP AMAT QCOM ON TXN ADI NXPI KLAC ASML ARM GFS AAPL CSCO CDW",
    "Software_IT": "MSFT PLTR MSTR ADBE APP CRWD PANW FTNT DDOG ZS TEAM WDAY MDB SNPS CDNS ADSK INTU ANSS ROP TTD CTSH",
    "Communication": "GOOGL META NFLX EA TTWO WBD CMCSA CHTR TMUS",
    "Cons_Discretionary": "AMZN PDD MELI BKNG ABNB DASH SBUX ROST LULU ORLY MAR",
    "Cons_Staples": "COST PEP MDLZ KDP KHC MNST CCEP",
    "Health_Care": "AMGN GILD VRTX REGN BIIB AZN ISRG DXCM GEHC IDXX",
    "Industrials": "HON CSX PCAR ODFL FAST CTAS PAYX ADP VRSK CPRT AXON",
    "Utilities": "CEG AEP EXC XEL",
    "Financials": "PYPL COIN",
    "Other": "BKR FANG LIN CSGP"}
REF = "QQQ"; CSV = os.path.join(S.ROOT, "config", "sectors.csv")


def write_config():
    rows = [("NQ", "Reference", "CME front-month future"), (REF, "Reference", "Nasdaq-100 ETF")]
    rows += [(s, sec, "illustrative: 2 names" if sec == "Financials" else "") for sec, names in SECTORS.items() for s in names.split()]
    t = pd.DataFrame(rows, columns=["symbol", "sector", "note"]); assert not t.symbol.duplicated().any()
    t.to_csv(CSV, index=False); return t


def check(bursts):
    """One row per symbol and day: quote coverage over the session, and the share of bursts at which the quote can be used."""
    out = []
    for day in DAYS:
        t0, t1 = S.session(day); g = np.arange(t0 + S.SEC, t1, S.SEC); st = bursts[bursts.day == day].start.to_numpy() - S.W
        for s in [REF] + [x for v in SECTORS.values() for x in v.split()]:
            q = S.quotes(day, s); r = dict(day=day, symbol=s, updates=0, covered=0., wide=np.nan, age_p50=np.nan, age_p99=np.nan)
            if len(q["ts"]):
                i = np.searchsorted(q["ts"], g, "right") - 1; age = np.where(i >= 0, (g - q["ts"][np.maximum(i, 0)]) / S.SEC, np.inf); w = np.where(i >= 0, q["bps"][np.maximum(i, 0)], np.nan)
                r.update(updates=int(((q["ts"] >= t0) & (q["ts"] < t1)).sum()), covered=float(np.mean(i >= 0)), wide=float(np.mean(w > S.MAX_BPS)), median_bps=float(np.nanmedian(w)), age_p50=float(np.median(age)), age_p99=float(np.quantile(age, .99)), age_max=float(age.max()))
                j = np.searchsorted(q["ts"], st, "right") - 1; a = np.where(j >= 0, (st - q["ts"][np.maximum(j, 0)]) / S.SEC, np.inf); wb = np.where(j >= 0, q["bps"][np.maximum(j, 0)], np.inf)
                r["burst_wide"] = float(np.mean(wb > S.MAX_BPS))
                for c in (1, 5, 10, 30, 60): r[f"burst_stale_{c}s"] = float(np.mean(a > c))
            out.append(r)
    return pd.DataFrame(out)
