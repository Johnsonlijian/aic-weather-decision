# Reproducing version 2.0.0

Start in the extracted archive root or the v2 directory of the GitHub release. Create an isolated Python 3.12 environment and install the packages with python -m pip install -r requirements.txt. Use python -B run_reproduction.py --verify-only for integrity checks and python -B run_reproduction.py --work recomputed for the full offline analysis. Choose an empty output directory. Keep the two original input tables and the manifest unchanged.

These calculations start from processed station data. The upstream audit checks the supplied extracts and recorded file locations. It does not reconstruct all provider files or decode all original GRIB fields.

## Inputs and splits

The tested system used 64-bit CPython 3.12.10 and the exact scientific package versions in `requirements.txt`. The supplied CSVs have unique station and decision-time keys, with timestamps in UTC. `epoch` is the decision time. `run_issue` is the initialisation time of the selected forecast cycle, and `decision_margin_hours` gives its age. For horizon H, `block_max_LH` is the available sampled forecast maximum, `obs_max_gust_LH` is the observed maximum across the following hours and `LH_thrB` equals one for a strict observed exceedance of B m/s. The main horizon is 12 h. `lead_LH` gives the minimum forecast lead among the available samples in that forward window. Station coordinates identify public KNMI observation sites.

The earlier file supplies FIT (2021–2023), CAL (2024) and TEST (January–September 2025). The second file is the October 2025–August 2026 assessment period. Its archived split label is OTHER. The scripts explicitly assign this second file to LATER. Package starts are constructed independently within each split at a given station, using 60 consecutive 12-hour epochs from an uninterrupted sequence. The synthetic ten-task construction network and all tariff assumptions appear at the start of `analysis/package/replay.py`.

## Calculation order

1. `audit_support.py` reconstructs the package dates, calendar overlap, forecast labels and available-message counts. The offline run provides the `--message-extracts` switch and joins the per-station forecast samples by issue time, station and eligible validity interval. It also checks the archived index modification times against the decision times. This timestamp is a proxy for archive availability. The 42 single-valid-time CAL decisions belong to one epoch. Every TEST and LATER package decision has the expected two six-hour samples.
2. `window_replay.py` fits the monotone probability calibrator, tunes the raw trigger on CAL, and evaluates frozen decision rules on the two test periods. It also checks the FIT/CAL label boundary. `window_metrics.csv` gives counts and calibration skill. `window_expenses.csv` gives the cost and its reference for selected ratios.
3. `replay.py` fits and selects the package policies, replays the same 309 TEST and 476 LATER packages under each policy and tariff, and saves the cost components. `affine_package_costs.csv.gz` records each fixed action path's nonfee cost and interruption count, including CAL. The independently implemented scalar scheduler then checks the selected cost and physical outcome fields against these runs.
4. `paired_uncertainty.py` resamples national calendar blocks, carrying all paired policies and stations in each block. The random seed is 20535 for 20,000 draws. It repeats the comparisons for 7, 14, 30 and 60 days with two block origins. `switch_uncertainty.py` preserves the paired nonfee difference and interruption count in each draw, calculating the crossing as a ratio of means. The nonoverlapping cohort sensitivity uses the 32 stations represented on every retained date.
5. The figure entry points call `journal_figures.py`. `window_figures.py` and `prepare_tables.py` rebuild Figures 1–5 and their data tables. `plot_fee.py` and `plot_reservation.py` generate Figures 6 and 7 after the remaining booking comparisons, and `plot_figure9.py` draws Figure 9 from the two-limit and delay-contract audit. The runner compares numerical CSV values to the supplied references with absolute and relative tolerances of 1e-10, plus the textual table rows and JSON metadata. It verifies image-file signatures and regenerates PDF, SVG and PNG. Fonts or plotting-library versions can change rendered file bytes.

## Upstream source checks

For the package evaluation, `archive/messages_early.csv.gz` and `archive/messages_later.csv.gz` contain the station identifier, forecast initialisation and validity times in integer Unix hours, gust speed in m/s and index modification time in fractional Unix hours. `archive/archive_messages.csv.gz` contains the complete list of contributing archived message locators, exact inclusive byte ranges, GRIB and index SHA-256 values and timestamps. These records permit an independent check against the NOAA service. Retain the original study cutoff and the station selection when repeating the extraction, as historical data providers can update records.

