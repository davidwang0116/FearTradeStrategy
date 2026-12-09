# Matched quote-backed runs on QuantConnect (Dec 9, 2026)

> **Correction.** The hedged runs in the first table (R2, R4–R9) were made with the original `qc/hedge.py`, which has a round-trip bug in its 09:31–10:00 window: when a buy filled before 10:00, the next minute sold the new put back at the bid, and the next calm day re-bought it. That churn paid the spread about four times too often, but it also kept re-striking the put at 85% of the current price, so it protected better than intended. The bug is fixed (`on_order_event` closes the intent once the replacement put is bought). The execution study below replaces findings 1–4, and the strike and QLD-cap runs (R5–R9) were repeated with the fixed code (T4, T6, T7, T8 in the execution study); findings 4 and 5 are restated there. The controls (R1, R3) are unaffected.

This closes the item left open in `integration/QUANTCONNECT.md`: full-window pairs, with and without the put, on real historical option quotes and with identical settings inside each pair. It also tests the put strike and the leverage cap from `rationale/README.md` on real quotes.

## Setup

- **Project:** QuantConnect "FearTradeStrategy/QuoteBacked_Rationale" (id 40728208, org DUKE_MA585). The project's files are in `quantconnect/QuoteBacked_Rationale/`: `main.py` is the bundle of `qc/signals.py`, `qc/hedge.py` and `qc/main.py` (rebuilt by `tools/build_qc_projects.py`), reading its parameters from `run_params.py`.
- **Engine:** LEAN v2.5.0.0.18319.
- **Window and money:** 2012-01-03 → 2026-12-08, $1,000,000.
- **Shared parameters:** `price_mode=raw`, `powder=CASH`, `trace_signals=0`. The put arm adds `overlay=HEDGE12M`, `hedge_exit=hold` and `hedge_proceeds=tbill`.
- **v2:** `sleeves=HEADLINE`, `core=QQQ:0.5,SPY:0.5`.
- **A+V:** `sleeves=BASKET`, `core=QQQ:0.8,SPY:0.2`, `core_target=0.80`, `ladder=SCALED` (leverage cap 0.20), `tranche_signal=VIX_EASING`.
- **Pipeline check:** a run with the 2020 stress-pair settings (2019-12-23 → 2020-04-01) reproduced the teammates' "Calculating Apricot Camel" result exactly: end equity $918,635.68, drawdown 17.9%.

## How the statistics were computed

- **Source:** daily equity comes from the backtest's Strategy Equity chart, taking the last sample per session. About 3% of sessions are missing from the chart sampling.
- **Our statistics:** Sharpe uses the panel's yearly T-bill rate, the same convention as `research/common.perf_stats`. Max drawdown is on these daily values.
- **QuantConnect's own statistics** (`qc_*` columns in `runs.csv`) use its own conventions. Its max drawdown also includes intraday marks.
- **Cash comparison ("blend"):** the control run held at weight k, with the rest in T-bills, where k matches the put run's daily volatility over the full window. k is chosen with hindsight, so the comparison is descriptive.
- **Bootstrap:** paired, 63-session moving blocks, 5,000 draws; 3,000 draws for the 2020-onward window.

## Results

| Run | Sharpe | CAGR | Max DD | Same-vol T-bill blend (Sharpe / CAGR / Max DD) | ΔSharpe vs control [5%, 95%] |
|---|---|---|---|---|---|
| R1 v2, no put | 0.949 | 13.18% | −26.4% | | |
| R9 v2 + 80% put | 0.957 | 11.79% | −22.8% | 0.949 / 11.60% / −22.9% | +0.004 [−0.059, +0.067] |
| R2 v2 + 85% put | 0.928 | 11.02% | −20.6% | 0.949 / 11.16% / −21.9% | −0.025 [−0.130, +0.069] |
| R7 v2 + 85% put, QLD cap 15% | 0.925 | 10.90% | −20.6% | 0.949 / 11.08% / −21.7% | −0.028 [−0.132, +0.064] |
| R3 A+V, no put | 0.982 | 14.08% | −27.8% | | |
| R8 A+V + 75% put | 0.988 | 12.81% | −26.9% | 0.982 / 12.62% / −24.6% | +0.002 [−0.057, +0.057] |
| R5 A+V + 80% put | 0.996 | 12.55% | −24.5% | 0.982 / 12.28% / −23.9% | +0.009 [−0.087, +0.114] |
| R4 A+V + 85% put | 0.955 | 11.92% | −22.3% | 0.982 / 12.14% / −23.6% | −0.031 [−0.130, +0.059] |
| R6 A+V + 90% put | 0.875 | 10.72% | −25.6% | 0.982 / 11.87% / −23.0% | −0.110 [−0.274, +0.000] |

