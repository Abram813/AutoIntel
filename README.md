# AutoIntel
**Used-car market intelligence without pretending that asking prices are sale prices.**

AutoIntel is an end-to-end, reproducible automotive analytics product built on a real US historical listing snapshot. It supports vehicle research, transparent statistical valuation, side-by-side comparisons, and preference-based discovery.

![Marketplace showing real historical data](docs/screenshots/market-desktop.png)

The Buying assistant is the starting workflow: listing details, historical and current comparables, model estimates, recall research, and optional consent-gated photo evidence.

![Buying assistant workspace](docs/screenshots/buyer-review-desktop.png)

## Demo
Explore the marketplace, filter by Manufacturer → Model → Trim (for example Honda → Accord → Sport), save a vehicle, add two to Compare, or open a listing and choose Estimate these specifications. Marketplace, discovery, and market analytics all support dependent model and trim filters. The Methodology page reports measured validation and test results, interval coverage, and error slices.

| Valuation | Analytics | Comparison |
| --- | --- | --- |
| ![Estimator](docs/screenshots/estimator-desktop.png) | ![Analytics](docs/screenshots/analytics-desktop.png) | ![Compare](docs/screenshots/compare-desktop.png) |

[Trim-search screenshot](docs/screenshots/market-trim.png) · [Marketplace mobile screenshot](docs/screenshots/market-mobile.png) · [Buying assistant mobile screenshot](docs/screenshots/buyer-review-mobile.png) · [Technical case study](PROJECT_WALKTHROUGH.md) · [Interview prep](INTERVIEW_PREP.md) · [Evidence](docs/)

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

**The core app is free to run locally and needs no API keys, account, database service, or paid AI.** It uses the included historical snapshot. Manual buying analysis, estimates, analytics, comparisons, and saved vehicles work without optional provider integrations. Local use runs on your computer and does not depend on hosted services.

