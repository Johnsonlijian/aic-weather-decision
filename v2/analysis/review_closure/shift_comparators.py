"""Cost of the fixed interruption rule against two operational alternatives."""
from pathlib import Path
import argparse
import numpy as np
import pandas as pd
from advance_booking import paired_interval
from booking_evidence import interval_means

KEYS=["station","epoch_start_hours"]
def main(args):
    runs=pd.read_csv(args.package/"selected_runs.csv").query("scenario=='base'")
    dates=pd.read_csv(args.dates)
    synced=dates[dates.synchronized_disjoint & dates.split.isin(["TEST","LATER"])]
    common=set.intersection(*[set(g.station) for _,g in synced.groupby(["split","epoch_start_hours"])])
    assert len(common)==32
    rows=[]
    for period in ("TEST","LATER"):
        def select(controller):
            sub=runs[(runs.split==period)&(runs.controller==controller)].set_index(KEYS).sort_index()
            assert sub.index.is_unique
            if controller!="no_weather":
                assert sub.tuned_param.eq("p0.5").all()
            return sub
        roll=select("calibrated")
        keep=select("calibrated_static")
        blind=select("no_weather")
        assert roll.index.equals(keep.index) and roll.index.equals(blind.index)
        starts=roll.index.to_frame(index=False)
        shared=synced[(synced.split==period)&synced.station.isin(common)]
        members=roll.index.isin(shared.set_index(KEYS).index)
        for comparator,ref in [("blind",blind),("keep",keep)]:
            assert ref.cancellations.eq(0).all()
            paths=starts.assign(intercept=(roll.cost-.5*roll.cancellations-ref.cost).to_numpy(),
                                extra=roll.cancellations.to_numpy(),keep_minus_blind=(keep.cost-blind.cost).to_numpy())
            for support,part in [("all",paths),("disjoint",paths.loc[members])]:
                for price in (0,.5,1,2,8):
                    diff=part.intercept+price*part.extra
                    dates0=part.epoch_start_hours
                    if support=="all":
                        lo,hi=paired_interval(diff,dates0,seed=20535)
                    else:
                        _,lo,hi=interval_means(diff.groupby(dates0).mean())
                    rows.append(dict(period=period,reference=comparator,support=support,n=len(part),
                                     fee=price,mean=diff.mean(),lo=lo,hi=hi,extra=part.extra.mean(),
                                     keep_minus_blind=part.keep_minus_blind.mean(),
                                     crossing=-part.intercept.sum()/part.extra.sum(),
                                     cheaper=int((diff< -1e-8).sum()),equal=int((abs(diff)<=1e-8).sum()),
                                     dearer=int((diff>1e-8).sum())))
    table=pd.DataFrame(rows)
    table.to_csv(args.out/"shift_comparators.csv",index=False,float_format="%.12g",lineterminator="\n")
    print(table.query("fee==2").round(4).to_string(index=False))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("package","dates","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    main(parser.parse_args())

