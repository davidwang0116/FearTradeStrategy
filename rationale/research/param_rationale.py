"""Where each parameter comes from: an economic target first, the backtest second.

The instructor asked for parameters that can be explained without "it was the best backtest". For each rule we
state the job it does, derive a value from a quantity that is not the strategy's own Sharpe (bear-market depth,
crisis volatility, an insurance budget, a risk-aversion level, a leverage ceiling), and only then check the
backtest around that value. A good parameter sits on a plateau: neighbours perform about the same, so the
choice is not a knife-edge optimum.

Sections (outputs in rationale/results, figures in rationale/figures, headline numbers in results/headline.json)
  1 drawdown anatomy   QQQ and 50/50 core declines >= 10%: depth, duration, how deep the market already was
                       on the first fear-tranche day, and how many 8% rungs the decline needed.
  2 crisis volatility  VXN on fear days -> the typical one-month move, which sets the rung spacing.
  3 equity share       Merton fraction w* = lambda / (gamma sigma^2); and whether buying more in fear is
                       consistent with it (conditional mean / variance by fear bucket).
  4 insurance rent     model cost per year of keeping a put on, by strike and maturity, when the market does
                       not move; an insurance budget of half the equity premium picks the strike.
  5 VIX threshold      what VIX 24 means (percentile, implied monthly move) and rising vs easing outcomes.
  6 plateau checks     backtests around the derived values: ladder spacing x size, leverage cap, equity
                       target (strategy engine); strike x maturity (the put study's registered trials).

Data: the v2 panel (data/panel_spytr.csv, SPY rebuilt as reinvested total return) for sections 1-3, 5-6;
the option trials in options/protective_put/results/extensions were run on the v1 panel (SPY understated; the
integration rerun on v2 moves Sharpe by <= 0.005, see rationale/README.md).

Run:  python rationale/research/param_rationale.py      (about a minute)
"""
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
for sub in ["research", "options/protective_put/research", "allocation/research"]:
    sys.path.insert(0, str(ROOT / sub))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from common import build_signals, load_panel, perf_stats  # noqa: E402
from options_model import CENTRAL, bs  # noqa: E402
from strategy import prepare, run  # noqa: E402
from allocation_study import V2_CORRECTED  # noqa: E402

OUT = ROOT / "rationale" / "results"
FIG = ROOT / "rationale" / "figures"
OUT.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)
A, B = "2007-02-01", "2026-09-11"
TRIALS = ROOT / "options" / "protective_put" / "results" / "extensions" / "trials.csv.gz"

# Inputs that are NOT taken from the strategy backtest
EQUITY_PREMIUM = 0.05        # long-run US equity premium over bills, ~4-6% in the long-history literature
INSURANCE_SHARE = 0.5        # spend at most half of the expected premium on protecting the hedged dollars
QUOTE_MARKUP = 1.254         # median historical ask / central model ask, 44 audited QC buys (integration/QUANTCONNECT.md)
STEP = 0.92                  # v2 rung spacing (price must be 8% below the last fill)
RUNGS = 4                    # v2: 30% reserve / 7.5% tranche
NAVY, TEAL, GOLD, GREY = "#203A55", "#167D7F", "#A76B29", "#8C99A6"
H = {}                       # headline numbers for the report


def style(ax, title=None):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#E8EFF3")
    if title:
        ax.set_title(title, loc="left", fontsize=11)


