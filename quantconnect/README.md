# QuantConnect projects, ready to upload

Each folder is one QuantConnect project, with exactly the files we ran in the cloud. Anyone can rerun them in their own QuantConnect account; no course subscription is needed. Results and backtest ids are in [docs/QUANTCONNECT.md](../docs/QUANTCONNECT.md).

| Folder | What it runs | Files |
|---|---|---|
| [`QuoteBacked_Rationale/`](QuoteBacked_Rationale) | The fear-tranche strategy (v2 or allocation + VIX gate), with or without the 12-month QQQ protective put traded on historical option quotes. Touch or patient execution, re-strike rule, sector cores | `main.py`, `run_params.py`, `README.ipynb` |
| [`SectorDiversification/`](SectorDiversification) | Static cores built with QC portfolio-construction tools (equal weight, risk parity, mean-variance, SectorWeighting) vs QQQ/SPY | `main.py`, `run_params.py`, `README.ipynb` |

## Run in the QuantConnect cloud (free account)

The free QuantConnect plan includes equity, index and options data and unlimited cloud backtesting, which is all these projects use.

1. **Create a project.** Sign in at quantconnect.com, then go to *Projects → Create New Project → Python*.
2. **Upload the files.** Upload the three files of one folder: in the editor's file explorer, use *New File* or drag and drop. They replace the default `main.py`. `README.ipynb` is optional; GitHub also renders it.
3. **Pick a run.** In `run_params.py`, set `RUN_PARAMETERS = RUNS["P2"]`, or another id listed in `RUNS`, and press *Backtest*.
4. **Compare with our results.** The table in [docs/QUANTCONNECT.md](../docs/QUANTCONNECT.md) has our numbers. The log prints `[OPT COST]` (spread paid vs mid) and `[OPT SUMMARY]` at the end of hedged runs.

**Runtimes.** On the course's cloud nodes, unhedged runs took about a minute, and runs with the put (which subscribe to minute option quotes) took roughly 1.5–6 minutes. Expect longer on a shared free-tier node.

**If a run differs from ours.** Small differences come from data updates since December 2026 and from a different LEAN version (we used 2.5.0.0.18319). To reproduce exactly, keep `end_date=2026-12-08`.

## Change the code

`QuoteBacked_Rationale/main.py` is generated: edit `qc/main.py`, `qc/signals.py` or `qc/hedge.py` instead, then run

```sh
python tools/build_qc_projects.py          # rebuilds both main.py files
python -m pytest -q rationale/tests        # fails if a committed main.py is out of date
```

`SectorDiversification/main.py` is a copy of `qc/sector_diversification.py`.

## Parameters of the fear strategy (`qc/main.py`, `qc/hedge.py`)

| Parameter | Values |
|---|---|
| `sleeves`, `core` | `HEADLINE` + `QQQ:0.5,SPY:0.5` (v2) or `BASKET` + any weights, e.g. `QQQ:0.8,SPY:0.2` |
| `core_target`, `ladder` | equity share (0.70 by default); `FIXED` (7.5% tranches) or `SCALED` (a quarter of the reserve) |
| `tranche_signal` | `COMPOSITE` (fear percentile ≥ 0.80) or `VIX_EASING` (VIX ≥ 24 and below its level 20 sessions earlier) |
| `lev`, `lev_cap` | `QLD` / `TQQQ` / `NONE`; cap of the leverage sleeve as a share of NAV |
| `overlay` | `NONE` or `HEDGE12M` (needs `price_mode=raw` and a start in 2012 or later) |
| `hedge_moneyness`, `hedge_restrike` | strike as a share of spot (0.85); re-strike while calm once strike < restrike × spot (0 = off) |
| `hedge_exec` | `touch` (cross at the open) or `patient` (10:30–15:45, from the mid; `hedge_win_start`, `hedge_win_end`, `hedge_step`, `hedge_w_max`, `hedge_max_spread`) |
| `start_date`, `end_date`, `capital`, `powder` | window, starting cash, reserve asset (`BIL` or `CASH`) |

The full list, with defaults and validation, is at the top of `qc/main.py` and in the `qc/hedge.py` docstring.

## Running locally with LEAN

`qc/main.py` runs on the open-source LEAN engine. Local backtests, however, need the QuantConnect data (minute option quotes, VXN, VIX), and the LEAN CLI's access to QuantConnect datasets requires a paid plan. The cloud route above is the practical one.

The offline harness in `tests/qc_harness.py` runs the strategy logic without LEAN. It is used by `tests/test_qc_headline.py` and needs no account.
