# AutoIntel — technical case study and walkthrough

## User problem and product strategy
Used-car shoppers have prices and specifications but often cannot judge which listing is unusually priced. The intended workflow is research, not a sales marketplace: search actual historical records, shortlist, compare, estimate asking-price range, interpret uncertainty, and explore comparable market segments. The measurable MVP outcomes are working end-to-end workflows, reproducible data quality, honest held-out error, and usable performance. No user adoption, transaction outcomes or survey results are claimed.

## Data engineering
The authorized source is Austin Reese's CC0-labeled Kaggle snapshot. Actual download: 295,451 rows, Sep–Nov 2026. Ingest only selected columns. From the input, 36,669 rows failed required-field/unit/range/contact-pattern checks; 77,687 repeated VIN records and 17,945 exact fingerprints were removed (no repeated listing IDs), yielding 163,150 records. Sixty-one raw model fields matched a conservative contact/VIN/length pattern, some already excluded by other validation rules. The published DB contains opaque IDs, no VIN, description, street, seller contacts or photo URLs. Keep the source hash and date bounds.

Core files:
- `autointel/etl.py`: data contract, normalization, quality accounting, deduplication.
- `autointel/model.py`: sklearn pipelines, split/selection/calibration/evaluation, score and reference contrasts.
- `autointel/pipeline.py`: batch orchestration and temporary snapshot build/publication.
- `autointel/db.py`: normalized dimension/record tables, indexes, parameterized queries and aggregation.
- `autointel/api.py`: Pydantic inputs, Starlette ASGI routes, cache.
- `web/src/main.tsx`: six responsive product views; `api.ts`: typed contracts.
- `scripts/snapshot.py`: checksummed compressed artifact with package-version and data-integrity checks.
- `tests/`, `e2e/`: unit/integration and actual-snapshot browser workflows.

## Model rationale
The median baseline sets a meaningful bar. Ridge captures linear regularized relationships; random forest models nonlinear interactions, but lacks native categorical group handling in this setup; histogram gradient boosting performs efficient splitting and represents nonlinear categorical relationships. HGB won the same 24,941-record validation set with MAE $3,791.38 versus $8,977.16 baseline (57.77% reduction). Later 26,097 test rows show MAE $3,770.03, RMSE $6,731.56, R² .7299. Fit data contains 88,563 records. The model is not a temporal forecast; it predicts historical asking price based on vehicle attributes.

### What did not work perfectly?
The first global interval radius was about $7,972 and produced 89.46% test coverage, but expensive vehicles had much higher point errors. A single radius makes cheap vehicle intervals too broad and expensive intervals too narrow. The revised calibration uses four predeclared predicted-price bands and residuals from the calibration partition (no actual price used at serving); the final recalibration yields 89.21% coverage overall, with ±$4,005 below $10k and ±$28,633 for estimates $40k+. The overall coverage slightly decreased; the reason to adopt the approach is differentiated uncertainty, not improvement in global coverage. Initial metrics are retained. The band design and privacy cleanup were done after an initial holdout inspection, so the rerun is retrospective and a fresh future snapshot is required to independently validate these refinements.

### Deal scoring and trustworthy UX
Score 50 when asking equals model estimate; one calibrated radius away changes score by 25 points. Low-score and high-score categories are interval based, not deterministic truth. Early top-ranked cards included implausible $500 asking prices for newer cars. The product flags extreme ratios outside the range, suppresses scores on 779 held-out anomalies, excludes them from discovery rank, and retains them for historical analytics with warnings. This may suppress true bargains and cannot identify fraud; buyer should verify actual full price, title, condition and availability. Show salvage/title warnings. Only test-set records have out-of-sample catalog valuations; earlier records remain searchable but unscored.

### Explanation
One-variable-at-a-time model sensitivity uses a training reference value for selected features and changes nothing else. The result is local comparison, not SHAP, causation, or additive attribution. Category encoding of rare model names can reduce accuracy for uncommon vehicles; unknown model pairs warn the user.

## Architecture and tradeoffs
Starlette rather than FastAPI was chosen to reuse installed ASGI dependencies and avoid a blocked external installation; Pydantic validation still provides typed inputs. SQLite stores a read-only portfolio snapshot, avoiding free-tier Postgres expiration and re-training on every boot. Schema is normalized and supports PostgreSQL for deployments with a dedicated persistent instance. Deployment artifact is 23.2 MiB rather than shipping the 1.1 GB raw input. A fixed snapshot fits product demo use but not live marketplace needs. Docker builds single same-origin service (no CORS), GitHub workflow runs data/ML/API tests and browser QA, and Render config uses free Docker runtime on main.

## Performance evidence
Local measured in-process benchmarks on the real snapshot: filtered search median ~29 ms, valuation including reference contrasts ~34 ms, all-market analytics first ~1.11 s and cached ~0.7 ms; see exact benchmark file. Full batch ~39.86 s. Cache is bounded, version keyed and useful because data is immutable for a release. Timings exclude real network, concurrency, and Render cold start. No load-test throughput claimed.

## Next experiments
1. Compare raw-vs-canonical model and manufacturer features, with fresh future-date holdout and pre-register selection criteria.
2. Add legitimate vehicle specification and title history sources, classify data provenance, and assess drift over months.
3. Compare group-aware calibration and conditional bias; verify actual chart/model usability with real people.
4. Introduce incremental ingestion, migrations and artifact storage once a provider permits updates.

## Reproduce the demo
See README for installation, raw dataset, model artifacts, tests and deployment. Step through the UI: filter Honda, compare two actual vehicles, inspect title status, open valuation from a detail card, cross-check high/low range, choose budget and body style in discovery, then see Methodology for actual model results.

### Search catalog enrichment
The marketplace, analytics and discovery use a manufacturer-scoped, longest-match catalog to separate model families and explicit trim labels. Distinct model families such as Rogue Sport are matched before Rogue. Trim is never inferred from mileage, year or price; incomplete labels are preserved as Not reported. Of 163,150 historical records, 155,523 match a model family and 47,979 match a trim label. The original cleaned model text stays in the dimension and is the estimator feature, keeping the existing holdout results and valuation artifact unchanged. A backward-compatible schema migration fills the new columns on older snapshots without recomputing prices. These deterministic classifications are coverage counts, not measured classification accuracy.

### From historical marketplace to a buying assistant
The live-data and inspection extension separates the public historical data pipeline, authorized private live queries, user-supplied listing inputs, and optional photo inference. This is a product and data-governance choice: provider licensing does not permit unrestricted redistribution or a competing persistent inventory database, so private requests are bounded and transient. Only the unchanged licensed historical snapshot trains the model. Current comparable samples (when available) take precedence over historical similar-record summaries, and model estimates are shown separately with range, support check and disagreement warnings. A condition flag is evidence to verify, not a diagnosis or a repair-cost deduction. The photo input is resized and consent-gated; structured output references photo number and location, qualitative visible-pattern confidence and missing views. No automated vehicle condition accuracy has been validated, so it is not represented as a trained automotive detector. Actual manual-assessment results and benchmarks are in the README and docs; external-provider and image-accuracy validation requires credentials and authorized test images.
