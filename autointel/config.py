from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data" / "processed"))
RAW_DIR = ROOT / "data" / "raw"
SOURCE_URL = "https://www.kaggle.com/datasets/austinreese/craigslist-carstrucks-data"
SOURCE_NAME = "Austin Reese · Craigslist Used Cars Dataset"
SOURCE_LICENSE = "CC0 1.0 (as published by dataset uploader)"
SOURCE_ID = "craigslist-reese"
SEED = 42
NUM = ["year", "mileage"]
CAT = ["make", "model", "transmission", "drive", "body", "state", "fuel", "condition", "title_status"]
FEATURES = NUM + CAT
