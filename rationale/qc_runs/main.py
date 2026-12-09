from AlgorithmImports import *

"""Composite fear score — QuantConnect-safe port of nasdaq-mood-dashboard v4.

Pure numpy/pandas/scipy so it runs unchanged in LEAN (algorithm or research)
and locally. `tests/test_signals_parity.py` checks it against the dashboard's
own scoring.score_frame to 1e-6.

Scope: VXN + adaptive drawdown + slow price-sentiment proxy. CNN Fear & Greed
and forward-P/E valuation are left as optional inputs (fgi=, val_score=) because
neither has point-in-time history on QC yet — see qc/README.md, TODO-3/TODO-4.
Higher score = more fear / cheaper.
"""
import math
from io import StringIO

import numpy as np
import pandas as pd
from scipy.interpolate import PchipInterpolator

# ---- parameters (copied from nasdaq-mood-dashboard/config.json, score_version 4) ----
W_FEAR, W_DD, W_VAL = 0.30, 0.35, 0.35
SPLIT_VXN, SPLIT_SENT = 0.5, 0.5
MIX_FGI = 0.7
VXN_CENTER, VXN_WIDTH, VXN_PCT_WIN, VXN_PCT_MIN, VXN_PCT_SHARE = 24.0, 4.0, 504, 126, 0.5
DD_LOOKBACK, DD_VOL_DAYS, DD_HORIZON, DD_VOL_FLOOR, DD_K = 252, 60, 63, 10.0, 0.6
PROXY = dict(trend_days=200, rsi_days=21, vol_short=40, vol_long=252,
             w_trend=0.4, w_rsi=0.3, w_vol=0.3,
             trend=[(-20, 0), (-10, 20), (0, 50), (10, 75), (20, 100)],
             rsi=[(20, 0), (30, 15), (50, 50), (70, 85), (80, 100)],
             vol_ratio=[(0.5, 100), (0.75, 80), (1.0, 50), (1.35, 20), (2.0, 0)])
GREED_TO_FEAR = [(0, 100), (25, 80), (40, 60), (55, 40), (75, 20), (100, 0)]
_pchip = PchipInterpolator([a for a, _ in GREED_TO_FEAR], [b for _, b in GREED_TO_FEAR])


def _lin(x, anchors):
    xs, ys = zip(*anchors)
    return pd.Series(np.interp(x, xs, ys), index=x.index).where(x.notna())


def _greed_to_fear(x):
    v = np.clip(np.asarray(x, dtype=float), 0, 100)
    return _pchip(v)


def _pct_rank(s, win, minp):
    return s.rolling(win, min_periods=minp).apply(lambda a: float((a <= a[-1]).mean()), raw=True)


def price_proxy(close):
    """0-100 greed-scale proxy: 40% trend vs MA200, 30% RSI21, 30% vol40/vol252."""
    r = close.pct_change()
    trend = (close / close.rolling(PROXY["trend_days"], min_periods=PROXY["trend_days"]).mean() - 1) * 100
    d = close.diff()
    n = PROXY["rsi_days"]
    g = d.clip(lower=0).rolling(n, min_periods=n).mean()
    l_ = -d.clip(upper=0).rolling(n, min_periods=n).mean()
    rsi = 100 - 100 / (1 + g / l_.replace(0, np.nan))
    rsi = rsi.mask((l_ == 0) & (g > 0), 100.0).mask((l_ == 0) & (g == 0), 50.0)
    vr = r.rolling(PROXY["vol_short"], min_periods=PROXY["vol_short"]).std() / \
        r.rolling(PROXY["vol_long"], min_periods=PROXY["vol_long"]).std().replace(0, np.nan)
    return (PROXY["w_trend"] * _lin(trend, PROXY["trend"]) + PROXY["w_rsi"] * _lin(rsi, PROXY["rsi"])
            + PROXY["w_vol"] * _lin(vr, PROXY["vol_ratio"]))


def composite_frame(close, vxn, fgi=None, val_score=None):
    """Daily frame of sub-scores and the composite on close's calendar."""
    close = close.astype(float).dropna()
    idx = close.index
    v = vxn.astype(float).dropna()
    v = v[~v.index.duplicated(keep="last")]
    vpct = _pct_rank(v, VXN_PCT_WIN, VXN_PCT_MIN).reindex(idx).ffill(limit=3)
    vx = v.reindex(idx).ffill(limit=3)
    level = 100 / (1 + np.exp(-(vx - VXN_CENTER) / VXN_WIDTH))
    s_vxn = level.where(vpct.isna(), (1 - VXN_PCT_SHARE) * level + VXN_PCT_SHARE * 100 * vpct)

    peak = close.rolling(DD_LOOKBACK, min_periods=60).max()
    dd = ((close / peak - 1) * 100).clip(upper=0)
    vol = close.pct_change().rolling(DD_VOL_DAYS, min_periods=DD_VOL_DAYS).std() * math.sqrt(252) * 100
    sig_h = np.maximum(vol, DD_VOL_FLOOR) * math.sqrt(DD_HORIZON / 252)
    s_dd = 100 * (1 - np.exp(-(-dd) / sig_h / DD_K))

    proxy = price_proxy(close)
    s_proxy = pd.Series(_greed_to_fear(proxy.fillna(50)), index=idx).where(proxy.notna())
    if fgi is not None:
        f = fgi.reindex(idx).ffill(limit=5)
        s_fgi = pd.Series(_greed_to_fear(f.fillna(50)), index=idx)
        s_sent = s_proxy.where(f.isna(), MIX_FGI * s_fgi + (1 - MIX_FGI) * s_proxy)
    else:
        s_sent = s_proxy

    fear = SPLIT_VXN * s_vxn + SPLIT_SENT * s_sent
    num = W_FEAR * fear + W_DD * s_dd
    den = W_FEAR + W_DD
    if val_score is not None:
        vs = val_score.reindex(idx).ffill(limit=3)
        num = num + (W_VAL * vs).fillna(0)
        den = den + W_VAL * vs.notna()
    return pd.DataFrame({"close": close, "s_vxn": s_vxn, "s_dd": s_dd, "s_sent": s_sent,
                         "fear": fear, "composite": num / den, "dd": dd, "vol": vol})


def expanding_pct(series, min_periods=504):
    """Causal percentile of each value within its own history (0-1)."""
    return series.expanding(min_periods).rank(pct=True)


# ---- seeding the percentile history in QC (research ranks against every composite value since 2000-03-08) ----
SEED_FROM = "1999-03-10"              # first QQQ date in data/panel.csv
SEED_LATEST_START = "2001-06-30"      # a seed that starts later than this is too short to match research
VIX_SEED_URL = ("https://raw.githubusercontent.com/davidwang0116/FearTradeStrategy/"
                "613318cfd290c757b84b4e8ccbdb2bc0e1e2208b/data/raw/vix_daily.csv")
# QC's VXN starts 2008-01-03. data/build_dataset.py back-fills earlier days as VIX x the 2008-2012 median VXN/VIX
# ratio; QC must do the same or its early composites, and so every percentile, differ from research.
VXN_VIX_RATIO = 1.055526132572263


def backfill_vxn(vxn, vix):
    """VXN closes, with days before the first VXN close filled as VIX x VXN_VIX_RATIO (as in data/build_dataset.py)."""
    vxn, vix = vxn.dropna(), vix.dropna()
    if not len(vix):
        return vxn
    pre = vix if not len(vxn) else vix[vix.index < vxn.index[0]]
    return pd.concat([pre * VXN_VIX_RATIO, vxn]).sort_index()


