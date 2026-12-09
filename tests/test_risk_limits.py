"""MATH 585 risk limits and course windows: each limit fires in qc/main.py (offline harness, NOT LEAN) and in
research/strategy.py, the two engines agree, the state survives live restarts, and the defaults change nothing."""
import json
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / p) for p in ("allocation/research", "options/protective_put/research", "research",
                                        "tests", "qc", "integration", "tools")]
import qc_harness as h  # noqa: E402
import risk_limits as rl  # noqa: E402
from allocation_study import cell_cfg  # noqa: E402
from common import build_signals, load_panel, perf_stats  # noqa: E402
from course_windows import CAPITAL, WINDOWS  # noqa: E402
from integrated_put import ModeledPut  # noqa: E402
from options_model import CENTRAL  # noqa: E402
from strategy import Cfg, prepare, run  # noqa: E402
from test_qc_headline import A, B, V2  # noqa: E402

INTEGRATED_QC = dict(core="QQQ:0.8,SPY:0.2", core_target=0.8, ladder="SCALED", tranche_signal="VIX_EASING")
ALL_LIMITS = dict(lev_stop=0.2, max_dd=0.10, dd_equity=0.5, daily_loss=0.02, var_limit=0.025)


@pytest.fixture(scope="module")
def data():
    P = load_panel(); D = prepare(P, build_signals(P)); D["r_cash"] = 0.0
    D["vix"], D["vxn_backfilled"] = P["vix"], P["vxn_backfilled"]
    raw = ROOT / "data" / "raw"
    D = D.join(pd.read_csv(raw / "options_etf_closes.csv", usecols=["date", "raw_qqq"], index_col="date",
                           parse_dates=True))
    gate = D["vix"].ge(24) & D["vix"].lt(D["vix"].shift(20))
    return P, D, gate


def path(moves, p=0.5, fear=(), n_hist=260):
    """n_hist flat bars of history, then QQQ daily returns `moves` (QLD 2x, SPY and bills flat). `fear` lists the
    window bars (counted from the first traded bar) whose fear percentile is 0.9."""
    r = np.r_[np.zeros(n_hist), moves]
    idx = pd.bdate_range("2019-01-01", periods=len(r))
    D = pd.DataFrame(index=idx)
    D["r_qqq"], D["r_spy"], D["r_qld"], D["r_tqqq"], D["rf"] = r, 0.0, 2 * r, 3 * r, 0.0
    D["qqq"], D["vxn"], D["p"] = 100 * np.cumprod(1 + r), 20.0, p
    for i in fear:
        D.iloc[n_hist + i, D.columns.get_loc("p")] = 0.9
    D["ma200"], D["vxn_recede"] = 100.0, False                # local engine inputs (trend guard off in the toys)
    return D, idx[n_hist], idx[-1]


def trade_days(logs, word):
    return [m.split()[1] for m in logs if m.startswith("[TRADE]") and word in m]


PLAIN = dict(lev="NONE", trend_guard=0, greed_p=-1)              # one 70% QQQ core sleeve, nothing else trading
LOCAL_PLAIN = Cfg("toy", lev=None, greed_p=-1, trend_guard=False)


# ---------------------------------------------------------------- shared arithmetic
def test_var_and_scaling_arithmetic():
    pnl = np.random.default_rng(5).standard_t(4, 1000) / 100
    var = rl.historical_var(pnl)
    assert var == pytest.approx(-np.quantile(pnl, 0.01))
    assert rl.historical_var(pnl[:rl.MIN_RETURNS - 1]) == 0.0           # too few returns: not evaluated
    k = rl.scale_to_limit(pnl, 0 * pnl, var / 2)
    assert k == pytest.approx(0.5, abs=1e-6) and rl.historical_var(k * pnl) <= var / 2
    assert rl.room(0.5 * pnl, pnl, var) == pytest.approx(0.5, abs=1e-6)
    assert rl.restore_step(0.20, 0.005) == 0.0 and rl.restore_step(0.20, 0.03) == 0.03
    assert rl.restore_step(0.004, 0.004) == 0.004                      # less than a step parked: all of it goes back


