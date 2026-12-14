"""Reproduce numerical tables and nine figures from included inputs in an empty directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pandas as pd
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parent


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_manifest():
    members = {}
    for line in (ROOT / "MANIFEST_SHA256.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if sha(ROOT / name) != digest:
            raise ValueError(f"Checksum mismatch for {name}")
        members[name] = digest
    print(f"Verified {len(members)} distributed file checksums.", flush=True)
    return members


def check_output(ref, calculated):
    if ref.name.endswith((".csv", ".csv.gz")):
        pd.testing.assert_frame_equal(pd.read_csv(ref), pd.read_csv(calculated), check_exact=False,
                                      check_dtype=True, rtol=1e-10, atol=1e-10)
    elif ref.suffix == ".json":
        a = json.loads(ref.read_text(encoding="utf-8"))
        b = json.loads(calculated.read_text(encoding="utf-8"))
        if ref.name == "uncertainty_settings.json":
            for obj, folder in [(a, ref.parent), (b, calculated.parent)]:
                assert obj.pop("run_sha256") == sha(folder.parent / "package" / "selected_runs.csv")
        assert a == b, ref.name
    else:
        assert ref.read_text(encoding="utf-8") == calculated.read_text(encoding="utf-8"), ref.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path("recomputed"), help="New or empty working directory")
    parser.add_argument("--verify-only", action="store_true", help="Verify all distributed file hashes and exit")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled.")
    members = verify_manifest()
    if args.verify_only:
        return
    work = args.work.resolve()
    if work.exists() and any(work.iterdir()):
        parser.error("--work must point to a new or empty directory")
    work.mkdir(parents=True, exist_ok=True)
    for name in members:
        if (name.startswith(("analysis/", "illustrations/")) or name in
            ("archive/window_availability.py","archive/package_availability.py")) and name.endswith(".py"):
            dest = work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
    (work / "illustrations/derived").mkdir(parents=True)
    (work / "illustrations/figures").mkdir(parents=True)
    env = {**os.environ, "MPLCONFIGDIR": str(work / ".matplotlib"), "PYTHONUTF8": "1"}
    def execute(script, *args):
        print(f"Running {script}", flush=True)
        with (work / "run.log").open("a", encoding="utf-8") as log:
            log.write(f"\n=== {script} ===\n")
            log.flush()
            subprocess.run([sys.executable, "-B", str(work / script), *map(str, args)], env=env,
                           cwd=work, check=True, stdout=log, stderr=subprocess.STDOUT)
    t0 = time.monotonic()
    unc = work / "analysis/uncertainty"
    pkg = work / "analysis/package"
    execute("analysis/uncertainty/audit_support.py", "--source", ROOT, "--message-extracts", ROOT / "archive")
    execute("analysis/window/window_replay.py", "--data", ROOT / "outputs", "--out", work / "analysis/window")
    execute("archive/window_availability.py", "--inputs", ROOT/"outputs", "--flags",
            ROOT/"archive/window_forecast_flags.csv", "--out", work/"archive")
    execute("archive/package_availability.py", "--inputs", ROOT/"outputs", "--flags",
            ROOT/"archive/window_forecast_flags.csv", "--dates", unc/"package_dates.csv", "--out", work/"archive")
    execute("analysis/package/replay.py", "--original", ROOT, "--out", pkg,
            "--partial-cal-keys", unc / "partial_forecast_windows.csv")
    execute("analysis/package/independent_scalar_check.py", "--original", ROOT, "--out", pkg)
    execute("analysis/uncertainty/paired_uncertainty.py")
    execute("analysis/uncertainty/switch_uncertainty.py")

    execute("illustrations/scripts/window_figures.py", ROOT)
    execute("illustrations/scripts/prepare_tables.py")
    extension = work / "analysis/review_closure"
    inputs = ["--inputs", ROOT/"outputs", "--archive", ROOT/"archive",
              "--dates", unc/"package_dates.csv", "--out", extension]
    execute("analysis/review_closure/advance_booking.py", *inputs)
    execute("analysis/review_closure/reservation_check.py", *inputs, "--matched", pkg/"matched_triggers.csv")
    execute("analysis/review_closure/booking_evidence.py", *inputs, "--affine",pkg/"affine_package_costs.csv.gz")
    execute("analysis/review_closure/split_charges.py", *inputs)
    execute("analysis/review_closure/window_evidence.py", *inputs)
    execute("analysis/review_closure/selection_risk.py", "--affine", pkg/"affine_package_costs.csv.gz", "--out", extension)
    execute("analysis/review_closure/decision_stages.py", *inputs)
    execute("analysis/review_closure/task_history.py", *inputs)
    execute("analysis/review_closure/booking_outcomes.py", extension)
    execute("analysis/review_closure/fee_comparisons.py", ROOT, work/"analysis")
    execute("analysis/review_closure/shift_comparators.py", "--package",pkg,"--dates",unc/"package_dates.csv","--out",extension)
    execute("analysis/package/plot_fee.py")
    execute("analysis/review_closure/plot_reservation.py", "--data", extension, "--out", work/"illustrations/figures")
    execute("analysis/contracts/contract_bridge.py","--inputs",ROOT/"outputs","--out",work/"analysis/contracts")
    execute("analysis/package/settlement.py", ROOT/"outputs", work/"analysis")
    execute("analysis/review_closure/phase_test.py", ROOT, work/"analysis")
    execute("analysis/review_closure/phase_contract_audit.py", ROOT, work/"analysis")
    execute("analysis/review_closure/update_only.py", ROOT, work/"analysis")
    execute("analysis/review_closure/interruption_window.py", ROOT, work/"analysis")
    execute("illustrations/scripts/plot_figure9.py", "--data", extension, "--out", work/"illustrations/figures")
    execute("illustrations/scripts/plot_figure8.py", "--data", extension, "--out", work/"illustrations/figures")
    execute("analysis/historical/compare.py", ROOT, work/"analysis")
    compared = []
    for name in members:
        if not name.startswith(("analysis/", "illustrations/derived/", "archive/window_availability_",
                                "archive/package_availability.csv")):
            continue
        if not name.endswith((".csv", ".csv.gz", ".json", ".tex")):
            continue
        if name == "analysis/uncertainty/input_sha256.json":
            continue  # hashes for the original manifests, which are external
        if name == "analysis/package/partial_forecast_windows.csv":
            target = unc / "partial_forecast_windows.csv"
        else:
            target = work / name
        check_output(ROOT / name, target)
        compared.append(name)
    images, pixel_matches, vector_hashes = [], {}, {}
    for n in range(1, 10):
        for ext, signature in (("svg", b"<?xml"), ("pdf", b"%PDF-"), ("png", b"\x89PNG\r\n\x1a\n")):
            directory = pkg if n == 6 else work / "illustrations/figures"
            path = directory / f"Figure_{n}.{ext}"
            with path.open("rb") as stream:
                assert stream.read(len(signature)) == signature, path
            assert path.stat().st_size > 4000, path
            images.append(path.relative_to(work).as_posix())
            if ext in ("pdf", "svg"):
                vector_hashes[images[-1]] = sha(path) == sha(ROOT / images[-1])
            if ext == "png":
                with Image.open(path) as current, Image.open(ROOT/path.relative_to(work)) as reference:
                    identical = current.size == reference.size and ImageChops.difference(
                        current.convert("RGBA"), reference.convert("RGBA")).getbbox(alpha_only=False) is None
                    pixel_matches[str(n)] = identical
    if not all(pixel_matches.values()):
        raise ValueError(f"Regenerated PNG pixels differ: {pixel_matches}")
    report = {"input_checksums":len(members), "compared_outputs":compared, "generated_figures":images,
              "reference_png_pixels_identical":pixel_matches,
              "vector_bytes_identical":vector_hashes,
              "elapsed_seconds":round(time.monotonic()-t0,1), "status":"PASS"}
    (work / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: reproduced {len(compared)} reference tables and metadata files, regenerated nine PDF/SVG/PNG figures. "
          f"Detailed report in {work / 'verification.json'}", flush=True)


if __name__ == "__main__":
    main()
