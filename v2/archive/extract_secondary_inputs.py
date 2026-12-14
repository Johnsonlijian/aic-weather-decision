"""Build compact paired-window and lag-sensitivity inputs from the archived epoch reconstructions."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd

def hours(series):
    return pd.to_datetime(series,utc=True).to_numpy(dtype="datetime64[h]").astype("int64")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    stamps={}
    def read(name):
        path=a.source/"outputs"/name
        stamps[name]=hashlib.sha256(path.read_bytes()).hexdigest()
        t=pd.read_csv(path,usecols=['station_id','epoch','run_issue','obs_max_gust_L12','block_max_L12','split'])
        t['hour']=hours(t.pop('epoch'));t['issue']=hours(t.pop('run_issue'))
        assert not t.duplicated(['station_id','hour']).any()
        return t
    key=['station_id','hour']
    a6,a3=read("epochs_samp6.csv"),read("epochs_samp3.csv")
    paired=a6.merge(a3,on=key,validate="1:1",suffixes=('_6','_3')).sort_values(key)
    assert (paired.issue_6==paired.issue_3).all()
    assert (paired.obs_max_gust_L12_6==paired.obs_max_gust_L12_3).all()
    assert (paired.block_max_L12_3>=paired.block_max_L12_6-1e-10).all()
    reduced=paired[key+['issue_6','obs_max_gust_L12_6','block_max_L12_6','block_max_L12_3']].copy()
    reduced.columns=key+['issue','observed','gust6','enriched']
    reduced.to_csv(a.out/'matched_sampling.csv.gz',index=False)
    # Identical paired lags on this archive use the very same rows and model inputs.
    for base,comp in [(4,6),(8,12)]:
        ids=['station_id','hour','issue','split','obs_max_gust_L12','block_max_L12']
        left=read(f"epochs_lat{base}.csv")[ids].sort_values(key).reset_index(drop=True)
        right=read(f"epochs_lat{comp}.csv")[ids].sort_values(key).reset_index(drop=True)
        pd.testing.assert_frame_equal(left,right,check_exact=True)
        left.to_csv(a.out/f'lag{base}.csv.gz',index=False)
    (a.out/'secondary_upstream_hashes.json').write_text(json.dumps(stamps,indent=2)+'\n',encoding='utf-8')
    maps=set()
    for manifest in ('gfs_gust_manifest_multi.jsonl','gfs_gust_manifest_multi00.jsonl','gfs_gust_manifest_newperiod.jsonl'):
        with (a.source/'outputs'/manifest).open(encoding='utf-8') as stream:
            for line in stream:
                for station in json.loads(line)['stations']:
                    maps.add(tuple(station[k] for k in ('station_id','latitude','longitude','grid_latitude','grid_longitude')))
    sites=pd.DataFrame(sorted(maps),columns=['station_id','latitude','longitude','grid_latitude','grid_longitude'])
    assert not sites.station_id.duplicated().any()
    sites.to_csv(a.out/'station_grid.csv',index=False)
if __name__=='__main__':main()
