import json
from scripts.asgi_bridge import call

def query(app,url,method="GET",payload=None):
    code,headers,body=call(app,method,url,payload)
    return code,json.loads(body) if "application/json" in headers.get("content-type","") else body

def test_health_metadata_and_discovery(isolated_api):
    app=isolated_api
    code,health=query(app,"/api/health")
    assert code==200 and health["snapshot_ready"] and health["model_ready"]
    _,meta=query(app,"/api/meta")
    assert meta["ready"] and meta["quality"]["clean_rows"]==320
    code,result=query(app,"/api/discover?max_price=22000&make=honda")
    assert code==200 and len(result["items"])==20
    assert all(r["price"]<=22000 and r["recommendation"] for r in result["items"])
    assert query(app,"/api/discover")[0]==400

def test_listings_detail_compare(isolated_api):
    app=isolated_api
    code,result=query(app,"/api/listings?sort=deal&scored=true&limit=2")
    assert code==200 and len(result["items"])==2
    ids=[r["id"] for r in result["items"]]
    assert query(app,f"/api/listings/{ids[0]}")[1]["id"]==ids[0]
    assert query(app,"/api/listings/doesnotexist")[0]==404
    code,compare=query(app,"/api/compare?ids="+",".join(ids))
    assert code==200 and [r["id"] for r in compare["items"]]==ids
    assert query(app,"/api/compare?ids=invalid")[0]==400

def test_invalid_query_and_predictions(isolated_api):
    app=isolated_api
    for url in ["/api/listings?min_price=1000&max_price=100","/api/listings?limit=1000","/api/listings?sort=bad"]:
        assert query(app,url)[0]==422
    p={"make":"Honda","model":"accord","year":2018,"mileage":70000,"asking_price":14000}
    code,v=query(app,"/api/predict","POST",p)
    assert code==200 and v["low"]<=v["estimate"]<=v["high"]
    assert "deal_score" in v and "interval_band" in v
    p["mileage"]=-10
    assert query(app,"/api/predict","POST",p)[0]==422

def test_model_and_analytics(isolated_api):
    app=isolated_api
    code,d=query(app,"/api/analytics?make=honda")
    assert code==200 and d["summary"]["n"]==160
    assert query(app,"/api/facets?make=honda")[1]["model"][0]["value"]=="accord"
    code,report=query(app,"/api/model-report")
    assert code==200 and "bands" in report["interval"]

def test_trim_filters(isolated_api):
    app=isolated_api
    code,facets=query(app,"/api/facets?make=honda&model=accord")
    assert code==200 and facets["trim"]==[{"value":"unknown","n":160}]
    code,rows=query(app,"/api/listings?make=honda&model=accord&trim=unknown")
    assert code==200 and rows["total"]==160
    assert all(v["model_text"]=="accord" and v["trim"]=="unknown" for v in rows["items"])
    assert query(app,"/api/listings?make=honda&model=accord&trim=sport")[1]["total"]==0
    code,analytics=query(app,"/api/analytics?make=honda&model=accord&trim=unknown")
    assert code==200 and analytics["summary"]["n"]==160
    code,result=query(app,"/api/discover?max_price=22000&make=honda&model=accord&trim=unknown")
    assert code==200 and result["items"] and all(v["trim"]=="unknown" for v in result["items"])
