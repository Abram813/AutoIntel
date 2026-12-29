# AutoIntel redesign review

## Scope and decision

Reviewed the existing React/TypeScript interface and project specification on December 28, 2026. Approved direction: evidence-first automotive research console. The Buying assistant is the starting workflow. Existing product capabilities and backend contracts remain in scope.

## Baseline findings

- Seven tools were presented as one flat navigation list, and the app opened on the historical marketplace even though the buying assistant handles the highest-context task: evaluating a specific vehicle.
- Historical marketplace cards carried useful values but used repetitive containers and gave price, uncertainty, and deal score similar visual weight.
- The buyer workflow already supported links, pasted text, screenshots, manual vehicle details, comparable prices, predictions, VIN/recall lookup, and optional consent-gated photo review. It needed clearer guidance and a stronger distinction between evidence sources.
- Historical/current and model-price limitations were already documented in copy and methodology. This is core product trust and must remain visible.
- The frontend keeps much of its page and styling logic in two large files. The redesign uses shared semantic tokens and existing component classes without a framework or dependency change.
- The discovery filters inherited marketplace sticky behavior. Browser testing exposed that the sticky panel could intercept the Find matching vehicles action. Discovery now uses normal flow.

## Reviewed scope decisions

| Feature / workflow | Decision | Reason and acceptance |
| --- | --- | --- |
| Buying assistant entry | Keep and prioritize | Brings the app's supported buyer task to the first screen. Listing analysis remains manual when an external source is unavailable. |
| Marketplace, estimate, compare, discovery | Keep and group under Explore / Research | Existing functional workflows remain discoverable from desktop and mobile. |
| Market analytics and methodology | Keep under Research | Makes dataset context and model caveats available without crowding the main buyer flow. |
| Current inventory, URL import, screenshot and photo review | Keep | Existing optional provider gates and user consent remain unchanged. |
| Personal Accord repair and budget information | Do not add to the public app | It is useful workflow context, but is outside the accepted buying-research feature scope and contains personal project data. |
| New providers, subscriptions or vehicle-data sources | Defer | No new dependency is necessary to improve the existing product experience. |

## Acceptance and verification

- Default route is Buying assistant; historical marketplace, estimator, compare, discovery, analytics and methodology remain reachable.
- Desktop and mobile layouts fit their viewports; mobile More exposes the additional tools.
- Existing real-snapshot E2E still covers marketplace filters, saves, compare, valuation, analytics, discovery, methodology, listing import, photo permission and mobile behavior.
- Keep explicit labels for asking prices, current-source availability, estimate intervals, and qualitative photo limitations.
- Final screenshots and diagnostics are recorded in `docs/screenshots/`; build and tests are reported with their actual results.