An optional reconstruction from the authors’ original message manifests uses these commands, with PROJECT indicating a directory that has both the archived tables and the three named JSON-lines manifests inside `outputs/`. Use a working copy of the scripts, because the audit writes results beside itself.

    python -B analysis/uncertainty/audit_support.py --source PROJECT
    python -B archive/extract_archive_evidence.py --source PROJECT --dates analysis/uncertainty/package_dates.csv --out extracted_messages

`analysis/uncertainty/input_sha256.json` records hashes of the two processed inputs and all three original manifests. The upstream audit consumes the two earlier manifest files (`gfs_gust_manifest_multi.jsonl`, `gfs_gust_manifest_multi00.jsonl`) and a later file (`gfs_gust_manifest_newperiod.jsonl`). Audit coverage is limited to the station/decision pairs entering valid 30-day packages. Full regeneration of the epoch tables and independent verification of all observed labelling require the KNMI hourly records and the NOAA source forecast messages. These providers are listed in `DATASETS_AND_LINKS.csv`. The offline run starts from the exact processed tables, and independently reconstructs the included package-message audit from the station samples.

## Independent source checks across every station window

Two additional audits cover all 340,764 rows at each of the three horizons. Their summaries are included in `archive/`. To rerun them against upstream copies, place the KNMI text export files (named STATION_YEAR.txt, with suffixes for extra periods) in a single folder, and place the original project JSONL manifests and epoch tables together in an outputs folder.

    python -B archive/audit_observed_windows.py --epochs outputs --knmi KNMI_TEXT_DIRECTORY --out upstream_results
    python -B archive/audit_forecast_windows.py --source ORIGINAL_OUTPUTS_WITH_MANIFESTS --out upstream_results

The observation audit reads the original KNMI text header and converts FX from tenths of m/s. It interprets HH=24 as midnight at the end of the reporting day. Across 314 original text files (`knmi_input_sha256.csv`), it rebuilt 1,022,292 complete 6-, 12- and 24-hour maxima. Every maximum agreed within 1e-9 m/s and all 5,111,460 threshold labels agreed. The forecast audit independently checked the latest eligible initialization under the four-hour rule, the minimum lead, and the sampled maximum at all three horizons. All matching maxima agreed within 7.2e-15 m/s. See `knmi_reconstruction.csv` and `gfs_reconstruction.csv`.

Across standalone 12-hour windows, 180 FIT, 44 CAL and 90 first TEST windows had one of two expected samples. Another 360 FIT windows had at least one source index timestamp after the decision time. The later test set had neither condition. The offline calculation repeats all five operating-limit fits and calibrations after excluding these flagged cases (`window_forecast_flags.csv`). At 12 m/s, the first-period Brier skill changed from 0.412073 to 0.412217, and the later-period score changed from 0.382671 to 0.382849. `window_availability_metrics.csv` and `window_availability_costs.csv` contain the full comparison. The narrower set of contiguous package blocks has the separate coverage reported above.

The original epoch builder and station configuration are supplied as `archive/build_epoch_table_multi.py` and `archive/knmi_stations_multi.json`. The builder accepts --root, --stations-file, --forecast-dirs, --study-start, --study-end and --out. Its inputs are the processed KNMI hourly station CSVs (`data/raw/knmi_multi`) and station forecast CSVs (`data/raw/gfs_gust_multi` and `gfs_gust_multi00` for the earlier period, `gfs_gust_newperiod` for the later period). The supplied independent upstream checks read original KNMI text or parsed forecast-message archives directly.

The package sensitivity (`archive/package_availability.csv`) also refits the purged FIT model after omitting all 540 flagged rows, removes all 42 calibration packages containing a flagged block, and reselects the base trigger on the remaining 481 calibration packages. The selected probability cutoff remains 0.50. The first-period fixed-trigger crossing changes from 2.651 to 2.644 L per interruption, and the later crossing remains 2.011 L.

## Future bookings, measurement thresholds and selection