def extend_vix_history(vix, csv_text, first_price, before):
    """Prepend the pinned panel input only where QC predates its first VIX bar."""
    published = pd.read_csv(StringIO(csv_text), usecols=["DATE", "CLOSE"], parse_dates=["DATE"])
    closes = published.set_index("DATE")["CLOSE"].sort_index()
    cutoff = min(before, vix.index[0]) if len(vix) else before
    earlier = closes.loc[(closes.index >= first_price) & (closes.index < cutoff)]
    return pd.concat([earlier, vix])


def pct_of(hist, x, min_periods=504):
    """expanding_pct for one new value: average rank of x among hist + [x], NaN with fewer than min_periods values."""
    h = np.asarray(hist, dtype=float)
    if len(h) + 1 < min_periods or x != x:
        return float("nan")
    return float(((h < x).sum() + ((h == x).sum() + 2) / 2) / (len(h) + 1))


def close_series(hist, sym, *, midnight=False):
    """Daily close series (normalised dates, no duplicates) from a QC history frame indexed by (symbol, time)."""
    if hist is None or hist.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    s = hist.loc[sym]["close"].astype(float).dropna()
    ends = pd.to_datetime(s.index)
    sessions = ends.normalize()
    if midnight:
        # LEAN History indexes bars by EndTime. At midnight the bar belongs to the prior session.
        sessions = sessions.where(ends.hour >= 8, sessions - pd.Timedelta(days=1))
    s.index = sessions
    return s[~s.index.duplicated(keep="last")].sort_index()


def seed_composite(close, vxn, allow_short=False):
    """Composite history to rank against. Raises if it starts after SEED_LATEST_START (unless allow_short)."""
    comp = composite_frame(close, vxn)["composite"].dropna() if len(close) and len(vxn) else pd.Series(dtype=float)
    first = comp.index[0] if len(comp) else None
    if not allow_short and (first is None or first > pd.Timestamp(SEED_LATEST_START)):
        raise ValueError(f"composite history starts {first}, after {SEED_LATEST_START}: percentiles would not match "
                         "research. Check QQQ/VXN history depth, or set allow_short_seed=1 to run anyway.")
    return comp


"""Protective-put execution on LEAN minute quotes.

An after-close signal selects candidate symbols. A fresh quote during the next
session's opening window is required to submit a limit order. Only order events
move cash between sleeves. LEAN owns positions, fees and portfolio marks.

Execution modes (parameter hedge_exec):
  touch    (default, as before) 09:31-10:00, a limit at the ask to buy / bid to sell, cancelled at 10:00.
  patient  10:30-15:45 (hedge_win_start / hedge_win_end, minutes after midnight). The order starts at the
           mid and is repriced every hedge_step minutes toward hedge_w_max of the spread (0.5 = mid,
           1.0 = the far touch); only the urgent expiry sale goes all the way to the touch. A buy picks,
           among the four best-matching contracts, the one with the narrowest relative spread and skips
           contracts wider than hedge_max_spread. An unfilled order is cancelled at the window end and the
           intent is rebuilt at the next close, so non-urgent trades wait for a better day instead of
           crossing.
Re-striking (hedge_restrike, default off): while calm, a held put whose strike has fallen below
hedge_restrike x spot is replaced by a new put at hedge_moneyness, so the deductible stays near its target
instead of drifting wider during rallies.
Every fill is compared with the mid of the latest quote for that contract; the summary reports the
spread paid (dollars) and the premium traded, for both modes.
"""

from collections import Counter
from math import erf, exp, floor, isfinite, log, sqrt
from types import SimpleNamespace


def fresh_quote(bar, now):
    if bar is None or bar.is_fill_forward or bar.end_time != now or bar.bid is None or bar.ask is None:
        return None
    bid, ask = float(bar.bid.close), float(bar.ask.close)
    return (bid, ask) if 0 < bid <= ask and isfinite(ask) else None


def implied_put_delta(spot, strike, days, mid):
    """Approximate delta from a same-session mid for the optional roll-down rule."""
    time = max(days, 1) / 365
    rate = 0.03

    def cdf(x):
        return (1 + erf(x / sqrt(2))) / 2

    def price_delta(vol):
        width = vol * sqrt(time)
        d1 = (log(spot / strike) + (rate + vol * vol / 2) * time) / width
        price = strike * exp(-rate * time) * cdf(width - d1) - spot * cdf(-d1)
        return price, cdf(d1) - 1

    lo, hi = 0.01, 3.0
    if not price_delta(lo)[0] <= mid <= price_delta(hi)[0]:
        return None
    for _ in range(30):
        vol = (lo + hi) / 2
        if price_delta(vol)[0] > mid:
            hi = vol
        else:
            lo = vol
    return price_delta((lo + hi) / 2)[1]


