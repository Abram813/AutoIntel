"""Run real ASGI requests in-process without binding a socket (also used for E2E tests)."""
from __future__ import annotations
import asyncio
import base64
import json
import sys
from urllib.parse import urlsplit

async def exchange(app, method, url, body=b"", headers=None):
    parsed=urlsplit(url)
    scope={"type":"http","asgi":{"version":"3.0","spec_version":"2.4"},"http_version":"1.1",
           "method":method,"scheme":"http","path":parsed.path,"raw_path":parsed.path.encode(),
           "root_path":"","query_string":parsed.query.encode(),"headers":[(k.lower().encode(),v.encode()) for k,v in (headers or {}).items()],
           "client":("127.0.0.1",0),"server":("autointel.test",80)}
    messages=[]
    done=False
    async def receive():
        nonlocal done
        if not done:
            done=True
            return {"type":"http.request","body":body,"more_body":False}
        await asyncio.sleep(3600)
    async def send(message):
        messages.append(message)
    await app(scope,receive,send)
    start=next(m for m in messages if m["type"]=="http.response.start")
    data=b"".join(m.get("body",b"") for m in messages if m["type"]=="http.response.body")
    return start["status"],{k.decode():v.decode() for k,v in start["headers"]},data

def call(app,method,url,json_body=None):
    body=json.dumps(json_body).encode() if json_body is not None else b""
    return asyncio.run(exchange(app,method,url,body,{"content-type":"application/json"} if body else {}))

async def main():
    from autointel.api import app
    while line:=await asyncio.to_thread(sys.stdin.readline):
        try:
            req=json.loads(line)
            status,headers,data=await exchange(app,req["method"],req["url"],base64.b64decode(req.get("body","")),req.get("headers",{}))
            response={"status":status,"headers":headers,"body":base64.b64encode(data).decode()}
        except Exception as exc:
            response={"error":str(exc)}
        print(json.dumps(response),flush=True)

if __name__=="__main__":asyncio.run(main())