# ---------------------------------------------------------------- 1 drawdown anatomy
def episodes(px: pd.Series, p: pd.Series, thresh=0.10):
    # declines are measured from the trailing one-year high (the composite's own drawdown definition), so
    # 2008 is its own episode instead of a leg of the 2000-2015 QQQ drawdown
    px = px.dropna()
    peak = px.rolling(252, min_periods=1).max()
    dd = px / peak - 1
    grp = (px >= peak).cumsum()
    rows = []
    for g, seg in dd.groupby(grp):
        depth = seg.min()
        if depth > -thresh:
            continue
        start, trough = seg.index[0], seg.idxmin()
        nxt = dd.index[dd.index > seg.index[-1]]
        rec = nxt[0] if len(nxt) else pd.NaT
        pre = seg.loc[:trough]
        fear = p.reindex(pre.index) >= 0.80
        first = fear.idxmax() if fear.any() else pd.NaT
        dd_first = pre.loc[first] if fear.any() else np.nan
        rows.append(dict(peak=start.date(), trough=trough.date(), recovered=rec.date() if pd.notna(rec) else None,
                         depth=depth, sessions_to_trough=len(pre) - 1,
                         sessions_to_recover=(dd.index.get_loc(rec) - dd.index.get_loc(trough)) if pd.notna(rec) else np.nan,
                         first_fear_day=first.date() if pd.notna(first) else None, dd_at_first_fear=dd_first,
                         rungs_needed=(1 + np.floor(np.log((1 + depth) / (1 + dd_first)) / np.log(STEP)))
                         if pd.notna(dd_first) else 0))
    return pd.DataFrame(rows)


def section1(P, D):
    core = (1 + 0.5 * P["ret_qqq"] + 0.5 * P["ret_spy"]).loc["2005-02-01":].cumprod()
    out = []
    for name, px in [("QQQ", P["qqq"]), ("50/50 core", core)]:
        e = episodes(px, D["p"]).assign(index=name)
        out.append(e)
    E = pd.concat(out)
    E["bear"] = E.depth <= -0.20
    E.to_csv(OUT / "drawdown_anatomy.csv", index=False)
    q = E[(E["index"] == "QQQ") & (pd.to_datetime(E.peak) >= "2001-03-01")]   # composite needs 504 days
    bear = q[q.bear]
    corr = q[~q.bear]
    H["qqq_bears"] = len(bear)
    H["qqq_bear_median_depth"] = float(bear.depth.median())
    H["qqq_bear_median_sessions_to_trough"] = float(bear.sessions_to_trough.median())
    H["qqq_corr_median_depth"] = float(corr.depth.median())
    H["qqq_corr_p80_depth"] = float(corr.depth.quantile(0.2))
    H["qqq_bear_depths"] = [float(x) for x in bear.depth]
    H["qqq_median_dd_at_first_fear"] = float(q.dd_at_first_fear.median())
    H["ladder_depth_covered"] = float(1 - (1 + H["qqq_median_dd_at_first_fear"]) * STEP ** (RUNGS - 1))
    H["share_declines_within_4_rungs"] = float((q.rungs_needed <= RUNGS).mean())
    H["n_declines_qqq"] = len(q)
    return E


# ---------------------------------------------------------------- 2 crisis volatility
def section2(D):
    real = D.loc["2008-01-03":]          # actual VXN only (earlier values are a VIX-based back-fill)
    v = real.loc[real.p >= 0.80, "vxn"].median()
    calm = real.loc[real.p <= 0.50, "vxn"].median()
    H["vxn_median_fear"] = float(v)
    H["vxn_median_calm"] = float(calm)
    H["one_month_move_fear"] = float(v / 100 / np.sqrt(12))
    H["one_month_move_calm"] = float(calm / 100 / np.sqrt(12))


