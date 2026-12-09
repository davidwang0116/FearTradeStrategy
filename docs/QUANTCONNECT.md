# QuantConnect projects and backtests

All cloud backtests live in the DUKE_MA585 organization (LEAN 2.5.0.0.18319). The exact files of both projects are in [`quantconnect/`](../quantconnect/README.md), ready to upload to any QuantConnect account. Each project has a `README.ipynb` and a `run_params.py` listing the exact parameters of every run.

| QuantConnect project | Id | What it holds | Code in this repo |
|---|---|---|---|
| [FearTradeStrategy/QuoteBacked_Rationale](https://www.quantconnect.com/project/40728208) | 40728208 | Fear strategy with and without the 12-month put on historical option quotes; execution and re-strike variants; sector cores; course windows with the risk limits [`quantconnect/QuoteBacked_Rationale/`](../quantconnect/QuoteBacked_Rationale) (bundle of `qc/signals.py`, `qc/course_windows.py`, `qc/risk_limits.py`, `qc/hedge.py`, `qc/main.py`) |
| [FearTradeStrategy/SectorDiversification](https://www.quantconnect.com/project/40729254) | 40729254 | Static cores built with QC portfolio-construction tools [`quantconnect/SectorDiversification/`](../quantconnect/SectorDiversification) (`qc/sector_diversification.py`) |

Earlier runs by teammates (unhedged 2012–2026 baselines, 2020 and 2022 stress pairs, the long-window quote audit) are documented in [integration/QUANTCONNECT.md](../integration/QUANTCONNECT.md). Their hedged long-window runs used the original hedge code (see "Correction" below).

## Common settings

- **Window and capital:** 2012-01-03 → 2026-12-08, $1,000,000.
- **Hedge comparisons:** raw equity prices (needed for option strikes) and a cash reserve. Inside each pair, only the hedge changes.
- **Hedge:** a 12-month QQQ put (`overlay=HEDGE12M`) covering the unguarded core and twice the QLD sleeve. It is bought while the fear percentile is at or below 0.5, rolled with fewer than 122 days left, and its sale proceeds are restricted to pay the next premium.
- **Statistics:** computed from the daily equity of each backtest's chart, with Sharpe on yearly T-bill rates (the repository's convention). The platform's own Sharpe values are lower because QC uses different conventions; both are recorded.
- **Uncertainty:** paired 63-session moving-block bootstrap, giving 5% and 95% quantiles of the Sharpe difference.

## Results

### Hedge execution on historical quotes (project 40728208)

| Id | Core | Put rule | Execution | Sharpe | CAGR | Max DD | 2022 | Spread paid (% of premium) | ΔSharpe vs control [5%, 95%] |
|---|---|---|---|---|---|---|---|---|---|
| R1 | v2 | none (control) | | 0.949 | 13.18% | −26.4% | −23.6% | | |
| T1 | v2 | 85%, held | touch | 0.910 | 11.03% | −26.5% | −23.4% | 4.4% | −0.041 [−0.12, 0.02] |
| H2 | v2 | 85%, held | patient | 0.931 | 11.32% | −22.6% | −19.4% | 1.3% | −0.020 [−0.09, 0.05] |
| P4 | v2 | 85%, re-strike at 80% | touch | 0.957 | 10.89% | −22.1% | −18.9% | 3.6% | +0.008 [−0.09, 0.07] |
| **P1** | **v2** | **85%, re-strike at 80%** | **patient** | **0.996** | **11.04%** | **−19.4%** | **−16.3%** | **1.6%** | **+0.047 [−0.06, 0.12]** |
| R3 | A+V | none (control) | | 0.982 | 14.08% | −27.8% | −26.0% | | |
| T2 | A+V | 85%, held | touch | 0.948 | 12.03% | −27.9% | −25.9% | 4.3% | −0.037 [−0.11, 0.02] |
| H5 | A+V | 85%, held | patient | 0.968 | 12.31% | −24.2% | −22.1% | 1.3% | −0.017 [−0.08, 0.05] |
| **P2** | **A+V** | **85%, re-strike at 80%** | **patient** | **1.015** | **11.97%** | **−21.3%** | **−19.4%** | **1.6%** | **+0.033 [−0.06, 0.11]** |
| T3 | A+V | 80%, held | touch | 0.953 | 12.47% | −28.7% | | 4.5% | −0.033 |
| H4 | A+V | 80%, held | patient | 0.988 | 12.86% | −26.6% | | 1.2% | +0.003 |
| P3 | A+V | 80%, re-strike at 75% | patient | 1.001 | 12.63% | −24.9% | −22.8% | 1.6% | +0.016 [−0.06, 0.07] |
| T4 | v2 | 80%, held | touch | 0.914 | 11.53% | −27.3% | −24.1% | | −0.039 [−0.11, 0.01] |
| T7 | v2, QLD cap 15% | 85%, held | touch | 0.907 | 10.92% | −26.5% | −23.3% | | −0.044 [−0.12, 0.02] |
| T8 | A+V | 75%, held | touch | 0.963 | 12.84% | −28.7% | −26.5% | | −0.023 [−0.08, 0.02] |
| T6 | A+V | 90%, held | touch | 0.953 | 11.62% | −25.6% | −23.5% | | −0.032 [−0.12, 0.04] |

- **Cores.** v2 is `sleeves=HEADLINE, core=QQQ:0.5,SPY:0.5`. A+V is `sleeves=BASKET, core=QQQ:0.8,SPY:0.2, core_target=0.80, ladder=SCALED, tranche_signal=VIX_EASING`.
- **touch:** buy at the ask and sell at the bid between 09:31 and 10:00.
- **patient:** trade 10:30–15:45. The limit starts at the mid and moves toward 75% of the spread every 45 minutes. It picks the tightest of the four best-matching contracts. An unfilled order waits a day instead of crossing.
- **Re-strike:** while calm, a held put whose strike is below 80% of spot is replaced at 85%.
- Full table with backtest ids: [rationale/qc_runs/results/execution_study.csv](../rationale/qc_runs/results/execution_study.csv). Discussion: [rationale/qc_runs/README.md](../rationale/qc_runs/README.md).

### Sector cores (projects 40729254 and 40728208)

| Id | Core | Sharpe | CAGR | Max DD |
|---|---|---|---|---|
| S0 | QQQ/SPY 50/50 (static) | 0.987 | 16.4% | −30.6% |
| S1 | QQQ (static) | 0.998 | 18.5% | −34.8% |
| S2 | SPY (static) | 0.933 | 14.2% | −31.7% |
| S3 | nine sector SPDRs, `EqualWeightingPortfolioConstructionModel` | 0.900 | 13.1% | −36.7% |
| S4 | nine sector SPDRs, `RiskParityPortfolioConstructionModel` | 0.917 | 12.8% | −35.2% |
| S5 | five largest stocks per Morningstar sector, `SectorWeightingPortfolioConstructionModel` | 0.790 | 14.4% | −34.4% |
| F0 / F1 / F2 | fear strategy with a QQQ/SPY, nine-sector, or half-and-half core (no put) | 0.935 / 0.839 / 0.914 | 12.7 / 10.1 / 11.4% | −25.5 / −26.0 / −23.7% |

Details, intervals and the inconclusive mean-variance attempt: [rationale/qc_runs/sector/README.md](../rationale/qc_runs/sector/README.md).

### October 7 endpoint reruns with matched controls (project 40728208)

The December 9 discussion reported two hedged runs to 2026-10-07 (project 40727117) without controls. They were rerun with the corrected code, with controls and with the re-struck put. The held-put rows reproduce the reported platform figures (415.64% and 504.96% vs 504.75% total return), so those figures were not affected by the bug. The original code on the same dates (project 40738488, X1/X2) gives 414.59% / −20.6% and 496.38% / −22.4%.

| Id | Configuration | Daily Sharpe | Platform Sharpe | CAGR | Total return | Max DD | ΔSharpe vs control [5%, 95%] |
|---|---|---|---|---|---|---|---|
| O1 | v2, no put | 1.021 | 0.675 | 14.00% | 592.50% | −26.4% | |
| O2 | v2 + 85% put, held, touch | 0.987 | 0.631 | 11.74% | 415.64% | −26.5% | −0.036 [−0.11, 0.04] |
| O3 | v2 + 85% put, re-strike, patient | 1.063 | 0.677 | 11.61% | 406.73% | −19.4% | +0.042 [−0.06, 0.13] |
| O4 | A+V, no put | 1.066 | 0.719 | 15.11% | 699.78% | −27.8% | |
| O5 | A+V + 85% put, held, touch | 1.040 | 0.674 | 12.96% | 504.96% | −27.9% | −0.029 [−0.10, 0.04] |
| O6 | A+V + 85% put, re-strike, patient | 1.098 | 0.709 | 12.77% | 490.01% | −21.3% | +0.031 [−0.06, 0.12] |

Backtest ids: [rationale/qc_runs/results/oct7_reruns.csv](../rationale/qc_runs/results/oct7_reruns.csv).

### Course windows, including the blind window (project 40728208)

A+V+P with a fresh $10M account per window, raw prices, cash reserve, real option quotes; limits calibrated on 2015–2019 in the local engine (`lev_stop=0.15, max_dd=0.07, dd_equity=0.60, dd_resume=0.035, daily_loss=0.025, var_limit=0.0125`). Run ids `RUNS["<window>_off"]`, `RUNS["<window>_cal"]` and `RUNS["<window>_cal_P2"]` (re-struck put, patient execution) in `run_params.py`. Statistics from the daily equity chart: Sharpe over the bill rate, longest drawdown peak to recovery in months, daily volatility of NAV returns. **Bold** marks a missed target (Sharpe ≥ 1.0 in-sample and ≥ 0.6 out-of-sample, max DD < 10%, longest DD < 4 months, daily vol < 1%; stress windows: loss < 15%).

| Window | Limits | Sharpe | Max DD | Longest DD (months) | Daily vol | Return | SPY | Local engine Sharpe |
|---|---|---|---|---|---|---|---|---|
| IS 2015–2019 | off | **0.74** | **−13.6%** | **18.7** | 0.66% | 51.2% | 72.9% | 0.87 |
| | calibrated | **0.81** | −7.2% | **14.1** | 0.42% | 36.1% | 72.9% | 0.99 |
| OOS_A H1 2024 | off | 2.06 | −5.2% | 1.8 | 0.68% | 14.3% | 16.1% | 2.21 |
| | calibrated | 1.91 | −4.2% | 1.8 | 0.53% | 11.0% | 16.1% | 2.11 |
| OOS_B Apr–Sep 2022 | off | **−2.04** | **−16.3%** | **5.9** | **1.02%** | −15.2% | −20.5% | −1.62 |
| | calibrated | **−2.03** | −9.3% | **5.9** | 0.47% | −6.7% | −20.5% | −1.32 |
| OOS_C May–Oct 2026 | off | **0.16** | −7.3% | 3.7 | 0.90% | 2.6% | 5.4% | 0.16 |
| | calibrated | **0.08** | −4.6% | 3.7 | 0.59% | 2.1% | 5.4% | 0.21 |
| STRESS_2020 | off | 1.66 | **−17.2%** | 2.6 | 1.71% | 28.2% | 8.9% | 2.29 |
| | calibrated | 0.39 | −9.1% | 6.4 | 0.66% | 2.3% | 8.9% | 0.80 |
| STRESS_2025 | off | 2.75 | −4.9% | 1.0 | 0.71% | 23.1% | 22.3% | 2.87 |
| | calibrated | 1.42 | −4.4% | 1.0 | 0.43% | 8.6% | 22.3% | 1.52 |
| **OOS_BLIND Mar 6 – Dec 6, 2023** | off | 1.66 | −7.9% | **4.1** | 0.69% | 18.9% | 13.7% | 1.63 |
| | calibrated | 0.97 | −4.4% | 3.9 | 0.32% | 7.8% | 13.7% | 1.28 |

- **Blind window:** run once, nothing re-fit. With the calibrated limits it meets all four out-of-sample targets on QuantConnect, as in the local engine; the longest drawdown (3.9 months) passes narrowly. It trails SPY (7.8% vs 13.7%) because the VaR limit starts the account small while the lookback still holds 2022. Limits off it beats SPY (18.9%) but its longest drawdown is 4.1 months.
- **Same pattern as the local engine, a little weaker:** real put quotes cost more than the model (the quote audit found asks about 25% above it). With the limits off the 2020 stress drawdown is −17.2%, above the 15% loss limit; the calibrated limits hold it to −9.1%.
- **Re-struck put with patient execution** gives nearly the same numbers in these short windows (IS 0.79, A 2.00, B −2.03, C 0.07, 2020 0.38, 2025 1.42, blind 0.96).
- All ids: [integration/results/qc_course_windows.csv](../integration/results/qc_course_windows.csv). SPY and local-engine values: [integration/RISK_LIMITS.md](../integration/RISK_LIMITS.md).

## Correction: the original hedge code round-tripped the put

In `touch` mode, a put purchase that filled before 10:00 left the trading intent open. The next minute sold the new put back at the bid, and the next calm day bought it again. That churn paid the spread about four times too often (89 purchases instead of 22 over the window). It also kept re-buying puts at 85% of the current price, so the strike stayed close to the market and the hedge protected better than intended.

The bug is fixed in `qc/hedge.py`, and every hedged result above uses the fixed code. Affected runs are named `SUPERSEDED` in project 40728208 (R2, R4–R9, H1, H3; also `rationale/qc_runs/results/runs.csv`); the strike and QLD-cap runs among them were repeated as T4, T6, T7 and T8. Unhedged runs are unaffected. Both stress pairs were rerun with the fixed code and give the same results (−8.14% and −6.79%). The October 7 figures reported in the December 9 discussion reproduce with the fixed code (see above). The 84-fill quote audit in `integration/QUANTCONNECT.md` counts 22 purchases per run, the same number as the fixed code, so its fills show no churn.

## Reproduce a run

1. Open project 40728208 and set `RUN_PARAMETERS = RUNS["P2"]` (or another id) in `run_params.py`, then press Backtest.
2. Or upload the files of `quantconnect/QuoteBacked_Rationale/` to a project in your own account (see [quantconnect/README.md](../quantconnect/README.md)).
3. `python tools/build_qc_algorithm.py out.py --param KEY=VALUE ...` builds a single-file version with the parameters baked in.

The daily equity of every valid run is stored in project 40728208 as `daily_equity_controls.py`, `daily_equity_hedge_v2.py` and `daily_equity_hedge_av.py`, and `README.ipynb` recomputes the statistics from them.

## Caveats

- **Patient fills may be optimistic.** LEAN fills a resting limit when the opposite quote reaches it and ignores queue position.
- **The execution and re-strike settings were chosen after a first round of results.** Freeze them and test them on new data before relying on them.
- **Option quotes start in 2012**, so 2008 can only be studied with modeled prices (see `integration/` and `options/`).
- **Chart sampling.** The equity chart drops about 3% of sessions, and our max drawdown is on daily closes, so QC's own drawdown, which includes intraday marks, can be 0.5–1.5 points deeper.
