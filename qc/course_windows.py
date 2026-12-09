"""MATH 585 test windows and starting capital: the one place to set backtest dates and capital.

qc/main.py reads the QC parameter `window` (for example OOS_B) and falls back to WINDOW below; the `start_date`,
`end_date` and `capital` parameters still override. integration/calibrate_limits.py uses the same table.
Each window is a fresh run: the book, high-water mark and limits start empty at the start date. Data before the start
only warms up the signals (fear percentile and its inputs, MA200, VIX gate) and, with var_seed=1, the VaR lookback.
OOS_BLIND was released after the thresholds were calibrated on IS; it runs with the same parameters, nothing re-fit.
"""
CAPITAL = 10_000_000

WINDOWS = {
    "IS": ("2015-01-01", "2020-01-01"),            # in-sample: the only window used to calibrate thresholds
    "OOS_A": ("2024-01-01", "2024-07-01"),
    "OOS_B": ("2022-04-01", "2022-10-01"),
    "OOS_C": ("2026-05-01", "2026-11-01"),
    "STRESS_2020": ("2020-02-01", "2020-08-31"),
    "STRESS_2025": ("2025-04-01", "2025-10-31"),
    "OOS_BLIND": ("2023-03-06", "2023-12-06"),     # blind out-of-sample window, released after the calibration
}

WINDOW = ""    # default when the `window` parameter is empty; "" keeps start_year/start_date


def window_dates(name):
    """(start, end) ISO dates of a course window; "" returns (None, None)."""
    key = (name or "").strip().upper()
    if not key:
        return None, None
    if key not in WINDOWS:
        raise ValueError(f"window must be one of {', '.join(WINDOWS)}, not {name!r}")
    return WINDOWS[key]
