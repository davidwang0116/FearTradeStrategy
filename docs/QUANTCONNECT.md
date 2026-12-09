# QuantConnect projects and backtests

All cloud backtests live in the DUKE_MA585 organization (LEAN 2.5.0.0.18319). The exact files of both projects are in [`quantconnect/`](../quantconnect/README.md), ready to upload to any QuantConnect account. Each project has a `README.ipynb` and a `run_params.py` listing the exact parameters of every run.

| QuantConnect project | Id | What it holds | Code in this repo |
|---|---|---|---|
| [FearTradeStrategy/QuoteBacked_Rationale](https://www.quantconnect.com/project/40728208) | 40728208 | Fear strategy with and without the 12-month put on historical option quotes; execution and re-strike variants; sector cores [`quantconnect/QuoteBacked_Rationale/`](../quantconnect/QuoteBacked_Rationale) (bundle of `qc/signals.py`, `qc/hedge.py`, `qc/main.py`) |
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

## Correction: the original hedge code round-tripped the put

In `touch` mode, a put purchase that filled before 10:00 left the trading intent open. The next minute sold the new put back at the bid, and the next calm day bought it again. That churn paid the spread about four times too often (89 purchases instead of 22 over the window). It also kept re-buying puts at 85% of the current price, so the strike stayed close to the market and the hedge protected better than intended.

The bug is fixed in `qc/hedge.py`, and every hedged result above uses the fixed code. Affected runs are named `SUPERSEDED` in project 40728208 (R2, R4–R9, H1, H3; also `rationale/qc_runs/results/runs.csv`). The teammates' long-window hedged runs and the 84-fill quote audit in `integration/QUANTCONNECT.md` came from the same code. Unhedged runs are unaffected, and so is the 2020 stress pair, whose only purchase filled at 10:01, after the window closed. The 2022 stress pair should be rechecked with the fixed code.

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
