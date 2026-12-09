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
| `OOS_BLIND` | 2023-03-06 | 2023-12-06 |

`OOS_BLIND` is the blind out-of-sample window. The course released it after the thresholds below had been calibrated and the other windows reported, so it runs with every parameter unchanged.

Each window is a fresh run: the book, high-water mark and limits start at the start date. Pre-start data only warms up indicators: the fear percentile and its inputs, MA200, the VIX gate and, with `var_seed=1`, the VaR lookback. Holdings and P&L never come from before the start.

### Local data for the windows

The local panel stops on 2026-09-11 for SPY, raw QQQ and VXN, and on 2026-09-22 for VIX, before window C ends. [fetch_course_extension.py](../data/fetch_course_extension.py) adds Yahoo Finance daily closes fetched on 2026-12-09 ([yahoo_closes_2026-12.csv](../data/raw/yahoo_closes_2026-12.csv)). CBOE refused the download of its own VIX and VXN files, so those come from Yahoo too. Where the downloads overlap the series they extend, they agree:

- raw QQQ and SPY closes match exactly;
- QQQ's adjusted returns match the panel exactly;
- VIX and VXN correlate at 0.998 and 0.994.

[calibrate_limits.py](calibrate_limits.py) splices them in after each source's last close, so window C runs to its last session on 2026-10-30. Nothing up to 2026-09-11 changes, and a test checks that.

The SPY benchmark uses SPY's own dividend-adjusted closes. The panel's `spy` column turned out not to be SPY: its daily returns are 0.84–0.94 times SPY's in every year since 2007, while the raw SPY closes match SPY exactly. Over 2015–2019 the panel series gains 60.5%, against 72.9% for SPY. The strategy's 20% SPY sleeve still uses the panel series, so every published local result stays comparable. The "calibrated, true SPY" rows below rerun the selected thresholds with SPY's own returns in the core. QuantConnect runs use the real SPY.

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

| Window | Limits | Sharpe | Max DD | Longest DD (months) | Daily vol | Return | SPY | Targets met |
|---|---|---:|---:|---:|---:|---:|---:|---|
| IS | off | 0.87 | −11.7% | 18.2 | 0.62% | 57.8% | 72.9% | 1/4 |
| IS | calibrated | 0.99 | −6.6% | 14.1 | 0.39% | 41.6% | 72.9% | 2/4 (Sharpe, duration missed) |
| OOS_A | off | 2.21 | −4.9% | 1.7 | 0.66% | 14.6% | 16.1% | 4/4 |
| OOS_A | calibrated | 2.11 | −3.9% | 1.7 | 0.53% | 11.6% | 16.1% | 4/4 |
| OOS_B | off | −1.62 | −15.9% | 5.9 | 1.25% | −14.7% | −20.5% | 0/4 |
| OOS_B | calibrated | −1.32 | −8.9% | 5.9 | 0.57% | −5.0% | −20.5% | 2/4 (Sharpe, duration missed) |
| OOS_B | VaR only | −1.69 | −8.8% | 5.9 | 0.60% | −7.0% | −20.5% | 2/4 |
| OOS_C | off | 0.16 | −7.2% | 3.7 | 0.93% | 2.5% | 5.4% | 3/4 (Sharpe missed) |
| OOS_C | calibrated | 0.21 | −4.6% | 3.6 | 0.62% | 2.7% | 5.4% | 3/4 (Sharpe missed) |
| STRESS_2020 | off | 2.29 | −14.5% | 1.8 | 1.47% | 34.4% | 8.9% | 1/1 |
| STRESS_2020 | calibrated | 0.80 | −8.1% | 6.0 | 0.58% | 4.3% | 8.9% | 1/1 |
| STRESS_2020 | VaR only | 0.87 | −8.4% | 5.5 | 0.62% | 5.0% | 8.9% | 1/1 |
| STRESS_2025 | off | 2.87 | −4.8% | 0.9 | 0.81% | 26.6% | 22.3% | 1/1 |
| STRESS_2025 | calibrated | 1.52 | −4.8% | 1.0 | 0.50% | 9.8% | 22.3% | 1/1 |
| OOS_BLIND | off | 1.63 | −7.8% | 3.9 | 0.75% | 19.7% | 13.7% | 4/4 |
| OOS_BLIND | calibrated | 1.28 | −3.8% | 3.6 | 0.36% | 9.7% | 13.7% | 4/4 |

