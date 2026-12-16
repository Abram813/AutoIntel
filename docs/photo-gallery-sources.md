# Listing-to-photo review

## Real source references (checked December 16, 2026)

These are examples of listing formats, not scraped test data, endorsements, or promises of current availability.

| Source | Representative listing | Import behavior |
| --- | --- | --- |
| Facebook Marketplace | Marketplace item URL with an opaque numeric item ID (user's link; not published here) | Meta [explains its automated collection restrictions](https://about.fb.com/news/2021/04/how-we-combat-scraping/). No automated requests without authorization. Open the supplied listing, then copy/paste or upload individual photos with permission. |
| Dealer detail page | [Auto Gals 2018 Honda Accord Sport](https://www.autogals.com/inventory/2018-honda-accord-sport-1hgcv1f38ja063611) | VIN-bearing detail URL and photo gallery. Direct retrieval permission was not established: do not add the domain to the allowlist without authorization. Authorized analogues can import structured vehicle photos and explicitly marked static galleries. |
| Enthusiast auction | [Cars & Bids 1991 Toyota MR2](https://carsandbids.com/auctions/rj0On50x/1991-toyota-mr2) | Ended auction, not a current for-sale listing. The [terms](https://carsandbids.com/terms-of-use/) restrict unauthorized automated collection and content extraction. No automatic retrieval absent authorization; use permitted individual images. Authorized analogues can import auction galleries; bids are never asking prices. |
| Licensed VIN gallery | [Auto.dev vehicle photos API](https://docs.auto.dev/v2/reference/getVehiclePhotos) | If a licensed VIN listing exactly matches the supplied seller URL, eligible gallery images can be retrieved; preview-only unless written permission for external AI processing is configured. |

## User workflow

1. Open **Buying assistant → Photo inspection**. Paste the listing link; enter its VIN if known. A link imported on the Analyze listing tab is already populated.
2. Check the retrieval permission box if you are authorized to retrieve photos. Select **Find listing photos**. The first four permitted candidates are loaded automatically; without retrieval consent, the app only discovers candidate metadata.
3. Inspect individual previews, remove irrelevant images or private information, label the views, and choose the next photo set if more are available. If retrieval is unavailable, open the original listing and paste copied image files, drop photos, or select files. On macOS, Control–Shift–Command–4 copies a cropped screenshot to the clipboard; paste it into the photo upload region. URL-only clipboard/drag data is not downloaded.
4. Review the photos and provide separate external AI consent, then select **Run photo review**. The report lists tentative visual evidence, confidence wording, missing views and follow-up questions. It is not a mechanical diagnosis. Photos with preview-only provider rights cannot be submitted to the AI.

Changing the URL or VIN clears selected photos and the report to prevent mixing vehicles. A report from a different link is not attached to another car's price analysis. The selection window remains four photos per review; the importer returns up to 12 approved candidates.

## Implementation and verification

Direct fetching remains private and exact-host allowlisted, subject to robots rules, public pinned IP/TLS validation, response limits and no redirects or authentication bypass. A page must identify exactly one vehicle through structured metadata or a recognizable title plus uniquely labeled VIN. The static gallery parser supplements structured photos using explicitly marked vehicle/listing/auction/gallery containers and lazy image attributes, image links and srcset variants; it excludes related/recommended, profile/logo, hidden and unrelated images. Candidate tickets expire after 30 minutes; images are requested only with permission, validated and resized client-side. JavaScript-only galleries are not executed.

Tests use synthetic source page contracts, not cached live ads. They cover the dealer lazy gallery, a Cars & Bids-shaped fixture with and without allowlisting, a blocked Facebook Marketplace URL, candidate consent, unapproved image hosts, and the independent photo-first UI path. No real dealer or auction image was automatically downloaded in the development environment. Live source permission and AI API availability still need verification on your machine.
