# Wind forecasts and crane bookings

**[Use version 2.0.0](v2/README.md)** for the current simulations. The [Zenodo record](https://doi.org/10.5281/zenodo.25177642) and [GitHub release](https://github.com/Johnsonlijian/aic-weather-decision/releases/tag/v2.0.0) provide the same self-contained archive. Select **aic-weather-decision-2.0.0.zip** for reproduction. GitHub's automatically generated source downloads include earlier work as well.

The current analysis separates choosing a crane shift from changing an existing booking. Paired simulations use archived wind forecasts and station observations for 309 earlier and 476 later work packages. The work packages and contract terms are simulated.

## Run the analysis

In a clean Python 3.12 environment, start at the repository root.

    cd v2
    python -m pip install -r requirements.txt
    python -B run_reproduction.py --work recomputed

The calculation runs offline. See the [guide to results](v2/README.md) and the [runbook](v2/REPRODUCIBLE_RUNBOOK.md). The report in recomputed/verification.json covers the reference outputs and all nine figures. For a quick integrity check run python -B run_reproduction.py --verify-only inside v2.

## Cite this version

Ren, L. (2026). *Wind forecasts and crane bookings* (2.0.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25177642

The [MIT license](v2/LICENSE) applies to code. [Data sources and reuse terms](v2/DATASETS_AND_LINKS.csv) distinguish adapted KNMI observations under CC BY 4.0 from NOAA/NCEP GFS data.

## Earlier calculations

The original project files outside v2 are retained for the [September archive](https://doi.org/10.5281/zenodo.22803783). The [September snapshot](https://github.com/Johnsonlijian/aic-weather-decision/tree/83937174ed995041e566608768a198c1f59afa18) preserves its citation and environment. Use the scripts and dependency list inside v2 together for the current results.