def test_risk_state_transitions_and_validation():
    s = rl.RiskState(max_dd=0.10, daily_loss=0.02)
    assert s.dd_resume == pytest.approx(0.05) and s.active and s.buys_allowed
    assert s.update(100, "d1") is None
    assert s.update(97, "d2") is None and s.blocked and not s.buys_allowed     # -3% day
    assert s.update(96, "d3") is None and not s.blocked
    assert s.update(89.9, "d4") == "lock" and s.locked
    assert s.update(94, "d5") is None and s.locked                    # -6%: still deeper than the 5% resume level
    assert s.update(95.5, "d6") == "unlock" and s.buys_allowed
    saved = json.loads(json.dumps(s.to_dict()))
    t = rl.RiskState(max_dd=0.10, daily_loss=0.02)
    t.restore(saved)
    assert t.to_dict() == s.to_dict()
    assert t.update(95.5, "d6") is None and not t.blocked
    s.blocked_on = "d7"; t.restore(s.to_dict())
    assert t.update(95.5, "d7") is None and t.blocked                 # a restart inside a blocked session keeps it
    assert not rl.RiskState().active
    for bad in (dict(max_dd=1.2), dict(lev_stop=-0.1), dict(max_dd=0.1, dd_resume=0.2), dict(var_window=10),
                dict(var_limit=float("nan"))):
        with pytest.raises(ValueError):
            rl.RiskState(**bad)
    with pytest.raises(ValueError):
        Cfg("bad", max_dd=0.1, dd_resume=0.5)


# ---------------------------------------------------------------- defaults change nothing
# Recorded with qc/main.py and research/strategy.py at 0cbdba7, before the limits existed.
QC_GOLDEN = {"basket": ({}, 12.311415111988047, 18398.977281267664, 174),
             "headline": (dict(sleeves="HEADLINE"), 8.870087260437462, 14658.527405052499, 172),
             "integrated": (INTEGRATED_QC, 12.027072634932907, 18372.808153321206, 159)}
LOCAL_GOLDEN = {"IS": (15777212.571658144, 14968252641.006535, 45), "OOS_B": (8531157.459095554, 1170215336.144116, 7)}


@pytest.mark.parametrize("case", QC_GOLDEN)
def test_qc_defaults_reproduce_previous_runs(data, case):
    params, final, total, n_trades = QC_GOLDEN[case]
    r, a = h.run_qc(data[1], A, B, params)
    x = r.nav / r.nav.iloc[0]
    assert x.iloc[-1] == pytest.approx(final, rel=1e-12) and x.sum() == pytest.approx(total, rel=1e-12)
    assert len(trade_days(a.logs, "")) == n_trades and not a.risk.active
    off = h.run_qc(data[1], A, B, {**params, **dict.fromkeys(("lev_stop", "max_dd", "daily_loss", "var_limit"), 0)})[0]
    pd.testing.assert_frame_equal(r, off)


def test_local_defaults_reproduce_published(data):
    _, D, gate = data
    ref = pd.read_csv(ROOT / "integration" / "results" / "baseline.csv")
    ref = ref[ref.baseline.eq("corrected v2") & ref.test.str.startswith("B")].iloc[0]
    frame, trades = run(D, V2, A, B)
    assert perf_stats(frame.nav, D.rf)["Sharpe"] == pytest.approx(ref.Sharpe, abs=1e-12) == pytest.approx(0.70740, abs=5e-6)
    assert len(trades) == ref.trades
    off = run(D, replace(V2, lev_stop=0, max_dd=0, daily_loss=0, var_limit=0, dd_equity=0.4, var_window=100), A, B)[0]
    pd.testing.assert_frame_equal(frame, off)
    for window, (final, total, n_trades) in LOCAL_GOLDEN.items():
        f, tr = run(D, cell_cfg(.80, .80, "scaled"), *WINDOWS[window], CAPITAL, tranche_entry=gate,
                    overlay=ModeledPut(CENTRAL))
        assert f.nav.iloc[-1] == pytest.approx(final, rel=1e-12) and f.nav.sum() == pytest.approx(total, rel=1e-12)
        assert len(tr) == n_trades
        assert "var" not in f                                          # no risk columns unless a limit is on


