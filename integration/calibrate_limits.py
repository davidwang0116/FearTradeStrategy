"""Calibrate the MATH 585 risk-limit thresholds on 2015-2019 only, then report every course window.

Base: the integrated configuration (80% equity, 80/20 QQQ/SPY core, reserve-scaled ladder, VIX >= 24-and-easing
tranche gate, frozen 12-month 85% put on the central surface), $10,000,000, each window a fresh run. Windows and
capital come from qc/course_windows.py, the limits from qc/risk_limits.py through research/strategy.py.

Selection rule (in-sample only): count the in-sample targets met (Sharpe >= 1.0, max drawdown above -10%, longest
drawdown under 4 months, daily volatility under 1%); take the most targets, then the highest in-sample Sharpe. Many
settings tie exactly, because a limit that never binds in 2015-2019 leaves the run unchanged. Ties go to the setting
with all four limits armed (the guide requires them), then to the tightest triggers (lowest lev_stop, max_dd,
daily_loss, var_limit), then to the milder drawdown response (higher dd_equity, then dd_resume = max_dd / 2).
The first version broke ties toward the fewest limits instead; that twin ("VaR only") is still reported. Out-of-sample
and stress windows are only reported, never used to choose.

Data: data/panel.csv, extended past each source's last close (2026-09-11 for SPY, raw QQQ and VXN) with the Yahoo
closes in data/raw/yahoo_closes_2026-12.csv (data/fetch_course_extension.py), so window C runs to its end on
2026-10-30. Nothing up to 2026-09-11 changes.

Benchmark: the guide scores each window's return against SPY's. spy_return is buy-and-hold SPY from the window's
first close to its last, from SPY's dividend-adjusted Yahoo closes. It is not the panel's "spy" column, which is a
damped S&P 500 proxy: its daily returns are 0.84-0.94 times SPY's in every year since 2007. The strategy's 20% SPY
sleeve still uses the panel's series, so every published run stays comparable; the "calibrated, true SPY" rows
rerun the selected thresholds with SPY's own returns in the core.

Outputs: integration/results/limits_grid.csv (every in-sample run) and limits_windows.csv (limits off, the selected
thresholds, the VaR-only twin and the true-SPY rerun in each window). limits_second_pass.py widens the search after
the fact.
"""
import argparse
from dataclasses import replace
from itertools import product
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / path) for path in
                ("allocation/research", "options/protective_put/research", "research", "qc")]

from allocation_study import cell_cfg  # noqa: E402
from common import build_signals, load_panel, perf_stats  # noqa: E402
from course_windows import CAPITAL, WINDOWS  # noqa: E402
from integrated_put import ModeledPut  # noqa: E402
from options_model import CENTRAL  # noqa: E402
from strategy import prepare, run  # noqa: E402

STRESS = ("STRESS_2020", "STRESS_2025")
TARGETS = dict(sharpe_is=1.0, sharpe_oos=0.6, max_drawdown=-0.10, dd_months=4.0, daily_vol=0.01, stress_loss=-0.15)
TARGET_NAMES = ("sharpe", "max_drawdown", "dd_months", "daily_vol", "stress_loss")
LIMIT_KEYS = ("lev_stop", "max_dd", "dd_equity", "dd_resume", "daily_loss", "var_limit")
GRID = dict(
    lev_stop=(0.0, 0.15, 0.25),
    drawdown=((0.0, 0.70, None),) + tuple((m, e, m * r) for m in (0.05, 0.07, 0.09) for e in (0.40, 0.60)
                                          for r in (0.50, 0.75)),
    daily_loss=(0.0, 0.015, 0.025),
    var_limit=(0.0, 0.01, 0.0125, 0.015, 0.0175, 0.02, 0.025),
)


def base_config():
    return replace(cell_cfg(.80, .80, "scaled"), name="integrated: 80% equity, 80/20, scaled, VIX gate, 85% put")


RAW = ROOT / "data" / "raw"
EXTENSION = RAW / "yahoo_closes_2026-12.csv"      # data/fetch_course_extension.py


def splice(series, after, values):
    """`series` up to `after`, then `values` on the later dates (the panel's own values are kept up to `after`)."""
    late = series.index > after
    out = series.copy()
    out[late] = values.reindex(series.index[late]).to_numpy()
    return out


