"""Private, permission-aware URL import. No unrestricted HTTP proxy or browser scraping."""
from __future__ import annotations
import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import socket
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit, urljoin, unquote, parse_qsl
from urllib.robotparser import RobotFileParser
from pydantic import Field
from . import buyer as b
from .catalog import MODELS, classify
from .tls import verified_context

AGENT = 'AutoIntel'
MAX_HTML = 1_500_000
MAX_IMAGE = 4_000_000
IDENTITY = ('vin','make','model','trim','year','body','drive','fuel','transmission')
FIELDS = IDENTITY + ('asking_price','mileage','state','zip','description')
PROVIDER_IMAGE_HOSTS = {'api.auto.dev','retail.photos.vin'}

class ImportRequest(b.Strict):
    url: str = Field(min_length=1,max_length=2000)
    vin: str = Field('',max_length=17)

class ImageRequest(b.Strict):
    ticket: str = Field(min_length=1,max_length=6000)
    permission: bool = False


def configured():
    return len(os.getenv('AUTOINTEL_PRIVATE_TOKEN','')) >= 24


def authorize(token):
    if not configured():
        raise b.BuyerError('URL import requires a configured private access token.',503)
    if not hmac.compare_digest(token.encode(),os.environ['AUTOINTEL_PRIVATE_TOKEN'].encode()):
        raise b.BuyerError('Enter your private access token to import links.',401)


def hosts(key):
    return {h.strip().lower() for h in os.getenv(key,'').split(',') if h.strip()}


def checked_url(url):
    try:
        if len(url)>2000 or any(ord(c)<33 or ord(c)>126 for c in url) or '\\' in url:
            raise ValueError()
        p=urlsplit(url)
        host=p.hostname or ''
        if p.scheme!='https' or p.username is not None or p.password is not None or p.port not in (None,443):
            raise ValueError()
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?',host) or '.' not in host or '..' in host:
            raise ValueError()
        try: ipaddress.ip_address(host)
        except ValueError: pass
        else: raise ValueError()
        return urlunsplit(('https',host,p.path or '/',p.query,''))
    except (ValueError,TypeError):
        raise b.BuyerError('Enter a valid public HTTPS listing link.') from None


def same_listing(a,c):
    def key(url):
        p=urlsplit(checked_url(url)); q=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in {'gclid','fbclid'}]
        return (p.hostname,p.path.rstrip('/') or '/',sorted(q))
    try: return key(a)==key(c)
    except b.BuyerError: return False


def extract_vin(url):
    p=urlsplit(url)
    candidates=set(re.findall(r'(?<![A-Z0-9])'+b.VIN_PATTERN+r'(?![A-Z0-9])',unquote(p.path+'?'+p.query).upper()))
    # Not a VIN unless it includes the required numeric serial suffix.
    candidates={v for v in candidates if v[-4:].isdigit()}
    return next(iter(candidates)) if len(candidates)==1 else ''


def public_ips(host):
    try:
        addresses={r[4][0] for r in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
        if not addresses or any(not ipaddress.ip_address(a).is_global or ipaddress.ip_address(a).is_multicast or (isinstance(ipaddress.ip_address(a),ipaddress.IPv6Address) and (ipaddress.ip_address(a).ipv4_mapped or ipaddress.ip_address(a).sixtofour or ipaddress.ip_address(a).teredo)) for a in addresses):
            raise ValueError()
        return sorted(addresses)
    except (OSError,ValueError):
        raise b.BuyerError('Source did not resolve to an approved public network address.',502) from None


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,ip):
        super().__init__(host,443,timeout=5,context=verified_context()); self.ip=ip
    def connect(self):
        # Pin vetted IP but authenticate the original hostname with TLS.
        sock=socket.create_connection((self.ip,443),self.timeout)
        try: self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
        except BaseException:
            sock.close(); raise