# ---------------------------------------------------------------- each limit fires: qc/main.py
def test_qc_lev_stop():
    n = 320
    D, s, e = path(np.zeros(n - 260), p=0.6)
    D.iloc[290, D.columns.get_loc("p")] = 0.95
    D.iloc[290:, D.columns.get_loc("vxn")] = 15.0                     # receding: the QLD buy fires at bar 290's close
    r_qld = np.zeros(n); r_qld[292:] = -0.02
    D["r_qld"] = r_qld
    _, a = h.run_qc(D, s, e, dict(lev_stop=0.2))
    _, b = h.run_qc(D, s, e)
    stops = [m for m in a.logs if "lev stop" in m]
    # filled at bar 291; 0.98^12 = 0.785 is the first close at least 20% below cost
    assert len(stops) == 1 and D.index[291 + 12].strftime("%Y-%m-%d") in stops[0] and "-22%" in stops[0]
    assert a.risk_stats["lev_stops"] == 1 and a.book["lev"] == 0
    assert not [m for m in b.logs if "lev stop" in m or "lev exit" in m] and b.book["lev"] > 0


def test_qc_drawdown_limit_cuts_suspends_and_resumes():
    moves = np.r_[np.zeros(30), np.full(20, -0.01), np.full(60, 0.01)]
    D, s, e = path(moves, fear=range(45, 50))
    r, a = h.run_qc(D, s, e, dict(PLAIN, max_dd=0.08, dd_equity=0.5))
    base, b = h.run_qc(D, s, e, PLAIN)
    lock = r.locked.idxmax()
    i = r.index.get_loc(lock)
    assert 41 <= i <= 43 and base.nav.iloc[i] / base.nav.iloc[:i + 1].max() - 1 <= -0.08
    assert r.qqq.iloc[i] == pytest.approx(0.67, abs=0.01) and r.qqq.iloc[i + 1] == pytest.approx(0.50, abs=0.01)
    assert trade_days(b.logs, "tranche") == [str(r.index[45].date())]   # the unlimited run buys the fear
    assert not trade_days(a.logs, "tranche")                            # the locked run does not
    unlock = r.index[i + 1:][~r.locked.iloc[i + 1:].to_numpy()][0]
    assert r.nav.loc[unlock] / r.nav.loc[:unlock].max() - 1 > -0.04
    assert trade_days(a.logs, "risk restore") == [str(unlock.date())]
    j = r.index.get_loc(unlock)
    assert r.qqq.iloc[j + 1] == pytest.approx(0.69, abs=0.01) and r.parked.iloc[j] == pytest.approx(0, abs=1e-9)
    assert any("[RISK]" in m and "breaches" in m for m in a.logs) and a.risk_stats["dd_unlocks"] == 1


def test_qc_daily_loss_blocks_purchases_for_that_close():
    moves = np.r_[np.zeros(30), -0.05, np.zeros(20)]
    D, s, e = path(moves, fear=(30, 31))
    _, a = h.run_qc(D, s, e, dict(PLAIN, daily_loss=0.02))
    _, b = h.run_qc(D, s, e, PLAIN)
    assert trade_days(b.logs, "tranche") == [str(D.index[290].date())]
    assert trade_days(a.logs, "tranche") == [str(D.index[291].date())]   # the next close, without a loss, buys
    assert any("one-day loss -3.50%" in m for m in a.logs) and a.risk_stats["loss_blocks"] == 1


def test_qc_var_limit_scales_exposure(data):
    _, D, _ = data
    r, a = h.run_qc(D, "2020-01-02", "2020-06-30", dict(INTEGRATED_QC, var_limit=0.02))
    free, _ = h.run_qc(D, "2020-01-02", "2020-06-30", dict(INTEGRATED_QC, var_limit=0.9))   # measured, never binding
    assert r["var"].notna().all() and r["var"].max() <= 0.02 + 1e-9
    assert free["var"].max() > 0.03 and a.risk_stats["var_cuts"] >= 1
    assert (r.qqq + r.spy + 2 * r.qld).mean() < (free.qqq + free.spy + 2 * free.qld).mean() - 0.1
    seeded = [m for m in a.logs if "VaR lookback seeded" in m]
    assert seeded and "253 closes" in seeded[0]                          # var_window 252 returns from pre-start data
    _, c = h.run_qc(D, "2020-01-02", "2020-06-30", dict(INTEGRATED_QC, var_limit=0.02, var_seed=0))
    assert len(c.var_closes) == len(r)                                   # var_seed=0: in-window closes only


