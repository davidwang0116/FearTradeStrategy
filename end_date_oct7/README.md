# Ending the backtest at the October 2026 peak

How do the strategy results change if the backtest stops at the October 2026 market top instead of the latest data?

QQQ's highest close was on **Oct 6, 2026**, and Oct 7 closed only 0.25% lower. From that close, QQQ was down 9.1% by Oct 30 and 13.9% by Dec 4. This folder reruns the strategy comparison from two start dates (Feb 1, 2007 and Dec 31, 2019) and reports it ending at Oct 7. Oct 6, Oct 30 and Dec 4 are included for comparison.

## Results (QQQ core)

| Strategy | 2020 → Oct 7: CAGR / Sharpe | 2020 → Dec 4 | 2007 → Oct 7 | 2007 → Dec 4 | Max drawdown (2020 / 2007 start) |
|---|---|---|---|---|---|
| Buy & hold QQQ | 21.4% / 0.79 | 18.3% / 0.68 | 16.5% / 0.73 | 15.5% / 0.69 | −35% / −53% |
| 70/30 rebalanced | 16.2% / 0.79 | 14.2% / 0.68 | 12.4% / 0.73 | 11.7% / 0.69 | −25% / −40% |
| v2 live (no put) | 19.8% / 0.90 | 17.6% / 0.80 | 13.9% / 0.76 | 13.2% / 0.72 | −28% / −40% |
| v2 + calm 2x | 22.0% / 0.91 | 19.4% / 0.80 | 14.4% / 0.74 | 13.7% / 0.71 | −30% / −45% |
| **v2 + frozen put** | 19.0% / **1.05** | 17.1% / 0.94 | 12.2% / **0.86** | 11.7% / 0.82 | **−20% / −25%** |
| **80% stock + 5%-below put** | 19.1% / **1.11** | 17.1% / 0.99 | 12.0% / **0.91** | 11.5% / 0.87 | **−16% / −20%** |
| 90% stock + 5%-below put | 20.4% / 1.07 | 17.5% / 0.90 | 13.0% / 0.90 | 12.4% / 0.86 | −17% / −26% |

With the 50/50 QQQ/SPY core, the Sharpe ratios from 2020 to Oct 7 are: buy & hold 50/50 0.75, v2 0.89, frozen put 1.06, 80% stock + 5%-below put 1.12. Through Dec 4 they are 0.65, 0.79, 0.95 and 1.01. Every strategy, core, start and end date is in [`results/end_date_sensitivity.csv`](results/end_date_sensitivity.csv).

What the earlier end date changes:

- **Every strategy looks better.** From 2020, Sharpe rises about 0.11 (0.17 for the 90% put version) and CAGR rises 2–3 points compared with ending on Dec 4. From 2007 the rise is about 0.04 Sharpe and 1 point of CAGR or less.
- **From 2020, the put strategies clear a Sharpe of 1.** The frozen put reaches 1.05. From 2007, none of the strategies reaches 1 at any end date.
- **The ranking and gaps stay the same.** With the QQQ core, the frozen put beats buy & hold QQQ by about +0.26 Sharpe from 2020 and about +0.13 from 2007, at every end date tested (`sharpe_minus_bh_qqq`).
- **Buy & hold gains the most CAGR** (+3.1 points from 2020, compared with +1.9 for the frozen put). The puts are meant to soften falls like the one after October, so ending before that fall takes away part of their advantage.
- **Max drawdowns don't change.** The fall after October is smaller than each strategy's earlier worst drawdown.
- **Oct 6 and Oct 7 give the same numbers** to within 0.003.

### What the insurance cost through Oct 7 (QQQ core, from 2007)

[`results/put_cost_by_year.csv`](results/put_cost_by_year.csv) shows premiums paid and net put P&L for each year, as a share of the portfolio at the start of the year. Net P&L counts cash flows plus the change in the puts' model value.

| | Premiums paid per year | Net put P&L per year | 2008 | 2009 | 2022 | 2026 (to Oct 7) |
|---|---|---|---|---|---|---|
| v2 + frozen put | 2.6% | −1.8% | +10.2% | −11.1% | +7.0% | −2.2% |
| 80% stock + 5%-below put | 4.9% | −3.0% | +15.3% | −12.2% | +14.9% | −4.6% |

When the backtest stops at the top, the 2026 insurance is still a pure cost. Through Dec 4, the frozen put is about break-even for 2026 (+0.4%).

