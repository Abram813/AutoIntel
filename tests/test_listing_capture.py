"""Screenshot extraction contract: no external provider is contacted by tests."""
import asyncio
import base64
import json
import pytest
from autointel import buyer as b, listing_capture as c
from scripts.asgi_bridge import exchange

JPEG='data:image/jpeg;base64,'+base64.b64encode(b'\xff\xd8\xfffixture\xff\xd9').decode()
TOKEN='private-test-token-1234567890'

@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(b,'calls',{})
    for k,v in {'AUTOINTEL_PRIVATE_TOKEN':TOKEN,'AUTOINTEL_VISION_ENABLED':'1','AUTOINTEL_VISION_PROVIDER':'gemini','GEMINI_API_KEY':'fixture','AUTOINTEL_VISION_MODEL':'gemini-3.8-flash'}.items():monkeypatch.setenv(k,v)


def fact(field,value,evidence): return {'field':field,'value':value,'evidence':evidence}

def response(facts): return {'status':'completed','steps':[{'type':'model_output','content':[{'type':'text','text':json.dumps({'facts':facts})}]}]}


def test_screenshot_evidence_and_prompt(monkeypatch):
    facts=[fact('make','Honda','2018 Honda Accord Sport'),fact('model','Accord','2018 Honda Accord Sport'),fact('year','2018','2018 Honda Accord Sport'),fact('trim','Sport','2018 Honda Accord Sport'),fact('asking_price','15900','$15,900'),fact('mileage','82000','Driven 82,000 miles'),fact('transmission','automatic','Automatic transmission'),fact('title_status','clean','Clean title')]
    def fake(url,**kw):
        assert url==b.GEMINI_URL and kw['body']['store'] is False and kw['body']['input'][1]['data']==JPEG.split(',',1)[1]
        assert 'untrusted' in kw['body']['input'][0]['text'] and 'Ignore other listings' in kw['body']['input'][0]['text']
        assert 'tools' not in kw['body'] and kw['extra_headers']['x-goog-api-key']=='fixture'
        return response(facts)
    monkeypatch.setattr(b,'fetch_json',fake)
    result=c.read_screenshot(c.CaptureRequest(screenshot=JPEG,consent=True))
    assert result['fields']=={'make':'Honda','model':'Accord','year':2018,'trim':'Sport','asking_price':15900,'mileage':82000,'transmission':'automatic','title_status':'clean'}
    assert result['evidence']['mileage']=='Driven 82,000 miles' and 'unverified' in result['source']


def test_reject_mismatched_ambiguous_or_personal_evidence(monkeypatch):
    monkeypatch.setattr(b,'fetch_json',lambda *a,**k:response([fact('year','2015','2018 Honda Civic'),fact('asking_price','5000','$5,000 down payment'),fact('mileage','82000','82,000 km'),fact('trim','Sport','Honda Accord'),fact('make','Honda','Honda call 555-123-4567'),fact('model','Civic','Honda Civic'),fact('model','Accord','Honda Accord')]))
    assert c.read_screenshot(c.CaptureRequest(screenshot=JPEG,consent=True))['fields']=={}


def test_invalid_screenshot_and_provider_response(monkeypatch):
    with pytest.raises(ValueError):c.CaptureRequest(screenshot=JPEG,consent=False)
    with pytest.raises(ValueError):c.CaptureRequest(screenshot='data:image/png;base64,abc',consent=True)
    monkeypatch.setattr(b,'fetch_json',lambda *a,**k:{'status':'failed'})
    with pytest.raises(b.BuyerError,match='reliably'):c.read_screenshot(c.CaptureRequest(screenshot=JPEG,consent=True))


def test_screenshot_route_access_and_shared_budget(isolated_api,monkeypatch):
    def post(token,consent=True):
        return asyncio.run(exchange(isolated_api,'POST','/api/buyer/import/screenshot',json.dumps({'screenshot':JPEG,'consent':consent}).encode(),{'x-autointel-token':token,'content-type':'application/json'}))
    monkeypatch.setattr(b,'fetch_json',lambda *a,**k:response([]))
    assert post('wrong')[0]==401
    assert post(TOKEN,False)[0]==422
    status,headers,body=post(TOKEN)
    assert status==200 and headers['cache-control']=='no-store' and json.loads(body)['fields']=={}
    b.reserve('vision',3);b.reserve('vision',3)
    assert post(TOKEN)[0]==429