def test_qc_risk_state_survives_restart(data):
    _, D, _ = data
    params = dict(lev_stop=0.2, max_dd=0.08, dd_equity=0.5, daily_loss=0.02, var_limit=0.02)
    full, _ = h.run_qc(D, "2017-01-03", "2021-06-30", params, live=True, store=h.Store())
    mid = full.loc["2020-03":"2020-06"].locked.idxmax()
    assert full.locked.loc[mid] and full.parked.loc[mid] > 0.05           # restart while locked with money parked
    st = h.Store()
    p1, a1 = h.run_qc(D, "2017-01-03", mid, params, live=True, store=st)
    saved = json.loads(st["fear_tranche/state"])["risk"]
    assert saved["locked"] and saved["hwm"] > saved["last_nav"] and saved["parked"] > 0.05
    nxt = full.index[full.index.get_loc(mid) + 1]
    p2, a2 = h.run_qc(D, nxt, "2021-06-30", params, live=True, store=st,
                      account=dict(qty=a1.qty, cash=a1.cash, cost=a1.cost, pending=a1.pending))
    assert any("[RESTART]" in m for m in a2.logs) and a2.risk.hwm >= saved["hwm"]
    both = pd.concat([p1, p2])
    assert np.allclose(both.nav.to_numpy(), full.nav.to_numpy(), rtol=1e-10)
    assert (both.locked.to_numpy() == full.locked.to_numpy()).all()


class FakePut:
    """Stands in for hedge.ProtectivePut: no orders, a put whose dollar delta is `share` x NAV."""
    def __init__(self, algo, share): self.algo, self.share = algo, share
    def on_data(self, data): pass
    def plan(self, *a): pass
    def report(self): pass
    def nonspendable_value(self): return 0.0
    def delta_dollars(self, spot, vol): return self.share * self.algo.nav()


def test_qc_counts_the_put_in_exposure():
    moves = np.r_[np.zeros(30), np.full(20, -0.01), np.full(60, 0.01)]
    D, s, e = path(moves)
    mod = h.load_qc()

    class Hedged(mod.FearTrancheAccumulator):
        def initialize(self):
            super().initialize()
            self.hedge = FakePut(self, -0.15)
    r, a = h.run_qc(D, s, e, dict(PLAIN, max_dd=0.08, dd_equity=0.5), mod=NS(FearTrancheAccumulator=Hedged))
    i = r.index.get_loc(r.locked.idxmax())
    assert r.qqq.iloc[i + 1] == pytest.approx(0.65, abs=0.01)       # 0.5 cap + 0.15 of put delta (vs 0.50 unhedged)
    risky, other = a._weights()
    assert other[a.var_syms.index("QQQ")] == pytest.approx(-0.15)


def test_protective_put_delta_dollars():
    h.load_qc()
    hedge = sys.modules["hedge"]
    held = type("Contract", (), {"id": NS(strike_price=85.0, date=datetime(2021, 1, 15))})()
    algo = NS(time=datetime(2020, 1, 15), portfolio={held: NS(quantity=10)})
    put = hedge.ProtectivePut.__new__(hedge.ProtectivePut)
    put.algo, put.held, put.last_mark_quote = algo, held, None
    d = hedge.put_delta(100, 85, 366, 0.25)
    assert -0.3 < d < -0.1 and put.delta_dollars(100, 0.25) == pytest.approx(10 * 100 * 100 * d)
    put.last_mark_quote = (algo.time, 2.0, 2.2)                         # implied from the mid when quoted
    assert put.delta_dollars(100, 0.25) == pytest.approx(1000 * 100 * hedge.implied_put_delta(100, 85, 366, 2.1))
    assert hedge.put_delta(100, 300, 30, 0.2) == pytest.approx(-1, abs=1e-6) and put.algo.portfolio[held].quantity
    put.held = None
    assert put.delta_dollars(100, 0.25) == 0.0


