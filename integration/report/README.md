# Report revision: course risk limits and test windows

[FearTradeStrategy_Research_Report_Revised.tex](FearTradeStrategy_Research_Report_Revised.tex) is the team's revised report (the December 9 `.tex`) with the course risk limits and the required test windows added. [The compiled PDF](FearTradeStrategy_Research_Report_Revised.pdf) is included for review. The file compiles with `pdflatex` (two passes) without errors, undefined references or overfull boxes.

To build it elsewhere, for example in Overleaf, upload `figures/fig_course_windows.pdf` next to the `.tex`. It is the only external figure; every other figure in the report is drawn in TikZ.

## What changed

| Where | Change |
|---|---|
| Title page | Evidence cutoff adds October 30, 2026 for course window C. |
| Abstract | Four sentences on the limits, the course-window results and the blind window. |
| Abstract, evidence status | Names the new section as computed for this revision. |
| §1.2 Research design and scope | One sentence pointing to the course windows and the blind window. |
| Table 2 (data sources) | New row for the Yahoo Finance closes used for window C and the SPY benchmark. |
| **New §12 Course Risk Limits and Required Test Windows** | See the outline below. It sits after QuantConnect Execution Validation, so the later sections move down by one. |
| Limitations table | New row on the course-limit thresholds. |
| Agenda table | New P0 row: run the six windows and the blind window on QuantConnect. |
| Conclusion | One paragraph on the course windows and the blind window. |
| Appendix A registry | Five rows for the new code. The branch name has a `TODO` comment to replace once merged. |
| Appendix B checklist | Two items: the QuantConnect runs and merging the branch. |
| **§11.5 Full-window matched comparison (Dec 9 update)** | Replaced the table made with the original hedge code (round-trip bug) by the corrected execution study and a corrected strike/QLD-cap table (Tables 25–26). |
| **New §12.7 The windows on QuantConnect (Dec 9 update)** | All seven windows, the blind window included, rerun on QuantConnect with the calibrated limits (Table 32). |
| Abstract, validation note, agenda, conclusion, checklist (Dec 9 update) | Updated for the two items above. |

The new section contains:

1. **12.1 Limit design and implementation:** the four limits and the VaR formula. *Table 26.*
2. **12.2 Test windows and evaluation protocol:** the required windows, the blind window and how they are measured. *Table 27.*
3. **12.3 Calibration on the in-sample window:** the 819-setting choice and the 8,379-setting second search.
4. **12.4 Results by window:** off against calibrated in every window. *Table 28 and Figure 15.*
5. **12.5 Blind out-of-sample window:** March 6 to December 6, 2023, run once with every parameter unchanged. It meets all four targets with the limits on and off; the section explains the narrow drawdown-duration pass and why the calibrated account trails SPY.
6. **12.6 Why some windows miss: market regime and the timing of fear.**
   - *Table 29* shows the market regime in each window.
   - *Table 30* follows the same account for the twelve months after the window.
   - Paragraphs cover window B, window C, the in-sample drawdown duration, the stress windows and window A, followed by an interpretation.
   - An outstanding-validation note closes the section.

[section_course_windows.tex](section_course_windows.tex) is the same section on its own, in case it has to go into another copy of the report.

## Where the numbers come from

| Report item | Script | Output |
|---|---|---|
| Tables 26–28 | [calibrate_limits.py](../calibrate_limits.py) | `results/limits_windows.csv`, `results/limits_grid.csv` |
| Second search (§12.3) | [limits_second_pass.py](../limits_second_pass.py) | `results/limits_second_pass_*.csv` |
| Tables 29–30, Figure 15, in-sample drawdowns | [window_diagnostics.py](../window_diagnostics.py) | `results/window_regimes.csv`, `results/window_afterwards.csv`, `results/is_drawdowns.csv`, `figures/fig_course_windows.pdf` |

All are local-engine runs with central modeled put prices. The QuantConnect runs of the seven windows, the blind window included, are still outstanding.

The December 9 update was compiled where `newtx` is not installed, with `mathptmx` in its place (also Times); the `.tex` still loads `newtxtext,newtxmath`.
