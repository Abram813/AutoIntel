"""Download the published dataset archive; no scraping, bypass or private credentials."""
from pathlib import Path
import shutil
import urllib.request
import zipfile
import tempfile

URL="https://www.kaggle.com/api/v1/datasets/download/austinreese/craigslist-carstrucks-data"
target=Path(__file__).resolve().parents[1]/"data/raw/vehicles.csv"
target.parent.mkdir(parents=True,exist_ok=True)
if target.exists():
    raise SystemExit(f"{target} already exists; refusing overwrite. Remove/move it intentionally before updating.")
with tempfile.TemporaryDirectory(dir=target.parent) as work:
    archive=Path(work)/"source.zip"
    try:
        request=urllib.request.Request(URL,headers={"User-Agent":"AutoIntel/1.0 (research ETL)"})
        with urllib.request.urlopen(request,timeout=120) as response,archive.open("wb") as f:
            shutil.copyfileobj(response,f)
        with zipfile.ZipFile(archive) as z:
            candidates=[n for n in z.namelist() if Path(n).name=="vehicles.csv"]
            if len(candidates)!=1: raise ValueError("Expected exactly one vehicles.csv member.")
            extracted=Path(work)/"vehicles.csv"
            with z.open(candidates[0]) as src, extracted.open("wb") as dst: shutil.copyfileobj(src,dst)
            extracted.replace(target)
    except Exception as exc:
        raise SystemExit(f"Download unavailable: {exc}. Download manually from Kaggle and place vehicles.csv in {target.parent}")
print(f"Downloaded {target} ({target.stat().st_size:,} bytes)")
