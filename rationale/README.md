# Parameter rationale: an economic target first, the backtest second

The instructor asked us to explain each parameter in plain terms (what strike of put, what share of capital for what job) instead of "it was the best backtest". This folder does that. For every rule it states the job, derives a value from something other than the strategy's own Sharpe ratio, and only then checks the backtest around that value. A parameter is acceptable when it sits on a plateau, meaning its neighbours perform about the same.

It also fixes the SPY data defect found in the allocation study (see "Data version 2" below).

## The parameter card

| Parameter (current value) | Job | Rule of thumb, and the number it gives | Backtest check |
|---|---|---|---|
| Stock share (70%, integrated 80%) | Earn the equity premium | Merton share w = λ / (γσ²). With a 5% equity premium and 20.4% core volatility, 70% corresponds to risk aversion γ = 1.7 and 80% to γ = 1.5 | Sharpe rises from 0.678 to 0.744 as the target goes from 60% to 90%, while max drawdown stays between −39.0% and −40.0%. But the reserve is near empty (under 1% of NAV) on 404 → 1,166 days, so the ladder stops working above about 80% |
| Reserve (30%) = 4 rungs × 7.5% | Buy the typical bear market all the way down | The first fear-tranche day comes about 10% below the one-year high (median). Four 8% rungs from there reach 30% below the high. QQQ bear markets since 2001 bottomed at −51%, −23%, −29%, −35% and −23% (median −29%). 23 of 24 declines of 10% or more needed 4 rungs or fewer; only 2008 needed 8 | Across 25 ladder designs (spacing 4–12% × tranche 5–15%), Sharpe ranges from 0.687 to 0.721. One standard error of Sharpe over this window is about 0.25 |
| Rung spacing (8%) | Do not buy the same panic twice | One standard deviation of a month's move is VXN/√12. That is 9.5% at the median fear-day VXN (33) and 5.2% at the calm median (18). An 8% rung is about one crisis month, so 4 rungs spread over about 4 months, close to the median bear-market time to trough (80 sessions) | Same grid as above |
| VIX gate (≥ 24 and easing) | Buy the blood, not the falling knife | VIX 24 is the 79th percentile since 1990 (median 17.6) and implies a ±6.9% monthly move. Over 63 sessions, QQQ's 10th-percentile return after a VIX ≥ 24 day was −16.8% when VIX was still rising and −8.5% when it was easing | The integration study gives +0.016 Sharpe and does not reach significance (see `vix_entry/`) |
| Put maturity (12 months) | Keep protection alive until the bottom | The deductible resets every time the put rolls. The bear markets that set max drawdown took 216 (2022) and 267 (2008) sessions to reach the trough | Max drawdown is −38.8% with 3-month puts (no improvement), −27.6% with 6-month and −24.7% with 12-month |
| Put strike (85%) | Insure the bear-market tail and absorb normal corrections | Deductible ≈ an ordinary correction: the 80th percentile of non-bear declines is 15.7%. Stopping rule: raise the strike only while the CAGR given up per point of drawdown removed is below what holding T-bills costs (0.272) | Each 5-point strike step removes about 2.1 pp of drawdown. The step price rises 0.16 → 0.25 → 0.34 (central) and first exceeds T-bills at 90→95 under all three pricing surfaces, so the rule gives 85–90%. With real asks above the model, 85% is the prudent end |
| Buy puts only in calm | Insurance is cheaper before the fire | A 12-month 85% put costs 3.6% of covered dollars a year at calm VXN (18), against 4.4% at fear VXN (33), plus wider spreads | Teammates' "always eligible" cell: 0.790 Sharpe vs 0.805 |
| QLD cap (30% → suggest 15%) | Refill exposure, do not add to it | Cap so peak gross exposure stays near one tranche above fully invested | Cap 15%: Sharpe 0.704, CAGR 12.0%, peak exposure 114%. Cap 30%: 0.709, 12.2%, 125%. Removing leverage entirely: 0.699, 11.5% |

### Is buying in fear "optimal"? An honest answer from the Merton rule

By fear bucket, comparing forward mean excess return with forward variance (50/50 core, 2008–2026):

- **Calm days:** μ 14.6%, σ 18.4% over the following year.
- **Extreme fear:** μ 16.6% but σ 28.0%.

So μ/σ² in extreme fear is only 0.59× the average over 252 sessions, and 0.32× over 63 sessions. Expected returns do rise in fear, but variance rises much more. In mean-variance terms, fear is a reason to hold **less**, not more.

This is the volatility-managed-portfolio result (Moreira and Muir, 2017). It explains our results:

