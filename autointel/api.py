"""Same-origin ASGI API; all database statements use parameter binding."""
from __future__ import annotations
from functools import lru_cache
from contextlib import asynccontextmanager
from typing import Literal
import re
import joblib
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator, ConfigDict
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, FileResponse, Response
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from .config import ROOT,DATA_DIR,SOURCE_URL,SOURCE_NAME,SOURCE_LICENSE
from .db import Database
from .model import estimate
from .buyer_routes import routes as buyer_routes

db=Database()
ARTIFACT=DATA_DIR/"model.joblib"
DIST=ROOT/"dist"
Sort=Literal["price_asc","price_desc","mileage","year","deal","newest"]

class Filters(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    q:str|None=Field(None,max_length=150)
    make:str|None=Field(None,max_length=100)
    model:str|None=Field(None,max_length=150)
    trim:str|None=Field(None,max_length=100)
    transmission:str|None=Field(None,max_length=40)
    drive:str|None=Field(None,max_length=40)
    body:str|None=Field(None,max_length=40)
    state:str|None=Field(None,max_length=40)
    fuel:str|None=Field(None,max_length=40)
    condition:str|None=Field(None,max_length=40)
    title_status:str|None=Field(None,max_length=40)
    min_price:int|None=Field(None,ge=0,le=1000000)
    max_price:int|None=Field(None,ge=0,le=1000000)
    min_year:int|None=Field(None,ge=1980,le=2100)
    max_year:int|None=Field(None,ge=1980,le=2100)
    min_mileage:int|None=Field(None,ge=0,le=1000000)
    max_mileage:int|None=Field(None,ge=0,le=1000000)
    @model_validator(mode="after")
    def limits(self):
        for k in ("price","year","mileage"):
            lo,hi=getattr(self,"min_"+k),getattr(self,"max_"+k)
            if lo is not None and hi is not None and lo>hi:raise ValueError(f"Minimum {k} cannot exceed maximum.")
        return self

class ListingQuery(Filters):
    sort:Sort="newest"
    limit:int=Field(24,ge=1,le=100)
    offset:int=Field(0,ge=0,le=2000000)
    scored:bool=False

class Prediction(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    make:str=Field(min_length=1,max_length=100)
    model:str=Field(min_length=1,max_length=150)
    year:int=Field(ge=1980,le=2100)
    mileage:int=Field(ge=0,le=500000)
    transmission:str=Field("unknown",max_length=40)
    drive:str=Field("unknown",max_length=40)
    body:str=Field("unknown",max_length=40)
    state:str=Field("unknown",max_length=40)
    fuel:str=Field("unknown",max_length=40)
    condition:str=Field("unknown",max_length=40)
    title_status:str=Field("unknown",max_length=40)
    asking_price:int|None=Field(None,ge=500,le=500000)
    @field_validator("make","model","transmission","drive","body","state","fuel","condition","title_status")
    @classmethod
    def lower(cls,v): return " ".join(v.lower().split()) or "unknown"

def error(message,status=400): return JSONResponse({"error":message},status_code=status)

def parse_filters(request,cls=Filters):
    return cls.model_validate(dict(request.query_params)).model_dump(exclude_none=True)

def health(request):
    return JSONResponse({"status":"ok","snapshot_ready":bool(db.get_meta().get("quality")),"model_ready":ARTIFACT.is_file()})

def meta(request):
    m=db.get_meta()
    return JSONResponse({"ready":bool(m.get("quality")),"model_ready":ARTIFACT.is_file(),
                         "mode":"historical asking prices","source":{"name":SOURCE_NAME,"url":SOURCE_URL,"license":SOURCE_LICENSE},**m})

def listings(request):
    values=parse_filters(request,ListingQuery)
    sort=values.pop("sort");limit=values.pop("limit");offset=values.pop("offset");scored=values.pop("scored")
    return JSONResponse(db.listings(values,sort,limit,offset,scored))

def detail(request):
    rows=db.by_ids([request.path_params["id"]])
    return JSONResponse(rows[0]) if rows else error("Listing not found.",404)

def compare(request):
    ids=list(dict.fromkeys(request.query_params.get("ids","").split(",")))
    if not 1<=len(ids)<=4 or any(not re.fullmatch("[a-f0-9]{24}",i) for i in ids):return error("Supply one to four valid listing IDs.")
    return JSONResponse({"items":db.by_ids(ids)})

def snapshot_version(database):
    if database.url:
        quality=database.get_meta().get("quality",{})
        return (quality.get("input_sha256"),quality.get("clean_rows"),quality.get("scored_holdout_rows"))
    return database.path.stat().st_mtime_ns if database.exists else 0

@lru_cache(maxsize=64)
def cached_facets(database,version,make,search,model):
    return database.facets(make,search,model)

@lru_cache(maxsize=32)
def cached_analytics(database,version,items):
    return database.analytics(dict(items))

def facets(request):
    make=request.query_params.get("make","")[:100].lower() or None
    search=request.query_params.get("q","")[:150]
    model=request.query_params.get("model","")[:150].lower() or None
    return JSONResponse(cached_facets(db,snapshot_version(db),make,search,model))

def analytics(request):
    filters=parse_filters(request)
    return JSONResponse(cached_analytics(db,snapshot_version(db),tuple(sorted(filters.items()))))

def discovery(request):
    filters=parse_filters(request,Filters)
    if not filters.get("max_price"):return error("Choose a maximum budget.")
    # Strict preferences are filters. Scored listings are prioritized by uncertainty-aware deal rank.
    result=db.listings(filters,"deal",20,exclude_anomalies=True)
    for item in result["items"]:
        item["recommendation"]=f"Fits your budget and selected preferences. "+(
            f"{item['deal_category']} (historical estimate score {item['deal_score']}/100)." if item["deal_score"] is not None
            else "No independent holdout valuation available; not ranked as a verified deal.")
        if item["title_status"]!="clean":
            item["recommendation"]+=" Review the reported title status before considering this car."
    return JSONResponse(result)

@lru_cache(maxsize=1)
def load_artifact(path,mtime):
    # Never load untrusted uploads or remote pickles. Pipeline produces this file locally.
    return joblib.load(path)

async def predict(request):
    if not ARTIFACT.is_file():return error("Price model not trained. Import the historical dataset and run the pipeline.",503)
    try:
        if int(request.headers.get("content-length","0"))>8192:return error("Request body too large.",413)
        body=await request.body()
        if len(body)>8192:return error("Request body too large.",413)
        import json
        data=json.loads(body)
    except (ValueError,TypeError):return error("Invalid JSON body.")
    payload=Prediction.model_validate(data).model_dump()
    asking=payload.pop("asking_price")
    artifact=await run_in_threadpool(load_artifact,ARTIFACT,ARTIFACT.stat().st_mtime_ns)
    result=await run_in_threadpool(estimate,artifact,payload,asking)
    return JSONResponse(result)

def model_report(request):
    report=db.get_meta().get("model")
    return JSONResponse(report) if report else error("Model evaluation has not been run.",503)

def index(request):
    if (DIST/"index.html").exists():return FileResponse(DIST/"index.html")
    return Response("Frontend build missing. Run npm run build.",status_code=503)

async def validation_handler(request,exc):
    return JSONResponse({"error":"Invalid input","details":[{"field":".".join(map(str,e["loc"])),"message":e["msg"]} for e in exc.errors()]},status_code=422)

routes=[Route("/api/health",health),Route("/api/meta",meta),Route("/api/listings",listings),
        Route("/api/listings/{id}",detail),Route("/api/compare",compare),Route("/api/facets",facets),
        Route("/api/analytics",analytics),Route("/api/discover",discovery),Route("/api/predict",predict,methods=["POST"]),
        Route("/api/model-report",model_report)]+buyer_routes
if (DIST/"assets").is_dir():routes.append(Mount("/assets",StaticFiles(directory=DIST/"assets"),name="assets"))
routes.append(Route("/",index))
@asynccontextmanager
async def lifespan(app):
    if db.exists:
        await run_in_threadpool(db.initialize)
    yield

app=Starlette(routes=routes,exception_handlers={ValidationError:validation_handler},lifespan=lifespan)
