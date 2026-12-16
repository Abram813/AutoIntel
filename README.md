# AutoIntel
**Used-car market intelligence without pretending that asking prices are sale prices.**

AutoIntel is an end-to-end, reproducible automotive analytics product built on a real US historical listing snapshot. It supports vehicle research, transparent statistical valuation, side-by-side comparisons, and preference-based discovery.

![Marketplace showing real historical data](docs/screenshots/market-desktop.png)

## Demo
Explore the marketplace, filter by Manufacturer → Model → Trim (for example Honda → Accord → Sport), save a vehicle, add two to Compare, or open a listing and choose Estimate these specifications. Marketplace, discovery, and market analytics all support dependent model and trim filters. The Methodology page reports measured validation and test results, interval coverage, and error slices.

| Valuation | Analytics | Comparison |
| --- | --- | --- |
| ![Estimator](docs/screenshots/estimator-desktop.png) | ![Analytics](docs/screenshots/analytics-desktop.png) | ![Compare](docs/screenshots/compare-desktop.png) |

[Trim-search screenshot](docs/screenshots/market-trim.png) · [Mobile screenshot](docs/screenshots/market-mobile.png) · [Technical case study](PROJECT_WALKTHROUGH.md) · [Interview prep](INTERVIEW_PREP.md) · [Evidence](docs/)

## Results from the actual snapshot
- 295,451 raw records → **163,150 cleaned, deduplicated records** from Sep 30–Nov 3, 2026 (UTC).
- Manufacturer-scoped text normalization recognizes model families on 155,523 records and trim labels on 47,979 records; unrecognized trims remain Not reported. For Honda Accord alone, 2,323 records include 161 classified as Sport.
- 26,097 independently evaluated holdout records; 25,318 receive a numeric deal score; 779 extreme price anomalies have the score withheld.
- Histogram gradient boosting selected by validation MAE.
- Held-out **MAE $3,770.03**, RMSE $6,731.56, R² 0.7299.
- Predicted-price-band nominal 90% intervals covered 89.21% of the later holdout. This is a retrospective recalibration assessment, not a fresh test.
- Full local pipeline: 39.86 s; archive: 23.5 MiB (after catalog enrichment).

### Validation comparison
All candidates use the same 88,563 training records, 24,941 validation records, and fixed preprocessing learned only on training data.

| Candidate | Validation MAE | RMSE | R² |
| --- | ---: | ---: | ---: |
| Median baseline | $8,977.16 | $14,268.54 | -0.0478 |
| Ridge linear regression | $4,799.61 | $8,283.76 | 0.6468 |
| Random forest | $4,310.96 | $7,591.42 | 0.7034 |
| Histogram gradient boosting | **$3,791.38** | $6,784.92 | 0.7631 |

58% less validation MAE than the median baseline (not a claim about achieved deal savings). [Exact evaluation](docs/model-report.json), [initial global-interval evaluation](docs/initial-global-interval-report.json), [data audit](docs/data-quality.json).

## Run locally