- **Fear tranches** buy cheaper units and lift long-run CAGR. They are not a Sharpe engine, so they stay small and capped by the reserve.
- **Trend guard and put** are what raise Sharpe, because they cut exposure to the high-variance states.

## Data version 2: SPY rebuilt as a reinvested total return

**Diagnosis.** `data/panel.csv` takes SPY from QuantConnect's `TotalReturn` normalization. In that series, dividends are added to the price in dollars and never reinvested. Two checks against Yahoo adjusted SPY (2025-01-02 → 2026-09-11) confirm this:

- The panel's daily SPY returns have a beta of 0.871 to the real ones.
- The panel level equals raw SPY plus a dollar offset that steps up by each quarterly dividend.

**Fix.** `data/fix_spy_total_return.py` rebuilds the series as `r_t = Δpanel_t / (panel_{t−1} − accumulated dividends_{t−1})`, using raw SPY closes from 2007 on. It writes `data/panel_spytr.csv` and leaves the pinned panel untouched. The checks:

| | Panel (QC TotalReturn) | Rebuilt | Reference |
|---|---|---|---|
| 2013–2022 annualized | 10.76% | 12.46% | 12.42% (SPY NAV fact sheet) |
| 2022 | −16.07% | −18.23% | −18.17% (NAV) |
| Tracking vs Yahoo adjusted, 2025–26 | beta 0.871, 14 bp/day | beta 1.000, 0.0 bp/day | |

**Effect on results.** `FEAR_PANEL=data/panel_spytr.csv` makes every script that uses `research/common.load_panel` read the new panel. The reruns are in `results/v2_panel_reruns/`:

- **Integration (8 cells, central pricing):** Sharpe moves by +0.001 to +0.005 (Put alone, 2020–2026: −0.001). CAGR rises 0.2–0.6 pp, and max drawdown deepens 0.3–1.0 pp. All-switch: 0.869 / 12.2% / −24.1%, against corrected v2 at 0.709 / 12.2% / −39.8%. Still no positive simultaneous lower bound (all-switch: −0.028, step-down p 0.098).
- **Allocation:** QQQ-heavy cores still rank higher, but by less. 100% SPY at 70% equity goes from 0.570 to 0.594 Sharpe. Again 0 of 45 tests pass, and the smallest step-down p is now 0.205 (was 0.11).
- **Remaining gap:** SPY before 2007-01-03 uses an interpolated dividend path (flagged in `spy_tr_interpolated`). No 2007+ backtest uses it.

## Files

| Path | Contents |
|---|---|
| `research/param_rationale.py` | All sections; writes `results/` and `figures/` in about 15 s |
| `results/headline.json` | Every number quoted above |
| `results/drawdown_anatomy.csv` | QQQ and 50/50-core declines ≥ 10% from the one-year high: depth, duration, first fear day, rungs needed |
| `results/merton_share.csv`, `merton_by_fear.csv` | Merton share grid, and mean/variance by fear bucket at 63 and 252 sessions |
| `results/insurance_rent.csv`, `affordable_strike.csv` | Model cost per year of keeping a put on, by strike and maturity (model and ×1.254 observed-ask markup) |
| `results/put_strike_maturity_map.csv`, `price_of_drawdown.csv` | The put study's registered strike × maturity trials (full window, $1M), and the marginal CAGR cost per point of drawdown |
| `results/plateau_checks.csv` | Ladder spacing × size, leverage cap and equity-target sweeps on the v2 panel |
| `results/vix_rising_vs_easing.csv` | QQQ 21/63-session outcomes after VIX ≥ 24, rising vs easing |
| `results/v2_panel_reruns/` | Integration and allocation outputs rerun on the v2 panel |
| `figures/` | Declines and ladder, insurance rent, put map, price of drawdown, ladder plateau |
| `tests/test_rationale.py` | SPY rebuild vs fact sheet and Yahoo, panel unchanged elsewhere, rent monotonicity |

## Run

```sh
python data/fix_spy_total_return.py
python rationale/research/param_rationale.py
FEAR_PANEL=data/panel_spytr.csv python integration/run_ablation.py --output rationale/results/v2_panel_reruns
python -m pytest -q rationale/tests
```

## Caveats

- **Option inputs are not market data.** The option trials use model prices on the v1 panel. Observed asks were a median 25–31% above the central model, and the pessimistic surface is about that level, not a bound.
- **The checks are in-sample.** Merton buckets, VIX rising vs easing, and the drawdown anatomy are descriptive statistics from the same history as the backtests. What changes is the order of reasoning, not the independence of the data.
- **Few independent episodes.** Five bear markets and about 15–25 fear episodes.
- **The equity premium is an assumption.** The 5% is chosen, not estimated here. A range of 4–6% moves the Merton share by about ±20%.
