"""On-device Mac screenshot transcription and conservative vehicle field extraction."""
from __future__ import annotations
import base64
import csv
import io
import json
import os
import platform
import re
import subprocess
from pathlib import Path
from pydantic import Field, TypeAdapter
from . import buyer as b
from .catalog import MODELS, classify
from .config import ROOT

BINARY=ROOT/'.auto-local/listing_ocr'
STATES=set('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split())

class OCRLine(b.Strict):
    text: str=Field(max_length=1000)
    x: float=Field(ge=0,le=1)
    y: float=Field(ge=0,le=1)
    width: float=Field(ge=0,le=1)
    height: float=Field(ge=0,le=1)
    confidence: float=Field(ge=0,le=1)


def tesseract_binary():
    return next((Path(p) for p in ('/opt/homebrew/bin/tesseract','/usr/local/bin/tesseract') if Path(p).is_file() and os.access(p,os.X_OK)),None)


def available():
    return platform.system()=='Darwin' and os.getenv('AUTOINTEL_LOCAL_MODE')=='1' and ((BINARY.is_file() and os.access(BINARY,os.X_OK)) or tesseract_binary() is not None)


def tsv_lines(text):
    rows=list(csv.DictReader(io.StringIO(text),delimiter='\t')); groups={}
    page=next((r for r in rows if r['level']=='1'),None)
    if not page:raise ValueError('Missing OCR page')
    width,height=int(page['width']),int(page['height'])
    if width<=0 or height<=0:raise ValueError('Invalid OCR image size')
    for r in rows:
        if r['level']!='5' or not r['text'].strip():continue
        group=tuple(r[k] for k in ('page_num','block_num','par_num','line_num'))
        groups.setdefault(group,[]).append(r)
    result=[]
    for words in list(groups.values())[:256]:
        words.sort(key=lambda r:int(r['left']))
        left=min(int(r['left']) for r in words);top=min(int(r['top']) for r in words)
        right=max(int(r['left'])+int(r['width']) for r in words);bottom=max(int(r['top'])+int(r['height']) for r in words)
        result.append(OCRLine(text=' '.join(r['text'] for r in words)[:1000],x=max(0,left/width),y=max(0,top/height),width=min(1,(right-left)/width),height=min(1,(bottom-top)/height),confidence=max(0,min(1,sum(float(r['conf']) for r in words)/len(words)/100))))
    return result


def recognize(data):
    if not available():raise b.BuyerError('Local screenshot reading is unavailable. Restart with start.command to prepare it.',503)
    raw=base64.b64decode(data.split(',',1)[1],validate=True)
    # No shell, no temporary screenshot file, no inherited API credentials, no network.
    if BINARY.is_file() and os.access(BINARY,os.X_OK):
        try:
            result=subprocess.run([str(BINARY)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30,check=True,env={'PATH':'/usr/bin:/bin'})
            if len(result.stdout)>300_000:raise ValueError()
            lines=TypeAdapter(list[OCRLine]).validate_json(result.stdout)
            if len(lines)>256:raise ValueError()
            if lines:return lines,'Apple Vision'
        except (OSError,subprocess.SubprocessError,ValueError):pass
    engine=tesseract_binary()
    if engine:
        try:
            result=subprocess.run([str(engine),'stdin','stdout','-l','eng','--psm','11','tsv'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=35,check=True,env={'PATH':'/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin'})
            if len(result.stdout)>300_000:raise ValueError()
            lines=tsv_lines(result.stdout.decode('utf-8'))
            if lines:return lines,'Tesseract'
        except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):pass
        raise b.BuyerError('Both local OCR engines could not read this screenshot. Try a clearer cropped image or paste the listing text.',502)
    raise b.BuyerError('Apple Vision could not read this image. Try a clear cropped screenshot. If it still fails, install the free local fallback with `brew install tesseract`, then restart AutoIntel.',502)


def unique(items):
    values={v for v,_ in items}
    if len(values)==1:return items[0]
    return None


def titled_vehicle(text):
    match=re.match(r'^(?:used\s+)?((?:19|20)\d{2})\s+(.+)$',text.strip(),re.I)
    if not match:return None
    year=int(match[1]);tail=match[2].lower().replace('·',' ').replace('-',' ')
    tail=' '.join(tail.split())
    for make in sorted(MODELS,key=len,reverse=True):
        prefix=make.replace('-',' ')
        if tail.startswith(prefix+' '):
            model,trim=classify(make,tail[len(prefix)+1:])
            if model!='unclassified' and 1980<=year<=2100:return year,make,model,trim
    return None


def clean_description(lines):
    # Filter obvious contact/account strings; all text stays on device.
    private=re.compile(r'[\w.+-]+@[\w.-]+\.[a-z]{2,}|https?://|(?:\+1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]\d{4}\b',re.I)
    return ' '.join(private.sub('[contact omitted]',line) for line in lines).strip()[:5000]


def parse_lines(observations):
    # Vision geometry is normalized top-to-bottom. Keep columns separate so a
    # left-column odometer does not accidentally incorporate right-column VIN.
    lines=sorted((x for x in observations if x.confidence>=.5 and x.text.strip()),key=lambda x:(x.y,x.x))
    fields={}; evidence={}
    def add(key,item):
        if item is not None:fields[key],evidence[key]=item
    title_candidates=[(t,x) for x in lines if (t:=titled_vehicle(x.text))]
    titles={t for t,_ in title_candidates}
    if len(titles)!=1:return fields,evidence
    (year,make,model,trim),title=min(title_candidates,key=lambda t:t[1].y)
    # A single recognizable listing heading is required; do not mix unrelated cars.
    for k,v in [('year',year),('make',make),('model',model)]:add(k,(v,title.text))
    if trim!='unknown':add('trim',(trim,title.text))
    desc_headers=[x for x in lines if re.match(r"^seller[’']?s?\s+description\b|^description$",x.text.strip(),re.I) and x.y>=title.y]
    desc_y=min((x.y for x in desc_headers),default=2)
    spec_headers=[x.y for x in lines if re.match(r'^about this vehicle\b|^vehicle details\b|^specifications\b',x.text.strip(),re.I) and x.y>=title.y]
    spec_y=min(spec_headers,default=desc_y)
    specs=[x for x in lines if title.y<=x.y<desc_y]
    top=[x for x in specs if x.y<spec_y]
    amounts=[]
    for x in top:
        m=re.fullmatch(r'(?:asking price\s*:?\s*|price\s*:?\s*)?\$\s*([\d,]+)(?:\.00)?',x.text.strip(),re.I)
        if m:
            val=int(m[1].replace(',',''))
            neighbors=' '.join(i.text for i in top if abs(i.y-x.y)<=max(x.height,i.height)*1.2)
            if 500<=val<=500000 and not re.search(r'per month|/mo\b|monthly|down payment|installment|deposit',neighbors,re.I):amounts.append((val,x.text))
    add('asking_price',unique(amounts))
    mileages=[]; vins=[]; trans=[]; fuels=[]; conditions=[]; states=[]; drive=[]; bodies=[]
    for x in specs:
        line=x.text.strip()
        if m:=re.search(r'\b(?:driven|mileage|odometer)\s*:?\s*([\d,]+)\s*(?:mi\b|miles\b)',line,re.I):
            n=int(m[1].replace(',',''))
            if 0<=n<=500000:mileages.append((n,line))
        for match in re.finditer(r'(?<![A-Z0-9])'+b.VIN_PATTERN+r'(?![A-Z0-9])',line.upper()):
            v=match[0]
            if v[-4:].isdigit() and any(re.search(r'\bVIN\b',i.text,re.I) and abs(i.y-x.y)<max(x.height,i.height)*3 and abs(i.x-x.x)<.2 for i in specs):vins.append((v,line))
        if m:=re.search(r'\b(automatic|manual) transmission\b|^transmission\s*:\s*(automatic|manual)\b',line,re.I):trans.append(((m[1] or m[2]).lower(),line))
        if m:=re.search(r'^fuel(?: type)?\s*:\s*(gasoline|gas|diesel|electric|hybrid|plug-in hybrid)\b',line,re.I):fuels.append((m[1].lower(),line))
        if m:=re.fullmatch(r'(excellent|good|fair|poor|like new) condition',line,re.I):conditions.append((m[1].lower(),line))
        if m:=re.search(r'\b(?:listed .*? in|location:)\s+[^,]+,\s+([A-Z]{2})\b',line,re.I):
            if m[1].upper() in STATES:states.append((m[1].upper(),line))
        if m:=re.fullmatch(r'(?:drivetrain|drive)\s*:\s*(AWD|FWD|RWD|4WD|4x4|all-wheel drive|front-wheel drive|rear-wheel drive|four-wheel drive)',line,re.I):drive.append((m[1].lower(),line))
        if m:=re.fullmatch(r'body(?: style| type)?\s*:\s*(sedan|coupe|hatchback|wagon|suv|truck|convertible|van)',line,re.I):bodies.append((m[1].lower(),line))
    for k,items in [('mileage',mileages),('vin',vins),('transmission',trans),('fuel',fuels),('condition',conditions),('state',states),('drive',drive),('body',bodies)]:add(k,unique(items))
    description=[]
    if desc_headers:
        for x in lines:
            if x.y<=desc_y:continue
            line=x.text.strip()
            if re.match(r'^(?:see (?:less|more)|seller information|seller details|similar listings|sponsored|message seller|report listing)\b',line,re.I):break
            description.append(line)
        desc=clean_description(description)
        if desc:add('description',(desc,'Seller description transcribed from screenshot; review the full text in the form.'))
    title_status=[]
    for line in [x.text for x in specs]+description:
        for m in re.finditer(r'\b(clean|salvage|rebuilt) title\b',line,re.I):
            before=line[max(0,m.start()-18):m.start()]
            if not re.search(r'\b(?:not|no|unknown|maybe|uncertain)\b',before,re.I):title_status.append((m[1].lower(),m[0]))
    add('title_status',unique(title_status))
    return fields,evidence


def read_local_screenshot(q):
    b.reserve('local-ocr',12)
    lines,engine=recognize(q.screenshot)
    fields,evidence=parse_lines(lines)
    return {'fields':fields,'evidence':evidence,'source':engine+' on-device OCR (unverified transcription)','model':engine,'provider':'local','warning':'Read locally from the screenshot. Verify every field, especially VIN, mileage, title and price. No current listing availability or mechanical condition is verified.'}