SPY is SPY's own total return over the same sessions (see [Local data for the windows](#local-data-for-the-windows)). Rerunning the calibrated thresholds with SPY's own returns in the core moves Sharpe by at most 0.04 in any window. The VaR-only twin matches the calibrated row in the IS, A, C, 2025 and blind windows. [All windows](results/limits_windows.csv) · [All 819 in-sample runs](results/limits_grid.csv)

The limits bring the in-sample and window-B drawdowns and volatility inside their targets, and both stress tests stay under the 15% loss limit. The other targets remain open:

- In-sample Sharpe reaches 0.99, just under 1.0. The second pass below found nothing that clears 1.0 by more than noise.
- No setting in the first grid gets the longest in-sample drawdown under 14.1 months (8.3 months at best in the second pass). Limits cut drawdown depth, but recovery still needs equity gains, and less exposure makes recovery slower.
- Window B starts close to a peak and never recovers before it ends, so its longest drawdown is almost the whole window. Its Sharpe stays negative because the market fell throughout.
- Window C misses its Sharpe target: 0.21 against 0.6, and 0.69 up to 2026-09-11, where the local data used to end. The strategy was up 6.5% on October 6 and gave back more than half of that by the end; QQQ fell 3.5% on October 30, the window's last session. No setting in the second pass reaches 0.6 in window C; the best is 0.36.
- The VaR limit keeps exposure low after volatile periods. That turns the 2020 stress window's +34.4% into +4.3%, and the 2025 window's +26.6% into +9.8%.
- Against SPY, the calibrated limits trail in six of seven windows and lead only in window B. With the limits off the strategy leads in four (B, both stress windows and the blind window) but misses the drawdown target in-sample and both the drawdown and volatility targets in window B. The guide moves the score by up to 10% for beating or trailing SPY, and lowers it for material misses on the targets. This write-up keeps the limits on, because the targets apply to every window and the drawdown and volatility misses with the limits off are large.
- The thresholds depend on the put. In the offline QC harness, which cannot model the put, the same thresholds trip the 7% drawdown limit three times in 2015–2019 and give in-sample Sharpe 0.79 against 0.88 with the limits off. The cloud runs with real put quotes landed between the two: in-sample Sharpe 0.81 calibrated and 0.74 with the limits off (see [QuantConnect runs](#quantconnect-runs-of-the-windows)).

These are local-model numbers. They use the synthetic QLD path, next-close fills and modeled put prices.

## QuantConnect runs of the windows

All seven windows, including the blind window, were run on QuantConnect on December 9, 2026 (project 40728208, `RUNS["<window>_off"]` and `RUNS["<window>_cal"]` in `quantconnect/QuoteBacked_Rationale/run_params.py`): real QQQ, SPY and QLD prices, next-open fills, real option quotes and the thresholds above, unchanged. Statistics come from the daily equity chart with the same definitions as the table above.

| Window | Limits | Sharpe | Max DD | Longest DD (months) | Daily vol | Return | SPY | Targets met |
|---|---|---:|---:|---:|---:|---:|---:|---|
| IS | calibrated | 0.81 | −7.2% | 14.1 | 0.42% | 36.1% | 72.9% | 2/4 (Sharpe, duration missed) |
| OOS_A | calibrated | 1.91 | −4.2% | 1.8 | 0.53% | 11.0% | 16.1% | 4/4 |
| OOS_B | calibrated | −2.03 | −9.3% | 5.9 | 0.47% | −6.7% | −20.5% | 2/4 (Sharpe, duration missed) |
| OOS_C | calibrated | 0.08 | −4.6% | 3.7 | 0.59% | 2.1% | 5.4% | 3/4 (Sharpe missed) |
| STRESS_2020 | calibrated | 0.39 | −9.1% | 6.4 | 0.66% | 2.3% | 8.9% | 1/1 |
| STRESS_2025 | calibrated | 1.42 | −4.4% | 1.0 | 0.43% | 8.6% | 22.3% | 1/1 |
| OOS_BLIND | calibrated | 0.97 | −4.4% | 3.9 | 0.32% | 7.8% | 13.7% | 4/4 |
| OOS_BLIND | off | 1.66 | −7.9% | 4.1 | 0.69% | 18.9% | 13.7% | 3/4 (duration missed) |

The cloud confirms the local pattern, a little weaker because real put quotes cost more than the model. The calibrated limits meet the drawdown and volatility targets in every window and the loss limit in both stress windows; the misses are the same as in the local engine. The blind window passes all four targets with the calibrated limits (its longest drawdown, 3.9 months, narrowly). With the limits off the 2020 stress drawdown is −17.2%, beyond the 15% loss limit, which supports keeping the limits on. Limits-off rows, the re-struck put with patient execution and all backtest ids: [docs/QUANTCONNECT.md](../docs/QUANTCONNECT.md#course-windows-including-the-blind-window-project-40728208) · [qc_course_windows.csv](results/qc_course_windows.csv)

## Blind out-of-sample window

The blind window, 2023-03-06 to 2023-12-06 (192 sessions), was run once with the calibrated thresholds and nothing re-fit. It meets all four out-of-sample targets with the limits on and with them off in the local engine (table above). On QuantConnect it meets all four with the limits on (Sharpe 0.97, −4.4%, 3.9 months, 0.32%); with them off its longest drawdown is 4.1 months.

- **A calm, rising market.** Only 1% of sessions were in fear, during the regional-bank failures in March 2023, and VIX peaked at 26.5. QQQ returned 28.9% (Sharpe 1.77) and SPY 13.7% (Sharpe 1.00). The strategy holds its core and waits in this kind of market, as in window A.
- **Drawdown duration passes narrowly.** Both versions peaked on 2023-07-19 and bottomed on 2023-10-26, as long-term yields rose. The calibrated account was back at its peak on 2023-11-07 (3.6 months), the limits-off account on 2023-11-14 (3.9 months). SPY's own longest drawdown in the window was 4.0 months.
- **The calibrated account trails SPY by 4.0 points.** On the second session the VaR limit scaled the risky sleeves to 31% of their size, because the 252-session lookback still held the 2022 bear market: the book's VaR was 3.6% against the 1.25% limit. Exposure came back in ten steps, the largest in October 2023 as the October 2022 sessions left the lookback, and averaged 37% against 80% with the limits off. The limits-off account returned 19.7% and led SPY by 6.1 points. It is the stress windows' trade-off again, in a calm window that follows a volatile year.
- **Blind to the calibration only.** The thresholds never saw 2023, but the strategy's rules were developed on the full 2007–2026 history, which includes it.

## Second pass: can the limits do better?

[limits_second_pass.py](limits_second_pass.py) widened the search in December 2026, after the first calibration and its out-of-sample windows had been seen. It is a hunt for a clearly better in-sample setting, not a new test. It found none, and the first-pass thresholds stand.

**Wider limits, 8,379 in-sample runs.** The VaR lookback ran from 63 to 756 sessions and the VaR limit from 1% to 3%, with a deeper drawdown cut (30% equity) and the first pass's stop-loss and daily-loss choices. Feasible means max drawdown above −10% and daily volatility under 1%.

| VaR lookback (sessions) | 63 | 126 | 252 | 378 | 504 | 756 |
|---|---:|---:|---:|---:|---:|---:|
| Best in-sample Sharpe, feasible | 0.93 | 0.90 | **0.99** | 0.89 | 0.81 | 0.85 |
| Shortest longest drawdown (months), feasible | 17.8 | 16.7 | 14.1 | 12.7 | 8.3 | 8.5 |

The one-year lookback at 1.25% is still the best. Longer lookbacks react less to a single shock and give exposure back sooner, so the longest drawdown shortens, but drawdowns get deeper (−8.4% at 504 sessions) and Sharpe falls to about 0.8. The deeper drawdown cut never binds in 2015–2019.

**Allocation together with the limits, 168 settings in every window.** Equity share 60–90%, QQQ share of the core 50/80/100%, trend guard on or off, VaR limit off to 2.5%; the other limits at their calibrated values. The best in-sample Sharpe is 1.03 (60% equity, all-QQQ core, no trend guard, VaR 1%); all-QQQ at 80% equity with no guard and VaR 1.25% gives 1.02 with a 9.7-month longest drawdown. Those clear 1.0 by 0.02–0.03. Over five years the standard error of an annualised Sharpe ratio is roughly 0.5, so the gap is noise. They also give up part of window B (Sharpe −1.65 against −1.32) and overturn the allocation study's 80/20 core and trend guard. Not adopted. [Every run](results/limits_second_pass_allocation.csv) · [limit grid](results/limits_second_pass_grid.csv)

**Volatility-rescaled VaR (prototype only, not in the repo).** Filtered historical simulation rescales each past return by today's EWMA volatility over its own (λ 0.94, 0.97, 0.99), so VaR follows current volatility. The best case, λ 0.99 with a one-year window at 1.25%, reaches in-sample Sharpe 1.03, but its longest drawdown grows to 16.8 months and the 2020 stress window falls to +0.4%. The faster settings (λ 0.94 and 0.97) score 0.77–0.90. Dropped, so the engines are unchanged.

What the search says about the open targets:

- **In-sample Sharpe**: the best setting in each family lands between 0.99 and 1.03. Whether it clears 1.0 depends on choices that differ by noise.
- **Drawdown duration** cannot get under 4 months in 2015–2019 with this strategy. The market's own drawdowns in 2015–16 and 2018–19 lasted longer than that, and a long-only book recovers only as fast as its holdings. The best any setting manages is 8.3 months.
- **Window B** (SPY −17.9%) has no long-only setting with a positive return. The best is −4.5% (90% equity, all-QQQ, trend guard on, VaR 1.25%), still a negative Sharpe.

## Why some windows miss

[window_diagnostics.py](window_diagnostics.py) measures the market in each window: the share of sessions in fear, VIX, and SPY's and QQQ's own Sharpe ratio and drawdown. It also keeps each fresh account running 6 and 12 months past the window's end, and draws [Figure 15 of the report](../figures/fig_course_windows.png). The [report section](report/section_course_windows.tex) gives the full argument; in short:

- **Window B** is a fear window. Of its sessions, 81% were in fear, and SPY's own Sharpe ratio was −1.79. Twelve months after the window ended, the same account was up 4.1% from its start with the calibrated limits and 7.8% with them off, while SPY was down 3.3%.
- **Window C** is mostly calm: only 2% of its sessions were in fear. Its miss comes from QQQ trailing SPY (Sharpe 0.18 against 0.61) and from a sell-off in the last week.
- **In-sample drawdown length.** Both long in-sample drawdowns span fear episodes, and each lost about half as much as SPY. The strategy still recovered more slowly than SPY: its longest drawdown lasted 14.1 months, against 9.0 for SPY.
- **Limits against the fear-buying.** The VaR limit cuts exposure when volatility rises, which works against buying in fear. After 2020 the calibrated account gained 7.3% in the next year, against 20.2% with the limits off and 31.2% for SPY.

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