### Quick start on macOS
Double-click `start.command` or run:
```bash
cd "/Users/abram/Documents/ChatGPT/Side projects/AutoIntel"
./start.command
```
Open [http://127.0.0.1:8010](http://127.0.0.1:8010). The local script prefers this project's venv, then an available compatible Python interpreter, and only on this workspace can use the neighboring project's already-installed environment read-only. The standalone setup below is recommended.

### Independent setup (Python 3.14.2, Node 22+)
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-runtime.txt pytest pytest-cov
npm ci
npm run build
python -m scripts.snapshot restore
python -m uvicorn autointel.api:app --host 127.0.0.1 --port 8010
```
The versioned, integrity-checked snapshot is included in `artifacts/`; no Kaggle account or training required to run the demo. Never load untrusted joblib artifacts.

### Rebuild from upstream data
Download [Austin Reese's Craigslist Used Cars Dataset](https://www.kaggle.com/datasets/austinreese/craigslist-carstrucks-data), published as CC0 1.0 by the uploader. Extract its `vehicles.csv` to `data/raw/vehicles.csv`, or run `python scripts/download_data.py` where Kaggle's public download is accessible. No scraping or access-control bypass.
```bash
python -m autointel.pipeline --input data/raw/vehicles.csv
python -m scripts.snapshot pack
```
Actual source SHA-256 and snapshot file hashes are recorded in `artifacts/manifest.json`. Source versions can change; date bounds and record counts are computed from the input. Refresh is a full deterministic snapshot replacement rather than an unsupported incremental crawl. Raw files, derived local files and credentials are Git-ignored. The release archive excludes URLs, seller descriptions, images, actual VINs, addresses, contact fields and unredacted source listing IDs; pattern-based redaction of free-text model labels is conservative but not a guarantee against every possible identifier.

## Architecture and data model

```mermaid
flowchart LR
  A[Authorized Kaggle CSV] --> B[ETL: schema, clean, dedupe]
  B --> C[Calendar-day split]
  C --> D[Train four sklearn pipelines]
  D --> E[Validation MAE selection]
  E --> F[Separate price-band calibration]
  F --> G[Later test + scored records]
  B --> H[(Normalized relational catalog)]
  G --> H
  G --> I[Versioned model artifact]
  H --> J[Starlette REST API]
  I --> J
  J --> K[React + TypeScript UI]
```

```mermaid
erDiagram
  SOURCES ||--o{ LISTINGS : provides
  MAKES ||--o{ MODELS : contains
  MODELS ||--o{ LISTINGS : identifies
  LOCATIONS ||--o{ LISTINGS : locates
  LISTINGS ||--o| VALUATIONS : scores
  SOURCES {
    text id PK
    text name
    text url
    text license
  }
  MAKES {
    int id PK
    text name UK
  }
  MODELS {
    int id PK
    int make_id FK
    text name
    text base_name
    text trim_name
  }
  LOCATIONS {
    int id PK
    text state
    text region
  }
  LISTINGS {
    text id PK
    text source_id FK
    int model_id FK
    int location_id FK
    int year
    int mileage
    int price
    text posted_at
  }
  VALUATIONS {
    text listing_id PK
    int estimate
    int low
    int high
    int deal_score
    text deal_category
  }
```

The database also includes transmission, drive, body, fuel, condition, title status, opaque source identifier, estimate-minus-asking difference, and metadata JSON. Indexed price/year/mileage/model/location/date/score support queries. The code supports PostgreSQL via psycopg and SQLite; the portfolio deployment uses the read-only SQLite snapshot to avoid an expiring free database, paid persistence, and unnecessary operations. Cache keys track the local snapshot mtime or Postgres source metadata.

### PostgreSQL development
With Docker Compose available:
```bash
docker compose up -d postgres
export DATABASE_URL=postgresql://autointel:autointel_local_only@localhost:5432/autointel
python -m scripts.load_postgres
python -m uvicorn autointel.api:app --port 8010
```
Only run against a dedicated database; snapshot loading replaces the AutoIntel tables transactionally. Set live credentials securely using environment variables. The local SQLite adapter was tested; PostgreSQL integration is configured for CI but needs a provisioned instance.

## ML methodology
The target is historical USD **asking price**. Features: model year, odometer, normalized make and original cleaned seller model label, transmission, drivetrain, body style, state, fuel, condition and title status. No price target in features, posting date only determines chronological partitions, VIN used for deduplication only. Missing categories are marked unknown. Separate days prevent temporal overlap:

| Partition | Rows | UTC date span |
| --- | ---: | --- |
| Train | 88,563 | Sep 30–Oct 18 |
| Validation | 24,941 | Oct 19–23 |
| Calibration | 23,549 | Oct 24–28 |
| Test | 26,097 | Oct 29–Nov 3 |

Validation MAE chooses the model. Numeric/categorical preprocessing is part of sklearn pipelines; ridge uses standardized numerics + sparse one-hot, tree models use capped rare-category ordinal encoding, gradient boosting handles encoded categories natively. The initial global split-conformal interval was refined after inspection of price-dependent errors; the final point model was selected on validation only, but reported final test metrics after data sanitization and banded-calibration changes are a retrospective re-evaluation on the same holdout, not an untouched independent replication. See [case study](PROJECT_WALKTHROUGH.md).

The calibration radius is the conservative empirical 90th percentile of absolute residuals by **predicted** price band (global fallback if fewer than 100 calibration records). The score is clipped to 0–100: `50 + 25 * (estimated - asking) / radius`. Categories depend on whether asking falls below, inside, or above the interval. If the asking price lies outside the interval and below 35% of an estimate of at least $5,000, or above three times the estimate, withhold the deal score and flag it for verification. This is a product heuristic, not fraud detection. Only independent test records receive catalog valuations; custom inputs can receive predictions with caveats.

## REST API
All same-origin JSON, input validated with Pydantic; SQL values parameter-bound. Errors return 400/404/422/503 as appropriate.

| Method / path | Purpose |
| --- | --- |
| GET `/api/health` | Snapshot/model readiness |
| GET `/api/meta` | Source, data quality, evaluation |
| GET `/api/listings?make=honda&max_price=18000&sort=price_asc&limit=24` | Paginated catalog; `q, model, trim, body, drive, transmission, state, fuel, condition, title_status`, price/year/mileage min/max, `scored,offset` |
| GET `/api/listings/{id}` | One historical record |
| GET `/api/facets?make=honda&model=accord` | Model families by make; trims by make/model; original model labels for estimator suggestions |
| GET `/api/compare?ids=id1,id2` | One to four actual record IDs, in requested order |
| GET `/api/analytics?make=honda&state=wa` | Filtered summary, distributions, state/model/body/year/month groups, sampled scatter |
| GET `/api/discover?max_price=20000&max_mileage=100000&body=sedan` | Preference filters, ranking and explanations |
| POST `/api/predict` | Asking-price estimate, interval, reference sensitivity and optional deal score |
| GET `/api/model-report` | Actual model evaluation and error breakdown |

Example predictor:
```bash
curl -s http://127.0.0.1:8010/api/predict \
  -H 'Content-Type: application/json' \
  -d '{"make":"honda","model":"accord","year":2018,"mileage":75000,"asking_price":17000,"transmission":"automatic","drive":"fwd","body":"sedan","fuel":"gas","state":"wa","condition":"good","title_status":"clean"}'
```

## Testing and performance
```bash
python -m pytest -q --cov=autointel --cov-report=term-missing
npm run build
npx playwright install chromium
AUTOINTEL_PYTHON=python npm test
python -m scripts.benchmark
```
**Latest local result: 40 tests passed, one PostgreSQL integration test skipped; 94.5% executable-line hit estimate (669/708 Python package lines), TypeScript build and one comprehensive real-data desktop/mobile browser E2E passed.**

The E2E test forwards requests to the real ASGI application in-process, without a network listener or mock API response, and uses the shipped historical snapshot. It validates desktop filtering, dependent model and trim selections, actual predictions, saves, comparison, recommendations, analytics, methodology and mobile overflow. Screenshot evidence is in docs/screenshots. See [benchmarks](docs/benchmark.json) for actual local cold and warm in-process timings; no network or Render latency included. See [coverage diagnostic](docs/line-coverage.json) for stdlib executable-line hits; CI is configured to produce standard pytest-cov output and exercise PostgreSQL.

## Deployment
The app requires a web service, **not** a static site. The Dockerfile builds the React app, installs the training-compatible Python runtime and restores the sanitized snapshot during build. It runs a single Uvicorn worker on Render's PORT and does not train at boot. `render.yaml` defines free Docker web service, main, health path and autoDeployTrigger: commit.

Repository: [Abram813/AutoIntel](https://github.com/Abram813/AutoIntel). Run `./publish.command` in a local Terminal with GitHub and Render CLI authenticated. It pushes the reviewed local main commits and checks the active Render workspace before creating a free service. If the GitHub integration is not connected, use Render Dashboard → New → Blueprint, select Abram813/AutoIntel and choose the free plan. Confirm main, auto-deploy, health check, and actual deployed commit. Free service cold starts are expected. No paid resources are required; the local build environment cannot access the GitHub or Render network, so live deployment was not verified by the developer agent.

## Limitations and future improvements
- Snapshot represents Craigslist listings, not the entire US used-car market, active inventory, or verified transactions.
- Asking prices, trim strings, reported condition, and body style may be inaccurate. Trim and canonical model are derived from seller-entered model text using manufacturer-aware, longest-match rules, not VIN decoding; unknown labels are not guessed. The original sanitized model label (API `model_text`) remains searchable and is passed unchanged to the trained valuation model. No independent structured trim or vehicle history; no seller photos copied because provenance/rights are not established.
- Duplicate detection can both miss repeated postings with missing VIN and collapse identical records. Snapshot is 35 days; price-by-year is **cross-sectional**, not true depreciation, and monthly changes reflect different cars.
- Prediction accuracy is heterogeneous: expensive cars are substantially harder. Intervals are broad, distribution shift can reduce coverage, and model-sensitive factors are neither additive nor causal.
- No user accounts or server-side saved items; saved vehicles stay in browser storage. Marketplace and analytics include anomaly asks as historical data; ranked discovery excludes flagged ones.
- Future: paid/authorized live listing feed, independent VIN/trim verification and expanded classifier coverage, longer longitudinal coverage, group-aware calibration, independent future-date replication, object storage artifact releases, load testing and measured product usability research.

## Project documentation
[Specification](PROJECT_SPEC.md) · [Plan](PLAN.md) · [Progress](PROGRESS.md) · [Case study & walkthrough](PROJECT_WALKTHROUGH.md) · [Interview prep](INTERVIEW_PREP.md) · [Resume bullets](RESUME_BULLETS.md) · [GitHub presentation](GITHUB_PRESENTATION.md).
