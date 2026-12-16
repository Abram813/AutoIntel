"""Deterministic cleaning of the authorized historical source. No live scraping."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
import numpy as np
import pandas as pd
from .config import SOURCE_NAME, SOURCE_LICENSE, SOURCE_URL, SOURCE_ID

COLUMN_MAP = {"id":"source_id","manufacturer":"make","model":"model","year":"year",
              "odometer":"mileage","price":"price","transmission":"transmission","drive":"drive",
              "type":"body","state":"state","region":"region","fuel":"fuel","condition":"condition",
              "title_status":"title_status","posting_date":"posted_at","VIN":"vin"}
REQUIRED = {"id", "manufacturer", "model", "year", "odometer", "price", "posting_date"}
CATEGORIES = ["make","model","transmission","drive","body","state","region","fuel","condition","title_status"]
ALIASES = {"mercedes benz":"mercedes-benz", "mercedes":"mercedes-benz", "vw":"volkswagen",
           "chevy":"chevrolet", "4wd":"4wd", "awd":"awd"}
# Free-form model labels can occasionally contain contact strings. Drop those
# records instead of publishing or learning the string. No raw VIN copied.
PRIVATE_PATTERN = r"(?i)(?:https?://|www\.|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|(?<!\d)(?:\+?1[- .]?)?\(?\d{3}\)?[- .]\d{3}[- .]\d{4}(?!\d)|(?<!\d)\d{10}(?!\d)|\b[A-HJ-NPR-Z0-9]{17}\b)"
OUTPUT = ["id","source_id","make","model","year","mileage","price","transmission","drive","body",
          "state","region","fuel","condition","title_status","posted_at"]

def clean_text(s: pd.Series) -> pd.Series:
    return (s.astype("string").fillna("unknown").str.strip().str.lower()
            .str.replace(r"\s+", " ", regex=True).replace({"":"unknown","nan":"unknown","none":"unknown"}))

def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    raw = raw.copy()
    missing = REQUIRED - set(raw.columns)
    if missing:
        raise ValueError(f"Missing required dataset columns: {sorted(missing)}")
    for col in COLUMN_MAP:
        if col not in raw: raw[col] = pd.NA
    df = raw[list(COLUMN_MAP)].rename(columns=COLUMN_MAP)
    quality = {"raw_rows":len(df), "missing_before":{c:int(df[c].isna().sum()) for c in df}}
    privacy_filtered={}
    for col in CATEGORIES:
        df[col] = clean_text(df[col])
        flagged=df[col].str.contains(PRIVATE_PATTERN,regex=True,na=False) | df[col].str.len().gt(150)
        privacy_filtered[col]=int(flagged.sum())
        df.loc[flagged,col]="unknown"
    quality["contact_pattern_redactions"]=privacy_filtered
    df["make"] = df["make"].replace(ALIASES)
    df["source_id"] = df["source_id"].astype("string").str.strip()
    df["posted_at"] = pd.to_datetime(df["posted_at"],errors="coerce",utc=True)
    for col in ("year","mileage","price"):
        df[col] = pd.to_numeric(df[col],errors="coerce")
    valid = (df["source_id"].notna() & df["source_id"].ne("") & df["posted_at"].notna()
             & df["year"].between(1980, df["posted_at"].dt.year + 1)
             & df["mileage"].between(0,350000) & df["price"].between(500,150000)
             & df["year"].mod(1).eq(0) & df["mileage"].mod(1).eq(0) & df["price"].mod(1).eq(0)
             & df["make"].ne("unknown") & df["model"].ne("unknown"))
    df = df[valid.fillna(False)].copy()
    quality["invalid_rows_removed"] = quality["raw_rows"] - len(df)
    df = df.sort_values(["posted_at","source_id"],kind="stable")
    before = len(df)
    df = df.drop_duplicates("source_id",keep="first")
    quality["duplicate_listing_ids_removed"] = before-len(df)
    vin = clean_text(df["vin"]).str.upper()
    usable = vin.str.fullmatch(r"[A-HJ-NPR-Z0-9]{17}",na=False)
    dup_vin = usable & vin.where(usable).duplicated(keep="first")
    quality["duplicate_vins_removed"] = int(dup_vin.sum())
    df = df[~dup_vin].copy()
    # Conservative exact fingerprint also deduplicates vehicles without VIN or differently supplied VINs.
    signature = ["make","model","year","mileage","price","transmission","drive","body","state","fuel","condition","title_status"]
    before = len(df)
    df = df.drop_duplicates(signature,keep="first")
    quality["duplicate_fingerprints_removed"] = before-len(df)
    for col in ("year","mileage","price"): df[col]=df[col].astype("int64")
    df["id"] = df["source_id"].map(lambda x: hashlib.sha256(f"{SOURCE_ID}:{x}".encode()).hexdigest()[:24])
    df["posted_at"] = df["posted_at"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    out = df[OUTPUT].reset_index(drop=True)
    if out.empty: raise ValueError("No valid dated listings after cleaning.")
    quality.update(clean_rows=len(out), first_posted=out["posted_at"].min(),last_posted=out["posted_at"].max(),
                   unknown_after={c:int(out[c].eq("unknown").sum()) for c in CATEGORIES},
                   source=SOURCE_NAME,source_url=SOURCE_URL,license=SOURCE_LICENSE,currency="USD",
                   geography="United States", price_semantics="historical asking price")
    return out, quality

def read_source(path: Path) -> tuple[pd.DataFrame,dict]:
    # Only ingest structured fields; descriptions, seller contact, photos and URLs never loaded.
    raw = pd.read_csv(path, usecols=lambda c:c in COLUMN_MAP, dtype={"id":"string","VIN":"string"},
                      low_memory=False)
    df, quality = clean(raw)
    digest=hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda:fh.read(1024*1024),b""): digest.update(chunk)
    quality["input_sha256"]=digest.hexdigest()
    return df,quality
