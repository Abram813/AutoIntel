"""Benchmark actual in-process ASP endpoints; excludes network/browser/render overhead."""
import json
import time
import statistics
from autointel.api import app
from scripts.asgi_bridge import call

CASES=[
    ("marketplace (first 24)","GET","/api/listings?sort=deal&limit=24",None),
    ("filtered search","GET","/api/listings?make=honda&state=wa&max_price=20000&limit=24&sort=price_asc",None),
    ("facets (Honda)","GET","/api/facets?make=honda",None),
    ("trim facets (Honda Accord)","GET","/api/facets?make=honda&model=accord",None),
    ("trim search (Honda Accord Sport)","GET","/api/listings?make=honda&model=accord&trim=sport&limit=24",None),
    ("market analytics (all)","GET","/api/analytics",None),
    ("market analytics (Honda)","GET","/api/analytics?make=honda",None),
    ("manual buyer assessment","POST","/api/buyer/analyze",{"make":"honda","model":"accord","trim":"sport","year":2018,"mileage":82000,"asking_price":14500,"state":"wa"}),
    ("estimate including explanations","POST","/api/predict",{"make":"honda","model":"accord","year":2018,"mileage":75000,"asking_price":17000}),
]
def run(repeats=5):
    results={}
    for name,method,path,payload in CASES:
        t=time.perf_counter()
        code,_,response=call(app,method,path,payload)
        first_ms=round((time.perf_counter()-t)*1000,2)
        assert code==200,(name,code,response[:200])
        times=[]
        for _ in range(repeats):
            t=time.perf_counter()
            code,_,response=call(app,method,path,payload)
            assert code==200
            times.append(round((time.perf_counter()-t)*1000,2))
        results[name]={"first_ms":first_ms,"median_ms":round(statistics.median(times),2),"min_ms":min(times),"max_ms":max(times),"response_bytes":len(response),"repeats":repeats}
    return results
if __name__=="__main__":print(json.dumps(run(),indent=2))