### Quick start on macOS
Double-click `start.command` or run:
```bash
cd "/Users/abram/Documents/ChatGPT/Side projects/AutoIntel"
./start.command
```
Open [http://127.0.0.1:8010](http://127.0.0.1:8010). The local script prefers this project's venv, then an available compatible Python interpreter, and only on this workspace can use the neighboring project's already-installed environment read-only. The standalone setup below is recommended.

### Independent setup (macOS, Linux, or Windows; Python 3.14.2 and Node 22+)

Install Python 3.14.2 and Node.js 22 or newer from their official installers. On macOS/Linux, run:
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-runtime.txt pytest pytest-cov
npm ci
npm run build
python -m scripts.snapshot restore
python -m uvicorn autointel.api:app --host 127.0.0.1 --port 8010
```

On Windows PowerShell, run:
```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-runtime.txt pytest pytest-cov
npm ci
npm run build
python -m scripts.snapshot restore
python -m uvicorn autointel.api:app --host 127.0.0.1 --port 8010
```

Then open http://127.0.0.1:8010. If `py -3.14` is unavailable, install Python 3.14 from [python.org](https://www.python.org/downloads/) and Node.js 22+ from [nodejs.org](https://nodejs.org/), then reopen the terminal. The server binds to this computer only by default.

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
**Latest local result: 75 tests passed, one PostgreSQL integration test skipped; 92.2% executable-line hit estimate (1,658/1,798 Python package lines), TypeScript build and one comprehensive real-data desktop/mobile browser E2E (including the buyer assistant) passed.**

The E2E test forwards historical, manual-analysis and unsupported-source requests to the real ASGI application in-process without a network listener and uses the shipped historical snapshot. Its external listing and photo UI contract uses isolated test-only response fixtures, not fabricated marketplace data. It validates desktop filtering, dependent model and trim selections, actual predictions, saves, comparison, recommendations, analytics, methodology and mobile overflow. Screenshot evidence is in docs/screenshots. See [benchmarks](docs/benchmark.json) for actual local cold and warm in-process timings; no network or Render latency included. See [coverage diagnostic](docs/line-coverage.json) for stdlib executable-line hits; CI is configured to produce standard pytest-cov output and exercise PostgreSQL.

## Deployment
The app requires a web service, **not** a static site. The Dockerfile builds the React app, installs the training-compatible Python runtime and restores the sanitized snapshot during build. It runs a single Uvicorn worker on Render's PORT and does not train at boot. `render.yaml` defines a free Docker web service on `main` with `/api/health` as its health check. Render's free web services sleep after 15 minutes idle, can take about a minute to wake, have ephemeral filesystems, and share a 750-hour monthly workspace allowance; this suits a hobby demo, not an always-on service. See [Render's current free-service limits](https://render.com/docs/free). Hosting is optional; local use does not need Render.

Repository: [Abram813/AutoIntel](https://github.com/Abram813/AutoIntel) · [Hosted AutoIntel](https://autointel-abram.onrender.com) · [Health endpoint](https://autointel-abram.onrender.com/api/health).

The existing Render deployment configuration describes a free Docker web service in Oregon, connected to GitHub `main` with automatic deploys on commit. The public deployment uses the sanitized historical snapshot. Any separately configured private Gemini photo review or screenshot-reading uses the owner's secret settings; live inventory and direct seller/CDN allowlists remain disabled. The public marketplace, estimator, and analytics require no token. Free service cold starts and monthly limits apply. Do not enable paid services or provider billing if maintaining a $0 budget is required.

To publish a meaningful tested update, push or merge it to `main` and check the Render deployment status and GitHub Actions. `./publish.command` can push reviewed local commits and check the active Render workspace for the existing service; do not create another service. To provision a separate authorized environment, use the reviewed `render.yaml` Blueprint. Confirm the deployed commit and health endpoint after each release.

## Limitations and future improvements
- Snapshot represents Craigslist listings, not the entire US used-car market, active inventory, or verified transactions.
- Asking prices, trim strings, reported condition, and body style may be inaccurate. Trim and canonical model are derived from seller-entered model text using manufacturer-aware, longest-match rules, not VIN decoding; unknown labels are not guessed. The original sanitized model label (API `model_text`) remains searchable and is passed unchanged to the trained valuation model. No independent structured trim or vehicle history; no seller photos copied because provenance/rights are not established.
- Duplicate detection can both miss repeated postings with missing VIN and collapse identical records. Snapshot is 35 days; price-by-year is **cross-sectional**, not true depreciation, and monthly changes reflect different cars.
- Prediction accuracy is heterogeneous: expensive cars are substantially harder. Intervals are broad, distribution shift can reduce coverage, and model-sensitive factors are neither additive nor causal.
- No user accounts or server-side saved items; saved vehicles stay in browser storage. Marketplace and analytics include anomaly asks as historical data; ranked discovery excludes flagged ones.
- Future: paid/authorized live listing feed, independent VIN/trim verification and expanded classifier coverage, longer longitudinal coverage, group-aware calibration, independent future-date replication, object storage artifact releases, load testing and measured product usability research.

## Project documentation
[Specification](PROJECT_SPEC.md) · [Plan](PLAN.md) · [Progress](PROGRESS.md) · [Case study & walkthrough](PROJECT_WALKTHROUGH.md) · [Interview prep](INTERVIEW_PREP.md) · [Resume bullets](RESUME_BULLETS.md) · [GitHub presentation](GITHUB_PRESENTATION.md).

## Buying assistant: current inventory + manual analysis

Use **Buying assistant** in the navigation. Unlike Marketplace, this is a separate current-shopping workflow. You can analyze a listing immediately by entering a make/model/trim, price, mileage, year and optional title/condition/description. Pasted listing URLs are reference links only; AutoIntel never crawls them. The original historical snapshot and trained model are unchanged.

![Manual listing analysis using real historical reference records](docs/screenshots/buyer-analysis-desktop.png)

### Private live search (free developer evaluation)

Auto.dev lists active US dealer inventory and supports ZIP/radius, make, model, trim, year, asking-price and mileage filters. Its [pricing](https://www.auto.dev/pricing) currently lists a $0 Free plan with 1,000 monthly API calls and no payment method; its [terms](https://www.auto.dev/terms) limit the free allowance to evaluation, development, and small-scale applications, and prohibit production systems serving end users. This feature is optional, may require an account and acceptance of provider terms, and is not needed for the core app. AutoIntel uses it only for authorized private evaluation, **not** a public inventory feed, scraping target, or training dataset. See the [official listings API](https://docs.auto.dev/v2/products/vehicle-listings). Do not assume public display or reuse of seller photos is authorized. For strictly zero provider accounts and external API use, leave live inventory off and use manual analysis.

1. Create a free developer account at [Auto.dev](https://www.auto.dev/), review and accept its terms for this private use, and generate an API key in the [developer dashboard](https://www.auto.dev/dashboard/api-keys).
2. In your own Terminal, enter the AutoIntel workspace and run:

   ```bash
   ./configure-private.command
   ```

   Enter the provider key securely at the hidden prompt. Enter a free-tier Gemini key if you want to enable photo review, or leave it blank. The script writes the ignored local `.env` with owner-only permissions, preserves unrelated existing settings and generates a private access token. It does not create accounts, make provider requests, or enable billing.
3. Run `./start.command`. In **Buying assistant**, enter the locally generated `AUTOINTEL_PRIVATE_TOKEN` (not the provider API key). Select Live search, add ZIP/radius and selections, then submit.
4. Choose Analyze deal on a returned provider listing. Verify the seller's original listing page and asking price. Current comparison uses the first page of nearby same-make/model and supplied-trim records within ±1 model year and mileage tolerance (max of 20,000 miles or 20%). It excludes the subject VIN, deduplicates by VIN, and withholds a median for fewer than five records. A missing/incomplete/removed or duplicate record is not invented or silently treated as active.

Requests are explicit, capped at 20 records per page, private-token authenticated, and neither records nor provider credentials are stored in the browser or database. In-memory limits: 10 inventory requests/minute and 450 per rolling 31 days per server process, 3 photo reviews/minute and 20 per rolling day, 20 NHTSA requests/minute. These limits reset on restart and are not a durable billing guarantee; set provider account quotas/budgets. Private developer features are disabled by default on Render. The deployed owner’s private photo review is enabled behind a token; licensed live inventory stays disabled. Do **not** add keys to public GitHub or enable public inventory redistribution.

### How the deal reasoning works

- Current comparable sample, when authorized, at least 5 unique same-config records: compare ask to median and approximate empirical 25th/75th percentiles. This is an asking-price sample, not a confidence interval, transaction value or unbiased population estimate.
- Otherwise matched historical comparables: same make/model, known derived trim where available, year/mileage band, same state if at least 5 matches or explicitly labeled nationwide fallback. Unrecognized/unspecified trims use a labeled model-level sample, not an assertion of a matching trim.
- Otherwise validated historical model prediction only if its exact raw training label (or observed equivalent matching trim) and numeric inputs are in training support. The historical prediction interval is not calibrated for current data; omit unsupported estimates. Model sensitivity is shown independently; a >25% model/median discrepancy yields a caution.
- The assessment says potentially low/high or within the reference range, never mechanically safe or a confirmed bargain; extremely low asking prices prompt verification. No condition-adjusted repair estimate is invented. Seller text flags quote the matched wording and surrounding context, including possible negation, for verification. Unknown title and condition remain unknown.

### VIN and safety research

The keyless [NHTSA vPIC API](https://vpic.nhtsa.dot.gov/api/) can decode supplied VINs to populate editable specs. The [NHTSA recall API](https://www.nhtsa.gov/nhtsa-datasets-and-apis) returns campaigns for the make/model/year, not proof of an individual vehicle's unresolved recalls. Use the separate official [VIN recall lookup](https://www.nhtsa.gov/recalls) and obtain an independent inspection. Network errors must be visible; an error or zero results is not proof of a clean safety history.

### Photo inspection

Paste a listing URL directly in **Buying assistant → Photo inspection**, optionally include the VIN, and check retrieval permission before clicking **Find listing photos** to load the first four authorized photos automatically. If the gallery is unavailable, open the original listing and paste a copied photo, drag/drop image files, or upload individual permitted photos. Review the images before granting separate external AI consent. See [source examples, limitations, and the gallery workflow](docs/photo-gallery-sources.md).


![Photo inspection workflow](docs/screenshots/buyer-photos-desktop.png)

Upload up to four photos the user is authorized to share, label each view and review a practical inspection checklist. The browser resizes JPEGs, strips metadata and previews images locally. To enable AI observations, get a Gemini key in [Google AI Studio](https://aistudio.google.com/apikey). Use a project with available Free-tier quota and no billing enabled; verify in the dashboard. Run `./configure-private.command` again, enter the Gemini key, confirm free tier and restart. The default `gemini-3.8-flash` model supports image input and strict structured output through the [Interactions API](https://aistudio.google.com/docs/interactions-overview) ([image understanding](https://aistudio.google.com/docs/image-understanding), [structured outputs](https://aistudio.google.com/docs/structured-output), [pricing](https://aistudio.google.com/docs/pricing)). AutoIntel never falls back to a paid OpenAI provider; that option requires explicit configuration via `AUTOINTEL_VISION_PROVIDER=openai` and the metered API key. Free quotas and eligibility change, so leave billing off to avoid unexpected charges. Gemini's [unpaid-service terms](https://aistudio.google.com/docs/terms) permit Google to use submitted data to improve services; do not send personal, confidential, or sensitive information. Remove faces, plates, addresses and documents before submitting authorized photos.

The photo route requires explicit submission consent, a private token, bounded validated JPEG payloads, no persistence by AutoIntel, and requests `store:false` from the API (provider terms/retention and unpaid-service data-use policies still apply). It reports evidence per photo/location, qualitative visible-pattern confidence, missing views, and inspection follow-ups. No accuracy or calibrated confidence metrics exist yet. It cannot validate structural rust, tampering, collision history, mechanical faults, or roadworthiness from images. Do not submit dealer photos without permission for external processing; open the source listing and upload only authorized photos. Review AI evidence alongside price reasoning, not as an automated risk-adjusted valuation.

### Buyer HTTP API

| Endpoint | Use |
| --- | --- |
| GET `/api/buyer/capabilities` | Integration availability (no credentials returned) |
| POST `/api/buyer/analyze` | Manual input, exact matched historical comparisons, supported prediction, transparent price category, seller wording flags and checklist; optional private current comparables |
| POST `/api/buyer/live` | Private current search; requires `X-AutoIntel-Token` |
| GET `/api/buyer/vin/{vin}` | NHTSA VIN specifications |
| GET `/api/buyer/recalls?make=Honda&model=Accord&year=2018` | NHTSA model-year campaigns |
| POST `/api/buyer/photos` | Private authorized JPEG review; requires token and consent |

The historical browsing/analytics APIs remain unchanged. Live and vision credentials were not available for the development environment; contract tests use isolated synthetic responses only and do not seed, train, or display fabricated listings as real. A real NHTSA request from the restricted development environment failed; production-network verification remains pending. No real AI photo accuracy is claimed. The measured manual-buyer API benchmark (18 real historical comparison records for a test input) was 101.39 ms first response and 36.87 ms median of five later in-process requests; this excludes network and deployment latency.

### Import an online vehicle listing

In **Buying assistant → Analyze listing**, paste a listing URL (private developer token required only in non-local deployments) and select **Fill from listing link**. A supported exact listing match autofills available make/model/trim/year, asking price, mileage, VIN and specifications, with per-field source labels. All inputs remain editable. Price analysis remains an explicit action so users can verify the data first. Photos are retrieved only on explicit request; the photo-inspection tab supports its own listing URL and automatically loads the first four authorized images when retrieval permission is checked. Review the previews, remove unsuitable images, and provide separate AI submission consent.

- **Auto.dev:** a VIN in the URL (or a VIN entered manually) is looked up through the licensed [listing-by-VIN endpoint](https://docs.auto.dev/v2/reference/getVehicleListingByVin). Only an exact URL match (ignoring recognized tracking parameters) fills seller-specific price/mileage and offers its gallery. A different URL for the same VIN supplies identity/specification data only; it is linked separately, never treated as the pasted listing. The [photo API](https://docs.auto.dev/v2/reference/getVehiclePhotos) is VIN-based, so the photos must be confirmed against the seller. Private preview is allowed only within the configured evaluation authorization; sending Auto.dev images to external AI is disabled by default and requires applicable written authorization. If the provider does not return data, NHTSA can decode VIN specifications without price or listing photos. All provider calls are on demand with the existing in-memory evaluation quota.
- **Authorized dealer websites:** after verifying permission for automated access, run `./configure-import.command`, supply exact listing and image CDN hostnames, then restart. The importer reads published Schema.org Vehicle/Car JSON-LD, rejects ambiguous vehicles, checks `robots.txt` conservatively, and handles declared USD prices and mileage units. When no vehicle JSON-LD is present, it can read static HTML text on permitted dealer domains with one recognizable vehicle title and unique explicitly labeled VIN, using only unambiguous labeled asking price and mileage. On a verified single-vehicle page, the gallery parser also reads explicitly marked static vehicle/listing/auction galleries, including lazy-loading attributes and srcset variants; it excludes related inventory and unrelated images. It does not execute JavaScript, use login sessions, bypass CAPTCHA/robots, follow redirects, or scrape restricted sites. Unsupported structured fields stay blank; source information is not a verified inspection or confirmed availability. Pages with no structured vehicle data need manual input. Image downloads are bounded, source-allowlisted, require short-lived signed selection tickets and separate permission; HTTPS DNS is validated and pinned to public addresses to limit SSRF. No data is persisted by the importer.
- **Other links:** Facebook Marketplace, Craigslist, Cars.com, Autotrader and CarGurus links are not universally readable under their access restrictions. Use the VIN, if available, or open **Paste listing text instead** and copy the title plus relevant price/mileage/specification lines (omit personal information). If a blocked link itself includes a recognizable vehicle title, a catalog match may suggest year/make/model as unverified URL-text hints. Local parsing matches known make/model/trim title prefixes against the historical catalog and accepts explicit labeled fields; ambiguous or unknown fields remain blank. Review every suggestion. Manually upload only photos you have permission to submit.
- No new paid API or web crawling subscription is required. These integrations are not a general-purpose web scraper and are disabled by default on publicly deployed instances. Photo inspection is a visible-evidence aid, not a certified condition report; it does not diagnose unseen rust, confirm engine tampering, or override the statistical price assessment.

Additional REST endpoints (both private-token protected, no-store):

| Endpoint | Request / behavior |
|---|---|
| `POST /api/buyer/import` | `{ "url": "https://...", "vin": "" }`; returns matched/partial/manual status, grounded fields + provenance, bounded photo candidates, optional alternate listing and warnings. |
| `POST /api/buyer/import/photo` | `{ "ticket": "...", "permission": true }`; fetches one authorized signed candidate image, returns image data and inspection permission; previews are resized in-browser. |

The URL and image import implementation has isolated contract and security tests. Actual access to a listed seller depends on current provider entitlement, network, listing metadata and explicit site permissions; no external live page/image success is asserted from test fixtures.

### Restricted listing links: copy or screenshot

For opaque marketplace URLs (e.g. a Facebook Marketplace numeric item ID with no VIN), AutoIntel cannot resolve the vehicle from the ID alone. Meta's [automated collection policy explanation](https://about.fb.com/news/2021/04/how-we-combat-scraping/) and [research API eligibility](https://developers.facebook.com/documentation/meta-content-library/get-access) do not provide general authorization to access consumer listings in this product. AutoIntel does not automate logged-in sessions, use scraping proxies or circumvent restricted access. Search indexing also does not guarantee an exact listing result.

When a link cannot be retrieved, the import panel opens the copy/screenshot workflow. Open the listing and copy its visible title, price, mileage and relevant specs, then choose **Paste copied details & fill** (clipboard permission may be required) or paste into the textarea. Basic copied Marketplace-style details such as “Driven 82,000 miles”, “Automatic transmission”, and “Clean title” are parsed locally. Ambiguous numbers remain blank.

Alternatively, on macOS press Shift–Command–4 and select only the relevant listing text. Upload the screenshot (or paste a screenshot copied directly to the clipboard), review its local preview, confirm permission to send it to the existing configured vision provider and click **Read screenshot & fill**. Exclude seller names, photos, contact information, plates, messages and sensitive content. The browser resizes and strips image metadata; the server sends only the consented screenshot to the configured provider, not the source URL, social account or session. Evidence excerpts are returned with suggestions; invalid, unsupported and conflicting fields are omitted. AI transcription is unverified and may be incomplete or incorrect. This is separate from mechanical photo review and does not verify current availability. It uses the existing free-tier Gemini configuration and shares the same rate limits as photo review; no automatic paid fallback or new API key.

| Endpoint | Request / behavior |
|---|---|
| `POST /api/buyer/import/screenshot` | Private vision token + `{ "screenshot": "data:image/jpeg;base64,...", "consent": true }`; evidence-limited screenshot transcription and editable fields, no-store. |

A loading spinner indicates real in-flight URL imports, clipboard/text parsing and screenshot analysis. No artificial loading delay is added. Tests include static page parsing, screenshot evidence checks, token/consent requirements, and simulated external-provider UI contracts. Live vision OCR accuracy and external source access remain unverified in the restricted development runtime.

### Local Mac launch: no developer token entry, local screenshot OCR

Launch `./start.command` and use `http://127.0.0.1:8010` (or the configured localhost port). There is no developer-token field in this trusted local mode. The server binds only to loopback, disables proxy header trust, and validates loopback client, exact local Host/port, Origin, fetch-site and JSON/custom-header requests before permitting private API operations without a typed token. It retains a server-side secret for signed photo tickets and never exposes the secret or provider credentials in the browser. Remote/public deployments do not enable this mode and retain private access protection. The free hosted instance keeps licensed live inventory off. The owner may use private photo review on Render with the matching token stored securely as an environment variable. On macOS, run `./copy-private-token.command` to copy the existing local token without printing it; paste into the Buying assistant access field and clear the clipboard afterward. Never share the private token or API keys.

The launcher compiles a small Apple Vision text-recognition helper on macOS if Swift command-line tools are available; the local binary/cache are ignored by Git. In the screenshot form, **On-device (private, free)** is the default when available. Image bytes travel only to the loopback server and native OCR process, not to Gemini. Explicit permission precedes processing, and OCR extracts an actual listing title, asking price, odometer, VIN and declared specifications plus relevant seller description, keeping chassis mileage distinct from mentioned replacement-engine mileage. Confirm all OCR results. If Apple Vision fails, a separately installed [Tesseract OCR](https://tesseract-ocr.github.io/) automatically serves as a free local fallback (`brew install tesseract`, then restart); AutoIntel does not install system packages automatically. If a vision API is configured, select **Configured AI provider (cloud)** explicitly and confirm that separate external-processing consent. There is no automatic cloud transfer or metered fallback.

The Python environment initially had zero trusted root certificates loaded. HTTPS now builds a verified trust context, using the standard `certifi` CA bundle only when the default trust store is empty; certificate and hostname checking remain enabled. The local diagnostic measured 118 CA roots after the fallback. The provider also distinguishes DNS, TLS, timeout and response errors without logging keys or upstream response contents. Live Gemini/Auto.dev requests were not verified from the restricted development runtime. Native Swift OCR compiled successfully, but Apple Vision's pixel-buffer initialization failed in this restricted runtime on a synthetic image; end-to-end native OCR must still be verified in the normal local app. Parser, provider contracts, access guard and local UI are tested with isolated fixture data.
