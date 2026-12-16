"""Network fixtures exercise actual source contracts without representing live vehicles."""
import asyncio
import json
import socket
import pytest
from autointel import buyer as b, listing_import as imp
from scripts.asgi_bridge import exchange

VIN='1HGCV1F36JA000001'
URL='https://dealer.example/used/'+VIN
TOKEN='private-test-token-1234567890'
PHOTO='https://images.dealer.example/car.jpg'

@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(b,'calls',{})
    for key in ('AUTOINTEL_IMPORT_HOSTS','AUTOINTEL_IMPORT_IMAGE_HOSTS','AUTOINTEL_PROVIDER_PHOTO_AI','AUTOINTEL_LIVE_ENABLED','AUTODEV_API_KEY'):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv('AUTOINTEL_PRIVATE_TOKEN',TOKEN)


def car(**changes):
    return {'@type':'Car','brand':{'name':'Honda'},'model':'Accord','vehicleConfiguration':'Sport','vehicleIdentificationNumber':VIN,'vehicleModelDate':'2018','mileageFromOdometer':{'value':'82,000','unitCode':'SMI'},'offers':{'@type':'Offer','price':'15900','priceCurrency':'USD'},'image':[PHOTO],**changes}


def html(*nodes):
    return ('<html><script type="application/ld+json">'+json.dumps({'@graph':list(nodes)})+'</script></html>').encode()


def provider(link=URL):
    return {'data':{'vehicle':{'vin':VIN,'make':'Honda','model':'Accord','trim':'Sport','year':2018},'retailListing':{'used':True,'price':15900,'miles':82000,'vdp':link,'primaryImage':f'https://retail.photos.vin/{VIN}-1.jpg'}}}


def call(url,vin=''):
    return imp.import_listing(imp.ImportRequest(url=url,vin=vin),TOKEN)


def test_extract_url_validation_and_identity():
    assert imp.extract_vin(URL)==VIN
    assert imp.extract_vin('https://dealer.example/car?vin='+VIN.lower())==VIN
    assert imp.extract_vin('https://dealer.example/'+VIN+'/1HGCV1F36JA000002')==''
    assert imp.same_listing(URL+'?utm_source=google',URL+'/')
    assert not imp.same_listing(URL+'?stock=other',URL)
    for url in ('http://dealer.example','https://localhost/','https://127.0.0.1/','https://user:pass@dealer.example/','https://dealer.example:8080/','https://dealer.example/\nfoo','file:///tmp/test','https://dealer.example\\@bad.example/'):
        with pytest.raises(b.BuyerError): imp.checked_url(url)


def test_structured_import_and_photos(monkeypatch):
    monkeypatch.setenv('AUTOINTEL_IMPORT_HOSTS','dealer.example')
    monkeypatch.setenv('AUTOINTEL_IMPORT_IMAGE_HOSTS','images.dealer.example')
    monkeypatch.setattr(imp,'permitted_fetch',lambda *a:('text/html',html(car())))
    data=call(URL)
    assert data['status']=='matched' and data['fields']['make']=='Honda' and data['fields']['year']==2018 and data['fields']['mileage']==82000 and data['fields']['asking_price']==15900
    assert data['provenance']['trim']=='Seller structured page'
    assert len(data['photos'])==1 and data['photos'][0]['inspection_allowed'] is True
    ticket=data['photos'][0]['ticket']
    monkeypatch.setattr(imp,'permitted_fetch',lambda *a:('image/jpeg',b'\xff\xd8\xfffixture\xff\xd9'))
    assert imp.image_data(imp.ImageRequest(ticket=ticket,permission=True))['data'].startswith('data:image/jpeg;')
    with pytest.raises(b.BuyerError): imp.image_data(imp.ImageRequest(ticket=ticket+'x',permission=True))
    with pytest.raises(b.BuyerError): imp.image_data(imp.ImageRequest(ticket=ticket,permission=False))
    monkeypatch.setattr(imp,'permitted_fetch',lambda *a:('text/html',b'<html>not an image</html>'))
    with pytest.raises(b.BuyerError): imp.image_data(imp.ImageRequest(ticket=ticket,permission=True))


def test_structured_no_guessing_and_ambiguity():
    with pytest.raises(b.BuyerError): imp.structured_listing(html(car(),car()),URL)
    with pytest.raises(b.BuyerError): imp.structured_listing(html(car(url='https://dealer.example/different')),URL)
    with pytest.raises(b.BuyerError): imp.structured_listing(html(car(vehicleIdentificationNumber='1HGCV1F36JA000002')),URL,VIN)
    data,_=imp.structured_listing(html(car(offers={'price':10000,'priceCurrency':'CAD'},mileageFromOdometer={'value':100000})),URL)
    assert 'asking_price' not in data and 'mileage' not in data
    data,_=imp.structured_listing(html(car(mileageFromOdometer={'value':100000,'unitCode':'KMT'})),URL)
    assert data['mileage']==62137


