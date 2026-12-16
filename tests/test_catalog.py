import sqlite3
import pytest
from autointel.catalog import classify
from autointel.db import Database

@pytest.mark.parametrize("make,raw,expected",[
    ("honda","Honda Accord Sport",("accord","sport")),
    ("honda","accord exl sedan",("accord","ex-l")),
    ("honda","accord sport se",("accord","sport special edition")),
    ("honda","accord sport special edition",("accord","sport special edition")),
    ("honda","accord hybrid touring",("accord","touring")),
    ("honda","accord",("accord","unknown")),
    ("honda","accord premium wheels",("accord","unknown")),
    ("honda","crv ex l",("cr-v","ex-l")),
    ("honda","civic sport touring",("civic","sport touring")),
    ("nissan","rogue sport sv",("rogue sport","sv")),
    ("ford","bronco sport badlands",("bronco sport","badlands")),
    ("hyundai","santa fe sport",("santa fe sport","unknown")),
    ("mitsubishi","outlander sport se",("outlander sport","se")),
    ("honda","unrecognized vehicle sport",("unclassified","unknown")),
])
def test_seller_labels(make,raw,expected):
    assert classify(make,raw)==expected

def test_trim_facets_and_original_model_label(tmp_path,prepared,evaluated):
    frame,quality=prepared
    frame=frame.copy()
    honda=frame.index[frame.make=="honda"]
    frame.loc[honda[:4],"model"]=["accord sport","honda accord sport","accord exl","civic sport"]
    _,report,vals=evaluated
    db=Database(tmp_path/"catalog.sqlite",url="")
    db.populate(frame,vals,quality,report)
    assert db.facets()["model"]==[]
    assert db.facets("honda")["trim"]==[]
    f=db.facets("honda",model="accord")
    assert f["model"]==[{"value":"accord","n":159},{"value":"civic","n":1}]
    assert f["trim"]==[{"value":"ex-l","n":1},{"value":"sport","n":2},{"value":"unknown","n":156}]
    filtered=db.listings({"make":"honda","model":"accord","trim":"sport"})
    assert filtered["total"]==2
    assert {r["model_text"] for r in filtered["items"]}=={"accord sport","honda accord sport"}
    assert all(r["model"]=="accord" and r["trim"]=="sport" for r in filtered["items"])
    assert db.listings({"q":"honda accord sport"})["total"]==2
    assert db.analytics({"make":"honda","model":"accord","trim":"sport"})["summary"]["n"]==2
    assert db.facets("honda",model="civic")["trim"]==[{"value":"sport","n":1}]
    assert db.by_ids([filtered["items"][0]["id"]])[0]["model_text"] in {"accord sport","honda accord sport"}
    db.initialize()
    assert db.listings({"make":"honda","model":"accord","trim":"sport"})==filtered

def test_migrate_existing_model_dimension(tmp_path):
    path=tmp_path/"legacy.sqlite"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
        CREATE TABLE makes(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE);
        CREATE TABLE models(id INTEGER PRIMARY KEY,make_id INTEGER NOT NULL REFERENCES makes(id),name TEXT NOT NULL,UNIQUE(make_id,name));
        INSERT INTO makes VALUES (1,'honda');
        INSERT INTO models VALUES (1,1,'accord sport');
        """)
    db=Database(path,url="")
    db.initialize()
    db.initialize()
    assert db.query("SELECT name,base_name,trim_name FROM models")==[
        {"name":"accord sport","base_name":"accord","trim_name":"sport"}
    ]
