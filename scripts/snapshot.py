"""Make/restore a versioned, checked, sanitized snapshot for a read-only deployment."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import importlib.metadata as md
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tarfile
import tempfile
from autointel.config import ROOT,DATA_DIR

FILES=("market.sqlite","model.joblib","quality.json","model_report.json")
ARCHIVE=ROOT/"artifacts"/"market-snapshot.tar.gz"
MANIFEST=ROOT/"artifacts"/"manifest.json"
PACKAGES=("scikit-learn","numpy","scipy","pandas","joblib")

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def verify_db(directory):
    q=json.loads((directory/"quality.json").read_text())
    with sqlite3.connect(f"file:{directory/'market.sqlite'}?mode=ro",uri=True) as conn:
        assert conn.execute("PRAGMA quick_check").fetchone()[0]=="ok","SQLite integrity check failed"
        assert not conn.execute("PRAGMA foreign_key_check").fetchall(),"Broken foreign keys"
        assert conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]==q["clean_rows"]
        assert conn.execute("SELECT COUNT(*) FROM valuations WHERE deal_score IS NOT NULL").fetchone()[0]==q["scored_holdout_rows"]
        assert conn.execute("SELECT COUNT(*) FROM listings WHERE source_listing_id<>id").fetchone()[0]==0,"Opaque IDs required"
        from autointel.etl import PRIVATE_PATTERN
        pattern=re.compile(PRIVATE_PATTERN)
        for sql in ("SELECT name FROM models","SELECT name FROM makes","SELECT region FROM locations",
                    "SELECT DISTINCT transmission FROM listings","SELECT DISTINCT drive FROM listings",
                    "SELECT DISTINCT body FROM listings","SELECT DISTINCT fuel FROM listings",
                    "SELECT DISTINCT condition FROM listings","SELECT DISTINCT title_status FROM listings"):
            assert not any(pattern.search(row[0]) for row in conn.execute(sql)),"Contact-pattern review required"
    return q

def pack(directory,archive,manifest):
    directory,archive,manifest=map(Path,(directory,archive,manifest))
    q=verify_db(directory)
    archive.parent.mkdir(parents=True,exist_ok=True)
    with archive.open("wb") as raw,gzip.GzipFile(filename="",mode="wb",fileobj=raw,mtime=0,compresslevel=6) as gz,tarfile.open(fileobj=gz,mode="w|") as tar:
        for name in FILES:
            file=directory/name
            info=tarfile.TarInfo(name)
            info.size=file.stat().st_size;info.mtime=0;info.mode=0o644
            with file.open("rb") as f:tar.addfile(info,f)
    meta={"archive_sha256":sha(archive),"archive_bytes":archive.stat().st_size,
          "source_url":q["source_url"],"license":q["license"],"input_sha256":q["input_sha256"],
          "clean_rows":q["clean_rows"],"scored_holdout_rows":q["scored_holdout_rows"],
          "files":{f:sha(directory/f) for f in FILES},
          "artifact_versions":{p:md.version(p) for p in PACKAGES}}
    manifest.write_text(json.dumps(meta,indent=2)+"\n")
    print(f"Packed {q['clean_rows']:,} records, {archive.stat().st_size/1024**2:.1f} MiB archive")

def restore(archive,manifest,directory):
    archive,manifest,directory=map(Path,(archive,manifest,directory))
    metadata=json.loads(manifest.read_text())
    if sha(archive)!=metadata["archive_sha256"]:raise ValueError("Archive checksum mismatch")
    for pkg,version in metadata["artifact_versions"].items():
        if md.version(pkg)!=version:raise ValueError(f"Artifact requires {pkg}=={version}, got {md.version(pkg)}")
    directory.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        tmp=Path(tmp)
        with tarfile.open(archive,"r:gz") as tar:
            members=tar.getmembers()
            if set(m.name for m in members)!=set(FILES) or len(members)!=len(FILES) or any(not m.isfile() for m in members):
                raise ValueError("Unexpected archive members")
            for m in members:
                with tar.extractfile(m) as source,(tmp/m.name).open("wb") as destination:
                    shutil.copyfileobj(source,destination)
                if sha(tmp/m.name)!=metadata["files"][m.name]:raise ValueError(f"{m.name} checksum mismatch")
        verify_db(tmp)
        for name in FILES:(tmp/name).replace(directory/name)
    print(f"Verified snapshot restored: {metadata['clean_rows']:,} records")

def main():
    p=argparse.ArgumentParser();p.add_argument("action",choices=["pack","restore"])
    p.add_argument("--archive",type=Path,default=ARCHIVE);p.add_argument("--manifest",type=Path,default=MANIFEST)
    p.add_argument("--directory",type=Path,default=DATA_DIR)
    args=p.parse_args()
    if args.action=="pack":pack(args.directory,args.archive,args.manifest)
    else:restore(args.archive,args.manifest,args.directory)

if __name__=="__main__":main()
