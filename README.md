# FearTradeStrategy — Buying Blood, Not Knives

MATH 585 (Duke, Fall 2026), Group 7: David Wang, Justin Pan, Michael Yuan.

A fixed-capital strategy on broad US index beta (QQQ and SPY). It keeps most of the money invested, holds a cash reserve that is spent in small tranches when market fear is extreme, and protects the core with a trend guard and a long-dated QQQ put. Everything here is a backtest or simulation, not live performance or investment advice.

## 项目简介

- **思路：** 把"别人恐惧时我贪婪"做成可回测、资金固定的宽基指数策略。核心持有 QQQ/SPY；预留现金，在恐慌时分档买入；用 200 日均线的趋势保护和一年期 QQQ 看跌期权控制回撤。
- **结论：**
  - **本地模型：** 2007–2026 年，期权价格用模型估算。最终组合夏普 0.87、最大回撤 −24%，基准分别为 0.71、−39%，但提升不显著。
  - **QuantConnect：** 2012–2026 年，用真实期权报价。只有在耐心挂单（价差成本从权利金的约 4.4% 降到 1.6%），并且在执行价跌到现价 80% 以下时及时调高执行价时，看跌期权才有效：夏普 1.0，最大回撤约 −20%。
  - **多行业分散：** 不如 QQQ/SPY。
  - **课程测试窗口：** 七个窗口（含 2023-03-06 至 2023-12-06 的盲测窗口）已在 QuantConnect 上跑完；盲测窗口在风控参数下四项指标全部达标（夏普 0.97、最大回撤 −4.4%），但收益低于 SPY。
- **参数依据：** 每个参数都先由经济含义推出，再看回测里附近取值是否表现相近：
  - 备用资金的大小对应中位数熊市的跌幅；
  - 分档间距对应恐慌期一个月的波动；
  - 看跌期权的执行价按"免赔额"和"比持有现金更划算"来定。

## Headline results

| Setting | Configuration | Sharpe | CAGR | Max DD |
|---|---|---|---|---|
| Local engine, 2007-02 → 2026-09, model option prices | Corrected v2 (fear tranches + QLD sleeve + trend guard) | 0.707 | 11.8% | −38.8% |
| | v2 + allocation + VIX gate + 12-month 85% put | 0.868 | 12.0% | −23.7% |
| QuantConnect, 2012-01 → 2026-12, historical option quotes | v2, no put | 0.949 | 13.2% | −26.4% |
| | v2 + put, patient execution, re-strike at 80% | 0.996 | 11.0% | −19.4% |
| | allocation + VIX gate, no put | 0.982 | 14.1% | −27.8% |
| | allocation + VIX gate + put, patient execution, re-strike at 80% | **1.015** | 12.0% | −21.3% |
| QuantConnect, static cores | QQQ/SPY 50/50 vs nine sector ETFs (equal weight) | 0.987 vs 0.900 | 16.4% vs 13.1% | −30.6% vs −36.7% |
| QuantConnect, blind window 2023-03-06 → 2023-12-06, $10M | allocation + VIX gate + put, calibrated course risk limits | 0.97 | 7.8% (window return; SPY 13.7%) | −4.4% |

The blind window meets all four course targets on QuantConnect (longest drawdown 3.9 months, daily volatility 0.32%); all seven course windows are in [integration/RISK_LIMITS.md](integration/RISK_LIMITS.md#quantconnect-runs-of-the-windows). None of the Sharpe improvements over its own baseline is statistically significant (paired block bootstrap; the local factorial also adjusts for multiple comparisons). The gains are concentrated in 2020–2026.

## Where things are

| Topic | Read | Code |
|---|---|---|
| Fear indicators: trading and DCA edge | [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) | `research/evidence.py`, `research/edge_study.py` |
| Baseline strategy v2 (fixed capital) | [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) | `research/strategy.py` |
| Allocation: equity share × QQQ/SPY mix | [allocation/README.md](allocation/README.md) | `allocation/research/` |
| VIX entry timing | [vix_entry/SUMMARY.md](vix_entry/SUMMARY.md) | `vix_entry/research/` |
| Protective put (model prices) | [options/protective_put/README.md](options/protective_put/README.md) | `options/protective_put/research/` |
| Integration: 2×2×2 factorial of the three switches | [integration/README.md](integration/README.md) | `integration/run_ablation.py` |
| Parameter rationale and SPY data repair | [rationale/README.md](rationale/README.md) | `rationale/research/param_rationale.py`, `data/fix_spy_total_return.py` |
| Course risk limits (stop-loss, drawdown, daily loss, 99% VaR) and the required test windows, including the blind window | [integration/RISK_LIMITS.md](integration/RISK_LIMITS.md) | `qc/risk_limits.py`, `qc/course_windows.py`, `integration/calibrate_limits.py` |
| QuantConnect projects, backtests, execution and sector studies | [docs/QUANTCONNECT.md](docs/QUANTCONNECT.md) | `qc/` (source), [`quantconnect/`](quantconnect/README.md) (upload-ready projects) |
| End-date sensitivity (Oct 2026 peak) | [end_date_oct7/README.md](end_date_oct7/README.md) | `end_date_oct7/research/` |
| Earlier studies: leverage (QLD/TQQQ/LEAPS), volatility selling, top-10 stocks | [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) | `research/` |

### Repository layout

```
data/          daily panel (QQQ, SPY, VIX, VXN, T-bills, synthetic QLD/TQQQ); panel_spytr.csv = data version 2
research/      shared engine (strategy.py, common.py) and the first-round studies
allocation/    vix_entry/    options/    integration/    rationale/    end_date_oct7/   one folder per study
qc/            QuantConnect algorithm source: main.py + signals.py + hedge.py + risk_limits.py + course_windows.py (strategy),
               sector_diversification.py,
               put_writing.py, top10_dollar_volume.py
quantconnect/  upload-ready QuantConnect projects (main.py + run_params.py + README.ipynb), built by tools/build_qc_projects.py
tests/         regression and parity tests (each study folder also has tests/)
docs/          QUANTCONNECT.md (cloud runs index), RESEARCH_LOG.md (full project log to Dec 9)
deck/ figures/ results/ tools/ vendor/   midterm deck, first-round outputs, build tools, vendored scoring code
```

## Reproduce

Python 3.10 or later; run `pip install -r requirements.txt` first.

```sh
python data/build_dataset.py                     # pinned panel (data/panel.csv)
python data/fix_spy_total_return.py              # data version 2 (data/panel_spytr.csv)
python research/strategy.py                      # baseline v2 and variants
python integration/run_ablation.py               # factorial of allocation x VIX x put (reproduces integration/results)
python rationale/research/param_rationale.py     # parameter rationale and plateau checks
python -m pytest -q tests allocation/tests vix_entry/tests options/protective_put/tests rationale/tests
```

To run a script on data version 2, set `FEAR_PANEL=data/panel_spytr.csv`. To rerun the QuantConnect backtests in your own (free) QuantConnect account, upload a folder from [`quantconnect/`](quantconnect/README.md).

## Limitations

- **Pre-2008 VXN** is back-filled from VIX. QLD and TQQQ before inception are synthetic, and T-bill rates are annual averages.
- **2008 cannot be checked with real option quotes**, because QuantConnect's option data start in 2012. All 2007–2011 option results use model prices.
- **The later sample is not an untouched test.** Both historical periods were examined during development, including the 2020–2026 slice.
- **Patient-execution fills in LEAN ignore queue position**, so mid-price fills may be optimistic.
