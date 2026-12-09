"""Why do some course windows miss their targets? Market regime, fear and what came after each window.

For every course window this reports, with the calibrated thresholds and with the limits off:
  regime        share of sessions in fear (composite percentile p >= 0.80, the tranche threshold; and VIX >= 24),
                the percentile on the window's last session, and SPY/QQQ's own Sharpe, drawdown and return
  activity      fear tranches, QLD buys and VaR cuts inside the window, and average equity exposure
  afterwards    the same fresh account kept running 6 and 12 months past the window's end (where data exist),
                against SPY over the same dates
and, for the in-sample window, every drawdown longer than 3 months with the fear share inside it.

It reads the same inputs as calibrate_limits.py and changes nothing. Outputs: integration/results/window_regimes.csv,
window_afterwards.csv, is_drawdowns.csv, and figures/fig_course_windows.{png,pdf}.
"""
from dataclasses import replace

import matplotlib
import numpy as np
import pandas as pd

import calibrate_limits as C
import matplotlib.dates

from common import perf_stats, plt

CALIBRATED = dict(lev_stop=0.15, max_dd=0.07, dd_equity=0.60, dd_resume=0.035, daily_loss=0.025, var_limit=0.0125)
FEAR_P = 0.80
FIGURES = C.ROOT / "figures"


def buy_and_hold(r, sessions):
    """NAV of a buy-and-hold position bought at the first session's close."""
    r = r.reindex(sessions).fillna(0.0)
    r.iloc[0] = 0.0
    return (1 + r).cumprod()


def counts(trades):
    a = trades.action
    return dict(tranches=int((a == "tranche").sum()), qld_buys=int(a.str.startswith("buy qld").sum()),
                var_cuts=int(a.str.contains("VaR").sum()), restores=int((a == "risk restore").sum()))


def regime(data, gate, window):
    a, b = C.WINDOWS[window]
    w = data.loc[a:b].dropna(subset=["r_qqq", "r_spy"])
    vix = data.vix_level.loc[w.index]
    spy = buy_and_hold(data.r_spy_bench, w.index)
    qqq = buy_and_hold(data.r_qqq, w.index)
    s, q = perf_stats(spy, data.rf), perf_stats(qqq, data.rf)
    return dict(window=window, sessions=len(w), fear_share=float((w.p >= FEAR_P).mean()),
                vix24_share=float((vix >= 24).mean()), vix_max=float(vix.max()), p_last=float(w.p.iloc[-1]),
                spy_return=float(spy.iloc[-1] - 1), spy_sharpe=s["Sharpe"], spy_max_dd=s["MaxDD"],
                spy_dd_months=C.longest_drawdown_months(spy), qqq_return=float(qqq.iloc[-1] - 1),
                qqq_sharpe=q["Sharpe"], qqq_max_dd=q["MaxDD"])


def main():
    data, gate = C.load_data()
    data["vix_level"] = C.splice(
        pd.read_csv(C.RAW / "vix_daily.csv", usecols=["DATE", "CLOSE"], index_col="DATE",
                    parse_dates=True)["CLOSE"].reindex(data.index),
        pd.Timestamp("2026-09-22"), pd.read_csv(C.EXTENSION, index_col="date", parse_dates=True).vix)
    base = C.base_config()
    configs = {"calibrated": replace(base, **CALIBRATED), "off": base}

    rows, after, frames = [], [], {}
    for window in C.WINDOWS:
        reg = regime(data, gate, window)
        for label, cfg in configs.items():
            frame, trades = C.simulate(data, gate, cfg, window)
            frames[window, label] = frame
            m = C.window_metrics(frame, data.rf, data.r_spy_bench)
            rows.append(dict(reg, limits=label, sharpe=m["sharpe"], max_drawdown=m["max_drawdown"],
                             dd_months=m["dd_months"], window_return=m["window_return"], avg_exposure=m["avg_exposure"],
                             **counts(trades)))
            start, end = C.WINDOWS[window]
            last = frame.index[-1]
            for months in (6, 12):
                stop = last + pd.DateOffset(months=months)
                if stop > data.r_spy_bench.last_valid_index():
                    continue
                longer, _ = C.run(data, cfg, start, stop.strftime("%Y-%m-%d"), C.CAPITAL, tranche_entry=gate,
                                  overlay=C.ModeledPut(C.CENTRAL))
                spy = buy_and_hold(data.r_spy_bench, longer.index)
                nav = longer.nav / longer.nav.iloc[0]
                after.append(dict(window=window, limits=label, months_after=months, through=longer.index[-1].date(),
                                  in_window=float(nav.loc[last] - 1), after_window=float(nav.iloc[-1] / nav.loc[last] - 1),
                                  start_to_end=float(nav.iloc[-1] - 1),
                                  spy_after_window=float(spy.iloc[-1] / spy.loc[last] - 1),
                                  spy_start_to_end=float(spy.iloc[-1] - 1),
                                  sharpe_start_to_end=perf_stats(longer.nav, data.rf)["Sharpe"]))
    regimes, afterwards = pd.DataFrame(rows), pd.DataFrame(after)

    # in-sample drawdowns longer than three months, with the fear share inside each
    nav = frames["IS", "calibrated"].nav
    peak = nav.cummax()
    episodes, start = [], None
    for t in nav.index:
        if nav[t] < peak[t] and start is None:
            start = nav.loc[:t][nav.loc[:t] >= peak[t]].index[-1]
        elif nav[t] >= peak[t] and start is not None:
            episodes.append((start, t))
            start = None
    if start is not None:
        episodes.append((start, nav.index[-1]))
    dd = []
    for a, b in episodes:
        seg = nav.loc[a:b]
        months = (b - a).days / 30.4375
        if months >= 3:
            p = data.p.loc[a:b]
            dd.append(dict(peak=a.date(), trough=seg.idxmin().date(), recovered=b.date(), months=months,
                           depth=float(seg.min() / seg.iloc[0] - 1), fear_share=float((p >= FEAR_P).mean()),
                           spy_depth=float(buy_and_hold(data.r_spy_bench, seg.index).min() - 1)))
    drawdowns = pd.DataFrame(dd)

    out = C.HERE / "results"
    regimes.round(6).to_csv(out / "window_regimes.csv", index=False)
    afterwards.round(6).to_csv(out / "window_afterwards.csv", index=False)
    drawdowns.round(6).to_csv(out / "is_drawdowns.csv", index=False)
    figure(data, frames)

    pd.set_option("display.width", 220)
    cols = ["window", "limits", "fear_share", "vix24_share", "vix_max", "p_last", "spy_sharpe", "spy_max_dd",
            "sharpe", "max_drawdown", "window_return", "spy_return", "avg_exposure", "tranches", "qld_buys", "var_cuts"]
    print(regimes[cols].round(3).to_string(index=False))
    print(afterwards.round(3).to_string(index=False))
    print(drawdowns.round(3).to_string(index=False))


