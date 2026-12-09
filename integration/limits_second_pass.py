"""Second pass on the risk limits: can anything within reach beat the first calibration on Sharpe or drawdown length?

Run in December 2026, after calibrate_limits.py had chosen its thresholds and after its out-of-sample and stress
windows had been seen, so nothing here is a clean out-of-sample test. It is a search for a clearly better in-sample
setting; calibrate_limits.py's choice stands unless one turns up.

Part 1, wider limits (2015-2019 only). VaR lookback 63 to 756 sessions, VaR limit 1% to 3%, a deeper drawdown cut
(dd_equity 30%), and the same stop-loss and daily-loss choices as the first pass: 8,379 runs.
Part 2, allocation together with the limits (every window, reported). Equity share 60-90%, QQQ share of the core
50/80/100%, trend guard on or off, VaR limit off to 2.5% at the 252-session lookback, the other limits at their
calibrated values: 168 settings x 7 windows (the blind window included). The first pass's base is 80% equity,
80% QQQ, trend guard on.

Feasible in-sample means max drawdown above -10% and daily volatility under 1%, the two targets the limits can meet.
Inputs and the SPY benchmark come from calibrate_limits.load_data(): the panel extended with Yahoo closes to 2026-11-10,
so window C runs to its end on 2026-10-30.

Outputs: integration/results/limits_second_pass_grid.csv and limits_second_pass_allocation.csv.
"""
import argparse
import multiprocessing as mp
from dataclasses import replace
from itertools import product
from pathlib import Path

import pandas as pd

import calibrate_limits as C
from allocation_study import cell_cfg

CALIBRATED = dict(lev_stop=0.15, max_dd=0.07, dd_equity=0.60, dd_resume=0.035, daily_loss=0.025, var_limit=0.0125,
                  var_window=252)
VAR_WINDOWS = (63, 126, 252, 378, 504, 756)
VAR_LIMITS = (0.01, 0.0125, 0.015, 0.0175, 0.02, 0.0225, 0.025, 0.03)
DRAWDOWN = ((0.0, 0.70, None),) + tuple((m, e, m * r) for m in (0.05, 0.07, 0.09) for e in (0.30, 0.45, 0.60)
                                        for r in (0.50, 0.75))
ALLOCATION = dict(equity=(0.60, 0.70, 0.80, 0.90), qqq=(0.5, 0.8, 1.0), trend_guard=(True, False),
                  var_limit=(0.0, 0.01, 0.0125, 0.015, 0.0175, 0.02, 0.025))

DATA = GATE = BASE = None                  # set in main() before the worker pool forks


def limit_grid():
    vars_ = [(252, 0.0)] + list(product(VAR_WINDOWS, VAR_LIMITS))
    for (var_window, var_limit), lev_stop, daily_loss, (max_dd, dd_equity, dd_resume) in product(
            vars_, (0.0, 0.15, 0.25), (0.0, 0.015, 0.025), DRAWDOWN):
        yield dict(var_window=var_window, var_limit=var_limit, lev_stop=lev_stop, daily_loss=daily_loss,
                   max_dd=max_dd, dd_equity=dd_equity, dd_resume=dd_resume)


def run_limits(kw):
    frame, trades = C.simulate(DATA, GATE, replace(BASE, **kw), "IS")
    m = C.window_metrics(frame, DATA.rf)
    return dict(kw, **m, risk_trades=int(trades.action.str.contains("risk|stop|drawdown").sum()))


def run_allocation(kw):
    others = {k: v for k, v in CALIBRATED.items() if k != "var_limit"}
    cfg = replace(cell_cfg(kw["equity"], kw["qqq"], "scaled"), trend_guard=kw["trend_guard"],
                  var_limit=kw["var_limit"], **others)
    rows = []
    for window in C.WINDOWS:
        frame, _ = C.simulate(DATA, GATE, cfg, window)
        m = C.window_metrics(frame, DATA.rf, DATA.r_spy_bench)
        rows.append(dict(kw, window=window, **m, **{f"meets_{k}": v for k, v in C.targets_met(m, window).items()}))
    return rows


def feasible(frame):
    return frame[(frame.max_drawdown > C.TARGETS["max_drawdown"]) & (frame.daily_vol < C.TARGETS["daily_vol"])]


def main():
    global DATA, GATE, BASE
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output", type=Path, default=C.HERE / "results")
    parser.add_argument("--workers", type=int, default=max(mp.cpu_count() - 1, 1))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    DATA, GATE = C.load_data()
    BASE = C.base_config()

    with mp.get_context("fork").Pool(args.workers) as pool:
        grid = pd.DataFrame(pool.map(run_limits, list(limit_grid()), chunksize=25))
        alloc = pd.DataFrame([row for rows in pool.map(run_allocation, [dict(zip(ALLOCATION, v)) for v in
                                                                        product(*ALLOCATION.values())])
                              for row in rows])
    grid.round(6).to_csv(args.output / "limits_second_pass_grid.csv", index=False)
    alloc.round(6).to_csv(args.output / "limits_second_pass_allocation.csv", index=False)

    pd.set_option("display.width", 220)
    ok = feasible(grid)
    print(f"Part 1: {len(grid)} in-sample runs, {len(ok)} feasible")
    print(ok.groupby("var_window").agg(best_sharpe=("sharpe", "max"), shortest_dd_months=("dd_months", "min"))
          .round(3).to_string())
    print("Most in-sample Sharpe, feasible:")
    print(ok.sort_values("sharpe", ascending=False).drop_duplicates(["sharpe", "dd_months"]).head(5)
          [["var_window", "var_limit", "sharpe", "max_drawdown", "dd_months", "daily_vol", "window_return"]]
          .round(4).to_string(index=False))
    print("Shortest longest drawdown, feasible:")
    print(ok.sort_values(["dd_months", "sharpe"], ascending=[True, False]).drop_duplicates(["sharpe", "dd_months"])
          .head(5)[["var_window", "var_limit", "sharpe", "max_drawdown", "dd_months", "daily_vol", "window_return"]]
          .round(4).to_string(index=False))

    keys = list(ALLOCATION)
    wide = alloc.pivot_table(index=keys, columns="window", values=["sharpe", "max_drawdown", "dd_months",
                                                                     "daily_vol", "window_return"])
    is_ok = wide[(wide["max_drawdown", "IS"] > -0.10) & (wide["daily_vol", "IS"] < 0.01)]
    top = is_ok.sort_values(("sharpe", "IS"), ascending=False).head(8)
    print(f"\nPart 2: {len(wide)} allocation settings, {len(is_ok)} feasible in-sample; most in-sample Sharpe:")
    print(top[["sharpe", "dd_months"]].round(2).to_string())
    print("First-pass base (80% equity, 80% QQQ, trend guard on, VaR 1.25%):")
    print(wide.loc[[(0.80, 0.8, True, 0.0125)], ["sharpe", "dd_months"]].round(2).to_string())


if __name__ == "__main__":
    main()
