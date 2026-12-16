"""ASGI buyer workflow; independent from historical marketplace data."""
import json
import os
from urllib.parse import urlsplit
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.concurrency import run_in_threadpool
from . import buyer as b
from . import listing_import as importer
from . import listing_capture as capture
from . import local_ocr
from .model import estimate

def response(data,status=200):
    return JSONResponse(data,status_code=status,headers={"Cache-Control":"no-store"})

async def bounded_json(request,limit):
    chunks=[];size=0
    async for chunk in request.stream():
        size+=len(chunk)
        if size>limit:raise b.BuyerError("Request body too large.",413)
        chunks.append(chunk)
    try:return json.loads(b"".join(chunks))
    except (ValueError,TypeError):raise b.BuyerError("Invalid JSON.") from None

def trusted_local(request):
    """Only start.command's loopback service may use tokenless private routes.

    Exact Host and Origin checks plus JSON/custom-header POSTs prevent DNS
    rebinding and cross-site requests from silently consuming local quotas.
    Deployment defaults to token authentication; never trust forwarding headers.
    """
    if os.getenv("AUTOINTEL_LOCAL_MODE")!="1" or request.client is None or request.client.host not in ("127.0.0.1","::1"):return False
    try:
        host=request.headers.get("host","")
        target=urlsplit("http://"+host)
        if target.hostname not in ("127.0.0.1","localhost","::1") or target.username is not None or target.password is not None or target.path or target.query or target.fragment:return False
        if target.port!=int(os.getenv("PORT","8010")):return False
        origin=request.headers.get("origin")
        if origin and origin.lower()!=("http://"+host).lower():return False
        if request.headers.get("sec-fetch-site") not in (None,"same-origin","none"):return False
        if request.method=="POST" and (request.headers.get("content-type","").split(";",1)[0].strip().lower()!="application/json" or request.headers.get("x-autointel-local")!="1"):return False
        return True
    except (ValueError,TypeError):return False

def access_token(request):
    if trusted_local(request):return os.getenv("AUTOINTEL_PRIVATE_TOKEN","")
    return request.headers.get("x-autointel-token","")

def protected(request,service):
    b.require_private(service,access_token(request))

async def execute(fn,*args):
    try:return response(await run_in_threadpool(fn,*args))
    except b.BuyerError as e:return response({"error":str(e)},e.status)

def capabilities(request):
    return response({"live_enabled":b.enabled("live"),"import_enabled":importer.configured(),"vision_enabled":b.enabled("vision"),"local_access":trusted_local(request),"local_ocr_enabled":trusted_local(request) and local_ocr.available(),
        "live_source":"Auto.dev private developer evaluation; authorized access only",
        "photo_source":("Google Gemini (free-tier development; provider may use input to improve products)" if b.vision_provider()=="gemini" else "OpenAI (metered; explicitly configured)"),
        "vision_provider":b.vision_provider(),
        "recall_source":"NHTSA model-year campaigns"})

async def live(request):
    try:
        protected(request,"live")
        q=b.LiveQuery.model_validate(await bounded_json(request,8192))
        return await execute(b.live_search,q)
    except b.BuyerError as e:return response({"error":str(e)},e.status)

async def vin(request):
    return await execute(b.vin_decode,request.path_params["vin"].upper())

async def recalls(request):
    q=b.RecallQuery.model_validate(dict(request.query_params))
    return await execute(b.recalls,q)

