# Wind forecasts and crane bookings

Version 2.0.0 · Lijian Ren · [Zenodo archive](https://doi.org/10.5281/zenodo.25177642) · [Tagged source](https://github.com/Johnsonlijian/aic-weather-decision/tree/v2.0.0/v2)

This release uses archived NOAA forecasts and KNMI observations to compare crane scheduling decisions on the same weather histories. It isolates the savings from choosing a shift and the additional cost or saving from changing a booking. The 309 earlier and 476 later work packages, their deadlines and the contract rates are simulated. L denotes the assumed loss for an exposed attempt. Station gusts define the weather events in the simulation. Equipment availability is guaranteed.

For the work-package analysis, use the corrected shift clock in analysis/package/replay.py. A crane that completes a task remains occupied through the end of the shift. The first attempt counts toward utilization, and unfinished work is included in settlement. The historical scripts are supplied only to trace previous calculations. The [September 2026 archive](https://doi.org/10.5281/zenodo.22803783) remains available for earlier work.

## Reproduce the calculations

Use a clean CPython 3.12 environment and run these commands from the extracted root.

    python -m pip install -r requirements.txt
    python -B run_reproduction.py --work recomputed

The second command runs offline. It checks the SHA-256 manifest, rebuilds the analyses in a new or empty folder, compares every reported numerical and text output and redraws nine figures in PDF, SVG and PNG. The report is `recomputed/verification.json`. The execution record is `recomputed/run.log`. Run `python -B run_reproduction.py --verify-only` to check the distributed files without recomputing the analyses.

The reference run used 64-bit CPython 3.12.10 on Windows with the listed dependencies. Use the pinned versions for pixel comparisons. Variations in font rendering can change raster output on other systems. The verification also records vector file hash comparisons.

## Find a result

| Question | Files |
|---|---|
| Which wind observations and forecast cycles entered the calculations? | `outputs/` contains the two derived station tables. `archive/` contains forecast samples, message locations, hashes, observation checks and sample coverage. |
| How well do the rules identify single windows? | `analysis/window/` contains verification and expense tables. `analysis/review_closure/` contains the sampling, spatial and threshold checks. |
| How does dispatch affect cost? | `analysis/package/` contains the network, cost components, selected runs and a separate scalar scheduler. `analysis/uncertainty/` contains date groups, intervals and matched station cohorts. |
| Which baseline determines the fee at which costs break even? | `analysis/review_closure/shift_comparators.csv` compares the fixed shift-start rule against ignoring forecasts and keeping work in progress. |
| What changes with advance booking? | `analysis/review_closure/stage_pairs.csv` contrasts rules for screening starts, holding reservations, withdrawing and interrupting. `stage_costs.csv` gives the common-cutoff and separately selected mean costs. |
| How do charges affect a fixed booking rule? | `analysis/review_closure/split_charges.csv` changes the two prices on the same paths. `split_charge_paths.csv` gives paired counts by package. |
| Do conclusions depend on the contract? | `analysis/contracts/` contains hire, deadline, settlement, candidate threshold and chronological checks. |
| How does lateness reach inspection? | The independent task loop in analysis/review_closure/task_history.py reconstructs both schedules for each test package. See task_paths.csv, task_totals.csv and task_accounting.csv. |
| Which assumption about rental or unfinished work changed? | analysis/package/settlement_contrasts.csv holds the dispatch rule at 0.50 and compares it with ignoring forecasts. terminal_prices.csv reports all candidate costs. |
| How do completion rules affect the value of a change? | See analysis/review_closure/phase_results.csv. For each task the stringent rule applies until the first successful shift. The two constant-limit cases provide controls. |
| How do continuation limits and delay contracts change the value of revision? | `analysis/review_closure/phase_contract_audit.py` writes `phase_aligned_results.csv` (12/12, 12/20 and 20/20 observed rules), `contract_delay_pricing.csv` (milestone-summed vs final-makespan tariffs) and `leave_one_group_out.csv`; `phase_contract_summary.json` records the counts and tuning selections. Figure 9 is drawn by `illustrations/scripts/plot_figure9.py`. |
| Which change acts on a held slot? | In analysis/review_closure/, update_only.py independently reconstructs forecasts, schedules and paired contrasts. See update_only.csv for the two steps, verified_choices.csv for selection and tail_pricing.csv for completion after shift 60. |
| How does the reference policy change the fee estimate? | In analysis/review_closure/, fee_comparisons.py computes savings before fees relative to ignoring forecasts (pooled) or honoring bookings (incremental). The gap is the cost of ignoring minus honoring divided by the same number of changes. See fee_comparisons.csv, fee_groups.csv. The all-sample figures use 20,000 draws of 30-day groups with seed 20536. For the disjoint sensitivity, whole synchronized start dates at the 32 common stations are resampled. The counts of draws with zero changes are reported separately and these undefined ratios are excluded. These distributions condition on the fixed booking rule. |
| How could the same first and last shifts conceal a cost saving? | station286.csv in the same directory follows shifts 8 through 12 in the package starting October 1, 2025 at 12:00 UTC. Archived gust maxima for the same valid shift come from two consecutive forecasts. Costs use a single charge after an unsuccessful first attempt. The time fields are hours since January 1, 1970 at 00:00 UTC. |
| Which changes leave task dates intact? | In analysis/review_closure/, booking_outcomes.py matches all ten first attempts and finishes, compares task records with package costs and reports counts, savings and additional charges in booking_outcomes.csv. |
| How did the historical calculation change? | See analysis/historical/historical_comparison.csv and historical_clock.json. Use replay.py for the corrected dispatch model. The four older programs under historical are retained solely to reconstruct the earlier results. |
| Where are the figures? | `illustrations/figures/` contains Figures 1–5, 7, 8 and 9. Figure 6 is in `analysis/package/`. The shared renderer is `illustrations/scripts/journal_figures.py`; Figures 8 and 9 use plot_figure8.py and plot_figure9.py. |

For definitions, reproduction boundaries and checks against upstream sources, see `REPRODUCIBLE_RUNBOOK.md` and `DATASETS_AND_LINKS.csv`. The code is licensed under the MIT license. The data attribution terms in `LICENSE` apply to the derived KNMI and NOAA materials separately. Raw KNMI source files and NOAA GRIB fields are outside this archive.


## Interruption decisions and Figure 8

After update_only.py, run analysis/review_closure/interruption_window.py with
the same two arguments. It uses the existing roster and issued forecasts.
This exploratory comparison keeps the five-shift search for new bookings and
the full check before the first attempt. After any attempt, the added policy
checks only the current shift. The baseline checks the nominal remaining task.
The 15 m/s trigger and the 12 m/s station-event threshold stay fixed.

The three files share the interruption_ prefix in analysis/review_closure.
In interruption_paths.csv and interruption_trace.csv the label current denotes the interruption rule after
an attempt. In the earlier stage_packages.csv, current denotes checking the
current shift before starting and keeping active tasks. The two rules differ.
The interruption_window.csv file gives policy minus reference for each sample. Use cents
in interruption_paths.csv divided by 100 for losses per package. A kept shift is an attempt
that this policy allowed despite an adverse later forecast for the same task.
The full sample and 32-station comparisons are paired separately. Figure 8
uses the actual shift trace for station 251 and both full test samples.
The 30-day bootstrap uses 20,000 group draws, seed 20536. The separate date
check uses a t interval across nonoverlapping date means. No test period was
held back after this example motivated the added comparison.

## Citation and reuse

Ren, L. (2026). Wind forecasts and crane bookings (2.0.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25177642

The MIT license covers the code. The processed hourly observations are adapted from KNMI data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Processing converts gusts to m/s and derives forward maxima and event indicators. Forecast samples and aggregates derive from the NOAA/NCEP Global Forecast System via NOAA Open Data Dissemination. Retain provider attribution when reusing data. The archive includes station extracts and derived tables. Obtain the original hourly files and GRIB fields from the providers listed in DATASETS_AND_LINKS.csv. The providers do not endorse the simulations.
