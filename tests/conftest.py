from pathlib import Path
import os
import pytest
import pandas as pd
from autointel.etl import clean
from autointel.model import evaluate
from autointel.db import Database

@pytest.fixture(scope="session")
def fixture_raw():
    """Test-only generated rows. Never installed into the consumer snapshot."""
    rows=[]
    for i in range(320):
        rows.append({"id":str(i+1),"manufacturer":"Honda" if i%2 else "Toyota",
                     "model":"accord" if i%2 else "camry","year":2008+i%15,
                     "odometer":25000+i*333,"price":12000+(i%15)*870-i*8,
                     "transmission":"automatic","drive":"fwd","type":"sedan","state":"wa",
                     "region":"seattle","fuel":"gas","condition":"good","title_status":"clean",
                     "posting_date":f"2026-10-{1+i//16:02d}T15:00:00Z","VIN":None})
    return pd.DataFrame(rows)

@pytest.fixture(scope="session")
def prepared(fixture_raw):
    return clean(fixture_raw)

@pytest.fixture(scope="session")
def evaluated(prepared):
    frame,quality=prepared
    return evaluate(frame,max_train=1000)

@pytest.fixture(scope="session")
def test_db(tmp_path_factory,prepared,evaluated):
    frame,quality=prepared
    artifact,report,valuations=evaluated
    db=Database(tmp_path_factory.mktemp("market")/"test.sqlite",url="")
    db.populate(frame,valuations,quality,report)
    return db

@pytest.fixture()
def isolated_api(monkeypatch,test_db,evaluated,tmp_path):
    import joblib
    from autointel import api
    path=tmp_path/"model.joblib"
    joblib.dump(evaluated[0],path)
    monkeypatch.setattr(api,"db",test_db)
    monkeypatch.setattr(api,"ARTIFACT",path)
    api.load_artifact.cache_clear()
    yield api.app
    api.load_artifact.cache_clear()
