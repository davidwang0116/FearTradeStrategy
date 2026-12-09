# Sector diversification on QuantConnect: does it beat QQQ/SPY?

The instructor suggested testing whether diversifying across sectors improves Sharpe. This study uses QuantConnect's own diversification tools in `qc/sector_diversification.py` (project "FearTradeStrategy/SectorDiversification", id 40729254).

## Setup

- **Window and money:** January 3, 2012 → December 8, 2026, $1M.
- **Prices and costs:** adjusted (total-return) prices, IB fees, rebalanced at each month end.
- **Sector set:** the nine Select Sector SPDRs that exist for the whole window (XLB XLE XLF XLI XLK XLP XLU XLV XLY).
- **Statistics:** computed from the daily equity chart with the panel T-bill series. The bootstrap is paired, with 63-session blocks and 3,000 draws.

## Step 1: static cores, no timing

| Core | QuantConnect tool | Sharpe | CAGR | Max DD | Vol | 2012–2019 | 2020 onward | ΔSharpe vs QQQ/SPY [5%, 95%] |
|---|---|---|---|---|---|---|---|---|
| QQQ | Manual universe, equal weighting | 0.998 | 18.5% | −34.8% | 17.4% | 1.322 | 0.785 | +0.011 [−0.08, 0.10] |
| **QQQ/SPY 50/50** | Manual universe, equal weighting | **0.987** | **16.4%** | **−30.6%** | 15.4% | 1.314 | 0.770 | |
| SPY | Manual universe | 0.933 | 14.2% | −31.7% | 13.9% | 1.251 | 0.718 | −0.047 [−0.14, 0.06] |
| 9 sectors, equal weight | `EqualWeightingPortfolioConstructionModel` | 0.900 | 13.1% | −36.7% | 13.2% | 1.202 | 0.697 | −0.085 [−0.34, 0.15] |
| 9 sectors, risk parity | `RiskParityPortfolioConstructionModel` (252-day) | 0.917 | 12.8% | −35.2% | 12.6% | 1.258 | 0.688 | −0.068 [−0.34, 0.19] |
| 9 sectors, mean-variance | `MeanVarianceOptimizationPortfolioConstructionModel` | 0.900 | 13.1% | −36.7% | 13.2% | | | (path identical to equal weight) |
| Top 5 stocks in each Morningstar sector | Fundamental universe + `SectorWeightingPortfolioConstructionModel` | 0.790 | 14.4% | −34.4% | 16.6% | 1.009 | 0.643 | −0.182 [−0.49, 0.09] |
| Half QQQ/SPY, half 9 sectors | daily blend of the two curves | 0.977 | 14.8% | −33.7% | 13.9% | 1.288 | 0.764 | −0.011 [−0.14, 0.10] |

The mean-variance run returned exactly the equal-weight path both times. With the default minimum-variance optimizer and a 2% return target, LEAN appears to fall back to equal weights, so that row says nothing about mean-variance itself. A first attempt at the half-and-half core as a scheduled static algorithm gave an inconsistent equity series (its volatility was above both parts). It is replaced here by the daily blend of the two measured curves.

## Step 2: the fear strategy with a sector core

This uses `qc/main.py` with `sleeves=BASKET` and no put; the trend sleeve holds the same basket. Raw prices and a cash reserve, the same settings as R1/R3.

| Core | Sharpe | CAGR | Max DD | 2012–2019 | 2020 onward | ΔSharpe vs F0 [5%, 95%] |
|---|---|---|---|---|---|---|
| F0 QQQ/SPY 50/50 | 0.935 | 12.7% | −25.5% | 1.281 | 0.767 | |
| F1 9 sectors, equal weight | 0.839 | 10.1% | −26.0% | 1.165 | 0.678 | −0.096 [−0.34, 0.11] |
| F2 QQQ 25% / SPY 25% / sectors 50% | 0.914 | 11.4% | −23.7% | 1.245 | 0.746 | −0.021 [−0.14, 0.07] |

## Reading

- **Sector diversification did not beat QQQ/SPY in 2012–2026, statically or inside the strategy.** Every sector construction had a lower Sharpe; none of the differences is significant.
- **Equal-weighting sectors is not new diversification.** SPY already holds all eleven sectors at market weight. Equal-weighting them mostly moves money from technology to energy, utilities and materials, which earned less in this window. In 2020, energy's crash made the drawdown worse (−36.7% vs −30.6%): US sectors fall together in a market-wide sell-off.
- **Risk parity lowers volatility a little but gives up more return.**
- **Sector-balanced stock picking is the weakest.** The largest five stocks per sector add stock-specific risk on top of the sector tilt.
- **Diversification that could raise Sharpe has to come from assets that do not fall with US equities** (Treasuries, gold, possibly international stocks). For this strategy, the natural place is the reserve and the trend-guarded half, which currently sit in cash/T-bills. That is the suggested next experiment.

## Files

- `static_cores.csv`: step 1, with backtest ids.
- `fear_strategy_cores.csv`: step 2, with backtest ids.