### Findings

1. **On real quotes, the put does not raise Sharpe over 2012–2026.** The changes range from −0.03 to +0.01 for strikes of 75–85%, and every interval contains zero. The local model's +0.10 does not reproduce in this window.
2. **The put is about as efficient as holding fewer stocks.**
   - At the same volatility, the 85% put and the T-bill blend have almost the same CAGR (11.0% vs 11.2% for v2, 11.9% vs 12.1% for A+V).
   - The put leaves a slightly smaller drawdown.
   - By the "price of drawdown" rule, the 85% put cost 0.37–0.39 points of CAGR per point of max drawdown removed. Holding T-bills cost 0.44–0.46, so the put is still a little cheaper.
3. **The put helps in the bad periods and costs in the good ones.**
   - 2012–2019 is a weak period for the put: Sharpe 1.149 vs 1.279 for v2.
   - Since 2020 it adds +0.03 to +0.04 Sharpe, not significant.
   - In 2022 it cut the year's loss from −23.6% to −17.3% (v2) and from −26.0% to −20.1% (A+V).
   - In 2017 it gave up 9.5 points of return for v2.
4. **Strike: 80–85% is the sensible range, and 90% is clearly too expensive on real quotes.**
   - At 90%, net option cash is −$1.06M against −$0.74M at 85%; Sharpe falls by 0.11, and the drawdown is no better than at 85%.
   - 80% has the best Sharpe. Moving from 80% to 85% costs 0.29 (A+V) or 0.35 (v2) points of CAGR per point of drawdown removed, below the T-bill price (0.44–0.46), so the price-of-drawdown rule still accepts 85%.
   - At 75%, the put barely reduces drawdown (−26.9% vs −27.8%).
   - These results match `rationale/`: after the observed ask markup, the cost-based rule points to 75–80% and the drawdown-price rule to about 85%.
5. **A 15% QLD cap costs almost nothing.** It gave 0.925 vs 0.928 Sharpe and 10.90% vs 11.02% CAGR, with the same drawdown.
6. **Option execution:**
   - About 2.9% of held sessions had no two-sided quote (102 of ~3,500).
   - 26–59 limit orders were canceled per run, and 68–85 hedge intents never produced an order.
   - Net option cash over the window was −$0.55M to −$1.06M, before the final open marks of $19–45k.

## Execution study: spread costs and keeping the deductible (after the fix)

### How the real quotes are used

- **Choosing contracts.** After each close, `qc/hedge.py` lists QQQ puts whose expiry is within ±120 days of the target and whose strike is near the target moneyness. It subscribes to minute bid/ask quote bars for the eight best matches.
- **Placing orders.** Orders are limit orders priced from a fresh, two-sided quote of the same minute, and they fill through LEAN's quote-based fill model.
- **Measuring cost.** Every fill is compared with the mid of the latest quote for that contract. `[OPT COST]` in the log reports the spread paid and the premium traded.

### Two execution modes (`hedge_exec`)

- **touch** (original): 09:31–10:00. Buys at the ask and sells at the bid. The order is cancelled at 10:00.
- **patient** (new):
  - Trades 10:30–15:45, avoiding the opening, when spreads are widest.
  - The limit starts at the mid and moves toward 75% of the spread every 45 minutes. Only the urgent expiry sale goes all the way to the touch.
  - A buy takes, among the four best-matching contracts, the one with the narrowest relative spread, and skips contracts whose spread is wider than 30% of the mid.
  - An unfilled order waits for the next day instead of crossing.

### Keeping the deductible (`hedge_restrike`)

