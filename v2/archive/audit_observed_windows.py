"""Reconstruct held and fitted gust labels directly from the upstream KNMI text files."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

HOUR_NS = 3_600_000_000_000
LIMITS = [9., 12., 13., 16.5, 20.]


def observed(station, raw, receipt):
    frames = []
    for path in sorted(raw.glob(f"{station}_*.txt")):
        data = path.read_bytes()
        if not data.strip():
            continue
        header = next(line for line in data.splitlines() if line.lstrip().startswith(b"# STN,"))
        names = header.lstrip(b"# ").decode("ascii").replace(" ", "").split(",")
        df = pd.read_csv(path, comment="#", names=names, usecols=["STN","YYYYMMDD","HH","FX"], skipinitialspace=True)
        assert df.STN.eq(station).all() and df.HH.between(1,24).all()
        hour = pd.to_datetime(df.YYYYMMDD.astype(str),format="%Y%m%d",utc=True).dt.as_unit("ns").astype("int64") // HOUR_NS + df.HH
        frames.append(pd.Series(df.FX.to_numpy(dtype=float)*.1, index=hour))
        receipt.append({"file":path.name, "bytes":len(data), "sha256":hashlib.sha256(data).hexdigest()})
    if not frames:
        raise ValueError(f"No station text files for {station}")
    series = pd.concat(frames)
    assert not (series.groupby(level=0).nunique()>1).any(), f"Conflicting duplicates for {station}"
    return series[~series.index.duplicated(keep="first")]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--epochs",type=Path,required=True)
    ap.add_argument("--knmi",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    keys=["station_id","epoch","split"]
    for hours in [6,12,24]:
        keys += [f"obs_max_gust_L{hours}"] + [f"L{hours}_thr{x}" for x in LIMITS]
    early=pd.read_csv(args.epochs/"epochs_multi3.csv",usecols=keys)
    later=pd.read_csv(args.epochs/"epochs_holdout.csv",usecols=keys).assign(split="LATER")
    rows,files=[],[]
    for station, data in pd.concat([early,later],ignore_index=True).groupby("station_id"):
        source=observed(station,args.knmi,files)
        h=pd.to_datetime(data.epoch,utc=True).dt.as_unit("ns").astype("int64").to_numpy()//HOUR_NS
        block=source.reindex((h[:,None]+np.arange(1,25)).ravel()).to_numpy().reshape(-1,24)
        for hours in (6,12,24):
            maxima=block[:,:hours].max(axis=1)
            error=np.abs(maxima-data[f"obs_max_gust_L{hours}"].to_numpy())
            disagree=np.stack([(maxima>x) != data[f"L{hours}_thr{x}"].to_numpy() for x in LIMITS],axis=1)
            for period in pd.unique(data.split):
                sel=data.split.to_numpy()==period
                rows.append({"station":int(station),"split":period,"horizon_h":hours,"windows":int(sel.sum()),
                             "incomplete":int(np.isnan(maxima[sel]).sum()),"maximum_abs_error_ms":float(error[sel].max()),
                             "errors_over_1e_9":int((error[sel]>1e-9).sum()),"thresholds_checked":int(sel.sum())*len(LIMITS),
                             "threshold_mismatches":int(disagree[sel].sum())})
    a=pd.DataFrame(rows)
    args.out.mkdir(parents=True,exist_ok=True)
    a.to_csv(args.out/"knmi_reconstruction.csv",index=False)
    pd.DataFrame(files).to_csv(args.out/"knmi_input_sha256.csv",index=False)
    print(a.groupby("horizon_h")[["windows","incomplete","errors_over_1e_9","thresholds_checked","threshold_mismatches"]].sum())
    assert (a[["incomplete","errors_over_1e_9","threshold_mismatches"]]==0).all().all()


if __name__=="__main__":
    main()