## The strategies

- **Buy & hold QQQ / 50/50:** fully invested, never traded.
- **70/30 rebalanced:** 70% stock and 30% T-bills, rebalanced daily.
- **v2 live:** the frozen live strategy (`research/strategy.py`, `V2`). It holds 70% stock and 30% cash, buys 7.5% tranches in high fear, runs a QLD sleeve in extreme fear, and trims in greed. A trend guard moves half the stock to T-bills when QQQ is more than 3% below its 200-day average.
- **v2 + calm 2x:** v2, except the trend half holds QLD (2x) while the trend is up and fear is at or below its median.
- **v2 + frozen put:** v2 plus a one-year QQQ put struck 15% below the price. It is bought only when fear is below its median, renewed when 4 months are left if it is still calm, and otherwise held to expiry. It covers the stock not protected by the trend guard, plus 2× the QLD. Payouts go to a T-bill reserve that pays the next premium. The study and its rules are in `options/protective_put/`.
- **80% / 90% stock + 5%-below put:** the same put rules with an 80% or 90% stock target and a strike 5% below the price.

## Caveats

- **This is the most flattering end date possible.** It was chosen after seeing the fall. Lead with the latest data and use this as a sensitivity row.
- **The options are model-priced** (the study's central volatility surface), not real quotes.
- **The 80% and 90% put versions were picked after looking at 2020–2026 results.**
- **Sharpe has a standard error of about 0.4 over 7 years.** Gaps of 0.1–0.2 between strategies from 2020 are not statistically distinguishable.
- **Data:** the repo panel stops at a different date for each series (SPY Sep 11, VXN Sep 16, VIX Sep 25, QQQ and T-bills Nov 10, 2026). Later values come from Yahoo daily data in `data/`. QQQ and SPY returns are chained onto the panel's last level, and QLD uses its real returns from Sep 12. The T-bill rate is held at 3.75% after Nov 10. The put study's loader requires raw QQQ/SPY closes on every date, so Yahoo's are appended after Sep 11. In the fractional-contract mode used here, strikes and option prices use the adjusted series.

## How this differs from `integration/README.md`

The numbers here are not directly comparable to the integration tables.

| | `integration/` tables | This folder |
|---|---|---|
| Last date | Sep 11, 2026, the last date with every panel series | Oct 6, Oct 7, Oct 30 and Dec 4, 2026, with Yahoo data appended |
| Engine | Shared `research/strategy.py` with the put as a `ModeledPut` overlay | The put study's own engine, `options/protective_put/research/options_overlay.py`, as published |
| v2 rules | Corrected v2: QLD take-profit and holding age read at the signal close | Published v2 (the correction moves one April 2020 sale by a day) |
| Capital and contracts | $1 million, whole contracts | $100,000, fractional contracts |
| Core | 50/50 QQQ/SPY reference; 80/20 in the allocation cells | QQQ in the main table; 50/50 in the CSVs |
| 2020 start | Carried from 2007, or a fresh start on Jan 2, 2020 | Fresh start on Dec 31, 2019 |

## Layout and how to run

| Path | Contents |
|---|---|
| `research/run_end_dates.py` | The whole run: copies the engine and data, adds the Yahoo data, runs every strategy and writes `results/` |
| `data/yahoo_daily_2025-01-02_2026-12-04.csv` | Yahoo chart API daily closes: adjusted QQQ, SPY, QLD and VIX/VXN levels, plus raw QQQ/SPY closes |
| `results/oct7_metrics.csv` | Every strategy ending Oct 7 |
| `results/end_date_sensitivity.csv` | The same at Oct 6, Oct 7, Oct 30 and Dec 4 |
| `results/put_cost_by_year.csv` | Premiums and net put P&L by year through Oct 7 |

The script copies `research/`, `vendor/`, `data/` and `options/protective_put/research/` into a temporary folder and adds the Yahoo data there, so no repo file changes. Use the environment from the repo's `requirements.txt`. A run takes a few seconds:

```sh
python end_date_oct7/research/run_end_dates.py                 # writes results/
python end_date_oct7/research/run_end_dates.py --check-causal  # also reruns with every input cut at Oct 7
```

`--check-causal` confirms the Oct 7 numbers don't use later data. The last run found no difference (0.0) between the full run and the run with every input cut at Oct 7.
