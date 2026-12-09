"""Checks for the SPY total-return rebuild and the insurance-rent helper."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT / "options/protective_put/research"))
sys.path.insert(0, str(ROOT / "rationale/research"))

from fix_spy_total_return import ann, spy_total_return  # noqa: E402


@pytest.fixture(scope="module")
def rebuilt():
    P = pd.read_csv(ROOT / "data/panel.csv", index_col=0, parse_dates=True)
    raw = pd.read_csv(ROOT / "data/raw/options_etf_closes.csv", index_col=0, parse_dates=True)["raw_spy"]
    return P, spy_total_return(P["spy"], raw)[0]


def test_matches_fact_sheet(rebuilt):
    _, tr = rebuilt
    assert abs(ann(tr, "2012-12-31", "2022-12-30") - 0.1242) < 0.001     # SPY NAV, 10 years to Dec 2022
    assert abs(ann(tr, "2021-12-31", "2022-12-30") + 0.1817) < 0.002     # SPY NAV, 2022


def test_matches_yahoo_adjusted(rebuilt):
    _, tr = rebuilt
    y = pd.read_csv(ROOT / "end_date_oct7/data/yahoo_daily_2025-01-02_2026-12-04.csv", index_col=0, parse_dates=True)["spy"]
    j = pd.concat([tr.pct_change(), y.pct_change()], axis=1, join="inner").dropna()
    assert (j.iloc[:, 0] - j.iloc[:, 1]).abs().max() < 5e-4


def test_panel_unchanged_elsewhere():
    v1 = pd.read_csv(ROOT / "data/panel.csv", index_col=0, parse_dates=True)
    v2 = pd.read_csv(ROOT / "data/panel_spytr.csv", index_col=0, parse_dates=True)
    for c in ["qqq", "vxn", "vix", "rf", "ret_qqq", "ret_qld"]:
        pd.testing.assert_series_equal(v1[c], v2[c], check_names=False)
    np.testing.assert_allclose(v2.loc["2007-02-01":, "spy_qc_totalreturn"], v1.loc["2007-02-01":, "spy"])


def test_rent_rises_with_strike_and_markup():
    from param_rationale import rent
    r = [rent(m, 365, 0.18, 0.02) for m in (0.75, 0.85, 0.95)]
    assert r[0] < r[1] < r[2]
    assert rent(0.85, 365, 0.18, 0.02, markup=1.25) > r[1]


def test_quantconnect_folders_match_qc_source():
    """quantconnect/*/main.py must be the current build of qc/ (python tools/build_qc_projects.py)."""
    sys.path.insert(0, str(ROOT / "tools"))
    from build_qc_projects import targets
    for path, text in targets().items():
        assert path.read_text() == text, f"{path} is stale: run python tools/build_qc_projects.py"
    for project in ("QuoteBacked_Rationale", "SectorDiversification"):
        for name in ("main.py", "run_params.py", "README.ipynb"):
            assert (ROOT / "quantconnect" / project / name).exists()


def test_run_params_catalog_is_complete():
    import importlib.util
    spec = importlib.util.spec_from_file_location("rp", ROOT / "quantconnect/QuoteBacked_Rationale/run_params.py")
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    assert {"R1", "R3", "P1", "P2", "F0", "F1", "F2"} <= set(rp.RUNS)
    assert all(isinstance(v, str) for run in rp.RUNS.values() for v in run.values())
    assert rp.RUN_PARAMETERS == rp.RUNS["P2"]
