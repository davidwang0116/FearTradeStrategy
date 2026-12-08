# Risk limits and course windows

The MATH 585 guide asks for a stop-loss, a drawdown limit, a daily-loss limit and a 99% VaR limit coded into the algorithm, and scores fixed QuantConnect windows. `qc/main.py` and the local engine `research/strategy.py` now share one implementation of the limit rules ([qc/risk_limits.py](../qc/risk_limits.py)). Every limit is off by default. With all of them off, both engines reproduce their earlier runs exactly: corrected v2 still gives Sharpe 0.707395, and tests pin the previous QC and local results.

## The limits

| Parameter | Default | Rule |
|---|---:|---|
| `lev_stop` | 0 (off) | Sell the QLD sleeve when it is down `lev_stop` from what it cost. This adds to the 60% take-profit and the 378-session time stop. |
| `max_dd` | 0 (off) | When NAV falls `max_dd` below its high-water mark, sell the leverage sleeve and cut equity to `dd_equity`. The cut is measured net of the put's delta and never exceeds the neutral mix. Fear tranches, leverage buys and re-buys stay suspended until the drawdown is back within `dd_resume`. |
| `dd_equity` | 0.70 | Equity share after a drawdown breach: the neutral 70/30 mix or lower. |
| `dd_resume` | `max_dd / 2` | Drawdown at which purchases resume. |
| `daily_loss` | 0 (off) | A one-day NAV loss of at least `daily_loss` blocks every purchase planned at that close. That covers tranches, leverage buys, re-investment, restores and trend re-entry. Sales still go ahead. |
| `var_limit` | 0 (off) | 99% one-day historical VaR, from today's weights applied to the last `var_window` daily ETF returns, must stay at or below `var_limit` × equity. Above the limit, core, the live trend half and leverage are scaled down together to 90% of the limit. Purchases only use room up to that 90%. |
| `var_window` | 252 | VaR lookback in sessions. |
| `var_seed` | 1 | 1: pre-start ETF returns warm the VaR lookback up, like the fear percentile. 0: in-window returns only, with VaR inactive for the first 60 sessions. |

The limits are evaluated on every daily bar before any order. The drawdown lock and its cut and the daily-loss block come before the strategy rules. Restores and the VaR cut come after the rules and before the orders. With `overlay=HEDGE12M`, the put enters both the drawdown cap and the VaR simulation as its delta on QQQ. That delta is implied from the last two-sided quote, or from Black–Scholes at VXN. Money a limit moves out of equity is remembered. It goes back into the core basket, in steps of at least 1% of NAV, once purchases are allowed and VaR has room. A greed trim clears that memory. Put purchases are not blocked, because they reduce risk.

In live trading the high-water mark, lock, daily-loss block and parked money are saved with the book under `state_key`, so a restart continues with the same limits. Backtests never read the store, so every window starts fresh.

## Course windows

[qc/course_windows.py](../qc/course_windows.py) is the one place for dates and capital. The default capital is $10,000,000. Set the QC parameter `window`; `start_date`, `end_date` and `capital` still override it.

| `window` | Start | End |
|---|---|---|
| `IS` | 2015-01-01 | 2020-01-01 |
| `OOS_A` | 2024-01-01 | 2024-07-01 |
| `OOS_B` | 2022-04-01 | 2022-10-01 |
| `OOS_C` | 2026-05-01 | 2026-11-01 |
| `STRESS_2020` | 2020-02-01 | 2020-08-31 |
| `STRESS_2025` | 2025-04-01 | 2025-10-31 |

Each window is a fresh run: the book, high-water mark and limits start at the start date. Pre-start data only warms up indicators: the fear percentile and its inputs, MA200, the VIX gate and, with `var_seed=1`, the VaR lookback. Holdings and P&L never come from before the start.

## Calibration on 2015–2019

[calibrate_limits.py](calibrate_limits.py) runs the integrated configuration with $10 million in the local engine on 2015–2019 only. That configuration is 80% equity, an 80/20 QQQ/SPY core, the reserve-scaled ladder, the VIX ≥ 24-and-easing gate and the frozen 12-month 85% put on the central surface. The script searches 819 threshold combinations:

- `lev_stop` ∈ {off, 15%, 25%}
- `max_dd` ∈ {off, 5%, 7%, 9%} × `dd_equity` ∈ {40%, 60%} × `dd_resume` ∈ {½, ¾} × `max_dd`
- `daily_loss` ∈ {off, 1.5%, 2.5%}
- `var_limit` ∈ {off, 1%, 1.25%, 1.5%, 1.75%, 2%, 2.5%}

Ranking uses the number of in-sample targets met, then in-sample Sharpe. Fifty-four settings tie for the best result, because a limit that never binds in 2015–2019 leaves the run unchanged. Ties go to the setting with all four limits armed and the tightest triggers. The first pass broke ties toward the fewest limits. That gave the VaR-only twin, which is still reported below. The out-of-sample and stress windows played no part in the choice.

| Selected threshold | Value |
|---|---:|
| `lev_stop` | 15% |
| `max_dd` | 7% |
| `dd_equity` | 60% |
| `dd_resume` | 3.5% |
| `daily_loss` | 2.5% |
| `var_limit` | 1.25% |

