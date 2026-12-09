"""Rebuild the upload-ready QuantConnect project folders in quantconnect/ from the source in qc/.

    quantconnect/QuoteBacked_Rationale/main.py   = qc/signals.py + qc/hedge.py + qc/main.py bundled into one file,
                                                    reading its parameters from run_params.py
    quantconnect/SectorDiversification/main.py   = qc/sector_diversification.py

run_params.py and README.ipynb in each folder are edited by hand and left alone.

Run:   python tools/build_qc_projects.py          (rewrites the two main.py files)
Check: python tools/build_qc_projects.py --check  (exit 1 if a committed main.py is out of date; used by tests)
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_qc_algorithm import bundle  # noqa: E402

OUT = ROOT / "quantconnect"


def fear_strategy_bundle() -> str:
    code = bundle({"__placeholder__": "1"})
    marker = "RUN_PARAMETERS = {'__placeholder__': '1'}"
    if marker not in code:
        raise RuntimeError("build_qc_algorithm.bundle changed; update build_qc_projects.py")
    return code.replace(marker, "from run_params import RUN_PARAMETERS")


def targets() -> dict:
    return {OUT / "QuoteBacked_Rationale" / "main.py": fear_strategy_bundle(),
            OUT / "SectorDiversification" / "main.py": (ROOT / "qc" / "sector_diversification.py").read_text()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    stale = []
    for path, text in targets().items():
        if args.check:
            if not path.exists() or path.read_text() != text:
                stale.append(path.relative_to(ROOT))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print("wrote", path.relative_to(ROOT))
    if stale:
        print("out of date:", *stale, "- run python tools/build_qc_projects.py")
        sys.exit(1)


if __name__ == "__main__":
    main()