While calm, a held put whose strike has fallen below `restrike` × spot is replaced at the target moneyness. With 85% puts and restrike 0.80, the deductible is reset once a rally has widened it from 15% to more than 20%.

### Results (v2 control 0.949 / 13.18% / −26.4%; A+V control 0.982 / 14.08% / −27.8%)

| Run | Hedge rule | Execution | Sharpe | CAGR | Max DD | 2022 | Spread paid vs mid / premium traded | ΔSharpe vs control [5%, 95%] | ΔSharpe vs same-vol bills |
|---|---|---|---|---|---|---|---|---|---|
| H1 | v2 85% (original, round-trip bug) | touch | 0.928 | 11.02% | −20.6% | −17.3% | $200k / $4.58M (4.4%) | −0.025 [−0.13, 0.07] | −0.021 |
| T1 | v2 85%, hold | touch | 0.910 | 11.03% | −26.5% | −23.4% | $48k / $1.09M (4.4%) | −0.041 [−0.12, 0.02] | −0.042 |
| H2 | v2 85%, hold | patient | 0.931 | 11.32% | −22.6% | −19.4% | $15k / $1.20M (1.3%) | −0.020 [−0.09, 0.05] | −0.021 |
| P4 | v2 85%, re-strike at 80% | touch | 0.957 | 10.89% | −22.1% | −18.9% | $124k / $3.43M (3.6%) | +0.008 [−0.09, 0.07] | +0.007 |
| **P1** | **v2 85%, re-strike at 80%** | **patient** | **0.996** | **11.04%** | **−19.4%** | **−16.3%** | **$57k / $3.61M (1.6%)** | **+0.047 [−0.06, 0.12]** | **+0.046** |
| T2 | A+V 85%, hold | touch | 0.948 | 12.03% | −27.9% | −25.9% | $46k / $1.07M (4.3%) | −0.037 [−0.11, 0.02] | −0.037 |
| H5 | A+V 85%, hold | patient | 0.968 | 12.31% | −24.2% | −22.1% | $15k / $1.18M (1.3%) | −0.017 [−0.08, 0.05] | −0.018 |
| **P2** | **A+V 85%, re-strike at 80%** | **patient** | **1.015** | **11.97%** | **−21.3%** | **−19.4%** | **$56k / $3.59M (1.6%)** | **+0.033 [−0.06, 0.11]** | **+0.032** |
| T3 | A+V 80%, hold | touch | 0.953 | 12.47% | −28.7% | | $35k / $0.78M (4.5%) | −0.033 | |
| H4 | A+V 80%, hold | patient | 0.988 | 12.86% | −26.6% | | $11k / $0.91M (1.2%) | +0.003 | |
| P3 | A+V 80%, re-strike at 75% | patient | 1.001 | 12.63% | −24.9% | −22.8% | $39k / $2.40M (1.6%) | +0.016 [−0.06, 0.07] | +0.016 |

### What the table shows

1. **The spread is a real cost, and patient execution removes about two-thirds of it.**
   - Crossing at the open paid 4.3–4.5% of every premium dollar above the mid; the patient orders paid 1.2–1.6%.
   - With the same re-strike rule (P4 vs P1), the spread bill falls from $124k to $57k. Sharpe rises by 0.04 and max drawdown improves by 2.7 points.
2. **A buy-and-hold 12-month put loses its protection as the market rises.** Bought at 85% of the price and held for about eight months, the put's strike drifts far below spot after a rally. In 2022 the held put (T1) barely helped: −23.4% vs −23.6% unhedged.
3. **Keeping the deductible near 15% is what makes the hedge work.** Re-striking when the deductible exceeds 20% (P1, P2) gives:
   - the best real-quote results: Sharpe 0.996 (v2) and 1.015 (A+V), max drawdown −19.4% and −21.3%;
   - a 2022 loss of −16.3%, against −23.6% unhedged (v2);
   - a better result than holding fewer stocks at the same volatility: +0.6 points of CAGR for v2 and +0.5 for A+V. One point of drawdown costs 0.31–0.33 points of CAGR with the put, against 0.44–0.45 with T-bills.

   It costs more premium ($3.6M traded vs $1.2M), which is why it needs the cheap execution.
