"""Check cycle selection, lead fields and sampled gust maxima against original GFS manifests."""
import argparse
import json
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import numpy as np
import pandas as pd

HOUR_NS = 3_600_000_000_000
FILES = [("epochs_multi3.csv", ("gfs_gust_manifest_multi.jsonl", "gfs_gust_manifest_multi00.jsonl")),
         ("epochs_holdout.csv", ("gfs_gust_manifest_newperiod.jsonl",))]


def hours(values):
    return pd.to_datetime(values,utc=True).dt.as_unit("ns").astype("int64").to_numpy() // HOUR_NS


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True,help="Directory containing both epoch CSVs and the three JSONL manifests")
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    rows, availability_flags=[], []
    for filename, manifests in FILES:
        cols=["epoch","station_id","run_issue","split","decision_margin_hours"]
        cols += [f"{field}_L{width}" for width in [6,12,24] for field in ["block_max","lead"]]
        frame=pd.read_csv(args.source/filename,usecols=cols)
        if filename=="epochs_holdout.csv":
            frame["split"]="LATER"
        epoch, issued=hours(frame.epoch),hours(frame.run_issue)
        ages=epoch-issued
        assert (ages==frame.decision_margin_hours).all()
        assert (ages%6==0).all() and ages.min()>=4 and ages.max()<=48
        sites={s:i for i,s in enumerate(sorted(frame.station_id.unique()))}
        keys={h:i for i,h in enumerate(sorted(set(issued)))}
        max_lead=int(ages.max()+24)
        shape=(len(keys),max_lead//6+1,len(sites))
        winds=np.full(shape,np.nan)
        published=np.full(shape[:2],np.nan)
        known = set()
        for name in manifests:
            with (args.source/name).open("rb") as stream:
                for line in stream:
                    msg=json.loads(line)
                    run=int(datetime.fromisoformat(msg["issue_time"]).timestamp()/3600)
                    known.add(run)
                    lead=msg["lead_hours"]
                    if run not in keys or not 0 < lead <= max_lead:
                        continue
                    assert lead % 6 == 0 and int(datetime.fromisoformat(msg["valid_time"]).timestamp()/3600)==run+lead
                    i,j=keys[run],lead//6
                    published[i,j]=parsedate_to_datetime(msg["index_last_modified"]).timestamp()/3600
                    for station in msg["stations"]:
                        s=int(station["station_id"])
                        if s in sites:
                            winds[i,j,sites[s]]=station["GUST_ms"]
        known=np.array(sorted(known))
        eligible=known.searchsorted(epoch-4,side="right")-1
        assert (eligible>=0).all()
        cycle_errors=known[eligible]!=issued
        cycle=np.array([keys[h] for h in issued])
        station=frame.station_id.map(sites).to_numpy()
        for horizon in [6,12,24]:
            leads=(ages[:,None]//6 + np.arange(1,horizon//6+1))
            gust=winds[cycle[:,None],leads,station[:,None]]
            time=published[cycle[:,None],leads]
            available=np.isfinite(gust)
            has=available.any(axis=1)
            maximum=np.max(np.where(available,gust,-np.inf),axis=1)
            minlead=np.min(np.where(available,leads*6,9999),axis=1)
            errors=np.abs(maximum-frame[f"block_max_L{horizon}"].to_numpy())
            partial = available.sum(axis=1)<horizon//6
            late = (available & (time>epoch[:,None])).any(axis=1)
            if horizon==12:
                flagged=frame.loc[partial|late,["split","station_id","epoch"]].copy()
                flagged["partial_forecast"] = partial[partial|late]
                flagged["late_index_proxy"] = late[partial|late]
                availability_flags.append(flagged)
            for split in frame.split.unique():
                selected=frame.split.eq(split).to_numpy()
                rows.append({"split":split,"horizon_h":horizon,"station_windows":int(selected.sum()),
                             "not_latest_eligible_cycle":int(cycle_errors[selected].sum()),
                             "no_valid_samples":int((~has[selected]).sum()),
                             "partial_windows":int((available[selected].sum(axis=1)<horizon//6).sum()),
                             "max_absolute_gust_error_ms":float(errors[selected].max()),
                             "errors_over_1e_9":int((errors[selected]>1e-9).sum()),
                             "minimum_lead_mismatches":int((minlead[selected]!=frame.loc[selected,f"lead_L{horizon}"].to_numpy()).sum()),
                             "index_time_missing_for_received_samples":int((available[selected]&~np.isfinite(time[selected])).sum()),
                             "windows_with_index_later_than_decision":int(late[selected].sum()),
                             "index_later_than_decision":int((available[selected]&(time[selected]>epoch[selected,None])).sum())})
    audit=pd.DataFrame(rows)
    args.out.mkdir(parents=True,exist_ok=True)
    audit.to_csv(args.out/"gfs_reconstruction.csv",index=False)
    pd.concat(availability_flags,ignore_index=True).to_csv(args.out/"window_forecast_flags.csv",index=False)
    print(audit.to_string(index=False))
    assert (audit[["not_latest_eligible_cycle","no_valid_samples","errors_over_1e_9","minimum_lead_mismatches"]]==0).all().all()


if __name__=="__main__":
    main()