For the advance-booking analysis the runner reconstructs ten valid times from each as-of model cycle for the prospective five-shift calendar. A package enters this comparison only if all 60 decisions have complete, timely inputs. The two tests retain 309 and 476 packages. In the 2024 tuning set, 393 of 523 qualify. The nine settings (eight numerical gust cutoffs plus off) are evaluated on exactly these same rows. The program compares binding reservations with and without paid revision, saves component costs and pre-start withdrawals separately, and regenerates Figure 7. The trace at station 242 records a reservation made at 00:00 UTC on January 3, 2025 for a 12:00 start. The updated decision at 12:00 withdraws it before the first attempt. Each decision uses a cycle initialized 12 hours earlier. The scalar reservation checker uses an independent event loop for all 1,178 eligible packages, testing each commitment mode at two numerical cutoffs and with the forecast switched off.

The window program evaluates the strict and inclusive event and forecast triggers explicitly, refits the inclusive probability map, and reselects the inclusive package trigger in CAL. It also evaluates held-out stations and whole GFS grid cells against the same training baseline, checks the as-issued sampling and lag comparisons, and computes 2,000 paired seven-day resamples for window expense and skill. Matched sampling inputs keep only identical station, window, issue and outcome. The extended archive contains small derived inputs and hashes of the original source files. The extraction script documents how to reconstruct them from the upstream project exports. The selection program independently resamples 30-day CAL and assessment start groups, preserving all stations within a group and fixing the earlier probability map. The released results distinguish frozen-policy uncertainty from the additional variability of selecting among policies.

Inputs for cold replay are distributed in this ZIP. The runner compares every reported review-closure CSV with its recomputed values and checks the pixels of all nine figures under the pinned environment. Archive URLs identify the upstream records; original GRIB messages and raw station files are outside this distribution.


## Hire contracts, trigger menus and the 2024 chronological check

The full replay also runs `analysis/contracts/contract_bridge.py`. The independent task loop replays each distinct forecast action using both dry completion and a 60-shift settlement,
nearest and upward milestone rounding, and fixed-term and release-on-completion hire.
Inputs are the same two distributed epoch tables. Use `python analysis/contracts/contract_bridge.py --inputs outputs --out calculated_contracts` for this calculation alone.
In selected_contracts, each threshold is chosen on CAL. In ranking_contrasts, positive means
gust minus probability is more expensive. In fixed_crossings, a positive charge crossing is
relative to the explicitly named comparator. All monetary values are multiples of base L.
One_price varies one charge on fixed dispatches. Membership_checks identifies forecast fitting
and tests, and physical_paths contains the package keys and reproducible event counts.
The 2024 forward test reuses the dates of the primary tuning year under a separate historical fit.

The paired advance-booking check joins identical station and start dates. See analysis/review_closure/booking_inference.csv for the complete and balanced disjoint cohorts and crossing_period_contrast.csv for the directly resampled later-minus-first break-even fee. The latter uses 20,000 draws with fixed dispatch rules. The reproducibility command rebuilds paired records, cohort estimates, comparison intervals and the direct price contrast offline.

## Comparing policy changes with price changes

`analysis/review_closure/decision_stages.py` uses 393 calibration packages and two evaluation samples of 309 and 476 packages. The matched comparisons in `stage_pairs.csv` use a common forecast cutoff of 15 m/s for weather-dependent policies. A candidate shift passes this screen at or below the cutoff. The observed event in the main replay remains a station gust strictly above 12 m/s. Neither number prescribes a safe lifting limit.

| Policy in the tables | Action |
|---|---|
| blind | Start ready work without consulting the forecast. |
| current | Screen only the proposed first shift and keep a task once started. |
| wait | Check the full remaining duration before starting now. If no task can start, wait for another forecast without reserving a future shift. |
| honor | Allow a binding future start and keep the booking until the task finishes. |
| withdraw_only | Permit forecast-driven withdrawals before any attempt under the current booking. |
| interrupt_only | Permit interruptions only once the current booking has been attempted. |
| revise | Permit both types of change when the updated forecast fails the remaining-duration screen. |

A policy that restricts when changes occur can alter the subsequent schedule. The separate price experiment below leaves both types of change enabled and changes only their charges.

`stage_packages.csv` contains package records and `stage_costs.csv` contains means, event counts and the numbers of packages checked by a separate single-package scheduler. The fixed 15 m/s comparison spans seven policies and 1,178 packages, including calibration. For the additional tuning comparison, `stage_tuning.csv` records the eligible actions and their mean calibration costs. The weather-independent policy has a single setting. The field `cost_retuned` reports the mean with each policy's own selected setting. The field `cost` reports the common-cutoff mean. For paired results, `delta` is the first policy's cost minus the reference policy's cost. The counts with equal costs can be calculated as `n - cheaper - dearer`.