# ---------------------------------------------------------------- 3 equity share
def section3(P, D):
    r = (0.5 * P["ret_qqq"] + 0.5 * P["ret_spy"]).loc[A:B]
    sig = r.std() * np.sqrt(252)
    H["core_vol"] = float(sig)
    rows = []
    for lam in [0.04, 0.05, 0.06]:
        for gam in [1.5, 2.0, 2.5, 3.0]:
            rows.append(dict(equity_premium=lam, risk_aversion=gam, merton_share=lam / (gam * sig ** 2)))
    M = pd.DataFrame(rows)
    M.to_csv(OUT / "merton_share.csv", index=False)
    H["gamma_for_70"] = float(EQUITY_PREMIUM / (0.70 * sig ** 2))
    H["gamma_for_80"] = float(EQUITY_PREMIUM / (0.80 * sig ** 2))

    # conditional: is owning more in fear consistent with Merton?  forward 63 and 252 sessions, 2008-2026
    rr = (0.5 * P["ret_qqq"] + 0.5 * P["ret_spy"])
    ex = rr - P["rf"] / 252
    bins = [-0.01, 0.5, 0.8, 0.9, 1.0]
    labels = ["calm (p<=0.5)", "middle (0.5-0.8)", "fear (0.8-0.9)", "extreme (>=0.9)"]
    out = []
    for hz in [63, 252]:
        mu = ex[::-1].rolling(hz).mean()[::-1].shift(-1) * 252
        var = (rr[::-1].rolling(hz).std()[::-1].shift(-1) * np.sqrt(252)) ** 2
        X = pd.DataFrame({"p": D["p"], "mu": mu, "var": var}).loc["2008-01-01":B].dropna()
        X["bucket"] = pd.cut(X.p, bins, labels=labels)
        G = X.groupby("bucket", observed=True).agg(days=("mu", "size"), mu=("mu", "mean"), var=("var", "mean"))
        allr = X.mu.mean() / X["var"].mean()
        G["vol"] = np.sqrt(G["var"])
        G["mu_over_var"] = G.mu / G["var"]
        G["merton_multiple"] = G.mu_over_var / allr
        for lab in labels:
            pos = X.index.get_indexer(X.index[X.bucket == lab])
            G.loc[lab, "episodes"] = 1 + int((np.diff(pos) > 21).sum()) if len(pos) else 0
        out.append(G.assign(horizon=hz))
        H[f"merton_multiple_fear_{hz}"] = float(G.loc["fear (0.8-0.9)", "merton_multiple"])
        H[f"merton_multiple_extreme_{hz}"] = float(G.loc["extreme (>=0.9)", "merton_multiple"])
        H[f"mu_calm_{hz}"], H[f"mu_extreme_{hz}"] = float(G.loc[labels[0], "mu"]), float(G.loc[labels[3], "mu"])
        H[f"vol_calm_{hz}"], H[f"vol_extreme_{hz}"] = float(G.loc[labels[0], "vol"]), float(G.loc[labels[3], "vol"])
    G = pd.concat(out)
    G.to_csv(OUT / "merton_by_fear.csv")
    return M, G


# ---------------------------------------------------------------- 4 insurance rent
def rent(m, days, vxn, r, surface=CENTRAL, markup=1.0):
    """Cost per year of holding a put struck at m x spot, bought at `days` and sold with days/3 left,
    if spot and VXN do not move: (ask now - bid at roll) / years held."""
    T0, T1 = days / 365, days / 3 / 365
    S, K = 1.0, m
    h = surface.h(vxn)
    mid0 = bs(S, K, T0, r, surface.iv(S, K, T0, vxn), "P")[0]
    mid1 = bs(S, K, T1, r, surface.iv(S, K, T1, vxn), "P")[0]
    ask = (mid0 * (1 + h) + surface.tick * S) * markup
    bid = max(mid1 * (1 - h) - surface.tick * S, 0.0)
    return (ask - bid) / (T0 - T1)


def section4(P):
    vxn = H["vxn_median_calm"] / 100
    r = float(P["rf"].loc["2008":].median())
    H["rf_median"] = r
    budget = EQUITY_PREMIUM * INSURANCE_SHARE
    H["insurance_budget"] = budget
    rows = []
    strikes = np.round(np.arange(0.70, 1.001, 0.01), 2)
    for days in [91, 182, 365, 548, 730]:
        for m in strikes:
            rows.append(dict(days=days, strike=m, rent_model=rent(m, days, vxn, r),
                             rent_quotes=rent(m, days, vxn, r, markup=QUOTE_MARKUP),
                             deductible=1 - m))
    R = pd.DataFrame(rows)
    R["worst_year_loss_model"] = R.deductible + R.rent_model
    R.to_csv(OUT / "insurance_rent.csv", index=False)
    aff = []
    for days, g in R.groupby("days"):
        for col in ["rent_model", "rent_quotes"]:
            ok = g[g[col] <= budget]
            aff.append(dict(days=days, pricing=col, highest_affordable_strike=ok.strike.max() if len(ok) else np.nan,
                            rent_at_85=float(g.loc[np.isclose(g.strike, 0.85), col].iloc[0])))
    Aff = pd.DataFrame(aff)
    Aff.to_csv(OUT / "affordable_strike.csv", index=False)
    k12 = Aff[(Aff.days == 365)].set_index("pricing")
    H["strike_12m_model"] = float(k12.loc["rent_model", "highest_affordable_strike"])
    H["strike_12m_quotes"] = float(k12.loc["rent_quotes", "highest_affordable_strike"])
    H["rent_12m_85_model"] = float(k12.loc["rent_model", "rent_at_85"])
    H["rent_12m_85_quotes"] = float(k12.loc["rent_quotes", "rent_at_85"])
    k3 = Aff[(Aff.days == 91)].set_index("pricing")
    H["strike_3m_model"] = float(k3.loc["rent_model", "highest_affordable_strike"])
    H["rent_3m_85_model"] = float(k3.loc["rent_model", "rent_at_85"])
    return R, Aff


