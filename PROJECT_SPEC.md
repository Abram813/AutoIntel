# AutoIntel — project specification
## Goal
Help a US used-car shopper evaluate a specific vehicle, research historical asking prices, compare candidates, and understand a model's uncertainty. The Buying assistant is the default entry point; the historical marketplace, estimate, compare, discovery and analytics tools remain directly available. Portfolio scope: reproducible ingestion, honest ML evaluation, usable full-stack workflows, documented limitations.
## Requirements
- Historical marketplace with searchable/filterable/sortable records; save and compare locally. Dependent make/model/trim filters use conservative manufacturer-scoped model and trim parsing; the source has no reliable structured trim column, so labels are unverified and unknown trims remain unreported.
- Estimate historical asking price with baseline, ridge linear regression, random forest and histogram gradient boosting. Select by validation MAE; report held-out MAE, RMSE, R², coverage and error slices. Split chronologically, remove duplicate VINs/fingerprints, calibrate separate from selection/test.
- Transparent deal score compares asking price with conformal interval; only truly held-out catalog records receive scores. Custom estimates show limitations and reference-period warnings.
- Analytics charts for price/mileage distributions, manufacturers/model, state, body type, model year and posting dates. Cross-sectional age differences are not depreciation over time.
- Discovery filters budget/body/drive/mileage and ranks by model-based deal score or budget fit for unscored records, with explanation.
- Historical catalog is distinct from current listings. No seller contact, images, VIN or free-text descriptions copied into the training snapshot. No unauthorized scraping.
- Evidence-first interface distinguishes historical asks, current provider comparables and model estimates, keeps ranges and limitations adjacent to conclusions, and does not embed private vehicle-project data.
- Buying assistant: manual listing evaluation using matched historical asking prices and trained-model support; optional private Auto.dev active inventory and nearby comparable sample; condition-related text evidence and NHTSA VIN/recall research; user-authorized JPEG upload and metered AI vision review, disabled by default. Never diagnose vehicles from photos or represent asking prices as transactions.
- Private provider routes require server-side credentials, explicit enable switches, private access token, bounded requests, transient data and rate limits. No paid usage or public redistribution without authorization.
## Architecture
React + TypeScript static web bundle; Python ASGI REST service; pandas/sklearn batch pipeline; normalized relational schema with SQLite for local demo and PostgreSQL adapter for deployment. Docker and CI. Static snapshot is trained offline and read by API. Browser localStorage for anonymous shortlist.
## Success criteria
A real source CSV is ingested; quality report and model artifact generated; holdout evaluation verified; actual data displayed; API validation and queries tested; UI mobile/desktop inspected; reproducible build documented. No live deployment without authorized credentials. Missing data disables estimates and charts, never inserts invented listings.
