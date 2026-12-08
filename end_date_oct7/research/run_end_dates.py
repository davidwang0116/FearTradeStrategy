"""Strategy metrics when the backtest ends at the October 2026 QQQ peak, compared with later end dates.

QQQ's highest close was Oct 6, 2026; Oct 7 closed 0.25% lower. Every strategy is run once from each start date
through Dec 4, 2026, and the metrics are then cut at Oct 6, Oct 7, Oct 30 and Dec 4. The signals are causal, so a
run that stops at Oct 7 gives the same Oct 7 numbers (checked with --check-causal).

The put strategies live on the options-put-hedge branch (options/protective_put/). This script extracts that code
at a pinned commit into a temporary folder with `git archive`, adds Yahoo daily data from Nov 11 to Dec 4, 2026 to
its panel (and raw QQQ/SPY closes from Sep 12 on, which the put study's loader requires), and runs:
  * buy & hold QQQ, buy & hold 50/50 QQQ/SPY, and a 70/30 stock/T-bill mix rebalanced daily
  * v2 live (the frozen fear-tranche accumulator, no options) and v2 + calm 2x (strategy.py)
  * v2 + frozen put, 80% stock + 5%-below put, 90% stock + 5%-below put (options_overlay.py, central surface)
for a QQQ core and a 50/50 QQQ/SPY core.

Outputs in end_date_oct7/results/:
  oct7_metrics.csv           every strategy, both cores, both starts, ending Oct 7
  end_date_sensitivity.csv   the same at all four end dates, with the Sharpe gap to buy & hold QQQ
  put_cost_by_year.csv       premium paid and net put P&L per year through Oct 7 (QQQ core, 2007 start)

Run from anywhere inside the repo (needs the options-put-hedge commit locally, e.g. after `git fetch`):
    python end_date_oct7/research/run_end_dates.py
"""
import argparse
import io
import subprocess
import sys
import tarfile
import tempfile
import warnings
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
ROOT = STUDY.parent
YAHOO = STUDY / "data" / "yahoo_daily_2025-01-02_2026-12-04.csv"
RESULTS = STUDY / "results"

PUT_COMMIT = "1cc3663"          # options-put-hedge: "Move the protective-put study into options/protective_put/"
REAL_QLD_FROM = "2026-09-12"    # the panel's ret_qld after this date is replaced with real QLD returns
LAST = "2026-12-04"
STARTS = {"2007": "2007-02-01", "2020": "2019-12-31"}
ENDS = {"Oct 6": "2026-10-06", "Oct 7": "2026-10-07", "Oct 30": "2026-10-30", "Dec 4": LAST}
PUT_CELLS = [("v2 live (no put)", "unhedged"), ("v2 + frozen put", "frozen"),
             ("80% stock + 5%-below put", "core-0.80-put-0.95"), ("90% stock + 5%-below put", "core-0.90-put-0.95")]


def extract_put_code(dest):
    """Unpack the options-put-hedge tree at PUT_COMMIT into dest."""
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", PUT_COMMIT],
                         check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        if hasattr(tarfile, "data_filter"):         # Python 3.11.4+
            t.extractall(dest, filter="data")
        else:
            t.extractall(dest)


