"""Provider contracts are isolated fixtures, never installed as consumer inventory."""
import asyncio
import base64
import json
import pytest
from autointel import buyer as b
from scripts.asgi_bridge import exchange
from scripts.asgi_bridge import call

def query(app,url,method="GET",payload=None):
    status,_,data=call(app,method,url,payload)
    return status,json.loads(data)

VIN="1HGCV1F36JA000001"
OTHER_VIN="1HGCV1F36JA000002"
def subject(**overrides):
    return b.Subject(make="Honda",model="Accord",year=2018,mileage=80000,asking_price=15000,**overrides)

def row(vin=VIN,price=16000,**overrides):
    return {"vin":vin,"vehicle":{"vin":vin,"make":"Honda","model":"Accord","year":2018,"trim":"Sport","transmission":"Automatic"},
        "retailListing":{"used":True,"price":price,"miles":80000,"state":"WA","city":"Yakima","zip":"98901",
                         "dealer":"Test fixture only","vdp":"https://example.com/vehicle"},**overrides}

@pytest.fixture(autouse=True)
def reset_buyer(monkeypatch):
    monkeypatch.setattr(b,"calls",{})
    for k in ("AUTODEV_API_KEY","AUTOINTEL_LIVE_ENABLED","AUTOINTEL_PRIVATE_TOKEN","AUTOINTEL_VISION_ENABLED","AUTOINTEL_VISION_PROVIDER","AUTOINTEL_VISION_MODEL","GEMINI_API_KEY","OPENAI_API_KEY"):
        monkeypatch.delenv(k,raising=False)

def test_live_normalization():
    assert b.normalize_listing(row())["asking_price"]==16000
    assert b.normalize_listing(row())["mileage"]==80000
    assert b.normalize_listing(row(removedAt="2026-10-01")) is None
    assert b.normalize_listing(row(price=0)) is None
    no_miles=row();del no_miles["retailListing"]["miles"]
    assert b.normalize_listing(no_miles) is None
    unsafe=row();unsafe["retailListing"]["vdp"]="javascript:alert(1)"
    assert b.normalize_listing(unsafe) is None
    new=row();new["retailListing"]["used"]=False
    assert b.normalize_listing(new) is None

def test_live_search_dedup_and_filters(monkeypatch):
    monkeypatch.setenv("AUTODEV_API_KEY","secret-test")
    def fake(url,params,**kwargs):
        assert url==b.AUTO_URL and params["vehicle.trim"]=="Sport" and params["retailListing.used"]=="true"
        assert params["retailListing.miles"]=="0-150000" and kwargs["key"]=="secret-test"
        return {"data":[row(),row(),row(OTHER_VIN,price=60000),row(removedAt="yesterday")],"total":4}
    monkeypatch.setattr(b,"fetch_json",fake)
    result=b.live_search(b.LiveQuery(zip="98944",make="Honda",model="Accord",trim="Sport"))
    assert result["returned"]==1 and result["items"][0]["vin"]==VIN
    assert result["source"]=="Auto.dev"

def test_current_comps_excludes_subject_and_small_samples(monkeypatch):
    monkeypatch.setattr(b,"live_search",lambda q:{"items":[b.normalize_listing(row()),b.normalize_listing(row(OTHER_VIN))],"retrieved_at":"now"})
    r=b.current_comps(subject(zip="98944",vin=VIN,trim="Sport"))
    assert r["n"]==1 and r["median"] is None
    with pytest.raises(b.BuyerError,match="VIN"):b.current_comps(subject(zip="98944"))

def test_assessment_is_price_only():
    r=b.evaluate_price(subject(),{"estimate":20000,"low":17000,"high":23000},None,None)
    assert r["category"]=="Potentially low asking price"
    assert r["difference"]==5000 and r["basis"]=="Historical model prediction"
    r=b.evaluate_price(subject(),{"estimate":20000,"low":17000,"high":23000},None,{"n":6,"median":13000,"q25":11000,"q75":14000})
    assert r["category"]=="Potentially high asking price" and r["basis"].startswith("Current")
    assert b.evaluate_price(subject(),None,None,None)["category"]=="Insufficient pricing evidence"

def test_seller_evidence_is_not_verified():
    r=b.text_flags(subject(description="No rust, but seller says engine swap.",title_status="rebuilt"))
    assert {x["category"] for x in r}=={"Reported title","Mechanical","Corrosion / damage"}
    assert any("No rust" in x["evidence"] for x in r)
    assert all("verify" in x["reason"].lower() or "check" in x["reason"].lower() for x in r)