def put_map():
    if not TRIALS.exists():
        return None
    t = pd.read_csv(TRIALS)
    t = t[(t.window == "full") & (t.capital_mode == "1000000")]
    rows = []
    for _, x in t.iterrows():
        if x.cell == "frozen":
            days, k = 365, 85
        elif x.cell.startswith("put-") and x.cell.endswith(tuple("0123456789")):
            parts = x.cell.split("-")
            days, k = int(parts[1][:-1]), int(parts[2])
        else:
            continue
        rows.append(dict(pricing=x.pricing, days=days, strike=k / 100, Sharpe=x.Sharpe, CAGR=x.CAGR, MaxDD=x.MaxDD,
                         gross_premium_nav=x.gross_premium, net_option_pnl_nav=x.net_option_pnl))
    Mp = pd.DataFrame(rows).sort_values(["pricing", "days", "strike"])
    Mp.to_csv(OUT / "put_strike_maturity_map.csv", index=False)
    c = Mp[(Mp.pricing == "central")]
    f = c[(c.days == 365) & np.isclose(c.strike, 0.85)].iloc[0]
    H["frozen_put"] = dict(Sharpe=f.Sharpe, CAGR=f.CAGR, MaxDD=f.MaxDD, gross=f.gross_premium_nav, net=f.net_option_pnl_nav)
    near = c[(c.days.isin([182, 365, 548])) & (c.strike.between(0.80, 0.90))]
    H["put_plateau_sharpe_range"] = [float(near.Sharpe.min()), float(near.Sharpe.max())]

    # The price of drawdown: CAGR given up per percentage point of max drawdown removed.
    # Cash benchmark = the volatility-matched v2 + T-bills blend (integration/results/cash_controls.csv).
    cc = pd.read_csv(ROOT / "integration" / "results" / "cash_controls.csv")
    cc = cc[(cc.put_strategy == "Put") & (cc.period == "full")].set_index("comparator")
    cash_price = (cc.loc["unhedged", "CAGR"] - cc.loc["vol-matched bills blend", "CAGR"]) / \
                 (cc.loc["vol-matched bills blend", "MaxDD"] - cc.loc["unhedged", "MaxDD"])
    H["cash_price_of_drawdown"] = float(cash_price)
    un = t[(t.cell == "unhedged")].set_index("pricing")
    rows = []
    for pricing, g in Mp[Mp.days == 365].groupby("pricing"):
        g = g.sort_values("strike")
        prev = dict(strike=None, CAGR=un.loc[pricing, "CAGR"], MaxDD=un.loc[pricing, "MaxDD"])
        for _, x in g.iterrows():
            dd_gain = x.MaxDD - prev["MaxDD"]
            rows.append(dict(pricing=pricing, from_strike=prev["strike"], to_strike=x.strike,
                             dd_removed_pp=100 * dd_gain, cagr_cost_pp=100 * (prev["CAGR"] - x.CAGR),
                             marginal_price=(prev["CAGR"] - x.CAGR) / dd_gain if dd_gain > 0 else np.nan,
                             average_price=(un.loc[pricing, "CAGR"] - x.CAGR) / (x.MaxDD - un.loc[pricing, "MaxDD"]),
                             cash_price=cash_price))
            prev = dict(strike=x.strike, CAGR=x.CAGR, MaxDD=x.MaxDD)
    PD = pd.DataFrame(rows)
    PD.to_csv(OUT / "price_of_drawdown.csv", index=False)
    for pricing, g in PD.groupby("pricing"):
        steps = g.dropna(subset=["from_strike"])
        over = steps[steps.marginal_price > cash_price]
        H[f"strike_where_put_costlier_than_cash_{pricing}"] = float(over.from_strike.min()) if len(over) else None
    return Mp


