# Matched quote-backed runs on QuantConnect (Dec 9, 2026)

This closes the item left open in `integration/QUANTCONNECT.md`: full-window pairs, with and without the put, on real historical option quotes and with identical settings inside each pair. It also tests the put strike and the leverage cap from `rationale/README.md` on real quotes.

## Setup

- **Project:** QuantConnect "FearTradeStrategy/QuoteBacked_Rationale" (id 40728208, org DUKE_MA585). The project's `main.py` is `rationale/qc_runs/main.py`: the `tools/build_qc_algorithm.py` bundle of `qc/signals.py`, `qc/hedge.py` and `qc/main.py`, reading its parameters from `run_params.py`.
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

## Files

| Path | Contents |
|---|---|
| `main.py` | The bundle uploaded to QuantConnect |
| `results/runs.csv` | Every run: backtest id, QuantConnect statistics, our statistics (full window, 2012–2019, 2020 onward) |
| `results/put_vs_cash.csv` | Each put vs its control and the same-volatility T-bill blend, price of drawdown, paired bootstrap |
| `results/option_execution.csv` | `[OPT SUMMARY]` counts from each hedged run's log |
| `results/yearly_returns.csv` | Calendar-year returns of R1–R5 (2026 through Dec 7) |

The daily equity of all nine runs is stored in the QuantConnect project as `daily_equity_runs_a.py` and `daily_equity_runs_b.py`. Each file is a CSV inside a Python string, because the project accepts only .py, .ipynb and similar files.