def test_historical_reference_and_analysis(isolated_api):
    status,r=query(isolated_api,"/api/buyer/analyze","POST",subject(state="wa",description="Rust noted").model_dump())
    assert status==200
    assert r["historical"]["n"]>=5 and r["historical"]["scope"]=="WA"
    assert r["prediction"] and r["prediction_model_label"]=="accord"
    assert r["current"] is None and r["flags"]
    status,r=query(isolated_api,"/api/buyer/analyze","POST",subject(current_comps=True,zip="98944",vin=VIN).model_dump())
    assert status==200 and r["current"] is None and "not configured" in r["current_error"]
    status,r=query(isolated_api,"/api/buyer/analyze","POST",subject(trim="unknown rare package").model_dump())
    assert status==200 and r["vehicle"]["trim"]=="unknown rare package" and r["prediction"] is None
    assert "not matched" in r["historical"]["trim_scope"]

def test_private_access_gating(isolated_api,monkeypatch):
    assert query(isolated_api,"/api/buyer/capabilities")[1]["live_enabled"] is False
    assert query(isolated_api,"/api/buyer/live","POST",{"zip":"98944"})[0]==503
    assert query(isolated_api,"/api/buyer/photos","POST",{})[0]==503
    monkeypatch.setenv("AUTODEV_API_KEY","fake")
    monkeypatch.setenv("AUTOINTEL_LIVE_ENABLED","1")
    monkeypatch.setenv("AUTOINTEL_PRIVATE_TOKEN","private-test-token-1234567890")
    assert query(isolated_api,"/api/buyer/capabilities")[1]["live_enabled"] is True
    assert query(isolated_api,"/api/buyer/live","POST",{"zip":"98944"})[0]==401
    monkeypatch.setattr(b,"fetch_json",lambda *a,**k:{"data":[row()]})
    status,headers,body=asyncio.run(exchange(isolated_api,"POST","/api/buyer/live",json.dumps({"zip":"98944"}).encode(),{"x-autointel-token":"private-test-token-1234567890"}))
    assert status==200 and json.loads(body)["items"][0]["vin"]==VIN and headers["cache-control"]=="no-store"

def test_nhtsa_contracts(isolated_api,monkeypatch):
    def fake(url,params):
        if url.startswith(b.VIN_URL):return {"Results":[{"Make":"HONDA","Model":"Accord","ModelYear":"2018","Trim":"Sport","ErrorText":"0"}]}
        assert params=={"make":"Honda","model":"Accord","modelYear":2018}
        return {"results":[{"NHTSACampaignNumber":"TEST","Component":"Fixture","Summary":"Example test only","Remedy":"Fixture"}]}
    monkeypatch.setattr(b,"fetch_json",fake)
    status,r=query(isolated_api,f"/api/buyer/vin/{VIN}")
    assert status==200 and r["model"]=="Accord" and r["year"]==2018
    status,r=query(isolated_api,"/api/buyer/recalls?make=Honda&model=Accord&year=2018")
    assert status==200 and r["count"]==1 and "not VIN-specific" in r["scope"]
    assert query(isolated_api,"/api/buyer/vin/invalid")[0]==400

def test_photo_validation_and_provider_contract(isolated_api,monkeypatch):
    # JPEG magic/termination fixture; validates transport, not real image analysis.
    jpeg="data:image/jpeg;base64,"+base64.b64encode(b"\xff\xd8\xfffixture\xff\xd9").decode()
    with pytest.raises(ValueError):b.Photo(view="engine bay",data="not an image")
    with pytest.raises(ValueError):b.PhotoRequest(photos=[{"view":"engine bay","data":jpeg}],consent=False)
    for k,v in {"OPENAI_API_KEY":"fake","AUTOINTEL_VISION_PROVIDER":"openai","AUTOINTEL_VISION_ENABLED":"1","AUTOINTEL_PRIVATE_TOKEN":"private-test-token-1234567890"}.items():monkeypatch.setenv(k,v)
    def fake(url,**kwargs):
        assert url==b.VISION_URL and kwargs["body"]["store"] is False
        assert kwargs["body"]["input"][0]["content"][1]["image_url"]==jpeg
        assert kwargs["body"]["text"]["format"]["strict"]
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps({"observations":[{"photo":1,"category":"corrosion","location":"lower edge","evidence":"Test fixture only","confidence":"low","next_step":"Inspect in person"}],"limitations":["Fixture only"],"missing_views":["underbody"]})}]}]}
    monkeypatch.setattr(b,"fetch_json",fake)
    body={"photos":[{"view":"engine bay","data":jpeg}],"consent":True}
    status,_,data=asyncio.run(exchange(isolated_api,"POST","/api/buyer/photos",json.dumps(body).encode(),{"x-autointel-token":"private-test-token-1234567890"}))
    assert status==200 and json.loads(data)["observations"][0]["photo"]==1
    assert "not a mechanical diagnosis" in json.loads(data)["disclaimer"]