# ---------------------------------------------------------------- 5 VIX threshold
def section5(P):
    vix = pd.read_csv(ROOT / "data" / "raw" / "vix_daily.csv", index_col="DATE", parse_dates=True)["CLOSE"]
    H["vix_pct_of_24"] = float((vix < 24).mean())
    H["vix_median"] = float(vix.median())
    H["vix24_month_move"] = 0.24 / np.sqrt(12)
    q = P["qqq"]
    v = vix.reindex(q.index)
    f21 = q.shift(-21) / q - 1
    f63 = q.shift(-63) / q - 1
    X = pd.DataFrame({"vix": v, "v20": v.shift(20), "f21": f21, "f63": f63}).loc["1999-04-01":"2026-06-01"].dropna()
    hi = X[X.vix >= 24]
    rows = []
    for lab, g in [("all days", X), ("VIX >= 24, rising (above its close 20 sessions ago)", hi[hi.vix >= hi.v20]),
                   ("VIX >= 24, easing (below its close 20 sessions ago)", hi[hi.vix < hi.v20])]:
        rows.append(dict(condition=lab, days=len(g), mean_21=g.f21.mean(), p10_21=g.f21.quantile(.1),
                         mean_63=g.f63.mean(), p10_63=g.f63.quantile(.1)))
    V = pd.DataFrame(rows)
    V.to_csv(OUT / "vix_rising_vs_easing.csv", index=False)
    return V


# ---------------------------------------------------------------- 6 plateau checks (strategy engine)
def section6(D):
    rf = D["rf"]
    base = V2_CORRECTED
    rows = []

    def one(tag, cfg, **meta):
        f, tr = run(D, cfg, A, B, capital=1_000_000.0)
        st = perf_stats(f.nav, rf)
        rows.append(dict(sweep=tag, **meta, Sharpe=st["Sharpe"], CAGR=st["CAGR"], MaxDD=st["MaxDD"],
                         tranches=int((tr.iloc[:, 1] == "tranche").sum()) if len(tr) else 0,
                         days_reserve_below_1pct=int((f.reserve < 0.01).sum()),
                         max_expo=float(f.expo.max()), mean_expo=float(f.expo.mean())))

    for step in [0.88, 0.90, 0.92, 0.94, 0.96]:
        for size in [0.05, 0.06, 0.075, 0.10, 0.15]:
            one("ladder", replace(base, tranche_step=step, tranche=size), step=step, size=size)
    for cap in [0.0, 0.10, 0.15, 0.20, 0.30, 0.40]:
        cfg = replace(base, lev=None) if cap == 0 else replace(base, lev_cap=cap, lev_size=min(base.lev_size, cap))
        one("leverage cap", cfg, lev_cap=cap)
    for tgt in [0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]:
        one("equity target", replace(base, core_target=tgt), core_target=tgt)
    S = pd.DataFrame(rows)
    S.to_csv(OUT / "plateau_checks.csv", index=False)
    lad = S[S.sweep == "ladder"]
    nb = lad[lad.step.between(0.90, 0.94) & lad["size"].between(0.06, 0.10)]
    H["ladder_neighbourhood_sharpe"] = [float(nb.Sharpe.min()), float(nb.Sharpe.max())]
    H["ladder_grid_sharpe"] = [float(lad.Sharpe.min()), float(lad.Sharpe.max())]
    v2 = lad[np.isclose(lad.step, 0.92) & np.isclose(lad["size"], 0.075)].iloc[0]
    H["v2_on_v2_panel"] = dict(Sharpe=v2.Sharpe, CAGR=v2.CAGR, MaxDD=v2.MaxDD, max_expo=v2.max_expo)
    lc = S[S.sweep == "leverage cap"].set_index("lev_cap")
    H["lev_cap"] = {str(k): dict(Sharpe=r.Sharpe, CAGR=r.CAGR, MaxDD=r.MaxDD, max_expo=r.max_expo) for k, r in lc.iterrows()}
    eq = S[S.sweep == "equity target"].set_index("core_target")
    H["equity_target"] = {str(k): dict(Sharpe=r.Sharpe, CAGR=r.CAGR, MaxDD=r.MaxDD) for k, r in eq.iterrows()}
    # Sharpe standard error over the window (Lo 2002, iid approximation) for scale
    yrs = (pd.Timestamp(B) - pd.Timestamp(A)).days / 365.25
    H["sharpe_se"] = float(np.sqrt((1 + 0.5 * v2.Sharpe ** 2) / yrs))
    return S