class ProtectivePut:
    def __init__(self, algo):
        self.algo = algo

        def parameter(key, default):
            value = algo.get_parameter("hedge_" + key)
            return type(default)(value) if value not in (None, "") else default

        self.cover = parameter("cover", "unguarded").strip().lower()
        self.exit = parameter("exit", "hold").strip().lower()
        self.proceeds = parameter("proceeds", "tranche").strip().lower()
        self.moneyness = parameter("moneyness", 0.85)
        self.dte = parameter("dte", 365)
        self.roll_dte = parameter("roll_dte", 122)
        self.entry_p = parameter("entry_p", 0.50)
        self.exit_p = parameter("exit_p", 0.90)
        self.roll_delta = parameter("rolldown_delta", -0.60)
        self.restrike = parameter("restrike", 0.0)     # 0 = off; e.g. 0.80 re-strikes once strike < 80% of spot
        self.exec_mode = parameter("exec", "touch").strip().lower()
        self.win_start = parameter("win_start", 630)
        self.win_end = parameter("win_end", 945)
        self.step = parameter("step", 45)
        self.w_max = parameter("w_max", 0.75)
        self.max_spread = parameter("max_spread", 0.30)
        if self.exec_mode not in ("touch", "patient"):
            raise ValueError("hedge_exec must be touch or patient")
        if not (0 <= self.restrike < self.moneyness or self.restrike == 0):
            raise ValueError("hedge_restrike must be 0 or below hedge_moneyness")
        if not (571 <= self.win_start < self.win_end <= 955 and self.step > 0
                and 0.5 <= self.w_max <= 1 and self.max_spread > 0):
            raise ValueError("invalid patient-execution window, step, w_max or max_spread")
        self.mids = {}
        self.spread_paid = 0.0
        self.premium_traded = 0.0
        if self.cover not in ("all", "unguarded") or self.proceeds not in ("tbill", "tranche"):
            raise ValueError("hedge_cover must be all or unguarded and hedge_proceeds must be tbill or tranche")
        if self.exit not in ("hold", "fear", "rolldown"):
            raise ValueError("hedge_exit must be hold, fear or rolldown")
        if not (0 < self.moneyness <= 1 and 7 < self.roll_dte < self.dte
                and 0 <= self.entry_p < self.exit_p <= 1 and -1 <= self.roll_delta < 0):
            raise ValueError("invalid hedge moneyness, tenor, roll timing or signal thresholds")

        self.bucket = 0.0
        self.held = None
        self.intent = None
        self.pending = None
        self.subscriptions = set()
        self.last_mark_quote = None
        self.stats = Counter()
        self.net_flow = 0.0

    def nonspendable_value(self):
        mark = float(self.algo.portfolio[self.held].holdings_value) if self.held is not None else 0.0
        return mark + self.bucket

    def plan(self, session, close, p, recede):
        """Create one intent once the equity decisions for this close are known."""
        a = self.algo
        self._finish_window()
        if self.pending is not None:
            return
        if self.held is not None and not a.portfolio[self.held].invested:
            self.held, self.last_mark_quote = None, None
        calm = p <= self.entry_p
        reason, replace_put = None, False
        if self.held is None:
            if calm:
                reason, replace_put = "entry", True
        else:
            days = (self.held.id.date.date() - session).days
            marked_today = self.last_mark_quote is not None and self.last_mark_quote[0].date() == session
            self.stats["held_sessions"] += 1
            self.stats["held_sessions_without_quote"] += not marked_today
            if days <= 7:
                reason = "expiry sale"
            elif self.exit == "fear" and p >= self.exit_p and recede:
                reason = "fear exit"
            elif self.exit == "rolldown" and marked_today:
                _, bid, ask = self.last_mark_quote
                delta = implied_put_delta(close, float(self.held.id.strike_price), days, (bid + ask) / 2)
                if delta is not None and delta <= self.roll_delta:
                    reason, replace_put = "roll-down", True
            if reason is None and days < self.roll_dte and calm:
                reason, replace_put = "roll", True
            if (reason is None and calm and self.restrike > 0
                    and float(self.held.id.strike_price) < self.restrike * close):
                # Keep the deductible: after a rally the held strike has drifted far below spot, so
                # re-strike at the target moneyness while it is calm (and cheap) to do so.
                reason, replace_put = "restrike", True

        nav = float(a.portfolio.total_portfolio_value)
        exposure = a.book["core"] + {"QLD": 2, "TQQQ": 3}.get(a.lev_mode, 0) * a.book["lev"]
        if self.cover == "all" and a.trend_on:
            exposure += a.book["trend"]
        target = max(0, floor(exposure * nav / (100 * close)))
        if reason == "entry" and target == 0:
            self.stats["zero_contract_target"] += 1
            reason = None
        candidates = self._subscribe(session, close) if replace_put and reason is not None else []
        active = set(candidates)
        if self.held is not None:
            active.add(self.held)
        for symbol in self.subscriptions - active:
            a.remove_security(symbol)
        self.subscriptions = active
        if reason is None:
            return
        self.intent = SimpleNamespace(session=session, reason=reason, buy=replace_put, candidates=candidates,
                                      target=target, powder=a.book["powder"] * nav,
                                      parked=0 if a.trend_on or a.powder is not None else a.book["trend"] * nav,
                                      submitted_buy=False, submitted_sell=False, cash_blocked=False)
        self.stats["intents"] += 1
        if replace_put and not candidates:
            self.stats["intents_without_candidates"] += 1

    def _subscribe(self, session, close):
        a = self.algo
        candidates = []
        for symbol in a.option_chain_provider.get_option_contract_list(a.qqq, a.time):
            if symbol == self.held or symbol.id.option_right != OptionRight.PUT:
                continue
            days = (symbol.id.date.date() - session).days
            if abs(days - self.dte) > min(120, self.dte - 8):
                continue
            score = 4 * abs(float(symbol.id.strike_price) / close - self.moneyness) + abs(days - self.dte) / 365
            candidates.append((score, str(symbol), symbol))
        shortlist = []
        for _, _, symbol in sorted(candidates)[:8]:
            if symbol not in self.subscriptions:
                a.add_option_contract(symbol, Resolution.MINUTE, fill_forward=False)
            shortlist.append(symbol)
        return shortlist

    def on_data(self, data):
        a = self.algo
        now = a.time
        held_quote = fresh_quote(data.quote_bars.get(self.held), now) if self.held is not None else None
        if held_quote is not None:
            self.last_mark_quote = (now, *held_quote)
        for symbol in self.subscriptions:
            q = fresh_quote(data.quote_bars.get(symbol), now)
            if q is not None:
                self.mids[symbol] = (q[0] + q[1]) / 2
        minute = now.hour * 60 + now.minute
        if self.exec_mode == "patient":
            self._patient(data, now, minute, held_quote)
            return
        if minute > 600 and self.intent is not None and now.date() > self.intent.session:
            self._finish_window()
        intent = self.intent
        if (intent is None or now.date() <= intent.session or not 571 <= minute <= 600
                or self.pending is not None):
            return
        # The stock and bill orders from the same close have priority at the open.
        if a.transactions.get_open_orders():
            return
        if self.held is not None and a.portfolio[self.held].invested:
            if held_quote is not None and not intent.submitted_sell and not intent.submitted_buy:
                intent.submitted_sell = True
                self._submit(self.held, -int(a.portfolio[self.held].quantity), held_quote)
        elif intent.buy and not intent.submitted_buy and intent.target > 0:
            # No use of unfilled proceeds or the trend sleeve's earmarked cash.
            capacity = max(0, min(intent.powder + self.bucket, float(a.portfolio.cash) - intent.parked))
            for symbol in intent.candidates:
                quote = fresh_quote(data.quote_bars.get(symbol), now)
                if quote is None or a.securities[symbol].symbol_properties.contract_multiplier != 100:
                    continue
                # Budget reserve allows for commissions. The actual broker fee comes from the fill.
                quantity = min(intent.target, floor(capacity / (100 * quote[1] + 2)))
                if quantity <= 0 or 2 * quantity < intent.target:
                    intent.cash_blocked = True
                    continue
                intent.submitted_buy = True
                self._submit(symbol, quantity, quote)
                break

    # ------------------------------------------------------------- patient execution
    def _level(self, minute, urgent):
        steps = max(1, (self.win_end - self.win_start) // self.step)
        k = min(steps, max(0, (minute - self.win_start) // self.step))
        top = 1.0 if urgent else self.w_max
        return k, 0.5 + (top - 0.5) * k / steps

    def _limit(self, symbol, quantity, quote, w):
        bid, ask = quote
        px = bid + w * (ask - bid) if quantity > 0 else ask - w * (ask - bid)
        tick = float(self.algo.securities[symbol].symbol_properties.minimum_price_variation) or 0.01
        px = round(round(px / tick) * tick, 4)
        return min(max(px, bid), ask)

    def _patient(self, data, now, minute, held_quote):
        a = self.algo
        intent = self.intent
        if intent is None or now.date() <= intent.session:
            return
        if minute > self.win_end:
            self._finish_window()
            return
        if minute < self.win_start:
            return
        if any(o.symbol.security_type != SecurityType.OPTION for o in a.transactions.get_open_orders()):
            return
        if intent.submitted_buy and self.pending is None:
            self.intent = None            # the replacement put was bought: this intent is done
            return
        urgent = intent.reason == "expiry sale"
        k, w = self._level(minute, urgent)
        if self.pending is not None:
            if self.pending.cancel_requested or getattr(self.pending, "level", k) >= k:
                return
            quote = fresh_quote(data.quote_bars.get(self.pending.symbol), now)
            if quote is None:
                return
            ticket = self.pending.ticket
            qty = int(ticket.quantity - ticket.quantity_filled)
            if qty == 0:
                return
            fields = UpdateOrderFields()
            fields.limit_price = self._limit(self.pending.symbol, qty, quote, w)
            ticket.update(fields)
            self.pending.level = k
            self.stats["reprices"] += 1
            return
        if self.held is not None and a.portfolio[self.held].invested:
            if held_quote is not None and not intent.submitted_sell and not intent.submitted_buy:
                intent.submitted_sell = True
                self._submit(self.held, -int(a.portfolio[self.held].quantity), held_quote, w, k)
        elif intent.buy and not intent.submitted_buy and intent.target > 0:
            capacity = max(0, min(intent.powder + self.bucket, float(a.portfolio.cash) - intent.parked))
            best = None
            for symbol in intent.candidates[:4]:
                quote = fresh_quote(data.quote_bars.get(symbol), now)
                if quote is None or a.securities[symbol].symbol_properties.contract_multiplier != 100:
                    continue
                rel = (quote[1] - quote[0]) / ((quote[0] + quote[1]) / 2)
                if rel > self.max_spread:
                    self.stats["wide_quote_skips"] += 1
                    continue
                if best is None or rel < best[0]:
                    best = (rel, symbol, quote)
            if best is None:
                return
            _, symbol, quote = best
            quantity = min(intent.target, floor(capacity / (100 * quote[1] + 2)))
            if quantity <= 0 or 2 * quantity < intent.target:
                intent.cash_blocked = True
                return
            intent.submitted_buy = True
            self._submit(symbol, quantity, quote, w, k)

    def _submit(self, symbol, quantity, quote, w=None, level=0):
        bid, ask = quote
        limit = (ask if quantity > 0 else bid) if w is None else self._limit(symbol, quantity, quote, w)
        a = self.algo
        self.pending = SimpleNamespace(symbol=symbol, ticket=None, cancel_requested=False,
                                       entry=self.intent.reason == "entry", bought=False, level=level)
        ticket = a.limit_order(symbol, quantity, limit, tag=f"HEDGE {self.intent.reason}")
        self.stats["orders"] += 1
        a.log(f"[OPT ORDER] {a.time} {self.intent.reason} qty={quantity} {symbol} bid={bid:.2f} ask={ask:.2f} "
              f"limit={limit:.2f}")
        if self.pending is not None:
            self.pending.ticket = ticket
            if ticket.status == OrderStatus.INVALID:
                self.stats["invalid_orders"] += 1
                self.pending = None

    def _finish_window(self):
        if self.pending is not None and not self.pending.cancel_requested:
            self.pending.cancel_requested = True
            self.pending.ticket.cancel("hedge opening window closed")
        if self.intent is not None:
            if not (self.intent.submitted_buy or self.intent.submitted_sell):
                key = "cash_blocked_intents" if self.intent.cash_blocked else "intents_without_order"
                self.stats[key] += 1
            self.intent = None

    def on_order_event(self, event):
        a = self.algo
        quantity = int(event.fill_quantity)
        if quantity and event.symbol == a.qqq:
            order = a.transactions.get_order_by_id(event.order_id)
            if order.type == OrderType.OPTION_EXERCISE:
                raise RuntimeError("A protective put delivered QQQ shares. Review expiry fills before using the run.")
        active = self.pending
        if active is None or event.symbol != active.symbol:
            return
        if active.ticket is not None and event.order_id != active.ticket.order_id:
            return
        if quantity:
            fee = float(event.order_fee.value.amount)
            cash = -quantity * 100 * float(event.fill_price) - fee
            self.net_flow += cash
            self.stats["buy_fills" if quantity > 0 else "sell_fills"] += 1
            self.stats["contracts_bought" if quantity > 0 else "contracts_sold"] += abs(quantity)
            mid = self.mids.get(event.symbol)
            if mid is not None:
                self.spread_paid += quantity * 100 * (float(event.fill_price) - mid)
            self.premium_traded += abs(quantity) * 100 * float(event.fill_price)
            if quantity > 0:
                active.bought = True
                self.held = event.symbol
                from_bucket = min(self.bucket, -cash)
                self.bucket -= from_bucket
                if self.intent is not None:
                    self.intent.powder = max(0, self.intent.powder + cash + from_bucket)
            else:
                if self.proceeds == "tbill":
                    self.bucket += max(0, cash)
                elif self.intent is not None:
                    self.intent.powder += cash
                if not a.portfolio[event.symbol].invested:
                    self.held, self.last_mark_quote = None, None
            a.log(f"[OPT FILL] {a.time} qty={quantity} {event.symbol} price={float(event.fill_price):.2f} "
                  f"fee={fee:.2f} cash={cash:.2f} restricted={self.bucket:.2f}")
        if event.status in (OrderStatus.FILLED, OrderStatus.CANCELED, OrderStatus.INVALID):
            if active.bought and event.status == OrderStatus.FILLED and self.intent is not None:
                # The replacement put is bought, so this intent is complete. Without this the opening
                # window kept running and sold the new put straight back at the bid (a round trip
                # through the spread), then re-bought it the next day.
                self.intent = None
            if active.entry and active.bought:
                # After premium is paid, unused P1 proceeds rejoin the powder.
                self.stats["restricted_cash_released"] += self.bucket
                self.bucket = 0.0
            if event.status != OrderStatus.FILLED:
                self.stats["invalid_orders" if event.status == OrderStatus.INVALID else "canceled_orders"] += 1
            self.pending = None

    def report(self):
        a = self.algo
        mark = self.nonspendable_value() - self.bucket
        a.log(f"[OPT COST] exec={self.exec_mode} spread_paid_vs_mid={self.spread_paid:.2f} "
              f"premium_traded={self.premium_traded:.2f}")
        a.log(f"[OPT SUMMARY] {dict(sorted(self.stats.items()))} net_cash={self.net_flow:.2f} "
              f"mark={mark:.2f} restricted={self.bucket:.2f} order_pending={self.pending is not None}")


# region imports
# endregion
"""Fear-Tranche Accumulator — QuantConnect algorithm (backtest + paper/live).

Same rules as research/strategy.py (variant "v2 + QLD + trend guard"); every
threshold is a QC parameter so the optimizer / walk-forward can sweep it.

Sleeves (tracked in a virtual book so the same ETF can sit in two sleeves):
  core   fear-tranched beta  (CORE, e.g. "QQQ:1" or "QQQM:0.5,VOO:0.5")
  trend  trend-guarded half of the core (the same CORE basket while QQQ >= 0.97 x MA200, else powder)
  lev    leverage sleeve: "QLD" | "TQQQ" | "LEAPS" | "NONE"
  powder dry powder in POWDER ETF (BIL/SGOV) or cash

Parameter sleeves = BASKET (default, described above) | HEADLINE (the README's 50/50 v2, research/strategy.py defaults):
  HEADLINE  the trend half holds QQQ only, core weights drift (no reset to target on trades), and T-bills parked by the
            trend guard stay separate from powder.  CORE then defaults to "QQQ:0.5,VOO:0.5".

Timing: signal on the daily bar that closes on day t (arrives after the close),
orders are market-on-open for t+1 (QC fills at the next open in backtests).

Percentile: today's composite is ranked against every composite since 2000-03-08, as research does; VXN before
2008-01-03 (QC's first VXN bar) is VIX x 1.0555, as in data/build_dataset.py.
Live restarts: state is saved to the ObjectStore every bar (live only) and restored, so a restart never trades by itself.

tranche_signal = COMPOSITE (default) | VIX_EASING | OFF. VIX_EASING requires a VIX close
at least 24 and lower than 20 QQQ sessions ago. Only the core tranche gate changes.
overlay = NONE (default) | HEDGE12M (backtest only). See hedge.py for execution and cash accounting.
LEAPS remains a separate experimental leverage sleeve.
"""
import json
from collections import deque
from datetime import datetime, timedelta
from math import isfinite

import numpy as np
import pandas as pd

from run_params import RUN_PARAMETERS


def _p(algo, name, default, cast=float):
    v = algo.get_parameter(name)
    return cast(v) if v not in (None, "") else default


def parse_core(spec):
    """"QQQ:0.8,VOO:0.2" -> {"QQQ": 0.8, "VOO": 0.2}, normalised to 1; rejects bad or non-positive weights."""
    w = {}
    for part in spec.split(","):
        t, sep, v = part.strip().partition(":")
        t, v = t.strip().upper(), float(v) if sep else float("nan")
        if not t or t in w or not 0 < v < float("inf"):
            raise ValueError(f"bad core spec {spec!r}: use TICKER:weight with distinct tickers and positive weights")
        w[t] = v
    tot = sum(w.values())
    if not isfinite(tot):
        raise ValueError("core weights must have a finite sum")
    return {t: v / tot for t, v in w.items()}


def ladder_defaults(mode, core_target):
    """FIXED = v2 sizes whatever the target; SCALED = powder/4 per tranche, powder/3 per leverage buy, cap = powder."""
    if mode == "FIXED":
        return dict(tranche=0.075, lev_size=0.10, lev_cap=0.30)
    if mode == "SCALED":
        r = 1 - core_target
        return dict(tranche=r / 4, lev_size=r / 3, lev_cap=r)
    raise ValueError(f"ladder must be FIXED or SCALED, not {mode!r}")


class FearTrancheAccumulator(QCAlgorithm):

    def get_parameter(self, name):
        return RUN_PARAMETERS.get(name) or super().get_parameter(name)

    def initialize(self):
        start_year = _p(self, "start_year", 2011, int)
        end_year = _p(self, "end_year", 0, int)
        start = datetime.fromisoformat(self.get_parameter("start_date") or f"{start_year:04d}-01-01")
        end_text = self.get_parameter("end_date") or (f"{end_year:04d}-12-31" if end_year else "")
        end = datetime.fromisoformat(end_text) if end_text else None
        capital = _p(self, "capital", 100_000)
        if (end is not None and end < start) or not isfinite(capital) or capital <= 0:
            raise ValueError("the end date must follow the start date and capital must be positive")
        self.set_start_date(start.year, start.month, start.day)
        if end is not None:
            self.set_end_date(end.year, end.month, end.day)
        self.set_cash(capital)
        self.set_brokerage_model(BrokerageName.INTERACTIVE_BROKERS_BROKERAGE, AccountType.MARGIN)
        # Underlying and Cboe indices have different closing times. In backtests synchronize
        # daily bars at midnight and use the bar's session date for all close signals.
        self.midnight_bars = not self.live_mode and hasattr(self, "settings")
        if self.midnight_bars:
            self.settings.daily_precise_end_time = False

        # ---- parameters (defaults = pre-registered v2) ----
        self.core_target = _p(self, "core_target", 0.70)
        if not 0 < self.core_target < 1:
            raise ValueError(f"core_target must be between 0 and 1, got {self.core_target}")
        ladder = ladder_defaults((self.get_parameter("ladder") or "FIXED").upper(), self.core_target)
        self.tranche = _p(self, "tranche", ladder["tranche"])      # an explicit parameter wins over the ladder
        self.tranche_p = _p(self, "tranche_p", 0.80)
        self.tranche_gap = _p(self, "tranche_gap", 10, int)
        self.tranche_step = _p(self, "tranche_step", 0.92)
        self.lev_mode = (self.get_parameter("lev") or "QLD").upper()
        self.lev_p = _p(self, "lev_p", 0.90)
        self.lev_size = _p(self, "lev_size", ladder["lev_size"])
        self.lev_cap = _p(self, "lev_cap", ladder["lev_cap"])
        self.lev_tp = _p(self, "lev_tp", 0.60)
        self.lev_exit_p = _p(self, "lev_exit_p", 0.50)
        self.lev_max_days = _p(self, "lev_max_days", 378, int)
        self.greed_p = _p(self, "greed_p", 0.15)
        self.greed_stretch = _p(self, "greed_stretch", 1.08)
        guard = _p(self, "trend_guard", 1, int)
        self.trend_guard = guard == 1
        self.trend_band = _p(self, "trend_band", 0.97)
        self.tranche_signal = (self.get_parameter("tranche_signal") or "COMPOSITE").strip().upper()
        self.vix_floor = _p(self, "vix_floor", 24.0)
        self.vix_easing_days = _p(self, "vix_easing_days", 20, int)
        self.cash_buffer = _p(self, "cash_buffer", 0.01)
        self.align_vix = self.midnight_bars or (self.live_mode and self.tranche_signal == "VIX_EASING")
        if self.tranche_signal not in ("COMPOSITE", "VIX_EASING", "OFF"):
            raise ValueError("tranche_signal must be COMPOSITE, VIX_EASING or OFF")
        if self.lev_mode not in ("QLD", "TQQQ", "LEAPS", "NONE"):
            raise ValueError("lev must be QLD, TQQQ, LEAPS or NONE")
        if not (guard in (0, 1) and 0 <= self.cash_buffer < 1
                and isfinite(self.vix_floor) and self.vix_floor > 0
                and 1 <= self.vix_easing_days <= 899):
            raise ValueError("invalid trend_guard, cash_buffer, vix_floor or vix_easing_days")
        if not (0 <= self.tranche <= 1 and 0 <= self.lev_size <= self.lev_cap <= 1
                and 0 < self.tranche_step <= 1 and self.tranche_gap >= 1 and self.lev_max_days >= 1
                and all(isfinite(v) and v >= 0 for v in (self.tranche_p, self.lev_tp, self.lev_p))
                and 0 <= self.lev_exit_p <= 1
                and -1 <= self.greed_p <= 1
                and all(isfinite(v) and v > 0 for v in (self.trend_band, self.greed_stretch))):
            raise ValueError("invalid tranche, leverage, greed or trend parameters")
        self.audit_dates = set((self.get_parameter("audit_dates") or "").split(","))
        self.trace_signals = _p(self, "trace_signals", 1, int) == 1

        mode = (self.get_parameter("sleeves") or "BASKET").upper()
        if mode not in ("BASKET", "HEADLINE"):
            raise ValueError(f"sleeves must be BASKET or HEADLINE, not {mode!r}")
        self.headline = mode == "HEADLINE"
        core_spec = self.get_parameter("core") or ("QQQ:0.5,VOO:0.5" if self.headline else "QQQ:1")
        self.core_w = parse_core(core_spec)
        powder = (self.get_parameter("powder") or "BIL").strip().upper()
        if powder in self.core_w or powder == self.lev_mode or powder == "QQQ" or self.lev_mode in self.core_w:
            raise ValueError("core, powder and leverage must use distinct tickers")

        overlay = (self.get_parameter("overlay") or "NONE").strip().upper()
        price_mode = (self.get_parameter("price_mode") or "AUTO").strip().upper()
        if overlay not in ("NONE", "HEDGE12M") or price_mode not in ("AUTO", "RAW", "ADJUSTED"):
            raise ValueError("overlay must be NONE or HEDGE12M and price_mode must be AUTO, RAW or ADJUSTED")
        if overlay == "HEDGE12M" and (self.lev_mode == "LEAPS" or self.live_mode):
            raise ValueError("HEDGE12M is a backtest overlay and requires ETF leverage or lev=NONE")
        if overlay == "HEDGE12M" and start.year < 2012:
            raise ValueError("HEDGE12M requires the QuantConnect option quote era (2012 onward)")
        if price_mode == "ADJUSTED" and (overlay == "HEDGE12M" or self.lev_mode == "LEAPS"):
            raise ValueError("QQQ options require raw underlying prices")

        norm = DataNormalizationMode.ADJUSTED if self.live_mode or price_mode == "ADJUSTED" else DataNormalizationMode.TOTAL_RETURN
        if self.lev_mode == "LEAPS" or overlay == "HEDGE12M" or price_mode == "RAW":
            norm = DataNormalizationMode.RAW   # option strikes need the raw underlying price
        add = lambda t: self.add_equity(t, Resolution.DAILY, data_normalization_mode=norm).symbol
        self.qqq = add("QQQ")
        self.core_syms = {t: self.qqq if t == "QQQ" else add(t) for t in self.core_w}
        self.powder = add(powder) if powder != "CASH" else None
        self.lev_sym = add(self.lev_mode) if self.lev_mode in ("QLD", "TQQQ") else None
        self.equity_symbols = set(self.core_syms.values()) | {self.qqq, self.powder, self.lev_sym}
        self.equity_symbols.discard(None)
        if self.midnight_bars:
            # A midnight daily bar spans time before a 01:00 order. Intraday bars let
            # LEAN fill opening orders before the following day's sleeve attribution.
            tickers = set(self.core_w) | {"QQQ", powder, self.lev_mode}
            for ticker in sorted(tickers - {"CASH", "NONE", "LEAPS"}):
                self.add_equity(ticker, Resolution.HOUR, data_normalization_mode=norm)
        self.vxn = self.add_index("VXN", Resolution.DAILY, fill_forward=False).symbol
        # A fill-forward observation can release the daily decision, but cannot trigger a VIX entry.
        self.vix = self.add_index("VIX", Resolution.DAILY).symbol
        self.hedge = ProtectivePut(self) if overlay == "HEDGE12M" else None
        self.pending_daily = self.latest_vix = None
        if self.lev_mode == "LEAPS":
            self._init_leaps()

        # ---- seed signal history (no look-ahead: history ends before start) ----
        # The percentile ranks today's composite against EVERY value since 2000, as research does
        # (strategy.prepare: expanding rank). The rolling inputs only need the last 900 bars.
        since = datetime.strptime(SEED_FROM, "%Y-%m-%d")
        hist = lambda s: close_series(self.history([s], since, self.time, Resolution.DAILY), s, midnight=self.midnight_bars)
        px, vx_raw, vix = hist(self.qqq), hist(self.vxn), hist(self.vix)
        if len(px) and (not len(vix) or vix.index[0] > px.index[0]) and hasattr(self, "download"):
            qc_count = len(vix)
            vix = extend_vix_history(vix, self.download(VIX_SEED_URL), px.index[0], pd.Timestamp(self.time.date()))
            self.log(f"[PROBE] prepended {len(vix) - qc_count} Cboe VIX closes before QC coverage")
        self.vxn_seen = len(vx_raw) > 0          # once real VXN exists, VIX is no longer used
        vx = backfill_vxn(vx_raw, vix)
        self.px_hist = deque(zip(px.index, px.to_numpy()), maxlen=900)
        self.vxn_hist = deque(zip(vx.index, vx.to_numpy()), maxlen=900)
        self.vxn_max10 = deque(vx.to_numpy()[-10:], maxlen=10)
        self.vix_history = deque(vix.reindex(px.index).to_numpy()[-self.vix_easing_days:], maxlen=self.vix_easing_days + 1)
        self.comp_hist, self.comp_from = [], None     # composite history for the expanding percentile
        self._seed_composite(px, vx)

        # ---- virtual book (fractions of NAV, re-based daily from realised returns) ----
        self.book = None
        self.trend_on = True
        self.lev_days = 0
        self.last_tranche_i = -999
        self.last_tranche_px = float("inf")
        self.last_trim_i = -999
        self.i = 0
        self.data_missing = {"vix": 0, "vxn": 0, "composite": 0}
        self.equity_delays = 0
        self.state_key = self.get_parameter("state_key") or "fear_tranche/state"
        self.set_warm_up(timedelta(days=5))
        self.log(f"[PROBE] seeded {len(px)} QQQ bars from {px.index[0].date() if len(px) else None}, {len(vx)} VXN bars "
                 f"from {vx.index[0].date() if len(vx) else None}, {len(self.comp_hist)} composite values from "
                 f"{self.comp_from}")

    # ------------------------------------------------------------------ signals
    def _frame(self):
        px = pd.Series(dict(self.px_hist)).sort_index()
        vx = pd.Series(dict(self.vxn_hist)).sort_index()
        return composite_frame(px, vx)

    def _seed_composite(self, px, vx):
        comp = seed_composite(px, vx, allow_short=_p(self, "allow_short_seed", 0, int) == 1)
        self.comp_hist = comp.tolist()
        self.comp_from = comp.index[0].date() if len(comp) else None

    def _pct(self, x):
        """Same as research's expanding rank: x ranked among all past composites and itself (needs 504 values)."""
        return pct_of(self.comp_hist, x)

    # ------------------------------------------------------------------ main loop
    def on_data(self, data: Slice):
        if self.is_warming_up:
            return
        if self.hedge is not None:
            self.hedge.on_data(data)
        qbar = data.bars.get(self.qqq)
        daily_qqq = qbar is not None and getattr(qbar, "period", timedelta(days=1)) >= timedelta(hours=3)
        vix_bar = data.bars.get(self.vix)
        if not self.align_vix:
            if daily_qqq:
                valid_vix = vix_bar if not getattr(vix_bar, "is_fill_forward", False) else None
                self._on_daily(self.time.date(), float(qbar.close), data.bars.get(self.vxn), valid_vix)
            return
        if vix_bar is not None:
            self.latest_vix = vix_bar.time.date(), vix_bar
        if daily_qqq:
            if self.pending_daily is not None:
                # A session with no VIX delivery is still counted, with the tranche gate closed.
                self._flush_daily(None)
            self.pending_daily = qbar.time.date(), float(qbar.close), data.bars.get(self.vxn)
        if self.pending_daily is not None:
            if self.latest_vix is not None and self.latest_vix[0] == self.pending_daily[0]:
                bar = self.latest_vix[1]
                self._flush_daily(bar if not bar.is_fill_forward else None)
            elif 2 <= self.time.hour < 9:
                self._flush_daily(None)

    def _flush_daily(self, vix_bar):
        t, close, vbar = self.pending_daily
        self.pending_daily = None
        self._on_daily(t, close, vbar, vix_bar)

    def _on_daily(self, t, close, vbar, vix_bar):
        self.px_hist.append((pd.Timestamp(t), close))
        vix_close = float(vix_bar.close) if vix_bar is not None else float("nan")
        self.vix_history.append(vix_close)
        self.data_missing["vix"] += vix_bar is None
        if vbar is not None:
            self.vxn_seen = True
        elif not self.vxn_seen and vix_bar is not None:
            vbar = type("Bar", (), {"close": vix_close * VXN_VIX_RATIO})()   # pre-2008 days
        if vbar is not None:
            v = float(vbar.close)
            self.vxn_hist.append((pd.Timestamp(t), v))
            self.vxn_max10.append(v)
        self.data_missing["vxn"] += vbar is None
        f = self._frame()
        comp = float(f["composite"].iloc[-1])
        ma200 = float(pd.Series([p for _, p in self.px_hist]).iloc[-200:].mean())
        p = self._pct(comp) if np.isfinite(comp) else float("nan")
        if np.isfinite(comp):
            self.comp_hist.append(comp)
            self.plot("Signal", "composite", comp)
        else:
            self.data_missing["composite"] += 1
        recede = vbar is not None and len(self.vxn_max10) == 10 and self.vxn_max10[-1] <= 0.85 * max(self.vxn_max10)
        self.plot("Signal", "pctile x100", 0 if np.isnan(p) else 100 * p)

        self.p_last = p
        nav = self.portfolio.total_portfolio_value
        new_book = self.book is None
        self.i += 1
        if not new_book and hasattr(self, "transactions") and any(
                order.symbol in self.equity_symbols for order in self.transactions.get_open_orders()):
            self.equity_delays += 1
            self.log(f"[ETF PENDING] {t} kept sleeve weights until the previous rebalance completes")
            return
        if new_book:
            if self.live_mode and self.portfolio.invested:
                self._restore_book(close, ma200)  # a restart: never trade just because the algorithm restarted
                new_book = False
            else:
                self._init_book()
        if not new_book:                       # the opening orders have not filled yet on the first bar
            if self.headline:
                self._drift_headline()
            else:
                self._drift_book()
        changed = False
        why = []

        # leverage exit (gain on what the position actually cost: average fill price x quantity)
        if self.book["lev"] > 0:
            self.lev_days += 1
            cost = self._lev_cost()
            gain = self._lev_value() / cost - 1 if cost > 0 else 0.0
            if (p <= self.lev_exit_p and close > ma200) or gain >= self.lev_tp or self.lev_days >= self.lev_max_days:
                self.book["powder"] += self.book["lev"]
                self.book["lev"] = 0.0
                self.lev_days = 0
                excess = self.book["powder"] - (1 - self.core_target)
                if excess > 0:
                    self.book["powder"] -= excess
                    self._buy_core(excess)
                changed = True; why.append(f"lev exit {gain:+.0%}")
        # tranche buy
        if self._tranche_allowed(p) and self.i - self.last_tranche_i >= self.tranche_gap and \
                (close <= self.tranche_step * self.last_tranche_px or self.i - self.last_tranche_i > 126):
            amt = min(self.tranche, self.book["powder"])
            if amt > 0.001:
                self.book["powder"] -= amt; self._buy_core(amt)
                self.last_tranche_i, self.last_tranche_px = self.i, close
                changed = True; why.append(f"tranche {amt:.1%}")
        # leverage entry
        if self.lev_mode != "NONE" and not np.isnan(p) and p >= self.lev_p and recede \
                and self.book["lev"] < self.lev_cap and self.book["powder"] > 0.001:
            amt = min(self.lev_size, self.lev_cap - self.book["lev"], self.book["powder"])
            if amt > 0.001:
                self.book["powder"] -= amt; self.book["lev"] += amt
                changed = True; why.append(f"lev buy {amt:.1%}")
        # greed trim
        if not np.isnan(p) and p <= self.greed_p and close >= self.greed_stretch * ma200 \
                and self.i - self.last_trim_i >= 21:
            core_tot = self.book["core"] + self.book["trend"]
            over = core_tot - self.core_target
            if over > 0.01:
                k = over / core_tot
                self.book["powder"] += over
                self.book["core"] *= 1 - k; self.book["trend"] *= 1 - k
                self.core_parts = {t: x * (1 - k) for t, x in self.core_parts.items()}
                self.last_trim_i = self.i; self.last_tranche_px = float("inf")
                changed = True; why.append(f"greed trim {over:.1%}")
        # trend guard
        if self.trend_guard:
            want = close >= self.trend_band * ma200
            if want != self.trend_on:
                self.trend_on = want
                changed = True; why.append("trend " + ("on" if want else "off"))

        if self.trace_signals:
            self.log(f"[SIGNAL] {t} close={close:.2f} comp={comp:.2f} p={p:.3f} recede={recede} book={self._fmt()}")
        if str(t) in self.audit_dates:
            self.log(f"[AUDIT] {t} QQQ={close:.4f} VXN={float(vbar.close) if vbar else float('nan'):.4f} "
                     f"VIX={vix_close:.4f} comp={comp:.5f} p={p:.5f} NAV={nav:.2f}")
        if changed:
            self.log(f"[TRADE] {t} {', '.join(why)}")
        if changed or new_book:
            self._rebalance()
        if self.hedge is not None:
            self.hedge.plan(t, close, p, recede)
        if self.live_mode:
            self._save_state(t)

    def _tranche_allowed(self, p):
        if self.tranche_signal == "COMPOSITE":
            return p >= self.tranche_p
        if self.tranche_signal == "OFF" or len(self.vix_history) < self.vix_easing_days + 1:
            return False
        prior, current = self.vix_history[0], self.vix_history[-1]
        return current >= self.vix_floor and current < prior

    # ------------------------------------------------------------------ book helpers
    def _init_book(self):
        c = self.core_target
        self.book = {"core": c / 2 if self.trend_guard else c, "trend": c / 2 if self.trend_guard else 0.0,
                     "lev": 0.0, "powder": 1 - c}
        self.core_parts = {t: self.book["core"] * w for t, w in self.core_w.items()}   # used by HEADLINE only

    def _buy_core(self, amt):
        """Sleeve flow at target weights; in HEADLINE mode existing holdings keep their drifted weights."""
        self.book["core"] += amt
        for t, w in self.core_w.items():
            self.core_parts[t] += amt * w

    def _drift_headline(self):
        """Re-base every sleeve leg from actual holdings. QQQ held by both core and trend splits by book share (same
        return); parked trend money and powder split the rest by book share (same T-bill return)."""
        nav = self.portfolio.total_portfolio_value
        if nav <= 0:
            return
        frac = lambda s: self.portfolio[s].holdings_value / nav
        trend = self.book["trend"] if self.trend_on else 0.0
        held = 0.0
        trend_new = frac(self.qqq) if self.trend_on and self.qqq not in self.core_syms.values() else 0.0
        if self.qqq not in self.core_syms.values():
            held += frac(self.qqq)
        for t, s in self.core_syms.items():
            f = frac(s)
            held += f
            if s == self.qqq and trend > 0:
                tot = self.core_parts[t] + trend
                trend_new = f * trend / tot
                f -= trend_new
            self.core_parts[t] = f
        self.book["core"] = sum(self.core_parts.values())
        self.book["lev"] = self._lev_value() / nav
        rest = max(1 - held - self.book["lev"] - self._hedge_value() / nav, 0.0)
        if self.trend_on:
            self.book["trend"], self.book["powder"] = trend_new, rest
        else:
            tot = self.book["trend"] + self.book["powder"]
            share = self.book["trend"] / tot if tot > 0 else 0.0
            self.book["trend"], self.book["powder"] = rest * share, rest * (1 - share)

    def _drift_book(self):
        """Re-base sleeve fractions from actual holdings so the book tracks the account."""
        nav = self.portfolio.total_portfolio_value
        if nav <= 0:
            return
        core_val = sum(self.portfolio[s].holdings_value for s in self.core_syms.values())
        lev_val = self._lev_value()
        powder_val = nav - core_val - lev_val - self._hedge_value()
        tot_core = self.book["core"] + (self.book["trend"] if self.trend_on else 0)
        if tot_core > 0:
            share = self.book["core"] / tot_core
            self.book["core"] = core_val * share / nav
            if self.trend_on:
                self.book["trend"] = core_val * (1 - share) / nav
        self.book["lev"] = lev_val / nav
        rest = max(powder_val / nav, 0.0)
        if self.trend_on:
            self.book["powder"] = rest
        else:
            # parked trend money and powder both sit in T-bills: split the rest by book share, so parked money
            # earns the same return as powder and never becomes spendable when NAV moves
            tot = self.book["trend"] + self.book["powder"]
            share = self.book["trend"] / tot if tot > 0 else 0.0
            self.book["trend"], self.book["powder"] = rest * share, rest * (1 - share)

    # ------------------------------------------------------------------ live restarts
    # QC restores brokerage holdings on a restart but re-runs initialize, so without this the book would be rebuilt at
    # target weights and the first bar would sell QLD and reset the tranche counters. Backtests never use the store:
    # it persists across backtests in a project.
    def _state(self, t):
        f = lambda x: None if x == float("inf") else x
        return dict(date=str(t), sleeves="HEADLINE" if self.headline else "BASKET", core=self.core_w,
                    book={k: float(v) for k, v in self.book.items()},
                    core_parts=self.core_parts, trend_on=bool(self.trend_on), lev_days=self.lev_days, i=self.i,
                    last_tranche_i=self.last_tranche_i, last_tranche_px=f(self.last_tranche_px),
                    last_trim_i=self.last_trim_i, tranche_signal=self.tranche_signal)

    def _save_state(self, t):
        self.object_store.save(self.state_key, json.dumps(self._state(t)))

    def _restore_book(self, close, ma200):
        st = json.loads(self.object_store.read(self.state_key)) if self.object_store.contains_key(self.state_key) else None
        if (st and st["sleeves"] == ("HEADLINE" if self.headline else "BASKET") and st["core"] == self.core_w
                and st.get("tranche_signal", "COMPOSITE") == self.tranche_signal):
            self.book, self.core_parts, self.trend_on = st["book"], st["core_parts"], st["trend_on"]
            self.lev_days, self.i, self.last_tranche_i, self.last_trim_i = (
                st["lev_days"], st["i"], st["last_tranche_i"], st["last_trim_i"])
            self.last_tranche_px = float("inf") if st["last_tranche_px"] is None else st["last_tranche_px"]
            self.log(f"[RESTART] state from {st['date']} restored; book re-based on actual holdings, no trade")
            return
        # No usable state: describe what the account holds and wait for real signals.
        nav = self.portfolio.total_portfolio_value
        frac = lambda s: self.portfolio[s].holdings_value / nav
        self.core_parts = {t: frac(s) for t, s in self.core_syms.items()}
        extra_qqq = frac(self.qqq) if self.qqq not in self.core_syms.values() else 0.0   # HEADLINE's trend half
        self.trend_on = close >= self.trend_band * ma200 if self.trend_guard else True
        lev = self._lev_value() / nav
        core = sum(self.core_parts.values())
        self.book = {"core": core, "trend": extra_qqq, "lev": lev, "powder": max(1 - core - extra_qqq - lev, 0.0)}
        self.lev_days = 0
        self.last_tranche_i, self.last_tranche_px = self.i + 1, close   # next tranche needs the gap and a lower price
        self.log(f"[WARN] restart with holdings but no saved state ({self.state_key}): book rebuilt from holdings "
                 f"{self._fmt()}, trend sleeve 0, tranche spacing restarts today. Check the account.")

    def _lev_cost(self):
        """What the leverage position cost (average fill price x quantity), from the brokerage holdings."""
        if self.lev_sym is not None:
            return self.portfolio[self.lev_sym].holdings_cost
        if self.lev_mode == "LEAPS":
            return sum(h.holdings_cost for s, h in self.portfolio.items()
                       if s.security_type == SecurityType.OPTION and h.invested)
        return 0.0

    def _lev_value(self):
        if self.lev_sym is not None:
            return self.portfolio[self.lev_sym].holdings_value
        if self.lev_mode == "LEAPS":
            return sum(h.holdings_value for s, h in self.portfolio.items()
                       if s.security_type == SecurityType.OPTION and h.invested)
        return 0.0

    def _hedge_value(self):
        return self.hedge.nonspendable_value() if self.hedge is not None else 0.0

    def _rebalance(self):
        targets = []
        trend_frac = self.book["trend"] if self.trend_on else 0.0
        if self.headline:
            want = {s: self.core_parts[t] for t, s in self.core_syms.items()}
            want[self.qqq] = want.get(self.qqq, 0.0) + trend_frac
            targets += [PortfolioTarget(s, f) for s, f in want.items()]
        else:
            core_frac = self.book["core"] + trend_frac
            tot_w = sum(self.core_w.values())
            for t, s in self.core_syms.items():
                targets.append(PortfolioTarget(s, core_frac * self.core_w[t] / tot_w))
        if self.lev_sym is not None:
            targets.append(PortfolioTarget(self.lev_sym, self.book["lev"]))
        if self.powder is not None:
            powder_frac = self.book["powder"] + (0.0 if self.trend_on else self.book["trend"])
            targets.append(PortfolioTarget(self.powder, max(powder_frac - self.cash_buffer, 0.0)))
        self.set_holdings(targets)
        if self.lev_mode == "LEAPS":
            self._rebalance_leaps()

    def _fmt(self):
        return " ".join(f"{k}={v:.1%}" for k, v in self.book.items()) + f" trend_on={self.trend_on}"

    # ------------------------------------------------------------------ LEAPS (TODO-5 skeleton)
    def _init_leaps(self):
        opt = self.add_option(self.qqq, Resolution.DAILY)
        opt.set_filter(lambda u: u.calls_only().strikes(-40, 5).expiration(450, 800))
        self.opt_symbol = opt.symbol
        self.leaps_target_delta = _p(self, "leaps_delta", 0.75)
        self.leaps_roll_dte = _p(self, "leaps_roll_dte", 250, int)

    def _rebalance_leaps(self):
        """Hold LEAPS calls whose $-delta = 2 x lev sleeve dollars (2x exposure, defined risk).
        TODO-5: validate chain coverage, Greeks availability at daily resolution, mid-price marks,
        roll at DTE <= leaps_roll_dte, and the cash ledger before trusting any result."""
        chain = self.current_slice.option_chains.get(self.opt_symbol) if self.current_slice else None
        nav = self.portfolio.total_portfolio_value
        want_dollar_delta = 2 * self.book["lev"] * nav
        held = [s for s, h in self.portfolio.items() if s.security_type == SecurityType.OPTION and h.invested]
        if want_dollar_delta <= 0:
            for s in held:
                self.liquidate(s, tag="LEAPS exit")
            return
        if held or chain is None:
            return
        calls = [c for c in chain if c.greeks is not None and c.greeks.delta]
        if not calls:
            self.log("[LEAPS] no contracts with Greeks today — skipped")
            return
        best = min(calls, key=lambda c: (abs(c.greeks.delta - self.leaps_target_delta), -c.expiry.toordinal()))
        mid = (best.bid_price + best.ask_price) / 2 if best.ask_price > 0 else best.last_price
        if mid <= 0:
            return
        n = int(want_dollar_delta / (best.greeks.delta * best.underlying_last_price * 100))
        if n > 0:
            self.market_order(best.symbol, n, tag=f"LEAPS d={best.greeks.delta:.2f} K={best.strike}")

    def on_end_of_algorithm(self):
        if self.hedge is not None:
            self.hedge.report()
        self.log(f"[DATA SUMMARY] sessions={self.i} missing={self.data_missing} equity_delays={self.equity_delays}")
        book = self._fmt() if self.book is not None else "uninitialized"
        self.log(f"[END] book={book} NAV={self.portfolio.total_portfolio_value:,.0f}")

    def on_order_event(self, event):
        if self.hedge is not None:
            self.hedge.on_order_event(event)

