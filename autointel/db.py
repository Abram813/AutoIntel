"""Relational read model. PostgreSQL in deployment, SQLite for zero-admin development."""
from __future__ import annotations
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import math
from decimal import Decimal
from .config import DATA_DIR,SOURCE_ID,SOURCE_NAME,SOURCE_URL,SOURCE_LICENSE
from .catalog import classify

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, license TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS makes (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS models (
 id INTEGER PRIMARY KEY, make_id INTEGER NOT NULL REFERENCES makes(id),
 name TEXT NOT NULL, base_name TEXT NOT NULL DEFAULT '', trim_name TEXT NOT NULL DEFAULT '', UNIQUE(make_id,name)
);
CREATE TABLE IF NOT EXISTS locations (
 id INTEGER PRIMARY KEY, state TEXT NOT NULL, region TEXT NOT NULL, UNIQUE(state,region)
);
CREATE TABLE IF NOT EXISTS listings (
 id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
 source_listing_id TEXT NOT NULL, model_id INTEGER NOT NULL REFERENCES models(id),
 location_id INTEGER NOT NULL REFERENCES locations(id), year INTEGER NOT NULL,
 mileage INTEGER NOT NULL CHECK(mileage>=0), price INTEGER NOT NULL CHECK(price>0),
 transmission TEXT NOT NULL, drive TEXT NOT NULL, body TEXT NOT NULL, fuel TEXT NOT NULL,
 condition TEXT NOT NULL, title_status TEXT NOT NULL, posted_at TEXT NOT NULL,
 UNIQUE(source_id,source_listing_id)
);
CREATE TABLE IF NOT EXISTS valuations (
 listing_id TEXT PRIMARY KEY REFERENCES listings(id), estimate INTEGER NOT NULL,
 low INTEGER NOT NULL, high INTEGER NOT NULL, deal_score INTEGER CHECK(deal_score BETWEEN 0 AND 100),
 deal_category TEXT NOT NULL, difference INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_listings_price ON listings(price);
CREATE INDEX IF NOT EXISTS idx_listings_year ON listings(year);
CREATE INDEX IF NOT EXISTS idx_listings_mileage ON listings(mileage);
CREATE INDEX IF NOT EXISTS idx_listings_model ON listings(model_id);
CREATE INDEX IF NOT EXISTS idx_listings_location ON listings(location_id);
CREATE INDEX IF NOT EXISTS idx_listings_posted ON listings(posted_at);
CREATE INDEX IF NOT EXISTS idx_valuations_score ON valuations(deal_score);
"""
BASE_JOIN = """FROM listings l JOIN models mo ON mo.id=l.model_id JOIN makes ma ON ma.id=mo.make_id
JOIN locations loc ON loc.id=l.location_id"""
JOIN = BASE_JOIN+" LEFT JOIN valuations v ON v.listing_id=l.id"
FIELDS = """l.id,ma.name AS make,mo.base_name AS model,mo.trim_name AS trim,mo.name AS model_text,l.year,l.mileage,l.price,l.transmission,l.drive,l.body,
loc.state,loc.region,l.fuel,l.condition,l.title_status,l.posted_at,
v.estimate,v.low,v.high,v.deal_score,v.deal_category,v.difference"""
FILTERS = {"make":"ma.name","model":"mo.base_name","trim":"mo.trim_name","transmission":"l.transmission","drive":"l.drive",
           "body":"l.body","state":"loc.state","fuel":"l.fuel","condition":"l.condition","title_status":"l.title_status"}
SORTS = {"price_asc":"l.price ASC", "price_desc":"l.price DESC","mileage":"l.mileage ASC",
         "year":"l.year DESC","deal":"CASE WHEN v.deal_score IS NULL THEN 1 ELSE 0 END, v.deal_score DESC",
         "newest":"l.posted_at DESC"}
RANGES = {"min_price":("l.price",">="),"max_price":("l.price","<="),"min_year":("l.year",">="),
          "max_year":("l.year","<="),"max_mileage":("l.mileage","<="),"min_mileage":("l.mileage",">=")}

class Database:
    def __init__(self,path:Path|None=None,url:str|None=None):
        self.path=path or DATA_DIR/"market.sqlite"
        self.url=os.getenv("DATABASE_URL") if url is None else url

    @property
    def exists(self): return bool(self.url) or self.path.exists()

    @contextmanager
    def connect(self):
        if self.url:
            import psycopg
            from psycopg.rows import dict_row
            conn=psycopg.connect(self.url,row_factory=dict_row)
        else:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            conn=sqlite3.connect(self.path,timeout=20)
            conn.row_factory=sqlite3.Row; conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback(); raise
        finally: conn.close()

    def sql(self,statement):
        return statement.replace("?", "%s") if self.url else statement

    def initialize(self):
        with self.connect() as conn:
            for statement in SCHEMA.split(";"):
                if statement.strip(): conn.execute(statement)
            # Upgrade existing, already trained snapshots without recomputing valuations.
            if self.url:
                columns={r["column_name"] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='models'").fetchall()}
            else:
                columns={r["name"] for r in conn.execute("PRAGMA table_info(models)").fetchall()}
            for col in ("base_name","trim_name"):
                if col not in columns:conn.execute(f"ALTER TABLE models ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
            cur=conn.cursor()
            pending=cur.execute("SELECT mo.id,ma.name AS make,mo.name AS raw_model FROM models mo JOIN makes ma ON ma.id=mo.make_id WHERE mo.base_name='' OR mo.trim_name=''").fetchall()
            if pending:
                cur.executemany(self.sql("UPDATE models SET base_name=?,trim_name=? WHERE id=?"),[( *classify(r["make"],r["raw_model"]),r["id"]) for r in pending])
            conn.execute("CREATE INDEX IF NOT EXISTS idx_models_catalog ON models(make_id,base_name,trim_name)")

    def query(self,statement,params=()):
        if not self.exists: return []
        with self.connect() as conn:
            return [{k:(float(v) if isinstance(v,Decimal) else v) for k,v in dict(r).items()}
                    for r in conn.execute(self.sql(statement),params).fetchall()]

    def get_meta(self):
        return {r["key"]:json.loads(r["value"]) for r in self.query("SELECT key,value FROM metadata")}

    def populate(self,df,valuations,quality,report):
        self.initialize()
        makes={v:i+1 for i,v in enumerate(sorted(df.make.unique()))}
        models={v:i+1 for i,v in enumerate(sorted(set(zip(df.make,df.model))))}
        locations={v:i+1 for i,v in enumerate(sorted(set(zip(df.state,df.region))))}
        with self.connect() as conn:
            cur=conn.cursor()
            for table in ("valuations","listings","models","makes","locations","sources","metadata"):
                cur.execute(f"DELETE FROM {table}")
            cur.execute(self.sql("INSERT INTO sources VALUES (?,?,?,?)"),(SOURCE_ID,SOURCE_NAME,SOURCE_URL,SOURCE_LICENSE))
            cur.executemany(self.sql("INSERT INTO makes VALUES (?,?)"),[(i,m) for m,i in makes.items()])
            cur.executemany(self.sql("INSERT INTO models (id,make_id,name,base_name,trim_name) VALUES (?,?,?,?,?)"),[(i,makes[m],mod,*classify(m,mod)) for (m,mod),i in models.items()])
            cur.executemany(self.sql("INSERT INTO locations VALUES (?,?,?)"),[(i,s,r) for (s,r),i in locations.items()])
            stmt=self.sql("INSERT INTO listings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
            rows=((r.id,SOURCE_ID,r.id,models[(r.make,r.model)],locations[(r.state,r.region)],
                   int(r.year),int(r.mileage),int(r.price),r.transmission,r.drive,r.body,r.fuel,r.condition,r.title_status,r.posted_at)
                  for r in df.itertuples(index=False))
            cur.executemany(stmt,rows)
            cur.executemany(self.sql("INSERT INTO valuations VALUES (?,?,?,?,?,?,?)"),
                ((r.id,int(r.estimate),int(r.low),int(r.high),int(r.deal_score) if r.deal_score is not None and not math.isnan(r.deal_score) else None,r.deal_category,int(r.difference)) for r in valuations.itertuples(index=False)))
            cur.executemany(self.sql("INSERT INTO metadata VALUES (?,?)"),[(k,json.dumps(v,allow_nan=False)) for k,v in (("quality",quality),("model",report))])

    def listings(self,filters,sort="newest",limit=24,offset=0,scored=False,exclude_anomalies=False):
        clauses,params=where(filters)
        if scored: clauses.append("v.deal_score IS NOT NULL")
        if exclude_anomalies: clauses.append("(v.listing_id IS NULL OR v.deal_score IS NOT NULL)")
        condition=condition_sql(clauses)
        if not self.exists:return {"items":[],"total":0}
        total=self.query("SELECT COUNT(*) AS n "+JOIN+condition,params)[0]["n"]
        items=self.query("SELECT "+FIELDS+" "+JOIN+condition+" ORDER BY "+SORTS[sort]+", l.id LIMIT ? OFFSET ?",[*params,limit,offset])
        return {"items":items,"total":total}

    def by_ids(self,ids):
        if not ids:return []
        rows=self.query("SELECT "+FIELDS+" "+JOIN+" WHERE l.id IN ("+",".join("?" for _ in ids)+")",ids)
        mapping={r["id"]:r for r in rows}
        return [mapping[i] for i in ids if i in mapping]

    def facets(self,make=None,search=None,model=None):
        output={}
        for name,col in {**FILTERS,"model_text":"mo.name"}.items():
            if (name in ("model","model_text") and not make) or (name=="trim" and (not make or not model)):
                output[name]=[];continue
            filters={"make":make} if name in ("model","trim","model_text") and make else {}
            if name=="trim":filters["model"]=model
            if name=="model" and search: filters["q"]=search
            c,p=where(filters)
            output[name]=self.query(f"SELECT {col} AS value,COUNT(*) AS n "+BASE_JOIN+condition_sql(c)+f" GROUP BY {col} ORDER BY "+(f"CASE WHEN {col} IN ('unknown','unclassified') THEN 1 ELSE 0 END, value" if name in ("model","trim") else "n DESC,value")+" LIMIT 300",p)
        return output

    def analytics(self,filters):
        c,p=where(filters); w=condition_sql(c)
        summary=self.query("SELECT COUNT(*) AS n,AVG(l.price) AS avg_price,AVG(l.mileage) AS avg_mileage,AVG(l.year) AS avg_year,MIN(l.posted_at) AS first,MAX(l.posted_at) AS last "+BASE_JOIN+w,p)
        def groups(expression,order="n DESC",limit=30):
            return self.query(f"SELECT {expression} AS label,COUNT(*) AS n,AVG(l.price) AS avg_price,AVG(l.mileage) AS avg_mileage "+BASE_JOIN+w+f" GROUP BY {expression} ORDER BY {order} LIMIT ?",[*p,limit])
        # Numeric buckets are integer division in both engines; CAST ensures consistent grouping.
        price=groups("CAST(l.price / 5000 AS INTEGER)","label ASC",32)
        mileage=groups("CAST(l.mileage / 25000 AS INTEGER)","label ASC",16)
        data={"summary":summary[0] if summary else {"n":0}, "make":groups("ma.name",limit=15),
              "model":groups("ma.name || ' ' || mo.base_name",limit=15),"state":groups("loc.state",limit=55),
              "body":groups("l.body",limit=15),"year":groups("l.year","label ASC",100),
              "month":groups("SUBSTR(l.posted_at,1,7)","label ASC",120),
              "price_distribution":price,"mileage_price":mileage}
        # Stable evenly distributed hash id ordering for up to 350 points of the filtered market.
        data["scatter"]=self.query("SELECT l.mileage,l.price,l.year,ma.name AS make "+BASE_JOIN+w+" ORDER BY l.id LIMIT 350",p)
        return data

def where(filters):
    clauses=[];params=[]
    for key,col in FILTERS.items():
        if filters.get(key): clauses.append(col+"=?");params.append(filters[key].lower())
    for key,(col,op) in RANGES.items():
        if filters.get(key) is not None: clauses.append(col+op+"?");params.append(filters[key])
    if filters.get("q"):
        # Escape user wildcard input; wildcard matching is explicit, SQL parameters prevent injection.
        q=filters["q"].lower().replace("!","!!").replace("%","!%").replace("_","!_")
        clauses.append("((ma.name || ' ' || mo.name || ' ' || loc.region || ' ' || loc.state) LIKE ? ESCAPE '!' OR (ma.name || ' ' || mo.base_name || ' ' || mo.trim_name) LIKE ? ESCAPE '!')")
        params.extend(["%"+q+"%","%"+q+"%"])
    return clauses,params

def condition_sql(clauses):return " WHERE "+" AND ".join(clauses) if clauses else ""