def test_provider_exact_vs_different_and_preview_only(monkeypatch):
    monkeypatch.setenv('AUTOINTEL_LIVE_ENABLED','1');monkeypatch.setenv('AUTODEV_API_KEY','fixture')
    def mock(url,**kw):
        if '/photos/' in url:return {'data':{'retail':[f'https://api.auto.dev/photos/retail/{VIN}-2.jpg', 'https://unapproved.example/no.jpg']}}
        return provider()
    monkeypatch.setattr(b,'fetch_json',mock)
    data=call(URL)
    assert data['status']=='matched' and data['fields']['asking_price']==15900 and len(data['photos'])==1
    assert not data['photos'][0]['inspection_allowed']
    assert any('External AI' in w for w in data['warnings'])
    monkeypatch.setenv('AUTOINTEL_PROVIDER_PHOTO_AI','1')
    assert call(URL)['photos'][0]['inspection_allowed']
    # Same VIN does not establish that asking price or photos came from the pasted listing.
    data=call('https://other.example/'+VIN)
    assert data['status']=='partial' and data['fields']['make']=='Honda' and 'asking_price' not in data['fields'] and 'mileage' not in data['fields'] and not data['photos'] and data['related_url']==URL


def test_declined_and_unknown_sources(monkeypatch):
    def unexpected(*args): raise AssertionError('Unapproved host must never be fetched')
    monkeypatch.setattr(imp,'permitted_fetch',unexpected)
    data=call('https://example.com/listing/123')
    assert data['status']=='manual' and not data['fields'] and not data['photos']
    monkeypatch.setattr(b,'vin_decode',lambda v:{'make':'Honda','model':'Accord','year':2018})
    data=call('https://example.com/listing/123',VIN)
    assert data['status']=='partial' and data['fields']['year']==2018 and 'asking_price' not in data['fields']
    with pytest.raises(b.BuyerError): call(URL,'1HGCV1F36JA000002')


def test_robots_and_dns_fail_closed(monkeypatch):
    monkeypatch.setattr(imp,'fetch',lambda *a:(200,'text/plain',b'User-agent: *\nDisallow: /used/*'))
    with pytest.raises(b.BuyerError,match='robots'): imp.permitted_fetch(URL,{'dealer.example'},999,'text/html')
    monkeypatch.setattr(imp,'fetch',lambda *a:(302,'text/plain',b''))
    with pytest.raises(b.BuyerError): imp.permitted_fetch(URL,{'dealer.example'},999,'text/html')
    for ip in ('127.0.0.1','169.254.169.254','10.0.0.1','::1','224.0.0.1'):
        monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**k:[(None,None,None,None,(ip,443))])
        with pytest.raises(b.BuyerError): imp.public_ips('dealer.example')
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**k:[(None,None,None,None,('8.8.8.8',443))])
    assert imp.public_ips('dealer.example')==['8.8.8.8']


def test_private_route(isolated_api,monkeypatch):
    def post(path,body,token=''):
        return asyncio.run(exchange(isolated_api,'POST',path,json.dumps(body).encode(),{'x-autointel-token':token,'content-type':'application/json'}))
    assert post('/api/buyer/import',{'url':'https://example.com/car'})[0]==401
    status,headers,body=post('/api/buyer/import',{'url':'https://example.com/car'},TOKEN)
    assert status==200 and headers['cache-control']=='no-store' and json.loads(body)['status']=='manual'
    assert post('/api/buyer/import',{'url':'http://localhost/'},TOKEN)[0]==400
    assert post('/api/buyer/import/photo',{'ticket':'tampered','permission':True},TOKEN)[0]==403
    monkeypatch.delenv('AUTOINTEL_PRIVATE_TOKEN')
    assert post('/api/buyer/import',{'url':'https://example.com/car'},TOKEN)[0]==503


def test_http_transport_is_bounded_and_pinned(monkeypatch):
    from email.message import Message
    seen=[]
    class Response:
        status=200
        headers=Message()
        headers['Content-Type']='text/html'
        headers['Content-Encoding']='identity'
        chunks=[]
        def read1(self,n): return self.chunks.pop(0) if self.chunks else b''
    class Connection:
        def __init__(self,host,ip): seen.append((host,ip)); self.response=Response()
        def request(self,method,path,headers): seen.append((method,path,headers))
        def getresponse(self): return self.response
        def close(self): seen.append('closed')
    monkeypatch.setattr(imp,'PinnedHTTPS',Connection)
    monkeypatch.setattr(imp,'public_ips',lambda host:['8.8.8.8'])
    Response.chunks=[b'hello']
    assert imp.fetch('https://dealer.example/car?id=1',{'dealer.example'},10,'text/html')==(200,'text/html',b'hello')
    assert seen[0]==('dealer.example','8.8.8.8') and seen[1][0:2]==('GET','/car?id=1')
    assert 'Cookie' not in seen[1][2] and 'Authorization' not in seen[1][2] and seen[-1]=='closed'
    Response.chunks=[b'too large']
    with pytest.raises(b.BuyerError,match='size limit'): imp.fetch(URL,{'dealer.example'},2,'text/html')
    Response.status=302
    assert imp.fetch(URL,{'dealer.example'},2,'text/html')[0]==302
    with pytest.raises(b.BuyerError,match='not configured'): imp.fetch(URL,{'other.example'},2,'text/html')