# ---------------------------------------------------------------- each limit fires: research/strategy.py
def test_local_limits_fire():
    moves = np.r_[np.zeros(30), np.full(20, -0.01), np.full(60, 0.01)]
    D, s, e = path(moves, fear=range(45, 50))
    f, tr = run(D, replace(LOCAL_PLAIN, max_dd=0.08, dd_equity=0.5), s, e)
    base, btr = run(D, LOCAL_PLAIN, s, e)
    cut = tr[tr.action.eq("risk: drawdown cut")]
    assert len(cut) == 1 and f.core.loc[cut.date.iloc[0]] == pytest.approx(0.5, abs=0.002)
    assert btr.action.eq("tranche").any() and not tr.action.eq("tranche").any()
    assert tr.action.eq("risk restore").sum() == 1 and f.dd_lock.sum() > 10
    assert f.risk_parked.iloc[-1] == pytest.approx(0, abs=1e-9) and f.core.iloc[-1] > 0.68

    D, s, e = path(np.r_[np.zeros(30), -0.05, np.zeros(20)], fear=(30, 31))
    tranche = lambda cfg: run(D, cfg, s, e)[1].query("action == 'tranche'").date.tolist()
    assert tranche(replace(LOCAL_PLAIN, daily_loss=0.02)) == [D.index[292]]   # signal at 291, traded next close
    assert tranche(LOCAL_PLAIN) == [D.index[291]]

    D, s, e = path(np.zeros(60), p=0.6)
    D.iloc[290, D.columns.get_loc("p")], D.iloc[290, D.columns.get_loc("vxn_recede")] = 0.95, True
    D["r_qld"] = np.where(np.arange(len(D)) > 291, -0.02, 0.0)
    qld = replace(LOCAL_PLAIN, lev="qld")
    stops = run(D, replace(qld, lev_stop=0.2), s, e)[1]
    assert stops.action.str.contains("stop").sum() == 1 and not run(D, qld, s, e)[1].action.str.startswith("sell").any()


def test_local_var_limit_and_put_exposure(data):
    _, D, gate = data
    cfg = cell_cfg(.80, .80, "scaled")
    put = lambda: ModeledPut(CENTRAL)
    f, tr = run(D, replace(cfg, var_limit=0.02), "2020-01-02", "2020-06-30", CAPITAL, tranche_entry=gate, overlay=put())
    free, _ = run(D, replace(cfg, var_limit=0.9), "2020-01-02", "2020-06-30", CAPITAL, tranche_entry=gate, overlay=put())
    assert f["var"].iloc[1:].max() <= 0.02 + 1e-9 and free["var"].max() > 0.03
    assert tr.action.str.startswith("risk: VaR").any() and f.expo.mean() < free.expo.mean() - 0.1

    class NoDelta(ModeledPut):
        def dollar_delta(self, row): return 0.0
    cut = {}
    for name, overlay in (("put counted", put()), ("put ignored", NoDelta(CENTRAL))):
        _, t = run(D, replace(cfg, max_dd=0.05, dd_equity=0.5), "2020-02-03", "2020-04-30", CAPITAL,
                   tranche_entry=gate, overlay=overlay)
        cut[name] = t[t.action.eq("risk: drawdown cut")].amount.iloc[0]
    assert cut["put counted"] < cut["put ignored"] - 0.02 * CAPITAL   # the put's delta offsets equity exposure


def test_engines_agree_with_all_limits_on(data):
    P, D, gate = data
    ref, _ = run(D, replace(cell_cfg(.80, .80, "scaled"), **ALL_LIMITS), A, B, tranche_entry=gate)
    r, a = h.run_qc(D, A, B, {**INTEGRATED_QC, **ALL_LIMITS})
    x, y = perf_stats(r.nav, P.rf), perf_stats(ref.nav, P.rf)
    assert x["Sharpe"] == pytest.approx(y["Sharpe"], abs=0.02) and x["MaxDD"] == pytest.approx(y["MaxDD"], abs=0.01)
    assert r.nav.pct_change().corr(ref.nav.pct_change()) > 0.999
    assert (r.locked.astype(float) - ref.dd_lock.reindex(r.index)).abs().mean() < 0.02
    assert all(a.risk_stats[k] > 0 for k in ("dd_locks", "var_cuts", "loss_blocks", "restores"))