def analyze_subject(subject,token):
    # Import here so existing API fixtures/configuration remain the source of truth.
    from . import api
    historical=b.historical_comps(api.db,subject)
    prediction=None; model_label=None
    make,raw,base,trim=b.catalog_subject(subject)
    if api.ARTIFACT.is_file():
        artifact=api.load_artifact(api.ARTIFACT,api.ARTIFACT.stat().st_mtime_ns)
        # Available exact original label wins. Otherwise use the observed label of
        # matching comparables; never silently substitute a different trim.
        support=artifact["support"]["makes_models"]
        model_label=raw
        if (make,raw) not in support and historical and trim!="unknown" and (make,historical["model_label"]) in support:
            model_label=historical["model_label"]
        values={"make":make,"model":model_label,"year":subject.year,"mileage":subject.mileage}
        for k in ("transmission","drive","body","state","fuel","condition","title_status"):
            values[k]=b.norm(getattr(subject,k)) or "unknown"
        values["fuel"]={"gasoline":"gas","plug-in hybrid":"hybrid"}.get(values["fuel"],values["fuel"])
        values["drive"]={"front-wheel drive":"fwd","rear-wheel drive":"rwd","all-wheel drive":"awd","four-wheel drive":"4wd"}.get(values["drive"],values["drive"])
        if (make,model_label) in support and all(artifact["support"][k][0]<=values[k]<=artifact["support"][k][1] for k in ("year","mileage")):
            prediction=estimate(artifact,values,subject.asking_price)
    current=None; current_error=None
    if subject.current_comps:
        try:
            b.require_private("live",token)
            current=b.current_comps(subject)
        except b.BuyerError as e:current_error=str(e)
    assessment=b.evaluate_price(subject,prediction,historical,current)
    flags=b.text_flags(subject)
    requests=["Verify full out-the-door price, fees, title and vehicle history.",
        "Ask for service records, cold-start demonstration and independent pre-purchase inspection.",
        "Check the specific VIN for unrepaired recalls through NHTSA."]
    if flags:requests.insert(0,"Clarify the flagged seller text or reported title; it is not a confirmed diagnosis.")
    return {"vehicle":{"year":subject.year,"make":subject.make,"model":subject.model,"trim":subject.trim,"asking_price":subject.asking_price,"mileage":subject.mileage},
        "historical":historical,"prediction":prediction,"prediction_model_label":model_label if prediction else None,
        "current":current,"current_error":current_error,"assessment":assessment,"flags":flags,"checklist":requests,
        "source_period":api.db.get_meta().get("quality",{}).get("last_posted"),
        "limitations":["Pricing is based on asking prices, not verified transactions.",
            "Unknown condition, trim and title information can materially change value.",
            "No pricing result confirms safety, mechanical condition, vehicle history or availability."]}

async def analyze(request):
    try:
        q=b.Subject.model_validate(await bounded_json(request,16384))
        return await execute(analyze_subject,q,access_token(request))
    except b.BuyerError as e:return response({"error":str(e)},e.status)

async def photos(request):
    try:
        protected(request,"vision")
        q=b.PhotoRequest.model_validate(await bounded_json(request,8_100_000))
        return await execute(b.inspect_photos,q)
    except b.BuyerError as e:return response({"error":str(e)},e.status)

async def import_url(request):
    try:
        token=access_token(request)
        importer.authorize(token)
        q=importer.ImportRequest.model_validate(await bounded_json(request,8192))
        return await execute(importer.import_listing,q,token)
    except b.BuyerError as e:return response({"error":str(e)},e.status)

async def import_photo(request):
    try:
        importer.authorize(access_token(request))
        q=importer.ImageRequest.model_validate(await bounded_json(request,12000))
        return await execute(importer.image_data,q)
    except b.BuyerError as e:return response({"error":str(e)},e.status)

async def import_screenshot(request):
    try:
        q=capture.CaptureRequest.model_validate(await bounded_json(request,2_010_000))
        if q.mode=="local":
            if not trusted_local(request):raise b.BuyerError("Local OCR is only available through the local AutoIntel app.",403)
            return await execute(local_ocr.read_local_screenshot,q)
        protected(request,"vision")
        return await execute(capture.read_screenshot,q)
    except b.BuyerError as e:return response({"error":str(e)},e.status)

routes=[Route("/api/buyer/import/screenshot",import_screenshot,methods=["POST"]),Route("/api/buyer/import",import_url,methods=["POST"]),Route("/api/buyer/import/photo",import_photo,methods=["POST"]),Route("/api/buyer/capabilities",capabilities),Route("/api/buyer/live",live,methods=["POST"]),
    Route("/api/buyer/analyze",analyze,methods=["POST"]),Route("/api/buyer/vin/{vin}",vin),
    Route("/api/buyer/recalls",recalls),Route("/api/buyer/photos",photos,methods=["POST"])]
