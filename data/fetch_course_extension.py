"""Yahoo Finance daily bars (fetched 2026-12-09) that finish course window C and give a true SPY benchmark.

The panel (data/panel.csv) stops on 2026-09-11 for SPY, 2026-09-16 for VXN and 2026-09-25 for VIX, and the raw QQQ
closes the modeled put needs (data/raw/options_etf_closes.csv) stop on 2026-09-11. Window C runs to 2026-11-01.
The panel's "spy" column is also not SPY: its daily returns are 0.84-0.94 times SPY's in every year since 2007
(a damped S&P 500 proxy), while raw_spy in options_etf_closes.csv matches SPY's close exactly. So SPY comes from
2007 on, for the benchmark; QQQ, VIX and VXN only for 2026.

This script turns the four Yahoo chart downloads into data/raw/yahoo_closes_2026-12.csv and checks each series
against the one it extends on the dates both cover. integration/calibrate_limits.py splices it in after each
series' last panel date and measures the SPY benchmark with it; nothing else reads it, so data/panel.csv and every
published result stay as they are.

Download into one new, empty folder (period1 = 2007-01-01 for SPY and 2026-01-01 for the rest, period2 = 2026-12-09,
in UTC seconds):
  curl -sSf -A "Mozilla/5.0" -o SPY.json "https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=1167609600&period2=1796774400&interval=1d&events=div%7Csplit&includeAdjustedClose=true"
  for T in QQQ %5EVIX %5EVXN; do curl -sSf -A "Mozilla/5.0" -o "${T#%5E}.json" \
    "https://query1.finance.yahoo.com/v8/finance/chart/$T?period1=1767225600&period2=1796774400&interval=1d&events=div%7Csplit&includeAdjustedClose=true"; done
CBOE's own VIX/VXN history files were refused (Cloudflare), so VIX and VXN come from Yahoo too.

Run:  python -I data/fetch_course_extension.py <folder with SPY.json QQQ.json VIX.json VXN.json>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "raw" / "yahoo_closes_2026-12.csv"
FETCHED = "2026-12-09"                # that day's bar was still trading; it is dropped


def chart(path):
    """Daily close and adjusted close from one Yahoo v8 chart JSON, indexed by New York trading date."""
    result = json.loads(Path(path).read_text())["chart"]["result"][0]
    days = (pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
            .normalize().tz_localize(None))
    close = pd.Series(result["indicators"]["quote"][0]["close"], index=days, dtype=float)
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose")
    adj = pd.Series(adj, index=days, dtype=float) if adj is not None else close
    return close, adj


def compare(name, ours, theirs, returns=False):
    both = pd.concat([ours, theirs], axis=1, join="inner").dropna()
    if returns:
        both = both.pct_change().dropna()
    diff = (both.iloc[:, 1] - both.iloc[:, 0]).abs()
    corr = both.corr().iloc[0, 1]
    print(f"{name:28s} {both.index[0].date()}..{both.index[-1].date()} n={len(both):3d} corr={corr:.6f} "
          f"median |diff|={diff.median():.6f} max |diff|={diff.max():.6f}")
    return corr


def main(folder):
    folder = Path(folder)
    spy_close, spy_adj = chart(folder / "SPY.json")
    qqq_close, qqq_adj = chart(folder / "QQQ.json")
    vix, _ = chart(folder / "VIX.json")
    vxn, _ = chart(folder / "VXN.json")
    ext = pd.DataFrame(dict(spy_adj=spy_adj, spy_close=spy_close, qqq_adj=qqq_adj, qqq_close=qqq_close,
                            vix=vix, vxn=vxn)).dropna(how="all").sort_index()
    ext = ext[(ext.index.dayofweek < 5) & (ext.index < FETCHED)]
    ext.index.name = "date"

    panel = pd.read_csv(ROOT / "panel.csv", index_col=0, parse_dates=True)
    raw = pd.read_csv(ROOT / "raw" / "options_etf_closes.csv", index_col="date", parse_dates=True)
    vix_raw = pd.read_csv(ROOT / "raw" / "vix_daily.csv", index_col="DATE", parse_dates=True)["CLOSE"]
    checks = [
        compare("SPY adj vs panel spy (ret)", panel.spy, ext.spy_adj, returns=True),
        compare("QQQ adj vs panel qqq (ret)", panel.qqq, ext.qqq_adj, returns=True),
        compare("QQQ close vs raw_qqq", raw.raw_qqq, ext.qqq_close),
        compare("SPY close vs raw_spy", raw.raw_spy, ext.spy_close),
        compare("VIX vs vix_daily", vix_raw, ext.vix),
        compare("VXN vs panel vxn (QC)", panel.vxn.where(~panel.vxn_backfilled.astype(bool)), ext.vxn),
    ]
    if min(checks) < 0.99:
        raise SystemExit("a downloaded series disagrees with the one it extends; not writing the extension")
    ext.round(6).to_csv(OUT)
    print(f"wrote {OUT.relative_to(ROOT.parent)}: {ext.index[0].date()}..{ext.index[-1].date()}, {len(ext)} rows")


if __name__ == "__main__":
    main(sys.argv[1])
