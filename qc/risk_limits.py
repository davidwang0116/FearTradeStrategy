"""Risk limits required by the MATH 585 project guide, shared by qc/main.py and research/strategy.py.

Pure numpy (no LEAN imports), so the QuantConnect algorithm and the local engine fire on the same arithmetic.
Every limit is 0 (off) by default; with all of them off neither engine changes a single trade.

  lev_stop    stop-loss on the leverage sleeve: sell it when it is down lev_stop from what it cost (on top of the 60%
              take-profit and the 378-session time stop)
  max_dd      portfolio drawdown limit: once NAV <= (1 - max_dd) x its high-water mark, sell the leverage sleeve and cut
              equity, net of the put's delta, to dd_equity (the neutral 70/30 mix or lower); fear tranches, leverage
              buys and re-buys stay suspended until the drawdown is back within dd_resume (default max_dd / 2)
  daily_loss  a one-day NAV loss of at least daily_loss blocks every purchase planned at that close (tranche, leverage
              buy, re-investment, restore, trend re-entry); sales still go ahead
  var_limit   99% one-day historical VaR, i.e. today's weights applied to the last var_window daily returns, must stay at
              or below var_limit x equity. Once VaR is above the limit the risky sleeves (core, live trend half,
              leverage) are scaled down together to VAR_TARGET x the limit; purchases only use room up to that target.
              The 10% band keeps a VaR that hovers near the limit from trading every day.

Money a limit moves out of equity is remembered ("parked"); once purchases are allowed again and VaR has room it is put
back into the core basket. A greed trim clears the memory, because the strategy itself wants the neutral mix then.
"""
import numpy as np

LEVEL = 0.99          # one-day VaR confidence
MIN_RETURNS = 60      # VaR is not evaluated on fewer daily returns
MIN_TRADE = 0.001     # the strategy's smallest sleeve change (fraction of NAV)
VAR_TARGET = 0.90     # VaR cuts go down to, and purchases go up to, this share of var_limit
RESTORE_MIN = 0.01    # parked money goes back in steps of at least 1% of NAV (or all of it, if less is parked)


def historical_var(pnl, level=LEVEL):
    """One-day historical VaR as a positive fraction of equity: minus the (1 - level) quantile of the simulated P&L."""
    pnl = np.asarray(pnl, dtype=float)
    pnl = pnl[np.isfinite(pnl)]
    if len(pnl) < MIN_RETURNS:
        return 0.0
    return max(-float(np.quantile(pnl, 1 - level)), 0.0)


def largest_fraction(var_at, limit, steps=30):
    """Largest t in [0, 1] with var_at(t) <= limit, for var_at non-decreasing in t; 0 when even t = 0 breaks it."""
    if var_at(1.0) <= limit:
        return 1.0
    if var_at(0.0) > limit:
        return 0.0
    lo, hi = 0.0, 1.0
    for _ in range(steps):
        mid = (lo + hi) / 2
        if var_at(mid) <= limit:
            lo = mid
        else:
            hi = mid
    return lo


def scale_to_limit(risky_pnl, other_pnl, limit):
    """Factor k for the risky sleeves so that VaR(k x risky + other) <= limit (1 = no cut)."""
    a, b = np.asarray(risky_pnl, float), np.asarray(other_pnl, float)
    return largest_fraction(lambda k: historical_var(k * a + b), limit)


def restore_step(parked, affordable):
    """Parked money (fractions of NAV) to put back now, given how much of it VaR affords: 0 below the RESTORE_MIN step."""
    return affordable if affordable > MIN_TRADE and affordable >= min(parked, RESTORE_MIN) - 1e-12 else 0.0


def room(base_pnl, add_pnl, limit):
    """Share of a planned purchase (its P&L per unit is add_pnl) that keeps VaR(base + share x add) <= limit."""
    a, b = np.asarray(add_pnl, float), np.asarray(base_pnl, float)
    return largest_fraction(lambda t: historical_var(b + t * a), limit)


class RiskState:
    """Thresholds plus the state the limits carry from bar to bar (high-water mark, drawdown lock, daily-loss block,
    parked money). to_dict/from_dict let qc/main.py keep it in the ObjectStore across live restarts."""

    PERSIST = ("hwm", "last_nav", "locked", "blocked_on", "parked")

    def __init__(self, lev_stop=0.0, max_dd=0.0, dd_equity=0.70, dd_resume=None, daily_loss=0.0, var_limit=0.0,
                 var_window=252):
        dd_resume = max_dd / 2 if dd_resume is None else dd_resume
        values = (lev_stop, max_dd, dd_equity, dd_resume, daily_loss, var_limit)
        if not (all(np.isfinite(v) for v in values) and 0 <= lev_stop < 1 and 0 <= max_dd < 1
                and 0 <= dd_equity <= 1 and 0 <= dd_resume <= max_dd and 0 <= daily_loss < 1
                and 0 <= var_limit < 1 and int(var_window) == var_window and var_window >= MIN_RETURNS):
            raise ValueError("risk limits: lev_stop, max_dd, daily_loss and var_limit must be in [0, 1), dd_equity in "
                             f"[0, 1], dd_resume in [0, max_dd] and var_window >= {MIN_RETURNS} sessions")
        self.lev_stop, self.max_dd, self.dd_equity, self.dd_resume = lev_stop, max_dd, dd_equity, dd_resume
        self.daily_loss, self.var_limit, self.var_window = daily_loss, var_limit, int(var_window)
        self.hwm = self.last_nav = self.blocked_on = None
        self.locked = self.blocked = False
        self.parked = self.last_ret = 0.0

    @property
    def active(self):
        return any(v > 0 for v in (self.lev_stop, self.max_dd, self.daily_loss, self.var_limit))

    @property
    def buys_allowed(self):
        return not (self.locked or self.blocked)

    @property
    def var_target(self):
        return VAR_TARGET * self.var_limit

    def drawdown(self, nav):
        return nav / self.hwm - 1 if self.hwm else 0.0

    def lev_stopped(self, gain):
        return self.lev_stop > 0 and gain <= -self.lev_stop

    def equity_cap(self, core_target):
        """Equity (net of the put's delta) allowed after a drawdown breach: dd_equity, never above the neutral mix."""
        return min(self.dd_equity, core_target)

    def update(self, nav, session):
        """Close of `session` with portfolio value `nav`: move the high-water mark, set the daily-loss block and the
        drawdown lock. Returns "lock" or "unlock" when the drawdown state changes, else None."""
        ret = self.last_ret = nav / self.last_nav - 1 if self.last_nav else 0.0
        self.last_nav = nav
        self.hwm = nav if self.hwm is None else max(self.hwm, nav)
        if self.daily_loss > 0 and ret <= -self.daily_loss:
            self.blocked_on = str(session)
        self.blocked = self.blocked_on == str(session)        # a restart inside the session keeps the block
        if self.max_dd <= 0:
            return None
        dd = self.drawdown(nav)
        if not self.locked and dd <= -self.max_dd:
            self.locked = True
            return "lock"
        if self.locked and dd > -self.dd_resume:
            self.locked = False
            return "unlock"
        return None

    def to_dict(self):
        return {k: getattr(self, k) for k in self.PERSIST}

    def restore(self, saved):
        for k in self.PERSIST:
            if k in saved:
                setattr(self, k, saved[k])
        self.parked = float(self.parked or 0.0)