def test_rejects_invalid_inputs(isolated_api):
    for payload in ({"year":2018},subject().model_dump()|{"url":"file:///etc/passwd"},subject().model_dump()|{"vin":"invalid"}):
        assert query(isolated_api,"/api/buyer/analyze","POST",payload)[0]==422

def test_buyer_rate_limits():
    b.reserve("test",1)
    with pytest.raises(b.BuyerError) as err:b.reserve("test",1)
    assert err.value.status==429

def test_current_sample_median(monkeypatch):
    rows=[b.normalize_listing(row(vin=f"1HGCV1F36JA{i:06d}",price=10000+i*1000)) for i in range(1,7)]
    monkeypatch.setattr(b,"live_search",lambda q:{"items":rows,"retrieved_at":"now"})
    r=b.current_comps(subject(zip="98944",vin=VIN,trim="Sport"))
    assert r["n"]==5 and r["median"]==14000
    assert r["q25"]<=r["median"]<=r["q75"]

def test_vision_invalid_output_fails_cleanly(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY","fake-test")
    monkeypatch.setenv("AUTOINTEL_VISION_PROVIDER","openai")
    jpeg="data:image/jpeg;base64,"+base64.b64encode(b"\xff\xd8\xfftest\xff\xd9").decode()
    monkeypatch.setattr(b,"fetch_json",lambda *a,**k:{"status":"incomplete"})
    with pytest.raises(b.BuyerError) as err:b.inspect_photos(b.PhotoRequest(photos=[{"view":"other","data":jpeg}],consent=True))
    assert err.value.status==502

def test_gemini_default_no_paid_fallback(isolated_api,monkeypatch):
    monkeypatch.setenv("AUTOINTEL_PRIVATE_TOKEN","private-test-token-1234567890")
    monkeypatch.setenv("AUTOINTEL_VISION_ENABLED","1")
    monkeypatch.setenv("OPENAI_API_KEY","fake-metered")
    assert b.vision_provider()=="gemini"
    assert query(isolated_api,"/api/buyer/capabilities")[1]["vision_enabled"] is False
    monkeypatch.setenv("GEMINI_API_KEY","fake-gemini")
    cap=query(isolated_api,"/api/buyer/capabilities")[1]
    assert cap["vision_enabled"] and cap["vision_provider"]=="gemini"
    jpeg="data:image/jpeg;base64,"+base64.b64encode(b"\xff\xd8\xfffixture\xff\xd9").decode()
    def fake(url,**kwargs):
        assert url==b.GEMINI_URL and "key" not in kwargs
        assert kwargs["extra_headers"]["x-goog-api-key"]=="fake-gemini"
        request=kwargs["body"]
        assert request["model"]=="gemini-3.8-flash" and request["store"] is False
        assert request["input"][1]=={"type":"image","mime_type":"image/jpeg","data":jpeg.split(",")[1]}
        assert request["response_format"]["mime_type"]=="application/json"
        return {"status":"completed","steps":[{"type":"model_output","content":[{"type":"text","text":json.dumps({"observations":[],"limitations":["Test fixture only"],"missing_views":["underbody"]})}]}]}
    monkeypatch.setattr(b,"fetch_json",fake)
    payload={"photos":[{"view":"exterior","data":jpeg}],"consent":True}
    status,_,data=asyncio.run(exchange(isolated_api,"POST","/api/buyer/photos",json.dumps(payload).encode(),{"x-autointel-token":"private-test-token-1234567890"}))
    assert status==200 and json.loads(data)["provider"]=="gemini"
    def limit(*a,**kw):
        assert a[0]==b.GEMINI_URL
        raise b.BuyerError("Provider rate or usage limit reached.",429)
    monkeypatch.setattr(b,"fetch_json",limit)
    status,_,_=asyncio.run(exchange(isolated_api,"POST","/api/buyer/photos",json.dumps(payload).encode(),{"x-autointel-token":"private-test-token-1234567890"}))
    assert status==429