def load_data(spy="panel"):
    """Course-window inputs: the panel, extended past each source's last close with the Yahoo closes.

    The splice starts the day after each source's last close (SPY and raw QQQ 2026-09-11, QC's VXN 2026-09-11, VIX
    2026-09-22); the panel's forward-filled VIX/VXN placeholders after those dates are replaced. Nothing up to those
    dates changes. spy="yahoo" swaps the panel's damped SPY proxy for SPY's dividend-adjusted closes in the core as
    well (a sensitivity; the calibration uses the panel's series). r_spy_bench is always the true SPY total return.
    """
    ext = pd.read_csv(EXTENSION, index_col="date", parse_dates=True)
    panel = load_panel()
    spy_end = panel.spy.last_valid_index()
    if spy == "yahoo":
        panel["spy"] = ext.spy_adj.reindex(panel.index)
        panel["ret_spy"] = panel.spy.pct_change(fill_method=None)
    elif spy == "panel":
        panel["spy"] = splice(panel.spy, spy_end, panel.spy[spy_end] * ext.spy_adj / ext.spy_adj[spy_end])
        panel["ret_spy"] = splice(panel.ret_spy, spy_end, panel.spy.pct_change(fill_method=None))
    else:
        raise ValueError(f"spy must be 'panel' or 'yahoo', not {spy!r}")
    vxn_end = pd.read_csv(RAW / "qc_mood_dca_daily.csv", encoding="utf-8-sig", usecols=["time", "vxn"],
                          index_col="time", parse_dates=True).vxn.last_valid_index()
    vix_raw = pd.read_csv(RAW / "vix_daily.csv", usecols=["DATE", "CLOSE"], index_col="DATE", parse_dates=True)["CLOSE"]
    panel["vxn"] = splice(panel.vxn, vxn_end, ext.vxn)
    panel["vix"] = splice(panel.vix, vix_raw.index[-1], ext.vix)
    data = prepare(panel, build_signals(panel))
    raw_qqq = pd.read_csv(RAW / "options_etf_closes.csv", usecols=["date", "raw_qqq"], index_col="date",
                          parse_dates=True).raw_qqq.reindex(data.index)
    data["raw_qqq"] = splice(raw_qqq, raw_qqq.last_valid_index(), ext.qqq_close)
    data["r_spy_bench"] = ext.spy_adj.dropna().pct_change().reindex(data.index)
    vix = splice(vix_raw.reindex(data.index), vix_raw.index[-1], ext.vix)
    return data, vix.ge(24) & vix.lt(vix.shift(20))


def longest_drawdown_months(nav):
    """Longest spell below a running peak, from the peak's date to the first close back at it (or the last close)."""
    peak, start, longest = -np.inf, None, 0
    for t, v in nav.items():
        if v >= peak:
            if start is not None:
                longest = max(longest, (t - start).days)
            peak, start = v, None
            peak_date = t
        elif start is None:
            start = peak_date
    if start is not None:
        longest = max(longest, (nav.index[-1] - start).days)
    return longest / 30.4375


def spy_return(r_spy, sessions):
    """Buy-and-hold SPY from the first to the last of `sessions` (the first session's own return is not earned)."""
    r = r_spy.reindex(sessions[1:])
    return float((1 + r).prod() - 1) if r.notna().all() else np.nan


def window_metrics(frame, rf, r_spy=None):
    nav = frame.nav
    stats = perf_stats(nav, rf)
    out = dict(first=nav.index[0].date(), last=nav.index[-1].date(), sessions=len(nav), sharpe=stats["Sharpe"],
               max_drawdown=stats["MaxDD"], dd_months=longest_drawdown_months(nav),
               daily_vol=nav.pct_change().std(), window_return=nav.iloc[-1] / nav.iloc[0] - 1,
               avg_exposure=frame.expo.mean())
    if r_spy is not None:
        spy = spy_return(r_spy, nav.index)
        out.update(spy_return=spy, vs_spy=out["window_return"] - spy)
    return out


def targets_met(m, window):
    """Pass/fail for each guide target that applies to `window` (stress windows: loss = max drawdown in the window)."""
    if window in STRESS:
        return dict(stress_loss=bool(m["max_drawdown"] > TARGETS["stress_loss"]))
    sharpe = TARGETS["sharpe_is"] if window == "IS" else TARGETS["sharpe_oos"]
    return dict(sharpe=bool(m["sharpe"] >= sharpe), max_drawdown=bool(m["max_drawdown"] > TARGETS["max_drawdown"]),
                dd_months=bool(m["dd_months"] < TARGETS["dd_months"]),
                daily_vol=bool(m["daily_vol"] < TARGETS["daily_vol"]))


def simulate(data, gate, cfg, window):
    start, end = WINDOWS[window]
    frame, trades = run(data, cfg, start, end, CAPITAL, tranche_entry=gate, overlay=ModeledPut(CENTRAL))
    return frame, trades


def grid_configs(base):
    for lev_stop, (max_dd, dd_equity, dd_resume), daily_loss, var_limit in product(*GRID.values()):
        yield replace(base, lev_stop=lev_stop, max_dd=max_dd, dd_equity=dd_equity, dd_resume=dd_resume,
                      daily_loss=daily_loss, var_limit=var_limit)


