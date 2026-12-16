import pandas as pd
import pytest
from autointel.etl import clean,read_source
from autointel.config import FEATURES

def test_clean_quality_and_no_private_fields(prepared):
    df,q=prepared
    assert q["raw_rows"]==q["clean_rows"]==320
    assert df.id.is_unique
    assert set(FEATURES)<=set(df.columns)
    assert not {"VIN","vin","description","url","image_url","address_street"}&set(df.columns)
    assert set(df.make)=={"honda","toyota"}
    assert df.posted_at.is_monotonic_increasing

def test_invalid_duplicate_unknown_and_vin(fixture_raw):
    d=fixture_raw.head(5).copy()
    d.loc[d.index[0],"VIN"]="1HGCM82633A004352"
    d.loc[d.index[1],"VIN"]="1HGCM82633A004352"
    d.loc[d.index[2],"price"]=0
    d.loc[d.index[3],"condition"]=None
    same=d.iloc[[4]].copy();same["id"]="12345"
    df,q=clean(pd.concat([d,same,d.iloc[[4]]],ignore_index=True))
    assert q["invalid_rows_removed"]==1
    assert q["duplicate_vins_removed"]==1
    assert q["duplicate_listing_ids_removed"]==1
    assert q["duplicate_fingerprints_removed"]==1
    assert len(df)==3 and "unknown" in df.condition.values

def test_schema_error():
    with pytest.raises(ValueError,match="Missing required"):
        clean(pd.DataFrame({"price":[1000]}))

def test_read_source_checksum_and_column_pruning(fixture_raw,tmp_path):
    d=fixture_raw.copy();d["description"]="test-only private text"
    path=tmp_path/"tiny.csv";d.to_csv(path,index=False)
    df,q=read_source(path)
    assert len(q["input_sha256"])==64 and "description" not in df

def test_empty_data_rejected(fixture_raw):
    d=fixture_raw.copy();d["price"]=1
    with pytest.raises(ValueError,match="No valid"):
        clean(d)


def test_contact_pattern_redaction(fixture_raw):
    rows=fixture_raw.copy();rows.loc[0,"model"]="vehicle test@example.invalid";rows.loc[1,"condition"]="http://example.invalid"
    frame,q=clean(rows)
    assert q["contact_pattern_redactions"]["model"]==1
    assert q["contact_pattern_redactions"]["condition"]==1
    assert len(frame)==len(rows)-1