# ---------------------------------------------------------------- figures
def figures(E, G, R, Mp, S):
    # Fig 1: declines and the ladder
    q = E[(E["index"] == "QQQ") & (pd.to_datetime(E.peak) >= "2001-03-01")].copy()
    fig, ax = plt.subplots(figsize=(8, 3.6))
    y = np.arange(len(q))
    ax.barh(y, -q.depth * 100, color=[NAVY if b else GREY for b in q.bear], height=0.6)
    ax.scatter(-q.dd_at_first_fear * 100, y, color=GOLD, zorder=3, s=22, label="first fear-tranche day")
    lad = -(1 - (1 + H["qqq_median_dd_at_first_fear"]) * STEP ** np.arange(RUNGS)) * -100
    for d in lad:
        ax.axvline(d, color=TEAL, lw=0.8, ls="--")
    ax.set_yticks(y, [str(p)[:7] for p in q.peak], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlabel("QQQ decline from peak (%)")
    ax.text(lad[-1] + 0.5, len(q) - 0.5, "4 rungs of 8%\nfrom the median\nfirst fear day", color=TEAL, fontsize=8, va="bottom")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    style(ax, "QQQ declines of 10% or more since 2001 (dark: bear markets of 20%+)")
    fig.tight_layout(); fig.savefig(FIG / "fig_declines_ladder.png", dpi=160); plt.close(fig)

    # Fig 2: insurance rent by strike for 3 maturities
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for days, col, lab in [(91, GREY, "3-month"), (182, GOLD, "6-month"), (365, NAVY, "12-month")]:
        g = R[R.days == days]
        ax.plot(g.strike * 100, g.rent_model * 100, color=col, lw=2, label=f"{lab}, model")
        if days == 365:
            ax.plot(g.strike * 100, g.rent_quotes * 100, color=col, lw=1.5, ls="--", label="12-month, x1.25 real asks")
    ax.axhline(H["insurance_budget"] * 100, color=TEAL, lw=1)
    ax.text(71, H["insurance_budget"] * 100 + 0.2, "budget: half of a 5% equity premium", color=TEAL, fontsize=8)
    ax.set_ylim(0, 10); ax.set_xlim(70, 100)
    ax.set_xlabel("put strike (% of spot)"); ax.set_ylabel("cost per year (% of covered $)")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    style(ax, f"Insurance rent when the market goes nowhere (VXN {H['vxn_median_calm']:.0f}, calm median)")
    fig.tight_layout(); fig.savefig(FIG / "fig_insurance_rent.png", dpi=160); plt.close(fig)

    # Fig 3: put map (backtest) - Sharpe and MaxDD by strike for maturities
    if Mp is not None:
        c = Mp[Mp.pricing == "central"]
        fig, axs = plt.subplots(1, 2, figsize=(9, 3.4))
        for days, col, lab in [(91, GREY, "3m"), (182, GOLD, "6m"), (365, NAVY, "12m"), (548, TEAL, "18m")]:
            g = c[c.days == days]
            axs[0].plot(g.strike * 100, g.Sharpe, color=col, marker="o", ms=3, label=lab)
            axs[1].plot(g.strike * 100, -g.MaxDD * 100, color=col, marker="o", ms=3, label=lab)
        for ax in axs:
            ax.axvline(85, color=GREY, lw=0.8, ls=":")
        axs[0].axhline(H["v2_on_v2_panel"]["Sharpe"], color=GREY, lw=0.8)
        axs[0].set_ylabel("Sharpe 2007-2026"); axs[1].set_ylabel("max drawdown (%)")
        for ax in axs:
            ax.set_xlabel("strike (% of spot)")
        axs[0].legend(frameon=False, fontsize=8, ncol=2)
        style(axs[0], "Backtest Sharpe"); style(axs[1], "Backtest max drawdown")
        fig.tight_layout(); fig.savefig(FIG / "fig_put_map.png", dpi=160); plt.close(fig)

    # Fig 3b: price of drawdown
    PD = pd.read_csv(OUT / "price_of_drawdown.csv").dropna(subset=["from_strike"])
    fig, ax = plt.subplots(figsize=(7, 3.4))
    w = 1.6
    for k, (pricing, col) in enumerate([("central", NAVY), ("pessimistic", GOLD)]):
        g = PD[PD.pricing == pricing]
        ax.bar(g.to_strike * 100 - 2.5 + (k - 0.5) * w, g.marginal_price, width=w, color=col,
               label=f"put, {pricing} prices")
    ax.axhline(H["cash_price_of_drawdown"], color=TEAL, lw=1.5)
    ax.text(71, H["cash_price_of_drawdown"] + 0.01, "holding T-bills instead", color=TEAL, fontsize=8)
    ax.set_xticks([72.5, 77.5, 82.5, 87.5, 92.5, 97.5], ["70-75", "75-80", "80-85", "85-90", "90-95", "95-100"])
    ax.set_xlabel("raising the 12-month strike from ... to ... (% of spot)")
    ax.set_ylabel("CAGR lost per 1 pp\nof max drawdown removed")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    style(ax, "Price of drawdown: insure only while cheaper than cash")
    fig.tight_layout(); fig.savefig(FIG / "fig_price_of_drawdown.png", dpi=160); plt.close(fig)

    # Fig 4: ladder plateau heatmap
    lad = S[S.sweep == "ladder"].pivot(index="size", columns="step", values="Sharpe")
    fig, ax = plt.subplots(figsize=(5.6, 3.6))
    im = ax.imshow(lad.values, cmap="Blues", aspect="auto", vmin=lad.values.min() - 0.02, vmax=lad.values.max())
    for i in range(lad.shape[0]):
        for j in range(lad.shape[1]):
            v = lad.values[i, j]
            ax.text(j, i, f"{v:.3f}", ha="center", va="center", fontsize=8,
                    color="white" if v > lad.values.mean() else NAVY,
                    fontweight="bold" if (np.isclose(lad.index[i], .075) and np.isclose(lad.columns[j], .92)) else None)
    ax.set_xticks(range(lad.shape[1]), [f"{(1 - s) * 100:.0f}%" for s in lad.columns])
    ax.set_yticks(range(lad.shape[0]), [f"{s * 100:.1f}%" for s in lad.index])
    ax.set_xlabel("rung spacing (price below last fill)"); ax.set_ylabel("tranche size (% NAV)")
    ax.grid(False)
    ax.set_title("Sharpe across ladder designs (bold: v2)", loc="left", fontsize=11)
    fig.tight_layout(); fig.savefig(FIG / "fig_ladder_plateau.png", dpi=160); plt.close(fig)


def main():
    os.environ.setdefault("FEAR_PANEL", str(ROOT / "data" / "panel_spytr.csv"))
    P = load_panel()
    D = prepare(P, build_signals(P))
    E = section1(P, D)
    section2(D)
    M, G = section3(P, D)
    R, Aff = section4(P)
    Mp = put_map()
    V = section5(P)
    S = section6(D)
    figures(E, G, R, Mp, S)
    (OUT / "headline.json").write_text(json.dumps(H, indent=2, default=float))
    pd.set_option("display.width", 200)
    print(json.dumps(H, indent=1, default=float))
    print(G.round(3)); print(Aff); print(V.round(4)); print(pd.read_csv(OUT / 'price_of_drawdown.csv').round(3).to_string())
    print(S.round(3).to_string())


if __name__ == "__main__":
    main()
