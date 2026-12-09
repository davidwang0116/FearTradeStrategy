"""Parameters for this project's next backtest. main.py (qc/sector_diversification.py in the GitHub repo) reads
RUN_PARAMETERS first and falls back to QuantConnect project parameters. Set RUN_PARAMETERS = RUNS["<id>"] to rerun."""

RUNS = {
    "S0": {"mode": "QQQ_SPY"},          # benchmark: QQQ/SPY 50/50, EqualWeightingPortfolioConstructionModel
    "S1": {"mode": "QQQ"},
    "S2": {"mode": "SPY"},
    "S3": {"mode": "SECTOR_EW"},        # nine sector SPDRs, EqualWeightingPortfolioConstructionModel
    "S4": {"mode": "SECTOR_RP"},        # nine sector SPDRs, RiskParityPortfolioConstructionModel
    "S5": {"mode": "SECTOR_STOCKS"},    # 5 largest stocks per Morningstar sector, SectorWeightingPortfolioConstructionModel
    "S6": {"mode": "SECTOR_MV"},        # MeanVarianceOptimizationPortfolioConstructionModel (fell back to equal weight)
}

RUN_PARAMETERS = RUNS["S0"]