def extend_data(tree):
    """Splice the Yahoo data onto the panel and the raw ETF closes inside the extracted tree."""
    Y = pd.read_csv(YAHOO, index_col=0, parse_dates=True)
    panel_path = tree / "data" / "panel.csv"
    P = pd.read_csv(panel_path, index_col=0, parse_dates=True)
    E = P.reindex(P.index.union(Y.index))
    for col in ["qqq", "spy"]:                       # chain Yahoo adjusted returns onto the panel's last level
        last = P[col].last_valid_index()
        r = Y[col].pct_change().loc[last:].iloc[1:]
        E.loc[r.index, col] = P.loc[last, col] * (1 + r).cumprod()
    for col in ["vix", "vxn"]:                       # index levels need no chaining
        last = P[col].last_valid_index()
        E.loc[Y.loc[last:].index[1:], col] = Y.loc[last:, col].iloc[1:]
    E["vxn_backfilled"] = E["vxn_backfilled"].fillna(False).astype(bool)
    E["rf"] = E["rf"].fillna(0.0375)                 # 3-month T-bill held at its last value
    r, rf_d = E["qqq"].pct_change(), E["rf"] / 252
    E["ret_qqq"], E["ret_spy"] = r, E["spy"].pct_change()
    E["ret_qld"] = 2 * r - (rf_d + 0.006 / 252) - 0.0095 / 252        # same synthetic as data/build_dataset.py
    E["ret_tqqq"] = 3 * r - 2 * (rf_d + 0.006 / 252) - 0.0086 / 252
    q = Y["qld"].pct_change().loc[REAL_QLD_FROM:].dropna()
    E.loc[q.index, "ret_qld"] = q
    E.to_csv(panel_path)

    closes_path = tree / "data" / "raw" / "options_etf_closes.csv"
    O = pd.read_csv(closes_path, index_col=0, parse_dates=True)
    new = Y.loc[Y.index > O.index[-1], ["raw_qqq", "raw_spy"]]
    O = pd.concat([O, new]); O.index.name = "date"
    O.to_csv(closes_path)
    return E


def cut_inputs(tree, cut):
    """Drop every input row after `cut` (panel, raw closes, VIX3M, SKEW) so a rerun cannot see later data."""
    raw = tree / "data" / "raw"
    for path in [tree / "data" / "panel.csv", raw / "options_etf_closes.csv"]:
        d = pd.read_csv(path, index_col=0, parse_dates=True)
        d.loc[:cut].to_csv(path)
    for name in ["VIX3M_History.csv", "SKEW_History.csv"]:
        d = pd.read_csv(raw / name, index_col="DATE", parse_dates=True)
        d.loc[:cut].to_csv(raw / name, date_format="%m/%d/%Y")


def run_all(tree, last, ends):
    """Run every strategy from each start through `last`; return metrics at each end date and the put results."""
    sys.path.insert(0, str(tree / "options" / "protective_put" / "research"))
    import options_experiments as exp
    from options_overlay import run as orun, V2
    from strategy import Cfg, run as srun, bh
    from common import perf_stats

    exp.B_ = last
    exp.init()
    X = exp.D.copy(); X["r_cash"] = 0.0
    rf = X.rf
    reg = exp.registry()
    rows, put_runs = [], {}

    def add(core, start, name, nav, expo):
        for end, e in ends.items():
            n = nav.loc[:e]
            st = perf_stats(n, rf)
            rows.append(dict(core=core, start=start, end=end, end_date=e, strategy=name,
                             total_return=n.iloc[-1] / n.iloc[0] - 1, CAGR=st["CAGR"], Vol=st["Vol"],
                             Sharpe=st["Sharpe"], MaxDD=st["MaxDD"], Calmar=st["Calmar"], avg_exposure=expo))

    for core_name, core in [("QQQ", (("qqq", 1.0),)), ("50/50", (("qqq", .5), ("spy", .5)))]:
        for s, a in STARTS.items():
            add(core_name, s, "Buy & hold QQQ", bh(X, {"qqq": 1.0}, a, last), 1.0)
            if core_name == "50/50":
                add(core_name, s, "Buy & hold 50/50", bh(X, {"qqq": .5, "spy": .5}, a, last), 1.0)
                add(core_name, s, "70/30 rebalanced", bh(X, {"qqq": .35, "spy": .35, "cash": .3}, a, last), .7)
            else:
                add(core_name, s, "70/30 rebalanced", bh(X, {"qqq": .7, "cash": .3}, a, last), .7)
            calm = Cfg("calm", core=core, lev="qld", trend_guard=True, calm_lev=True,
                       tranche=0.075, tranche_step=0.92, lev_cap=0.30)
            res, _ = srun(X, calm, a, last)
            add(core_name, s, "v2 + calm 2x", res["nav"], res["expo"].mean())
            for label, cell in PUT_CELLS:
                _, hedge, _ = reg[cell]
                w = float(cell.split("-")[1]) if cell.startswith("core-") else .70
                res, _, _, led = orun(X, replace(V2, core=core, core_target=w), a, last,
                                      hedge=hedge, surface=exp.SURFACES["central"], capital=100000)
                add(core_name, s, label, res["nav"], res["expo"].mean())
                put_runs[(core_name, s, cell)] = res
    return pd.DataFrame(rows), put_runs


