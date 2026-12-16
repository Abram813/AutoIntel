"""Tokenless local access guard and OCR parsing; external APIs are never called."""
import asyncio
import base64
import json
import pytest
from autointel import buyer as b, local_ocr as o
from scripts.asgi_bridge import exchange

TOKEN='private-test-token-1234567890'
JPEG='data:image/jpeg;base64,'+base64.b64encode(b'\xff\xd8\xfftest\xff\xd9').decode()

@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setattr(b,'calls',{})
    monkeypatch.setenv('AUTOINTEL_PRIVATE_TOKEN',TOKEN)
    monkeypatch.setenv('AUTOINTEL_LOCAL_MODE','1')
    monkeypatch.setenv('PORT','8010')
    monkeypatch.delenv('AUTOINTEL_VISION_ENABLED',raising=False)
    monkeypatch.delenv('AUTOINTEL_LIVE_ENABLED',raising=False)


def request(app,path,body=None,headers=None):
    local={'host':'127.0.0.1:8010','origin':'http://127.0.0.1:8010','sec-fetch-site':'same-origin','content-type':'application/json','x-autointel-local':'1'}
    local.update(headers or {})
    status,_,data=asyncio.run(exchange(app,'POST' if body is not None else 'GET',path,json.dumps(body).encode() if body is not None else b'',local))
    return status,json.loads(data)


def test_local_no_token_and_remote_access_still_protected(isolated_api,monkeypatch):
    monkeypatch.setattr(o,'available',lambda:True)
    monkeypatch.setattr(o,'read_local_screenshot',lambda q:{'fields':{'year':1991},'provider':'local'})
    status,caps=request(isolated_api,'/api/buyer/capabilities')
    assert status==200 and caps['local_access'] and caps['local_ocr_enabled']
    status,info=request(isolated_api,'/api/buyer/import',{'url':'https://example.com/listing'})
    assert status==200 and info['status']=='manual'
    assert request(isolated_api,'/api/buyer/import/screenshot',{'screenshot':JPEG,'consent':True,'mode':'local'})[1]['fields']['year']==1991
    for headers in ({'host':'evil.example:8010'},{'origin':'https://evil.example'},{'sec-fetch-site':'cross-site'},{'x-autointel-local':''},{'content-type':'text/plain'},{'host':'127.0.0.1:9999'},{'origin':'null'}):
        assert request(isolated_api,'/api/buyer/import',{'url':'https://example.com/listing'},headers)[0]==401
        assert request(isolated_api,'/api/buyer/import/screenshot',{'screenshot':JPEG,'consent':True,'mode':'local'},headers)[0]==403
    monkeypatch.delenv('AUTOINTEL_LOCAL_MODE')
    assert not request(isolated_api,'/api/buyer/capabilities')[1]['local_access']
    assert request(isolated_api,'/api/buyer/import',{'url':'https://example.com/listing'})[0]==401
    assert request(isolated_api,'/api/buyer/import',{'url':'https://example.com/listing'},{'x-autointel-token':TOKEN})[0]==200


def fixture():
    lines=[]
    def line(s,y,x=.03):lines.append(o.OCRLine(text=s,x=x,y=y,width=.4,height=.035,confidence=.95))
    for text,y,x in [('1991 Toyota MR2',.03,.03),('$6,500',.09,.03),('Listed 18 weeks ago in Seattle, WA',.13,.03),('About this vehicle',.25,.03),('Driven 221,000 miles',.31,.03),('Automatic transmission',.31,.52),('Fuel type: Gasoline',.38,.03),('VIN:',.38,.52),('JT2SW21N0M0000428',.41,.52),('Good condition',.46,.03),("Seller's description",.54,.03),('Needs body work. Clean title. Engine was replaced.',.60,.03),('Body has 221,000 miles, engine has around 90,000 miles.',.64,.03),('Email me at example@example.com',.67,.03),('See less',.7,.03)]:line(text,y,x)
    return lines


def test_mr2_style_screenshot_is_not_confused_by_engine_miles():
    fields,evidence=o.parse_lines(fixture())
    assert fields['year']==1991 and fields['make']=='toyota' and fields['model']=='mr2' and 'trim' not in fields
    assert fields['asking_price']==6500 and fields['mileage']==221000 and fields['vin']=='JT2SW21N0M0000428'
    assert fields['transmission']=='automatic' and fields['fuel']=='gasoline' and fields['condition']=='good' and fields['title_status']=='clean' and fields['state']=='WA'
    assert 'engine has around 90,000 miles' in fields['description'] and 'example@example.com' not in fields['description']
    assert 'Driven 221,000 miles' in evidence['mileage']


def test_ambiguous_and_unreadable_fields_omitted():
    lines=fixture()+[o.OCRLine(text='$8,000',x=.03,y=.18,width=.2,height=.04,confidence=.99)]
    assert 'asking_price' not in o.parse_lines(lines)[0]
    lines.append(o.OCRLine(text='2018 Honda Accord',x=.03,y=.2,width=.3,height=.04,confidence=.99))
    assert o.parse_lines(lines)==({}, {})


def test_tesseract_tsv_adapter():
    tsv='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n1\t1\t0\t0\t0\t0\t0\t0\t1000\t1000\t-1\t\n5\t1\t1\t1\t1\t1\t10\t20\t40\t30\t95\t1991\n5\t1\t1\t1\t1\t2\t55\t20\t50\t30\t96\tToyota\n5\t1\t1\t1\t1\t3\t110\t20\t70\t30\t97\tMR2\n'
    lines=o.tsv_lines(tsv)
    assert len(lines)==1 and lines[0].text=='1991 Toyota MR2' and lines[0].x==.01 and lines[0].y==.02
