"""Parameters for this project's next backtest.

main.py reads RUN_PARAMETERS first and falls back to QuantConnect project parameters. To rerun any backtest listed
in README.ipynb, set RUN_PARAMETERS = RUNS["<id>"] and press Backtest. All values are strings, as QC parameters are.
main.py is the bundle of qc/signals.py, qc/hedge.py and qc/main.py from
https://github.com/davidwang0116/FearTradeStrategy (quantconnect/QuoteBacked_Rationale/, built by
tools/build_qc_projects.py).
"""

COMMON = {"start_date": "2012-01-03", "end_date": "2026-12-08", "capital": "1000000",
          "price_mode": "raw", "powder": "CASH", "trace_signals": "0"}
V2 = {"sleeves": "HEADLINE", "core": "QQQ:0.5,SPY:0.5"}                       # corrected v2, 50/50 core
AV = {"sleeves": "BASKET", "core": "QQQ:0.8,SPY:0.2", "core_target": "0.80",  # allocation + VIX entry gate
      "ladder": "SCALED", "tranche_signal": "VIX_EASING"}
PUT = {"overlay": "HEDGE12M", "hedge_exit": "hold", "hedge_proceeds": "tbill"}  # 12-month protective put
PATIENT = {"hedge_exec": "patient"}          # 10:30-15:45, start at mid, tightest spread (qc/hedge.py docstring)


def run(*parts, **extra):
    out = {}
    for p in parts:
        out.update(p)
    out.update({k: str(v) for k, v in extra.items()})
    return out


RUNS = {
    # controls (no put)
    "R1": run(COMMON, V2, overlay="NONE"),
    "R3": run(COMMON, AV, overlay="NONE"),
    # put bought and held: touch vs patient execution
    "T1": run(COMMON, V2, PUT, hedge_moneyness="0.85"),
    "T4": run(COMMON, V2, PUT, hedge_moneyness="0.80"),
    "H2": run(COMMON, V2, PUT, PATIENT, hedge_moneyness="0.85"),
    "T2": run(COMMON, AV, PUT, hedge_moneyness="0.85"),
    "T3": run(COMMON, AV, PUT, hedge_moneyness="0.80"),
    "H4": run(COMMON, AV, PUT, PATIENT, hedge_moneyness="0.80"),
    "H5": run(COMMON, AV, PUT, PATIENT, hedge_moneyness="0.85"),
    # put re-struck once its deductible widens past 20% (strike < 80% of spot)
    "P1": run(COMMON, V2, PUT, PATIENT, hedge_moneyness="0.85", hedge_restrike="0.80"),
    "P2": run(COMMON, AV, PUT, PATIENT, hedge_moneyness="0.85", hedge_restrike="0.80"),
    "P3": run(COMMON, AV, PUT, PATIENT, hedge_moneyness="0.80", hedge_restrike="0.75"),
    "P4": run(COMMON, V2, PUT, hedge_moneyness="0.85", hedge_restrike="0.80"),
    # fear strategy with sector cores (no put)
    "F0": run(COMMON, sleeves="BASKET", core="QQQ:0.5,SPY:0.5", overlay="NONE"),
    "F1": run(COMMON, sleeves="BASKET", overlay="NONE",
              core="XLB:1,XLE:1,XLF:1,XLI:1,XLK:1,XLP:1,XLU:1,XLV:1,XLY:1"),
    "F2": run(COMMON, sleeves="BASKET", overlay="NONE",
              core="QQQ:2.25,SPY:2.25,XLB:0.5,XLE:0.5,XLF:0.5,XLI:0.5,XLK:0.5,XLP:0.5,XLU:0.5,XLV:0.5,XLY:0.5"),
}

RUN_PARAMETERS = RUNS["P2"]      # best configuration on historical quotes