def fetch(url,allowed,limit,accept):
    url=checked_url(url); p=urlsplit(url)
    if p.hostname not in allowed:
        raise b.BuyerError('This source is not configured for authorized automated retrieval.',403)
    conn=PinnedHTTPS(p.hostname,public_ips(p.hostname)[0]); deadline=time.monotonic()+12
    try:
        conn.request('GET',p.path+('?' + p.query if p.query else ''),headers={'User-Agent':AGENT+'/1.0','Accept':accept,'Accept-Encoding':'identity','Connection':'close'})
        res=conn.getresponse(); content_type=res.headers.get_content_type()
        if res.status!=200:
            return res.status,content_type,b''  # No redirects, login, retries, or challenge bypass.
        if res.headers.get('Content-Encoding','identity').lower()!='identity':
            raise b.BuyerError('Source compression is unsupported.',502)
        chunks=[]; size=0
        while True:
            if time.monotonic()>deadline: raise b.BuyerError('Source response timed out.',504)
            chunk=res.read1(min(65536,limit+1-size)); size+=len(chunk)
            if size>limit: raise b.BuyerError('Source response exceeds the import size limit.',413)
            if not chunk: break
            chunks.append(chunk)
        return 200,content_type,b''.join(chunks)
    except (OSError,http.client.HTTPException):
        raise b.BuyerError('Source unavailable or connection rejected.',502) from None
    finally: conn.close()


def permitted_fetch(url,allowed,limit,accept):
    url=checked_url(url); p=urlsplit(url)
    status,_,raw=fetch('https://'+p.hostname+'/robots.txt',allowed,128_000,'text/plain')
    if status==200:
        lines=raw.decode('utf-8','replace').splitlines(); robots=RobotFileParser(); robots.parse(lines)
        # Older stdlib robot parsers don't interpret wildcard/end-anchor rules.
        # Conservatively deny any matching Disallow rule, even if an Allow or
        # unrelated user-agent group might otherwise override it.
        target=unquote(p.path+('?' + p.query if p.query else ''))
        for line in lines:
            key,sep,value=line.split('#',1)[0].partition(':')
            value=unquote(value.strip())
            if sep and key.strip().lower()=='disallow' and value:
                # A wildcard rule conservatively denies its prefix; no expensive regex.
                prefix=value.split('*',1)[0].removesuffix('$')
                if target.startswith(prefix): raise b.BuyerError('Source robots.txt does not allow this retrieval.',403)
        if not robots.can_fetch(AGENT,url): raise b.BuyerError('Source robots.txt does not allow this retrieval.',403)
    elif status!=404:
        raise b.BuyerError('Could not confirm the source permits automated access.',403)
    status,mime,raw=fetch(url,allowed,limit,accept)
    if status!=200:
        raise b.BuyerError('Source did not return an accessible page or image; redirects and refusal are not bypassed.',502)
    return mime,raw


class NoStructuredVehicle(b.BuyerError):
    pass