def thresholds(cfg):
    out = {k: getattr(cfg, k) for k in LIMIT_KEYS}
    if not cfg.max_dd:
        out["dd_equity"] = out["dd_resume"] = None          # unused while the drawdown limit is off
    return out


def calibrate(data, gate, base):
    rows = []
    for cfg in grid_configs(base):
        frame, trades = simulate(data, gate, cfg, "IS")
        m = window_metrics(frame, data.rf)
        met = targets_met(m, "IS")
        rows.append(dict(**thresholds(cfg), **m, targets_met=sum(met.values()), **{f"meets_{k}": v for k, v in met.items()},
                         limits_on=sum(getattr(cfg, k) > 0 for k in ("lev_stop", "max_dd", "daily_loss", "var_limit")),
                         risk_trades=int(trades.action.str.contains("risk|stop|drawdown").sum())))
    grid = pd.DataFrame(rows)
    return grid, rank(grid).index[0]


def rank(grid, most_limits=True):
    """In-sample ranking: targets met, Sharpe, then the tie-breaks in the module docstring."""
    keys = ["targets_met", "sharpe", "limits_on", "lev_stop", "max_dd", "daily_loss", "var_limit", "dd_equity",
            "dd_resume"]
    up = [False, False, not most_limits, True, True, True, True, False, True]
    return grid.assign(sharpe=grid.sharpe.round(12)).sort_values(keys, ascending=up, kind="stable", na_position="last")


def fmt(x, kind):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "–"
    return {"pct": f"{x:.1%}", "pp": f"{x:.2%}", "num": f"{x:.2f}", "mo": f"{x:.1f}"}[kind]


def report(windows, chosen):
    lines = ["Selected thresholds (calibrated on 2015-2019 only): " +
             ", ".join(f"{k}={'off' if v in (0, None) else v}" for k, v in chosen.items()), "",
             "| Window | Dates | Limits | Sharpe | Max DD | Longest DD (months) | Daily vol | Return | SPY | Targets met |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in windows.itertuples():
        flags = {k: getattr(r, f"meets_{k}", None) for k in TARGET_NAMES}
        met = [k for k, v in flags.items() if isinstance(v, (bool, np.bool_)) and v]
        missed = [k for k, v in flags.items() if isinstance(v, (bool, np.bool_)) and not v]
        lines.append(f"| {r.window} | {r.first} → {r.last} | {r.limits} | {fmt(r.sharpe, 'num')} | "
                     f"{fmt(r.max_drawdown, 'pct')} | {fmt(r.dd_months, 'mo')} | {fmt(r.daily_vol, 'pp')} | "
                     f"{fmt(r.window_return, 'pct')} | {fmt(r.spy_return, 'pct')} | {len(met)}/{len(met) + len(missed)}"
                     f"{' (missed: ' + ', '.join(missed) + ')' if missed else ''} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output", type=Path, default=HERE / "results")
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)

    data, gate = load_data()
    base = base_config()
    grid, best = calibrate(data, gate, base)
    grid.to_csv(output / "limits_grid.csv", index=False)

    def config(i):
        chosen = {k: (None if pd.isna(grid.loc[i, k]) else float(grid.loc[i, k])) for k in LIMIT_KEYS}
        return chosen, replace(base, **{k: (v if v is not None else getattr(base, k)) for k, v in chosen.items()})
    chosen, selected = config(best)
    _, fewest = config(rank(grid, most_limits=False).index[0])

    true_spy, _ = load_data(spy="yahoo")
    rows = []
    for window in WINDOWS:
        for label, cfg, inputs in (("off", base, data), ("calibrated", selected, data),
                                   ("VaR only (tie)", fewest, data), ("calibrated, true SPY", selected, true_spy)):
            frame, _ = simulate(inputs, gate, cfg, window)
            m = window_metrics(frame, data.rf, data.r_spy_bench)
            met = targets_met(m, window)
            rows.append(dict(window=window, limits=label, **m, **{f"meets_{k}": v for k, v in met.items()},
                             **thresholds(cfg)))
    windows = pd.DataFrame(rows)
    windows.to_csv(output / "limits_windows.csv", index=False)
    top = rank(grid)
    pd.set_option("display.width", 200)
    print(f"{len(grid)} in-sample configurations; best in-sample Sharpe {grid.sharpe.max():.3f}, "
          f"shortest longest drawdown {grid.dd_months.min():.1f} months, "
          f"configs meeting all four in-sample targets: {(grid.targets_met == 4).sum()}")
    print(top.head(10)[list(LIMIT_KEYS) + ["sharpe", "max_drawdown", "dd_months", "daily_vol", "targets_met"]]
          .round(4).to_string(index=False))
    print()
    print(report(windows, chosen))


if __name__ == "__main__":
    main()
