# AutoIntel visual system

## Approved direction

Evidence-first automotive research console. The buyer workflow is the starting task. The interface brings the vehicle, asking price, reference range, evidence and next action together, while keeping historical and current sources clearly distinct.

Visual direction: deep graphite navigation, warm ivory workspace, restrained petrol accents and copper for caution states. Typography uses system sans-serif fallbacks and tabular numerals. Avoid decorative car photography where the underlying record has no genuine photo.

## Navigation and responsive behavior

- Review: Buying assistant.
- Explore: Marketplace, Vehicle discovery, Compare and saved vehicles.
- Research: Price estimator, Market analytics and Data & methodology.
- Desktop uses a fixed navigation rail and a scrollable content workspace.
- Mobile uses a compact bottom bar for Review, Browse, Estimate and Compare. A labeled More menu exposes discovery, analytics and methodology.
- Deep links remain hash based. Existing routes and data contracts are preserved.

## Product and data rules

- Do not present the historical Craigslist snapshot as current inventory or transaction prices.
- Keep source period and data scope visible wherever estimates or comparisons appear.
- Keep uncertainty ranges next to point estimates.
- Treat photo observations as tentative evidence, never a mechanical diagnosis.
- Keep provider access and external photo consent visible and explicit.
- Do not embed personal vehicle details from the owner's separate Accord project in the public interface.

## Tokens and implementation

Tokens, typography, breakpoints, components and motion preferences live in `web/src/style.css`. Use existing React and TypeScript components and existing APIs. No new paid services, fonts, image sources or UI libraries.

## Product review

Accepted scope preserves marketplace, estimate, comparison, discovery, market analytics, methodology, listing evaluation, VIN/recall research and consent-gated photo review. Navigation hierarchy and visual composition change; pricing semantics, access controls and source distinctions do not.

Acceptance: a first-time user can begin a listing review from the first screen; existing tools remain one or two actions away; value and evidence are readable on phone and desktop; primary workflows remain keyboard operable; loading, unavailable, empty, warning and error states remain explicit.
