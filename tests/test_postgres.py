"""Only run against explicitly provisioned disposable CI PostgreSQL."""
import os
import pytest
from autointel.db import Database

@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"),reason="Dedicated temporary test PostgreSQL not provisioned")
def test_postgres_snapshot_and_json(prepared,evaluated):
    frame,quality=prepared
    _,report,vals=evaluated
    db=Database(url=os.environ["TEST_DATABASE_URL"])
    db.populate(frame,vals,quality,report)
    assert db.listings({"make":"honda"},"price_asc",3)["total"]==160
    assert len(db.facets("honda")["model"])==1
    assert db.facets("honda",model="accord")["trim"]==[{"value":"unknown","n":160}]
    assert db.listings({"make":"honda","model":"accord","trim":"unknown"})["total"]==160
    assert isinstance(db.analytics({})["summary"]["avg_price"],float)
    assert db.get_meta()["quality"]["clean_rows"]==320
