# region imports
from AlgorithmImports import *
# endregion
"""Does spreading the equity core across sectors beat QQQ/SPY?  QuantConnect framework tools, one run per mode.

Static cores, rebalanced at each month end, adjusted (total-return) prices, IB fees, $1M. The point is to
compare cores on the same engine before any fear timing, using QC's own diversification tools:

  mode=SPY | QQQ | QQQ_SPY     benchmarks; QQQ_SPY = 50/50 (EqualWeightingPortfolioConstructionModel)
  mode=SECTOR_EW               the nine original Select Sector SPDRs (XLB XLE XLF XLI XLK XLP XLU XLV XLY),
                               equal weight (EqualWeightingPortfolioConstructionModel)
  mode=SECTOR_RP               the same nine ETFs, RiskParityPortfolioConstructionModel (252-day covariance)
  mode=SECTOR_MV               the same nine ETFs, MeanVarianceOptimizationPortfolioConstructionModel
                               (QC default minimum-variance optimizer, 63-day window)
  mode=SECTOR_STOCKS           point-in-time fundamental universe: the `per_sector` largest US stocks in every
                               Morningstar sector, weighted by SectorWeightingPortfolioConstructionModel
                               (each sector equal, stocks equal within a sector)
  mode=QQQ_SPY_SECTOR          half QQQ/SPY 50/50, half the nine sector ETFs equal weight (static weights)

The nine ETFs all trade from 1998, so every mode has the same 2012-2026 window. XLRE (2015) and XLC (2018)
are left out to keep the window equal; their stocks sit in XLF/XLK/XLY before those launches.
"""

try:                                   # optional: a run_params.py file in the QC project fixes a run's parameters
    from run_params import RUN_PARAMETERS
except ImportError:
    RUN_PARAMETERS = {}

SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]


class SectorDiversification(QCAlgorithm):

    def get_parameter(self, name):
        return RUN_PARAMETERS.get(name) or super().get_parameter(name)

    def initialize(self):
        start = datetime.fromisoformat(self.get_parameter("start_date") or "2012-01-03")
        end = datetime.fromisoformat(self.get_parameter("end_date") or "2026-12-08")
        self.set_start_date(start.year, start.month, start.day)
        self.set_end_date(end.year, end.month, end.day)
        self.set_cash(float(self.get_parameter("capital") or 1_000_000))
        self.set_brokerage_model(BrokerageName.INTERACTIVE_BROKERS_BROKERAGE, AccountType.MARGIN)
        self.universe_settings.resolution = Resolution.DAILY
        self.settings.free_portfolio_value_percentage = 0.01
        self.mode = (self.get_parameter("mode") or "QQQ_SPY").strip().upper()
        self.per_sector = int(self.get_parameter("per_sector") or 5)
        self.set_benchmark("SPY")
        monthly = Expiry.END_OF_MONTH
        tickers = {"SPY": ["SPY"], "QQQ": ["QQQ"], "QQQ_SPY": ["QQQ", "SPY"],
                   "SECTOR_EW": SECTORS, "SECTOR_RP": SECTORS, "SECTOR_MV": SECTORS}.get(self.mode)
        self.set_execution(ImmediateExecutionModel())
        if tickers is not None:
            symbols = [Symbol.create(t, SecurityType.EQUITY, Market.USA) for t in tickers]
            self.set_universe_selection(ManualUniverseSelectionModel(symbols))
            # The mean-variance model needs an expected-return magnitude. Its default optimizer also imposes
            # sum(w * magnitude) = 2%; giving every ETF the same 2% makes that constraint hold for any fully
            # invested weights, so the choice is left to the covariance matrix (a minimum-variance portfolio).
            # (With 1% the constraint is infeasible and LEAN falls back to equal weights.)
            magnitude = 0.02 if self.mode == "SECTOR_MV" else None
            self.set_alpha(ConstantAlphaModel(InsightType.PRICE, InsightDirection.UP, timedelta(days=31), magnitude))
            if self.mode == "SECTOR_RP":
                pcm = RiskParityPortfolioConstructionModel(monthly, PortfolioBias.LONG, 1, 252, Resolution.DAILY)
            elif self.mode == "SECTOR_MV":
                pcm = MeanVarianceOptimizationPortfolioConstructionModel(monthly, PortfolioBias.LONG, 1, 63,
                                                                         Resolution.DAILY)
            else:
                pcm = EqualWeightingPortfolioConstructionModel(monthly)
            self.set_portfolio_construction(pcm)
            self.set_warm_up(timedelta(days=400))
        elif self.mode == "SECTOR_STOCKS":
            self.last_month = -1
            self.add_universe(self.select_by_sector)
            self.set_alpha(ConstantAlphaModel(InsightType.PRICE, InsightDirection.UP, timedelta(days=31)))
            self.set_portfolio_construction(SectorWeightingPortfolioConstructionModel(monthly))
        elif self.mode == "QQQ_SPY_SECTOR":
            self.weights = {"QQQ": 0.25, "SPY": 0.25, **{t: 0.5 / len(SECTORS) for t in SECTORS}}
            for t in self.weights:
                self.add_equity(t, Resolution.DAILY)
            self.schedule.on(self.date_rules.month_start("SPY"), self.time_rules.after_market_open("SPY", 30),
                             self.rebalance_static)
        else:
            raise ValueError(f"unknown mode {self.mode}")

    def select_by_sector(self, fundamental):
        if self.time.month == self.last_month:
            return Universe.UNCHANGED
        self.last_month = self.time.month
        by_sector = {}
        for f in fundamental:
            if not f.has_fundamental_data or f.price < 5 or f.market_cap <= 0:
                continue
            code = f.asset_classification.morningstar_sector_code
            if code:
                by_sector.setdefault(code, []).append(f)
        chosen = []
        for code, group in by_sector.items():
            chosen += [f.symbol for f in sorted(group, key=lambda f: f.market_cap, reverse=True)[:self.per_sector]]
        return chosen

    def rebalance_static(self):
        self.set_holdings([PortfolioTarget(t, w) for t, w in self.weights.items()])

    def on_end_of_algorithm(self):
        self.log(f"[END] mode={self.mode} NAV={self.portfolio.total_portfolio_value:,.0f} "
                 f"holdings={sum(1 for h in self.portfolio.values() if h.invested)}")
