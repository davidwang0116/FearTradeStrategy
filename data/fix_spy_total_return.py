"""Rebuild SPY as a reinvested total return and write data/panel_spytr.csv (data version 2).

Why: the SPY column in data/panel.csv comes from QuantConnect's TOTAL_RETURN normalization. In LEAN that
series is the raw close plus the dividends paid since the series began, added in dollars and never
reinvested. Dividends then sit in the price as cash that does not compound, so the panel understates both
the mean and the volatility of SPY. Diagnosis against Yahoo adjusted SPY (end_date_oct7/data, 2025-01-02 ->
2026-09-11): daily-return beta 0.871, residual 1.3 bp/day; the level fits raw SPY + a dollar offset that
steps up by the quarterly dividend (1.70-1.99 a share in 2024-26).

Fix: with the raw SPY close R_t (data/raw/options_etf_closes.csv, 2007-01-03 on), the accumulated dividends
are CD_t = panel_t - R_t. Because panel_t - panel_{t-1} = (R_t - R_{t-1}) + dividend_t, the reinvested
total return is
    r_t = (panel_t - panel_{t-1}) / (panel_{t-1} - CD_{t-1}) = (dR + dividend) / R_{t-1}.
CD_t is noisy day to day before ~2011 (the two closes come from different vendors), so it is smoothed into
a non-decreasing path (21-day rolling median, then running max). It enters only the denominator, so the
noise does not leak into returns. Before 2007-01-03 there is no raw close: CD is interpolated linearly from
0 at the series start (2005-01-31) to its 2007 value; those two years are flagged and not used by the
2007+ backtests.

Checks (printed): 2013-2022 annualized vs 12.42% (State Street SPY fact sheet, Dec 2022, NAV);
2022 vs -18.17% (NAV); 2025 overlap vs Yahoo adjusted SPY.

Run:  python data/fix_spy_total_return.py      ->  data/panel_spytr.csv
Use:  FEAR_PANEL=data/panel_spytr.csv python <any research script>   (research/common.load_panel reads it)
"""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "panel_spytr.csv"
YAHOO = ROOT / "end_date_oct7" / "data" / "yahoo_daily_2025-01-02_2026-12-04.csv"


def spy_total_return(panel_spy: pd.Series, raw_spy: pd.Series) -> tuple[pd.Series, pd.Series]:
    s = panel_spy.dropna()
    raw = raw_spy.reindex(s.index)
    cd = (s - raw).rolling(21, min_periods=1, center=True).median()
    first = raw.first_valid_index()
    pre = s.index < first
    # linear ramp from 0 at the series start to the first observed accumulated dividends
    ramp = np.linspace(0.0, cd.loc[first], pre.sum() + 1)[:-1]
    cd.loc[pre] = ramp
    cd = cd.ffill().cummax()
    r = s.diff() / (s - cd).shift(1)
    tr = (1 + r.fillna(0)).cumprod() * s.iloc[0]
    flag = pd.Series(pre, index=s.index)
    return tr, flag


def ann(x, a, b):
    x = x.loc[a:b].dropna()
    yrs = (x.index[-1] - x.index[0]).days / 365.25
    return (x.iloc[-1] / x.iloc[0]) ** (1 / yrs) - 1


def main():
    P = pd.read_csv(HERE / "panel.csv", index_col=0, parse_dates=True)
    raw = pd.read_csv(HERE / "raw" / "options_etf_closes.csv", index_col=0, parse_dates=True)["raw_spy"]
    tr, flag = spy_total_return(P["spy"], raw)
    Q = P.copy()
    Q["spy_qc_totalreturn"] = P["spy"]
    Q["spy"] = tr.reindex(P.index)
    Q["spy_tr_interpolated"] = flag.reindex(P.index).fillna(False).astype(bool)
    Q["ret_spy"] = Q["spy"].pct_change()
    Q.to_csv(OUT)

    print("SPY checks             panel (QC)   rebuilt")
    for lab, a, b, ref in [("2013-2022 ann.", "2012-12-31", "2022-12-30", "12.42% (fact sheet NAV)"),
                           ("2022", "2021-12-31", "2022-12-30", "-18.17% (NAV)"),
                           ("2007-02 -> 2026-09 ann.", "2007-02-01", "2026-09-11", "")]:
        print(f"  {lab:24s} {ann(P['spy'], a, b):8.2%}   {ann(Q['spy'], a, b):8.2%}   ref {ref}")
    if YAHOO.exists():
        y = pd.read_csv(YAHOO, index_col=0, parse_dates=True)["spy"]
        j = pd.concat([P["spy"].pct_change(), Q["spy"].pct_change(), y.pct_change()], axis=1, join="inner").dropna()
        j.columns = ["panel", "rebuilt", "yahoo"]
        for c in ["panel", "rebuilt"]:
            beta = np.polyfit(j["yahoo"], j[c], 1)[0]
            te = (j[c] - j["yahoo"]).std() * 1e4
            print(f"  vs Yahoo adj. 2025-26: {c:8s} beta {beta:.3f}, daily tracking error {te:.1f} bp")
    v = P["spy"].pct_change().loc["2007-02-01":].std() * np.sqrt(252), Q["spy"].pct_change().loc["2007-02-01":].std() * np.sqrt(252)
    print(f"  annualized vol 2007-2026: panel {v[0]:.1%}, rebuilt {v[1]:.1%}")
    print("wrote", OUT, "sha256", hashlib.sha256(OUT.read_bytes()).hexdigest()[:16])


if __name__ == "__main__":
    main()