`shift_comparators.py` takes the fixed probability cutoff 0.50 from the shift-start cost comparison. `shift_comparators.csv` varies the charge at 0, 0.5, 1, 2 and 8 L per interruption, first against ignoring the forecast and then against retaining active work. Both comparators incur no interruption charges. Each crossing is computed as the negative sum of nonfee cost differences divided by the sum of extra interruptions. This differs from changing the selected cutoff at each price.

For both comparisons the full-sample 95% intervals use 20,000 paired resamples of 30-day start groups. The booking analysis uses seed 20536 and the shift-start analysis uses 20535. For the balanced sensitivity, the paired means on 32 common stations enter a Student t interval over seven and eleven nonoverlapping dates respectively. Tardiness adds delays across task milestones, measured in task-shifts. A 12-hour task-shift of tardiness does not imply a 12-hour delay to final completion.

The 4 h and 6 h eligibility thresholds select the same initialization times on the six-hour decision and issue grid. The 8 h and 12 h thresholds likewise select the same times. The lag check therefore uses two archived streams for the four reported labels. The standalone verification retains the original split by decision time and reports a boundary-purged sensitivity. For the primary package model the 44 observations whose 12-hour windows crossed the fitting boundary were removed before fitting.

## Separate prices for withdrawals and interruptions

From the root of the computational archive, use the pinned environment and run

    python -B analysis/review_closure/split_charges.py --out repriced

The default inputs are the two epoch tables in `outputs`, the archived forecast extracts in `archive`, and `analysis/uncertainty/package_dates.csv`. Alternatively, specify `--inputs`, `--archive`, and `--dates` to use a fresh copy. Running immediately after `booking_evidence.py` in the same results folder also checks the paired package records and the common-price intervals against that calculation.

The two advance-booking policies use the same 15 m/s forecast cutoff selected in the calibration period with a common charge of 0.5 L. Both use the same archived forecast at a given decision. Their schedules may diverge after the first change. The honor policy retains each booking through completion. The automatic policy revokes the booking when a forecast for any required remaining shift exceeds the cutoff. It counts a withdrawal before the first attempt under the current booking and an interruption once an attempt has occurred under that booking. An attempt can fail to advance the work. A new booking resets the attempt indicator.

The calculation retains all first and later test packages eligible for the paired comparison. It checks nine event counts per package and policy against an independent scalar scheduler. The event histories remain fixed when the two charges vary. No cutoff is reselected and no discretionary choice to pay a fee is simulated.

- `split_charge_paths.csv` gives the paired policy counts by station and package start. Time groups use the integer part of the Unix start hour divided by 720.
- `split_charges.csv` reports automatic revision minus honoring the booking. A positive difference means revision costs more. Each fee is in units of L per event. Field `mean_diff` and its bounds are in L per package. Total differences are in L across the indicated sample. Avoided exposures are honor minus revise. Extra idle time and aggregate task tardiness are revise minus honor.

The nonfee cost difference in hundredths of L is 2 times extra idle shifts plus 30 times extra late task-shifts minus 125 times avoided exposure shifts. The programs check that every test path finishes. In a fixed 60-shift hire the extra idle shifts then equal the avoided exposure shifts. For each fee pair, the calculation adds the relevant event charges to the nonfee difference.

Within each period, 20,000 draws resample the observed number of 30-day start groups with replacement and retain every station and both policies in each selected group. The same draws apply to all four price combinations within the period. The estimate for each draw is the sum of paired differences divided by the resampled package count. Bounds are the 2.5th and 97.5th percentiles. NumPy default_rng uses seed 20536 at the start of each period. These descriptive intervals condition on fixed policies and few start groups. Adjacent groups can share calendar weather when their package starts differ. The calculation does not measure the value of an option to decide whether to change a booking.

## Task completion and settlement