# ---------------------------------------------------------------- course windows
def test_window_parameter_sets_dates_and_capital(data):
    seen = {}

    class Algo(h.load_qc().FearTrancheAccumulator):
        def set_start_date(self, *a): seen["start"] = a
        def set_end_date(self, *a): seen["end"] = a
    mod = NS(FearTrancheAccumulator=Algo)
    _, a = h.run_qc(data[1], "2022-04-01", "2022-04-08", dict(window="oos_b"), mod=mod)
    assert seen == dict(start=(2022, 4, 1), end=(2022, 10, 1)) and a.cash0 == CAPITAL == 10_000_000
    assert set(WINDOWS) == {"IS", "OOS_A", "OOS_B", "OOS_C", "STRESS_2020", "STRESS_2025", "OOS_BLIND"}
    assert WINDOWS["OOS_BLIND"] == ("2023-03-06", "2023-12-06")
    h.run_qc(data[1], "2022-04-01", "2022-04-08", dict(window="OOS_B", start_date="2022-04-04", capital=5e5), mod=mod)
    assert seen["start"] == (2022, 4, 4) and seen["end"] == (2022, 10, 1)
    with pytest.raises(ValueError, match="window must be one of"):
        h.run_qc(data[1], "2022-04-01", "2022-04-08", dict(window="2022"))


def test_bundle_includes_windows_and_limits():
    from build_qc_algorithm import bundle
    src = bundle({"window": "OOS_B", "var_limit": "0.02"})
    compile(src, "bundled_main.py", "exec")
    assert "class RiskState" in src and "WINDOWS = {" in src and "def delta_dollars" in src
    assert "from risk_limits import" not in src and "from course_windows import" not in src


def test_longest_drawdown_months():
    from calibrate_limits import longest_drawdown_months, targets_met
    nav = pd.Series([100, 101, 99, 98, 101, 102, 100], index=pd.to_datetime(
        ["2020-01-01", "2020-02-01", "2020-03-01", "2020-04-01", "2020-05-01", "2020-06-01", "2020-07-01"]))
    assert longest_drawdown_months(nav) == pytest.approx(90 / 30.4375)   # Feb 1 peak back on May 1
    m = dict(sharpe=1.1, max_drawdown=-0.09, dd_months=5.0, daily_vol=0.009)
    assert targets_met(m, "IS") == dict(sharpe=True, max_drawdown=True, dd_months=False, daily_vol=True)
    assert targets_met(dict(m, max_drawdown=-0.16), "STRESS_2020") == dict(stress_loss=False)


def test_spy_benchmark_return():
    from calibrate_limits import spy_return, window_metrics
    days = pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07"])
    r_spy = pd.Series([0.50, 0.10, -0.05, 0.02], index=days)                # the first day's return is not earned
    assert spy_return(r_spy, days) == pytest.approx(1.10 * 0.95 * 1.02 - 1)
    assert np.isnan(spy_return(r_spy.iloc[:3], days))                         # no SPY close: no benchmark
    frame = pd.DataFrame(dict(nav=[100.0, 101.0, 100.0, 103.0], expo=0.8), index=days)
    m = window_metrics(frame, pd.Series(0.0, index=days), r_spy)
    assert m["vs_spy"] == pytest.approx(0.03 - (1.10 * 0.95 * 1.02 - 1))
    assert "spy_return" not in window_metrics(frame, pd.Series(0.0, index=days))


def test_course_extension_changes_nothing_before_the_splice():
    from calibrate_limits import load_data, spy_return
    data, gate = load_data()
    P = load_panel()
    old = prepare(P, build_signals(P))
    raw = pd.read_csv(ROOT / "data" / "raw" / "options_etf_closes.csv", index_col="date", parse_dates=True)
    vix = pd.read_csv(ROOT / "data" / "raw" / "vix_daily.csv", index_col="DATE", parse_dates=True)["CLOSE"]
    vix = vix.reindex(old.index)
    cut = "2026-09-11"                                       # last SPY, raw QQQ and QC VXN close in the panel
    pd.testing.assert_frame_equal(data.loc[:cut, old.columns], old.loc[:cut])
    pd.testing.assert_series_equal(data.raw_qqq.loc[:cut], raw.raw_qqq.reindex(old.index).loc[:cut], check_names=False)
    pd.testing.assert_series_equal(gate.loc[:cut], (vix.ge(24) & vix.lt(vix.shift(20))).loc[:cut])
    window_c = data.loc["2026-05-01":"2026-10-30", ["r_qqq", "r_spy", "vxn", "raw_qqq", "p", "r_spy_bench"]]
    assert window_c.notna().all().all() and window_c.index[-1] == pd.Timestamp("2026-10-30")
    sessions = data.loc["2015-01-01":"2019-12-31"].index
    assert spy_return(data.r_spy_bench, sessions) == pytest.approx(0.7289, abs=5e-4)   # SPY total return 2015-19