class StructuredHTML(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.blocks=[]; self.active=False; self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script' and (dict(attrs).get('type') or '').split(';')[0].strip().lower()=='application/ld+json':
            self.active=True; self.parts=[]
    def handle_data(self,data):
        if self.active: self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.active:
            self.active=False
            try: self.blocks.append(json.loads(''.join(self.parts)))
            except (ValueError,RecursionError): pass


def walk(root,depth=0):
    if depth>12: return
    if isinstance(root,dict):
        yield root
        for value in root.values(): yield from walk(value,depth+1)
    elif isinstance(root,list):
        for value in root: yield from walk(value,depth+1)


def types(node):
    raw=node.get('@type',[]); raw=[raw] if isinstance(raw,str) else raw
    return {x.rsplit('/',1)[-1] for x in raw if isinstance(x,str)} if isinstance(raw,list) else set()


def scalar(value):
    if isinstance(value,dict): value=value.get('name') or value.get('value')
    return value if isinstance(value,(str,int,float)) and not isinstance(value,bool) else ''


def number(value,lo,hi):
    s=scalar(value)
    n=b.integer(str(s).replace(',','')) if s!='' else None
    return n if n is not None and lo<=n<=hi else None


def valid_vin(v):
    v=str(scalar(v)).upper().strip()
    return v if re.fullmatch(b.VIN_PATTERN,v) else ''


def image_urls(value,page):
    if not isinstance(value,list): value=[value]
    result=[]
    for item in value[:32]:
        if isinstance(item,dict): item=item.get('contentUrl') or item.get('url')
        if not isinstance(item,str) or not item: continue
        try: url=checked_url(urljoin(page,item))
        except b.BuyerError: continue
        if url not in result: result.append(url)
    return result


def structured_listing(raw, page, expected_vin=''):
    # Do not import gallery metadata for an inventory page's canonical target.
    document=ListingTextHTML(); document.feed(raw.decode('utf-8','replace'))
    if any(not same_listing(urljoin(page,u),page) for u in document.canonicals):
        raise b.BuyerError('Page canonical URL differs from the provided listing.',422)
    parser=StructuredHTML(); parser.feed(raw.decode('utf-8','replace'))
    nodes=[]
    for block in parser.blocks:
        for x in walk(block):
            t=types(x)
            if t & {'Car','Vehicle','MotorVehicle'} or ('Product' in t and valid_vin(x.get('vehicleIdentificationNumber'))):
                nodes.append(x)
    # Choose one vehicle only; never treat listing/search pages as a single car.
    if expected_vin:
        matching=[n for n in nodes if valid_vin(n.get('vehicleIdentificationNumber'))==expected_vin]
        if matching: nodes=matching
        elif any(valid_vin(n.get('vehicleIdentificationNumber')) for n in nodes):
            raise b.BuyerError('The webpage vehicle VIN differs from the provided VIN.',422)
    if len(nodes)>1:
        exact=[n for n in nodes if isinstance(n.get('url'),str) and same_listing(urljoin(page,n['url']),page)]
        if len(exact)==1: nodes=exact
    if not nodes: raise NoStructuredVehicle('No structured vehicle metadata found.',422)
    if len(nodes)!=1: raise b.BuyerError('No unambiguous structured vehicle listing found. Enter the details manually.',422)
    n=nodes[0]; fields={}
    if isinstance(n.get('url'),str) and not same_listing(urljoin(page,n['url']),page):
        raise b.BuyerError('Structured vehicle points to a different listing URL.',422)
    for field,key in {'make':'brand','model':'model','trim':'vehicleConfiguration','body':'bodyType','drive':'driveWheelConfiguration','fuel':'fuelType','transmission':'vehicleTransmission'}.items():
        value=b.label(scalar(n.get(key)),100 if field in ('make','model','trim') else 40)
        if value: fields[field]=value
    if 'make' not in fields:
        value=b.label(scalar(n.get('manufacturer')),100)
        if value: fields['make']=value
    year=number(n.get('vehicleModelDate'),1980,2100)
    if not year and isinstance(n.get('vehicleModelDate'),str):
        match=re.fullmatch(r'(\d{4})-\d{2}-\d{2}',n['vehicleModelDate'])
        if match: year=number(match[1],1980,2100)
    if year: fields['year']=year
    if vin:=valid_vin(n.get('vehicleIdentificationNumber')): fields['vin']=vin
    mileage=n.get('mileageFromOdometer')
    if isinstance(mileage,dict):
        unit=str(mileage.get('unitCode') or mileage.get('unitText') or '').lower(); amount=number(mileage,0,805000)
        if amount is not None:
            if unit in ('smi','mi','mile','miles') and amount<=500000: fields['mileage']=amount
            elif unit in ('kmt','km','kilometer','kilometers','kilometres'): fields['mileage']=round(amount/1.609344)
    offers=n.get('offers'); offers=offers if isinstance(offers,list) else [offers]
    prices={number(o.get('price'),500,500000) for o in offers if isinstance(o,dict) and str(o.get('priceCurrency','')).upper()=='USD' and not str(o.get('availability','')).rsplit('/',1)[-1] in ('SoldOut','OutOfStock','Discontinued')}
    prices.discard(None)
    if len(prices)==1: fields['asking_price']=prices.pop()
    if not fields.get('vin') and not all(k in fields for k in ('make','model','year')):
        raise b.BuyerError('Structured metadata does not establish a single recognizable vehicle.',422)
    # Keep seller description manual; it can contain contact information.
    return fields,image_urls(n.get('image'),page)


class ListingTextHTML(HTMLParser):
    """Conservative static HTML text, not a rendered/authenticated DOM."""
    skip_tags={'script','style','noscript','nav','footer','head','form','template','svg','iframe'}
    block_tags={'h1','h2','h3','div','p','li','dt','dd','th','td','tr','section','article','br'}
    void_tags={'br','hr','img','input','meta','link','source','wbr','area','base','embed','col','param','track'}
    def __init__(self):
        super().__init__(convert_charrefs=True); self.stack=[]; self.visible=[]; self.headings=[]; self.canonicals=[]; self.h1=None
    def handle_starttag(self,tag,attrs):
        attrs={key:value or '' for key,value in attrs}
        if tag=='link' and 'canonical' in attrs.get('rel','').lower().split() and attrs.get('href'):self.canonicals.append(attrs['href'])
        blocked=any(x[1] for x in self.stack) or tag in self.skip_tags or 'hidden' in attrs or attrs.get('aria-hidden')=='true' or bool(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',attrs.get('style',''),re.I))
        if tag not in self.void_tags:self.stack.append((tag,blocked))
        if blocked:return
        if tag in self.block_tags:self.visible.append('\n')
        if tag=='h1':self.h1=[]
    def handle_endtag(self,tag):
        pos=next((i for i in range(len(self.stack)-1,-1,-1) if self.stack[i][0]==tag),None)
        if pos is None:return
        blocked=self.stack[pos][1];self.stack=self.stack[:pos]
        if blocked:return
        if tag in self.block_tags:self.visible.append('\n')
        if tag=='h1' and self.h1 is not None:self.headings.append(' '.join(' '.join(self.h1).split()));self.h1=None
    def handle_data(self,data):
        if any(x[1] for x in self.stack):return
        self.visible.append(data+' ')
        if self.h1 is not None:self.h1.append(data)


# Only media explicitly marked as part of the vehicle/listing/auction gallery.
# Never harvest every image on a page (logos, related cars, user avatars).
class VehicleGalleryHTML(HTMLParser):
    gallery = re.compile(r'(?:^|[\s_-])(?:vehicle|listing|auction|car)[\s_-]+(?:photo[s]?|image[s]?|gallery)(?:$|[\s_-])|(?:^|[\s_-])(?:photo|image)[\s_-]+gallery(?:$|[\s_-])', re.I)
    unwanted = re.compile(r'(?:^|[\s_-])(?:related|recommended|similar|sponsored|advertisement|logo|avatar|profile|thumbnail[s]?)(?:$|[\s_-])', re.I)

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.page=page; self.stack=[]; self.images=[]

    def handle_starttag(self,tag,attrs):
        a={key:value or '' for key,value in attrs}
        marker=' '.join(a.get(key,'') for key in ('id','class','data-testid','data-gallery','role'))
        gallery=bool(self.gallery.search(marker)) or 'data-vehicle-photo' in a or 'data-listing-photo' in a
        inherited=any(x[1] for x in self.stack)
        blocked=any(x[2] for x in self.stack) or tag in ListingTextHTML.skip_tags or 'hidden' in a or a.get('aria-hidden')=='true' or bool(self.unwanted.search(marker)) or bool(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',a.get('style',''),re.I))
        active=gallery or inherited
        if tag not in ListingTextHTML.void_tags:self.stack.append((tag,active,blocked))
        if blocked or not active or len(self.images)>=32:return
        url=''
        if tag=='a':
            href=a.get('href','')
            if re.search(r'\.(?:jpe?g|png|webp)(?:$|[?#])',href,re.I):url=href
        elif tag in ('img','source'):
            url=next((a[key] for key in ('data-full','data-full-size','data-original','data-zoom-image') if a.get(key)), '')
            if not url:
                # Choose the largest advertised variant instead of downloading
                # every thumbnail/resolution of the same photograph.
                candidates=[]
                for entry in (a.get('data-srcset') or a.get('srcset','')).split(',')[:32]:
                    match=re.fullmatch(r'\s*(\S+)\s+(\d+(?:\.\d+)?)[wx]\s*',entry)
                    if match:candidates.append((float(match[2]),match[1]))
                if candidates:url=max(candidates)[1]
            if not url:url=next((a[key] for key in ('data-src','data-lazy-src','src') if a.get(key)), '')
        for absolute in image_urls(url,self.page):
            if absolute not in self.images:self.images.append(absolute)

    def handle_endtag(self,tag):
        pos=next((i for i in range(len(self.stack)-1,-1,-1) if self.stack[i][0]==tag),None)
        if pos is not None:self.stack=self.stack[:pos]

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in ListingTextHTML.void_tags:self.handle_endtag(tag)


def gallery_images(raw,page):
    parser=VehicleGalleryHTML(page)
    parser.feed(raw.decode('utf-8','replace'))
    return parser.images


def source_kind(host, path=''):
    if host=='facebook.com' or host.endswith('.facebook.com') or host=='fb.com' or host.endswith('.fb.com'):
        return 'marketplace'
    if host=='carsandbids.com' or host.endswith('.carsandbids.com') or host=='bringatrailer.com' or host.endswith('.bringatrailer.com') or path.startswith(('/auctions/','/auction/')):
        return 'auction'
    return 'listing'


def text_listing(raw,page,expected_vin=''):
    parser=ListingTextHTML();parser.feed(raw.decode('utf-8','replace'))
    if any(not same_listing(urljoin(page,u),page) for u in parser.canonicals):raise b.BuyerError('Page canonical URL differs from the provided listing.',422)
    # Require a single explicit VIN and one recognizable vehicle title. Never
    # combine inventory-page prices, nearby vehicles, or seller contact details.
    lines=[' '.join(x.split()) for x in ''.join(parser.visible).splitlines() if x.strip()]
    text='\n'.join(lines)
    vins=set(re.findall(r'(?<![A-Z0-9])'+b.VIN_PATTERN+r'(?![A-Z0-9])',text.upper()))
    vins={v for v in vins if v[-4:].isdigit()}
    labeled=set(re.findall(r'(?im)^(?:vin|vehicle identification number)\s*:?\s*('+b.VIN_PATTERN+r')\b',text.upper()))
    if len(vins)!=1 or labeled!=vins or (expected_vin and expected_vin not in vins):raise b.BuyerError('No unique explicitly labeled VIN on the authorized text page.',422)
    title_matches=[]
    for title in parser.headings:
        m=re.match(r'^(?:used\s+|new\s+)?((?:19|20)\d{2})\s+(.+)$',title.strip(),re.I)
        if not m:continue
        year=number(m[1],1980,2100);tail=m[2].lower().strip()
        for make in sorted(MODELS,key=len,reverse=True):
            make_words=make.replace('-',' ');normalized=tail.replace('-',' ')
            if normalized.startswith(make_words+' '):
                model,trim=classify(make,normalized[len(make_words)+1:])
                if year and model!='unclassified':title_matches.append((year,make,model,trim))
                break
    if len(set(title_matches))!=1:raise b.BuyerError('No unique recognizable vehicle title on the authorized text page.',422)
    year,make,model,trim=title_matches[0];fields={'vin':next(iter(vins)),'year':year,'make':make,'model':model}
    if trim!='unknown':fields['trim']=trim
    # Only explicit bounded labels; duplicate conflicting values stay blank.
    price={number(x,500,500000) for x in re.findall(r'(?im)^(?:asking price|sale price|price)\s*:?\s*\$\s*([\d,]+)(?:\.00)?\s*$',text)}
    mileage={number(x,0,500000) for x in re.findall(r'(?im)^(?:mileage|odometer)\s*:?\s*([\d,]+)\s*(?:mi|miles)\s*$',text)}
    for key,values in [('asking_price',price),('mileage',mileage)]:
        values.discard(None)
        if len(values)==1:fields[key]=values.pop()
    return fields,[]


def sign_image(url,source):
    payload=base64.urlsafe_b64encode(json.dumps({'url':url,'source':source,'exp':int(time.time())+1800},separators=(',',':')).encode()).decode().rstrip('=')
    signature=hmac.new(os.environ['AUTOINTEL_PRIVATE_TOKEN'].encode(),payload.encode(),hashlib.sha256).hexdigest()
    return payload+'.'+signature


def make_candidates(urls,source,allowed):
    if source=='Auto.dev VIN gallery':
        urls=[u for u in urls if (urlsplit(u).hostname=='api.auto.dev' and urlsplit(u).path.startswith('/photos/retail/')) or urlsplit(u).hostname=='retail.photos.vin']
    return [{'ticket':sign_image(url,source),'source':source,'inspection_allowed':source!='Auto.dev VIN gallery' or os.getenv('AUTOINTEL_PROVIDER_PHOTO_AI')=='1'} for url in dict.fromkeys(urls) if urlsplit(url).hostname in allowed][:12]


def image_data(q):
    if not q.permission: raise b.BuyerError('Confirm permission to retrieve these listing photos.',403)
    b.reserve('listing-images',24)
    try:
        payload,sig=q.ticket.split('.',1)
        expected=hmac.new(os.environ['AUTOINTEL_PRIVATE_TOKEN'].encode(),payload.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,expected): raise ValueError()
        item=json.loads(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4)))
        if item['exp']<time.time(): raise ValueError()
        url=checked_url(item['url']); source=item['source']
    except (ValueError,KeyError,TypeError): raise b.BuyerError('Photo selection is invalid or expired. Import the listing again.',403) from None
    if source=='Auto.dev VIN gallery':
        if urlsplit(url).hostname=='api.auto.dev' and not urlsplit(url).path.startswith('/photos/retail/'):
            raise b.BuyerError('Invalid provider image path.',403)
        if not b.enabled('live'): raise b.BuyerError('Provider photo retrieval is not enabled.',403)
        allowed=PROVIDER_IMAGE_HOSTS
        status,mime,raw=fetch(url,allowed,MAX_IMAGE,'image/jpeg,image/png,image/webp')
        if status!=200: raise b.BuyerError('Provider photo unavailable.',502)
    elif source=='Listing page':
        allowed=hosts('AUTOINTEL_IMPORT_IMAGE_HOSTS')|hosts('AUTOINTEL_IMPORT_HOSTS')
        mime,raw=permitted_fetch(url,allowed,MAX_IMAGE,'image/jpeg,image/png,image/webp')
    else: raise b.BuyerError('Unknown photo source.',403)
    if not ((mime=='image/jpeg' and raw.startswith(b'\xff\xd8\xff')) or (mime=='image/png' and raw.startswith(b'\x89PNG\r\n\x1a\n')) or (mime=='image/webp' and raw[:4]==b'RIFF' and raw[8:12]==b'WEBP')):
        raise b.BuyerError('Source did not return a supported image.',422)
    return {'data':'data:'+mime+';base64,'+base64.b64encode(raw).decode(),'source':source,'inspection_allowed':source!='Auto.dev VIN gallery' or os.getenv('AUTOINTEL_PROVIDER_PHOTO_AI')=='1'}


def import_listing(q,token):
    authorize(token); b.reserve('listing-import',8)
    url=checked_url(q.url); parsed=urlsplit(url); host=parsed.hostname; kind=source_kind(host,parsed.path); vin=extract_vin(url)
    supplied=valid_vin(q.vin)
    if q.vin and not supplied: raise b.BuyerError('Enter a valid VIN or clear the optional VIN field.')
    if supplied and vin and supplied!=vin: raise b.BuyerError('The VIN in the link and entered VIN disagree. Verify the vehicle.',422)
    vin=vin or supplied; fields={}; provenance={}; photos=[]; warnings=[]; related_url=''; matched=False
    def merge(values,source):
        for key,v in values.items():
            if key in FIELDS and v is not None and v!='' and v!='unknown' and key not in fields:
                fields[key]=v; provenance[key]=source
    allowed=hosts('AUTOINTEL_IMPORT_HOSTS')
    if host in allowed:
        try:
            mime,raw=permitted_fetch(url,allowed,MAX_HTML,'text/html,application/xhtml+xml')
            if mime not in ('text/html','application/xhtml+xml'): raise b.BuyerError('Source did not return an HTML listing.',422)
            try:
                data,images=structured_listing(raw,url,vin);source='Seller structured page'
            except NoStructuredVehicle:
                data,images=text_listing(raw,url,vin);source='Authorized seller static text; verify title and labeled specs'
            # Never confuse an auction bid or historical hammer price with an asking price.
            if kind=='auction':
                data.pop('asking_price',None)
                warnings.append('Auction bids and historical auction results are not treated as asking prices.')
            merge(data,source); matched=True; vin=vin or fields.get('vin','')
            # Verified single vehicle first, then supplement JSON-LD photos with
            # explicitly marked static gallery images. Avoid unrelated inventory.
            images=list(dict.fromkeys(images+gallery_images(raw,url)))
            photos=make_candidates(images,'Listing page',allowed|hosts('AUTOINTEL_IMPORT_IMAGE_HOSTS'))
            if images and not photos: warnings.append('Seller photo hosts are not approved for automated retrieval.')
        except b.BuyerError as e: warnings.append(str(e))
    else:
        warnings.append('Direct page access is not enabled for this website. AutoIntel will not bypass source restrictions.')
        if kind=='marketplace':warnings.append('Facebook Marketplace requires authorized automated access. Open the listing and add individual vehicle photos you have permission to process.')
        elif kind=='auction':warnings.append('Auction galleries require source authorization. Open the original auction and add permitted vehicle photos; auction bids are not asking prices.')
    if vin:
        merge({'vin':vin},'VIN from link or entered by user; confirm on listing')
        if b.enabled('live'):
            try:
                b.reserve('live-evaluation',450,31*86400)
                payload=b.fetch_json(b.AUTO_URL+'/'+vin,key=os.environ['AUTODEV_API_KEY']); row=payload.get('data'); item=b.normalize_listing(row)
                if item and item['vin']==vin:
                    if same_listing(item['url'],url):
                        merge({k:v for k,v in item.items() if kind!='auction' or k!='asking_price'},'Auto.dev exact listing URL'); matched=True
                        if not photos:
                            primary=(row.get('retailListing') or {}).get('primaryImage')
                            photos=make_candidates(image_urls(primary,url),'Auto.dev VIN gallery',PROVIDER_IMAGE_HOSTS)
                            b.reserve('live-evaluation',450,31*86400)
                            gallery=b.fetch_json('https://api.auto.dev/photos/'+vin,key=os.environ['AUTODEV_API_KEY'])
                            data=gallery.get('data'); urls=data.get('retail',[]) if isinstance(data,dict) else []
                            if not gallery.get('removedAt') and isinstance(urls,list):
                                photos=make_candidates(image_urls(urls,url),'Auto.dev VIN gallery',PROVIDER_IMAGE_HOSTS) or photos
                            if photos: warnings.append('Auto.dev gallery is matched by VIN, not a guaranteed copy of the exact seller gallery. Confirm the photos depict this vehicle.')
                        if photos and photos[0]['source']=='Auto.dev VIN gallery' and not photos[0]['inspection_allowed']:
                            warnings.append('Provider images can be previewed privately. External AI processing requires explicit provider permission.')
                    else:
                        merge({k:item[k] for k in IDENTITY if k in item},'Auto.dev VIN match (different listing URL)')
                        related_url=item['url']; warnings.append('A different listing for this VIN was found. Its price, mileage and photos were not imported.')
            except b.BuyerError as e: warnings.append('Auto.dev: '+str(e))
        if not all(k in fields for k in ('year','make','model')):
            try: merge(b.vin_decode(vin),'NHTSA VIN decoder; confirm specifications')
            except b.BuyerError as e: warnings.append('VIN decode: '+str(e))
    if not vin and not matched: warnings.append('This link does not contain a unique VIN. Paste the VIN from the listing or enter details manually.')
    if not photos: warnings.append('No authorized listing photos imported. Upload photos you have permission to review.')
    return {'status':'matched' if matched else 'partial' if fields else 'manual','fields':fields,'provenance':provenance,'photos':photos,'warnings':warnings,'related_url':related_url,'url':url,'retrieved_at':b.now_iso()}