Targets: Sharpe ≥ 1.0 in-sample and ≥ 0.6 out-of-sample, max drawdown under 10%, longest drawdown under 4 months, daily volatility under 1%, and a stress-window loss under 15%. Stress loss is measured as the maximum drawdown inside the window. Longest drawdown runs from a peak to the first close back at it, or to the window's end.

| Window | Limits | Sharpe | Max DD | Longest DD (months) | Daily vol | Return | Targets met |
|---|---|---:|---:|---:|---:|---:|---|
| IS | off | 0.87 | −11.7% | 18.2 | 0.62% | 57.8% | 1/4 |
| IS | calibrated | 0.99 | −6.6% | 14.1 | 0.39% | 41.6% | 2/4 (Sharpe, duration missed) |
| OOS_A | off | 2.21 | −4.9% | 1.7 | 0.66% | 14.6% | 4/4 |
| OOS_A | calibrated | 2.11 | −3.9% | 1.7 | 0.53% | 11.6% | 4/4 |
| OOS_B | off | −1.62 | −15.9% | 5.9 | 1.25% | −14.7% | 0/4 |
| OOS_B | calibrated | −1.32 | −8.9% | 5.9 | 0.57% | −5.0% | 2/4 (Sharpe, duration missed) |
| OOS_B | VaR only | −1.69 | −8.8% | 5.9 | 0.60% | −7.0% | 2/4 |
| OOS_C* | off | 0.63 | −7.2% | 3.3 | 0.95% | 4.5% | 4/4 |
| OOS_C* | calibrated | 0.69 | −4.6% | 3.3 | 0.65% | 3.8% | 4/4 |
| STRESS_2020 | off | 2.29 | −14.5% | 1.8 | 1.47% | 34.4% | 1/1 |
| STRESS_2020 | calibrated | 0.80 | −8.1% | 6.0 | 0.58% | 4.3% | 1/1 |
| STRESS_2020 | VaR only | 0.87 | −8.4% | 5.5 | 0.62% | 5.0% | 1/1 |
| STRESS_2025 | off | 2.87 | −4.8% | 0.9 | 0.81% | 26.6% | 1/1 |
| STRESS_2025 | calibrated | 1.52 | −4.8% | 1.0 | 0.50% | 9.8% | 1/1 |

\*The local panel's SPY series ends on September 11, 2026, so window C covers May 1 to September 11 only. The VaR-only twin matches the calibrated row in the IS, A, C and 2025 windows. [All windows](results/limits_windows.csv) · [All 819 in-sample runs](results/limits_grid.csv)

The limits bring the in-sample and window-B drawdowns and volatility inside their targets, and both stress tests stay under the 15% loss limit. The other targets remain open:

- In-sample Sharpe reaches 0.99, just under 1.0. A finer VaR grid could probably edge past it, but that would be fitting noise in a five-year sample.
- No setting gets the longest in-sample drawdown under 14.1 months. Limits cut drawdown depth, but recovery still needs equity gains, and less exposure makes recovery slower.
- Window B starts close to a peak and never recovers before it ends, so its longest drawdown is almost the whole window. Its Sharpe stays negative because the market fell throughout.
- The VaR limit keeps exposure low after volatile periods. That turns the 2020 stress window's +34.4% into +4.3%, and the 2025 window's +26.6% into +9.8%.
- The thresholds depend on the put. In the offline QC harness, which cannot model the put, the same thresholds trip the 7% drawdown limit three times in 2015–2019 and give in-sample Sharpe 0.79 against 0.88 with the limits off. The cloud run uses real put quotes, which the quote audit found about 25% above the model's ask, so it may land between the two.

These are local-model numbers. They use the synthetic QLD path, next-close fills and modeled put prices, and the QuantConnect windows still need to be run in the cloud.

## Running a course window on QuantConnect

Upload `qc/main.py`, `qc/signals.py`, `qc/hedge.py`, `qc/course_windows.py` and `qc/risk_limits.py` as one project, or bundle them into a single file for the web editor. For the integrated configuration with the calibrated limits:

```sh
python tools/build_qc_algorithm.py /tmp/fear_qc_main.py \
  --param window=OOS_B --param core=QQQ:0.8,SPY:0.2 --param core_target=0.80 --param ladder=SCALED \
  --param tranche_signal=VIX_EASING --param overlay=HEDGE12M --param hedge_exit=hold --param hedge_proceeds=tbill \
  --param price_mode=raw --param powder=CASH --param trace_signals=0 \
  --param lev_stop=0.15 --param max_dd=0.07 --param dd_equity=0.60 --param dd_resume=0.035 \
  --param daily_loss=0.025 --param var_limit=0.0125
```

Change `window` for each run. Omit the six limit parameters for the limits-off control. The log adds `[RISK]` lines for each lock, resume and daily-loss block, and a `[RISK SUMMARY]` line at the end with counts of stops, locks, blocks, VaR cuts and restores. VaR cuts and restores also appear in `[TRADE]` lines.