# report palette (navy/teal/gold/muted in the LaTeX report), teal and gold nudged to pass the colour-blind checks
TEAL, GOLD, SLATE, NAVY, LIGHT = "#00918F", "#B8641A", "#657586", "#203A55", "#E8EFF3"


def figure(data, frames):
    """One panel per window, sized for a full-width figure in the report (6.5 in): calibrated, limits off and SPY,
    fear shaded. Two columns; with an odd number of windows the spare cell holds the legend."""
    names = {"IS": "In-sample, 2015–2019", "OOS_A": "Out-of-sample A, Jan–Jun 2024",
             "OOS_B": "Out-of-sample B, Apr–Sep 2022", "OOS_C": "Out-of-sample C, May–Oct 2026",
             "STRESS_2020": "Stress test, Feb–Aug 2020", "STRESS_2025": "Stress test, Apr–Oct 2025",
             "OOS_BLIND": "Blind out-of-sample, Mar–Dec 2023"}
    style = {"font.family": "serif", "font.serif": ["STIXGeneral", "Times New Roman", "DejaVu Serif"],
             "mathtext.fontset": "stix", "figure.facecolor": "white", "axes.facecolor": "white",
             "savefig.facecolor": "white", "axes.edgecolor": SLATE, "xtick.color": SLATE, "ytick.color": SLATE}
    with plt.rc_context(style):
        rows = -(-len(C.WINDOWS) // 2)
        spare = rows * 2 > len(C.WINDOWS)
        fig, axes = plt.subplots(rows, 2, figsize=(6.6, 2.05 * rows + (0 if spare else 0.25)))
        for ax, window in zip(axes.flat, C.WINDOWS):
            cal, off = frames[window, "calibrated"], frames[window, "off"]
            idx = cal.index
            fear = (data.p.reindex(idx) >= FEAR_P).to_numpy()
            lo, hi = np.inf, -np.inf
            for series, color, label, lw, ls in ((buy_and_hold(data.r_spy_bench, idx), SLATE, "SPY", 0.9, (0, (3.5, 1.8))),
                                                 (off.nav / off.nav.iloc[0], GOLD, "Limits off", 1.0, "-"),
                                                 (cal.nav / cal.nav.iloc[0], TEAL, "Calibrated limits", 1.5, "-")):
                y = (series - 1) * 100
                ax.plot(idx, y, color=color, lw=lw, ls=ls, label=label)
                lo, hi = min(lo, y.min()), max(hi, y.max())
            pad = 0.06 * (hi - lo)
            ax.fill_between(idx, lo - pad, hi + pad, where=fear, color=SLATE, alpha=0.16, lw=0, step="mid",
                            label="Fear (percentile ≥ 0.80)")
            ax.set_ylim(lo - pad, hi + pad)
            ax.axhline(0, color=NAVY, lw=0.5)
            ax.set_title(names[window], loc="left", fontsize=8.5, color=NAVY, pad=3)
            ax.set_ylabel("Cumulative return (%)", fontsize=7, color=SLATE)
            ax.grid(color=LIGHT, lw=0.5)
            ax.tick_params(labelsize=6.5, length=2)
            ax.xaxis.set_major_locator(matplotlib.dates.AutoDateLocator(minticks=3, maxticks=5))
            ax.xaxis.set_major_formatter(matplotlib.dates.ConciseDateFormatter(ax.xaxis.get_major_locator(),
                                                                                show_offset=False))
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        handles, labels = axes.flat[0].get_legend_handles_labels()
        if spare:
            axes.flat[-1].axis("off")
            axes.flat[-1].legend(handles, labels, loc="center", fontsize=7.5, frameon=False, handlelength=2.6)
            fig.tight_layout(h_pad=1.0, w_pad=1.2)
        else:
            fig.legend(handles, labels, loc="upper center", ncol=4, fontsize=7, frameon=False,
                       bbox_to_anchor=(0.5, 1.0), handlelength=2.2)
            fig.tight_layout(rect=(0, 0, 1, 1 - 0.26 / (2.05 * rows + 0.25)), h_pad=1.0, w_pad=1.2)
        FIGURES.mkdir(exist_ok=True)
        fig.savefig(FIGURES / "fig_course_windows.png", dpi=220)
        fig.savefig(FIGURES / "fig_course_windows.pdf")
        plt.close(fig)

if __name__ == "__main__":
    main()
