from autointel.db import Database

def test_search_paging_and_filters(test_db):
    rows=test_db.listings({"make":"honda","max_price":18000},"price_asc",10)
    assert rows["total"]>10
    assert len(rows["items"])==10
    assert all(r["make"]=="honda" and r["price"]<=18000 for r in rows["items"])
    assert [r["price"] for r in rows["items"]]==sorted(r["price"] for r in rows["items"])
    second=test_db.listings({"make":"honda","max_price":18000},"price_asc",10,10)
    assert not set(r["id"] for r in rows["items"])&set(r["id"] for r in second["items"])

def test_search_literal_sql_and_wildcards(test_db):
    assert test_db.listings({"q":"%_!%' OR 1=1 --"})["total"]==0
    assert test_db.listings({"q":"honda accord"})["total"]>0

def test_deal_sort_and_comparison(test_db,evaluated):
    rows=test_db.listings({},"deal",12,scored=True)
    scores=[v["deal_score"] for v in rows["items"]]
    assert scores==sorted(scores,reverse=True)
    assert rows["total"]==len(evaluated[2])
    ids=[rows["items"][2]["id"],rows["items"][0]["id"]]
    assert [v["id"] for v in test_db.by_ids(ids)]==ids

def test_facets_and_analytics(test_db):
    f=test_db.facets("honda")
    assert f["model"]==[{"value":"accord","n":160}]
    report=test_db.analytics({"state":"wa"})
    assert report["summary"]["n"]==320
    assert sum(row["n"] for row in report["price_distribution"])==320
    assert sum(row["n"] for row in report["month"])==320
    assert report["summary"]["avg_price"]>0
    assert len(report["scatter"])==320

def test_empty(tmp_path):
    db=Database(tmp_path/"absent.sqlite",url="")
    assert db.listings({})=={"items":[],"total":0}
    assert db.get_meta()=={}
    assert db.analytics({})["summary"]["n"]==0
    assert db.by_ids([])==[]