The two assignment experiments use different information and actions. For the advance-booking experiment, task_history.py uses the common archived issue/valid-time extracts and re-enters the durations, deadlines, dependencies and tie rules in an independent event loop. It compares each of 785 paired packages against the aggregate counts from the stage simulator, then saves ten task rows per pair. In task_paths.csv the shift indices are one-based. The worked example uses station 242 at epoch_start_hours 482136, the January 1, 2025 package. The two first tasks finish at 2 and 4 under both rules. Only the eight remaining tasks appear in Figure 7(b). Task_totals and task_accounting report counts and costs for each period. Grouping by realized changes in exposure is descriptive. These groups are unknown at decision time. All 309 and 476 test packages enter the means.

For shift-start dispatch, settlement.py replays the probability grid and the option to ignore forecasts at the base prices. Terminal adds one reference loss per uncompleted task-shift at the end of shift 60. Release_only subtracts idle hire after completion with the original rounded deadlines and original horizon. Release_ceil_dry also rounds deadlines upward and finishes residual work in hypothetical calm conditions. The contract comparison keeps the rule at 0.50 and subtracts ignoring the forecast in each settlement. The term full_nearest in settlement_contrasts is independently reproduced from the contract experiment. Figure 6(a,b) also compares the fixed rolling rule with keeping active tasks under exactly the same trigger for starts.

## Phase-specific disruption tests

The scalar scheduler in analysis/review_closure/phase_test.py reuses the archive reader. It calculates assignments, progress, fees, deadlines and paired intervals independently. It compares 3,925 one-crane policy outcomes to seven fields from the vector calculation at the original 12 m/s definition. It then contrasts a 12 m/s outcome until one successful shift followed by 20 m/s, with 12 throughout and 20 throughout. All comparisons use the same realized gusts and fixed forecast policy on each side. The current, wait, honor and revise rows use 15 m/s. The screen12 and screen18 controls use only the current forecast to admit new work at a cutoff of 12 or 18 m/s. Costs use L per package. In phase_results.csv the failure, late and change differences and fee_free are totals. The interval is for the mean after fees. Full-sample intervals resample 30-day groups (seed 20536, 20,000 draws), while balanced intervals use the t distribution over disjoint cohort means. These are constructed sensitivity cases.

## Two-limit alignment, delay contracts and seasonal stability

`analysis/review_closure/phase_contract_audit.py` extends the phase tests without altering the main simulator outputs. It first reproduces all 3,925 base trajectories against `stage_packages.csv` and cross-checks overlapping rows against `phase_results.csv`. It then applies the observed 12/20 m/s start–continuation rule under the unadjusted 15/15 forecast screen, the phase-matched 15/20 and 15/∞ screens, a restart reset, and both rules retuned on 2024 packages. `phase_aligned_results.csv` holds the 26 paired rows. The same script reprices fixed 15 m/s schedules under milestone-summed and final-makespan delay tariffs and retunes both policies on 2024 packages; `contract_delay_pricing.csv` holds the 14 rows. `leave_one_group_out.csv` omits each 30-day start group in turn. `phase_contract_summary.json` records the trajectory count, tuned cutoffs and row counts.

## Holding new bookings constant

The independent calculation in analysis/review_closure/update_only.py reconstructs forecast blocks from the cycle, valid time and station, uses the supplied observations and package roster, and checks 1,570 base paths, eight paired phase contrasts, 14 delay comparisons and 18 group omissions. Figure 9 draws from phase_aligned_results.csv, update_only.csv and contract_delay_pricing.csv. The update-only rule applies the 20 m/s continuation screen to existing reservations only. New and replacement bookings still use 15 throughout. The next contrast also changes those bookings. These are ordered differences.

The verified_choices.csv and tail_pricing.csv price fields use hundredths of L per late final shift or the label task for 0.30 L per late task-shift. The completion check finishes remaining work from shift 61 in deadline order with no further wind failures, fees or change in hire accounting. It extends delay charges. The first switch indicates whether this convention enters tuning, the second whether it enters scoring. The raw weather fields are outside the reconstruction. Reproduction tests implementation and arithmetic under the stated assumptions.


## Interruption decisions and Figure 8

After update_only.py, run analysis/review_closure/interruption_window.py with
the same two arguments. It uses the existing roster and issued forecasts.
This exploratory comparison keeps the five-shift search for new bookings and
the full check before the first attempt. After any attempt, the added policy
checks only the current shift. The baseline checks the nominal remaining task.
The 15 m/s trigger and the 12 m/s station-event threshold stay fixed.

The three new files share the interruption_ prefix in analysis/review_closure.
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