def test_authorized_static_text_fallback(monkeypatch):
    raw=f'''<html><head><link rel="canonical" href="{URL}"></head><body><main><h1>Used 2018 Honda Accord Sport</h1><dl><dt>VIN</dt><dd>{VIN}</dd><dt>Price</dt><dd>$15,900</dd><dt>Mileage</dt><dd>82,000 miles</dd></dl><p hidden>Price: $500</p><script>Price: $1000</script></main></body></html>'''.encode()
    monkeypatch.setenv('AUTOINTEL_IMPORT_HOSTS','dealer.example')
    monkeypatch.setattr(imp,'permitted_fetch',lambda *a:('text/html',raw))
    data=call(URL)
    assert data['status']=='matched' and data['fields']['make']=='honda' and data['fields']['trim']=='sport' and data['fields']['asking_price']==15900 and data['fields']['mileage']==82000
    assert data['provenance']['year'].startswith('Authorized seller static text')
    assert not data['photos']
    conflict=raw.replace(b'</main>',b'<p>Price: $17,000</p></main>')
    fields,_=imp.text_listing(conflict,URL,VIN)
    assert 'asking_price' not in fields
    with pytest.raises(b.BuyerError): imp.text_listing(raw.replace(VIN.encode(),b'1HGCV1F36JA000002'),URL,VIN)
    with pytest.raises(b.BuyerError): imp.text_listing(raw.replace(b'</main>',b'<h1>2019 Toyota Camry</h1></main>'),URL,VIN)


def test_dealer_lazy_gallery_with_unrelated_images(monkeypatch):
    """Representative dealer detail page: labeled VIN, lazy-loaded image gallery."""
    raw=f'''
      <html><head><link rel="canonical" href="{URL}"></head><body>
      <h1>Used 2018 Honda Accord Sport</h1><p>VIN: {VIN}</p>
      <img src="/dealer-logo.jpg">
      <section class="vehicle-photo-gallery">
        <img src="/blank.gif" data-src="/front.jpg">
        <img src="/small.jpg" srcset="/small.jpg 400w, /engine.jpg 1200w">
        <a href="/underbody.webp"><span>Full size</span></a>
        <div class="related-vehicles"><img src="/other-car.jpg"></div>
        <img hidden src="/hidden.jpg">
        <img src="https://unapproved.example/untrusted.jpg">
      </section>
      <section class="recommended"><div class="vehicle-gallery"><img src="/wrong-car.jpg"></div></section>
      <div class="listing-gallery"><img data-full-size="/front.jpg"></div>
      </body></html>'''.encode()
    monkeypatch.setenv('AUTOINTEL_IMPORT_HOSTS','dealer.example')
    monkeypatch.setattr(imp,'permitted_fetch',lambda *args:('text/html',raw))
    result=call(URL)
    assert result['status']=='matched'
    assert len(result['photos'])==3
    def unsigned_url(ticket):
        import base64
        encoded=ticket.split('.')[0]
        return json.loads(base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)))['url']
    assert [unsigned_url(p['ticket']) for p in result['photos']]==[
        'https://dealer.example/front.jpg','https://dealer.example/engine.jpg','https://dealer.example/underbody.webp']


def test_auction_gallery_authorization_and_bid_is_not_asking_price(monkeypatch):
    """Representative auction fixture; the real site is not contacted."""
    auction='https://carsandbids.com/auctions/test-fixture/2018-honda-accord'
    raw=html(car(image=['/exterior.jpg'])).replace(b'</html>',b'<section class="auction-gallery"><img data-src="/engine.jpg"><img src="/rust.jpg"></section></html>')
    def fail(*args):raise AssertionError('Unapproved auction must not be fetched')
    monkeypatch.setattr(imp,'permitted_fetch',fail)
    unavailable=call(auction)
    assert unavailable['status']=='manual' and not unavailable['photos']
    assert any('Auction galleries require source authorization' in w for w in unavailable['warnings'])
    # Only an actually authorized deployment may enable its domain; simulate that here.
    monkeypatch.setenv('AUTOINTEL_IMPORT_HOSTS','carsandbids.com')
    monkeypatch.setattr(imp,'permitted_fetch',lambda *args:('text/html',raw))
    result=call(auction)
    assert result['status']=='matched' and len(result['photos'])==3
    assert 'asking_price' not in result['fields']


def test_marketplace_opaque_link_never_fetched_without_authorization(monkeypatch):
    """Facebook Marketplace has an opaque listing ID, not an embedded VIN."""
    def fail(*args):raise AssertionError('Restricted marketplace must not be fetched')
    monkeypatch.setattr(imp,'permitted_fetch',fail)
    result=call('https://www.facebook.com/marketplace/item/1234567890/?ref=browse_tab')
    assert result['status']=='manual' and not result['photos']
    assert any('Facebook Marketplace requires authorized automated access' in w for w in result['warnings'])