4. **Still not statistically significant.** The best ΔSharpe is +0.047 with an interval of [−0.06, +0.12]. In 2012–2019 every hedged variant has a lower Sharpe than its control; the gain comes from 2020 onward.

### Held put by strike after the fix (touch execution)

| Run | Core | Strike | Sharpe | CAGR | Max DD | 2022 | Same-vol bills CAGR / Max DD | ΔSharpe vs control [5%, 95%] |
|---|---|---|---|---|---|---|---|---|
| T4 | v2 | 80% | 0.914 | 11.53% | −27.3% | −24.1% | 11.84% / −23.4% | −0.039 [−0.11, 0.01] |
| T1 | v2 | 85% | 0.910 | 11.03% | −26.5% | −23.4% | | −0.041 [−0.12, 0.02] |
| T7 | v2, QLD cap 15% | 85% | 0.907 | 10.92% | −26.5% | −23.3% | 11.29% / −22.2% | −0.044 [−0.12, 0.02] |
| T8 | A+V | 75% | 0.963 | 12.84% | −28.7% | −26.5% | 12.97% / −25.4% | −0.023 [−0.08, 0.02] |
| T3 | A+V | 80% | 0.953 | 12.47% | −28.7% | | | −0.033 |
| T2 | A+V | 85% | 0.948 | 12.03% | −27.9% | −25.9% | | −0.037 [−0.11, 0.02] |
| T6 | A+V | 90% | 0.953 | 11.62% | −25.6% | −23.5% | 11.87% / −23.0% | −0.032 [−0.12, 0.04] |

- Held and bought at the open, no strike from 75% to 90% raises Sharpe, and every one does slightly worse than holding fewer stocks at the same volatility.
- The old finding that 90% is "clearly too expensive" came from the buggy runs. After the fix, 90% removes about 2 points of drawdown for about 2.5 points of CAGR, like the other strikes.
- A 15% QLD cap still costs almost nothing (−0.003 Sharpe, −0.11 points of CAGR).

### October 7 endpoint

The two hedged runs to 2026-10-07 from the December 9 discussion reproduce with the fixed code, and matched controls give the same picture as here: the held put lowers Sharpe by 0.03–0.04, the re-struck put with patient execution raises it by 0.03–0.04 (not significant). Table and ids: [docs/QUANTCONNECT.md](../../docs/QUANTCONNECT.md#october-7-endpoint-reruns-with-matched-controls-project-40728208), [results/oct7_reruns.csv](results/oct7_reruns.csv).

### Caveats for patient execution

- **Fills may be optimistic.** LEAN fills a resting limit when the opposite quote reaches it and ignores queue position, so mid-price fills are likely somewhat better than a live trader would get.
- **The rules were chosen by us, after seeing results.** The 10:30–15:45 window, 45-minute steps, 75% cap and 30% spread filter are researcher choices made after the first round. The restrike level follows the deductible logic in `rationale/` but was also set after seeing T1.
- **Patient mode sometimes hedges late or not at all.** Up to 296 held sessions without a quote, and more cancelled orders.

## Files

| Path | Contents |
|---|---|
| `../../quantconnect/` | The files uploaded to QuantConnect (moved there on Dec 9) |
| `results/runs.csv` | Every run: backtest id, QuantConnect statistics, our statistics (full window, 2012–2019, 2020 onward) |
| `results/put_vs_cash.csv` | Each put vs its control and the same-volatility T-bill blend, price of drawdown, paired bootstrap |
| `results/option_execution.csv` | `[OPT SUMMARY]` counts from each hedged run's log |
| `results/execution_study.csv` | Touch vs patient execution, hold vs re-strike, spread paid, same-vol bills comparison |
| `sector/` | Sector-diversification study (see `sector/README.md`) |
| `results/yearly_returns.csv` | Calendar-year returns of R1–R5 (2026 through Dec 7) |

The daily equity of all nine runs is stored in the QuantConnect project as `daily_equity_runs_a.py` and `daily_equity_runs_b.py`. Each file is a CSV inside a Python string, because the project accepts only .py, .ipynb and similar files.
