"""Explicitly load a PostgreSQL instance from a trusted local prepared snapshot."""
import os
import sqlite3
import pandas as pd
from autointel.config import DATA_DIR
from autointel.db import Database

def main():
    url=os.getenv("DATABASE_URL")
    if not url:raise SystemExit("Set DATABASE_URL to the intended dedicated AutoIntel instance.")
    src=Database(DATA_DIR/"market.sqlite",url="")
    if not src.exists:raise SystemExit("Restore or build the local snapshot first.")
    with sqlite3.connect(src.path) as conn:
        data=pd.read_sql_query("""SELECT l.id,l.source_listing_id AS source_id,ma.name AS make,
        mo.name AS model,l.year,l.mileage,l.price,l.transmission,l.drive,l.body,loc.state,loc.region,
        l.fuel,l.condition,l.title_status,l.posted_at FROM listings l JOIN models mo ON l.model_id=mo.id
        JOIN makes ma ON ma.id=mo.make_id JOIN locations loc ON l.location_id=loc.id""",conn)
        values=pd.read_sql_query("SELECT listing_id AS id,estimate,low,high,deal_score,deal_category,difference FROM valuations",conn)
    meta=src.get_meta()
    Database(url=url).populate(data,values,meta["quality"],meta["model"])
    print(f"Loaded {len(data):,} records into the configured PostgreSQL database.")
if __name__=="__main__":main()
