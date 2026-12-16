"""One reproducible command: validate raw data, train, publish snapshot and metrics."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import time
import tempfile
import os
import joblib
from .config import DATA_DIR,RAW_DIR
from .etl import read_source
from .model import evaluate
from .db import Database

def run(input_path:Path,output:Path,max_train:int=100000):
    start=time.perf_counter()
    df,quality=read_source(input_path)
    print(f"Cleaned {quality['clean_rows']:,} / {quality['raw_rows']:,} rows",flush=True)
    artifact,report,valuations=evaluate(df,max_train)
    output.mkdir(parents=True,exist_ok=True)
    quality["holdout_valuations"]=len(valuations)
    quality["scored_holdout_rows"]=int(valuations.deal_score.notna().sum())
    quality["price_anomaly_rows"]=int(valuations.deal_score.isna().sum())
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        tmp=Path(tmp)
        # Build local database out of sight; atomically publish only a succeeding pipeline.
        db=Database(tmp/"market.sqlite",url="")
        db.populate(df,valuations,quality,report)
        joblib.dump(artifact,tmp/"model.joblib",compress=3)
        if os.getenv("DATABASE_URL"):
            Database(url=os.environ["DATABASE_URL"]).populate(df,valuations,quality,report)
        quality["pipeline_seconds"]=round(time.perf_counter()-start,2)
        for name,payload in [("quality.json",quality),("model_report.json",report)]:
            (tmp/name).write_text(json.dumps(payload,indent=2,allow_nan=False))
        for name in ("market.sqlite","model.joblib","quality.json","model_report.json"):
            (tmp/name).replace(output/name)
    print(json.dumps({"quality":quality,"selected":report["selected_model"],"test":report["test"]},indent=2))
    return quality,report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",type=Path,default=RAW_DIR/"vehicles.csv")
    p.add_argument("--output",type=Path,default=DATA_DIR)
    p.add_argument("--max-train",type=int,default=100000)
    args=p.parse_args()
    if not args.input.is_file(): p.error(f"Missing {args.input}. Download the source CSV; see README.")
    if args.max_train<100:p.error("--max-train must be >=100")
    run(args.input,args.output,args.max_train)

if __name__=="__main__":main()