def put_cost(res, end):
    """Premium paid and net put P&L (cash flows plus change in mark) per calendar year, as a share of start NAV."""
    res = res.loc[:end]
    nav, flow, mark = res["nav"], res["opt_flow"], res["opt_mark"]
    yr = nav.index.year
    out = []
    for y in sorted(set(yr)):
        m = yr == y
        mark0 = mark[yr < y].iloc[-1] if (yr < y).any() else 0.0
        out.append(dict(year=y, premium_paid=-flow[m][flow[m] < 0].sum() / nav[m].iloc[0],
                        net_put_pnl=(flow[m].sum() + mark[m].iloc[-1] - mark0) / nav[m].iloc[0]))
    return pd.DataFrame(out)


def tidy(df):
    """Round floats to 4 places and turn -0.0 into 0.0 for the CSVs."""
    df = df.copy()
    cols = df.select_dtypes("float").columns
    df[cols] = df[cols].round(4) + 0.0
    return df


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check-causal", action="store_true",
                    help="also rerun with data cut at Oct 7 and confirm the Oct 7 metrics do not change")
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    RESULTS.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "put-branch"
        extract_put_code(tree)
        E = extend_data(tree)
        T, put_runs = run_all(tree, LAST, ENDS)
        if args.check_causal:
            cut_inputs(tree, ENDS["Oct 7"])
            T7, _ = run_all(tree, ENDS["Oct 7"], {"Oct 7": ENDS["Oct 7"]})
            a = T[T.end == "Oct 7"].reset_index(drop=True)
            cols = ["total_return", "CAGR", "Vol", "Sharpe", "MaxDD", "Calmar"]
            diff = (a[cols] - T7[cols]).abs().to_numpy().max()
            print(f"causal check: largest difference between the full run and a run stopped at Oct 7 = {diff:.2e}")

    qqq = E["qqq"]
    peak = qqq.loc["2026-09-01":LAST].idxmax()
    print(f"QQQ peak close {peak.date()}; Oct 7 {qqq.loc['2026-10-07'] / qqq.loc[peak] - 1:+.2%}, "
          f"Oct 30 {qqq.loc['2026-10-30'] / qqq.loc[peak] - 1:+.2%}, Dec 4 {qqq.loc[LAST] / qqq.loc[peak] - 1:+.2%}")

    bh_sharpe = T[T.strategy == "Buy & hold QQQ"].set_index(["core", "start", "end"]).Sharpe
    T["sharpe_minus_bh_qqq"] = T.Sharpe - bh_sharpe.reindex(pd.MultiIndex.from_frame(T[["core", "start", "end"]])).values
    tidy(T).to_csv(RESULTS / "end_date_sensitivity.csv", index=False)
    tidy(T[T.end == "Oct 7"].drop(columns="end")).to_csv(RESULTS / "oct7_metrics.csv", index=False)

    cost = []
    for label, cell in PUT_CELLS[1:3]:
        c = put_cost(put_runs[("QQQ", "2007", cell)], ENDS["Oct 7"])
        c.insert(0, "strategy", label)
        cost.append(c)
    C = pd.concat(cost, ignore_index=True)
    tidy(C).to_csv(RESULTS / "put_cost_by_year.csv", index=False)

    pd.set_option("display.width", 200)
    show = T[(T.core == "QQQ") & T.end.isin(["Oct 7", "Dec 4"])]
    print(show.pivot_table(index="strategy", columns=["start", "end"], values=["CAGR", "Sharpe"], sort=False).round(3))
    print(C.groupby("strategy")[["premium_paid", "net_put_pnl"]].mean().round(4))


if __name__ == "__main__":
    main()
