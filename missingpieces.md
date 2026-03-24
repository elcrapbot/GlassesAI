	^^x ^X exit exit# Missing Pieces To A 
Workable Product exit

## Current State

The codebase is already a working scanner prototype in the narrow engineering sense:

- HTTP endpoints exist and run
- image decode and preprocessing work
- crop proposal, barcode extraction, OCR extraction, visual fallback, and decision paths are wired
- handoff contract exists
- automated tests are passing
- marketplace enrichment is now wired into the scan pipeline

What is not done is the set of upgrades required to make the system dependable on real-world product photos.

## What A Workable Product Must Do

A workable product should reliably turn a messy real image into one of these outcomes:

- correct product identification with enough evidence to act on it
- plausible candidate identification with honest uncertainty
- explicit, diagnosable failure when evidence is insufficient

That means the system must be strong not only at running, but at:

- extracting useful signal from poor photos
- ranking conflicting candidates correctly
- avoiding false confident matches
- handling configuration and provider availability cleanly
- producing evidence that explains why it made a decision

## Missing Pieces

### 1. Real-Photo Reliability

This is the biggest gap.

The scanner still needs stronger performance on ordinary, imperfect photos:

- weak barcode recovery on partial, blurred, reflective, or low-contrast labels
- weak OCR quality on curved packaging, glare, small text, and non-ideal framing
- inconsistent crop quality when the product fills only part of the image or multiple objects appear
- limited proof that the visual fallback helps more than it hurts on real images

What is needed:

- a fixed benchmark set of real product photos
- expected outcomes for each image
- repeatable measurement of barcode hit rate, useful OCR rate, candidate retrieval rate, and final decision quality
- tuning against that benchmark instead of tuning only against synthetic/unit fixtures

### 2. Confidence And Ranking Calibration

The system can now generate candidates from multiple sources, but the ranking logic is still prototype-grade.

Current risks:

- title-based marketplace matches can still be overweighted in edge cases
- visual matches may look stronger than they really are without enough corroboration
- a single confidence scale is being used across signals that are not equally trustworthy
- decision quality depends on heuristic combinations that need real-world calibration

What is needed:

- stronger priority for exact barcode-backed matches
- stricter treatment of marketplace title similarity when barcode/model evidence is absent
- better separation between candidate confidence and final decision confidence
- regression tests for false positives and overconfident `possible` decisions

### 3. OCR Interpretation Beyond Raw Text

OCR currently extracts text, but the product layer still does not do enough with it.

Missing capabilities:

- reliable brand extraction
- reliable model extraction
- smarter filtering of junk OCR fragments
- better normalization of OCR tokens before matching
- stronger distinction between useful text and incidental packaging noise

What is needed:

- rules or lightweight extraction logic for obvious brand/model phrases
- better OCR usefulness heuristics validated on real examples
- regression tests for noisy, duplicated, partial, and low-information OCR output

### 4. Scan Metadata And Operational Honesty

Some metadata and behavior still reflect prototype assumptions rather than actual work performed.

Examples:

- search counters should reflect real enrichment attempts, not just theoretical limits
- skipped enrichment should report why it was skipped
- output should make provider/cache/live lookup behavior easy to inspect
- decision evidence should stay specific enough for downstream debugging

What is needed:

- honest counters for attempted external lookups
- explicit skip reasons in crop output
- stable metadata around cache hits, provider failures, and fallback paths
- proof artifacts from real scans to confirm the metadata matches reality

### 5. Configuration And Documentation Drift

The docs and sample environment contract are behind the code.

Current risk:

- an operator can follow the README or `.env.example` and still configure the wrong variables
- old references to Google Custom Search and other superseded paths remain
- provider expectations are not described clearly enough for setup or debugging

What is needed:

- update `scanner-api/README.md`
- update `.env.example`
- document the actual visual lookup and marketplace provider env vars
- document the current fallback order and the conditions under which enrichment runs or is skipped

### 6. End-To-End Product Validation

The service layer works, but a workable product needs proof that the full route is useful from image capture to final response.

Missing proof:

- repeated bridge-to-scanner tests on current code and current config
- current real-image handoff proofs
- saved outputs that show the scanner produces useful structured results outside unit tests

What is needed:

- a small repeatable evaluation script or workflow over real handoff images
- artifact capture for before/after comparison when tuning
- a short pass/fail definition for demo readiness

### 7. Marketplace And Price Trustworthiness

Marketplace enrichment is now integrated, but that does not mean pricing is product-grade yet.

Remaining concerns:

- provider responses may not represent the exact scanned item
- title similarity does not guarantee product identity
- pricing may be conditional, promotional, stale, or variant-specific
- the system still needs stronger evidence before treating marketplace output as product truth

What is needed:

- conservative use of marketplace candidates
- stronger identity validation before trusting a returned price
- tests for conditional sale pricing and near-match products
- policy for when marketplace output is only advisory versus decision-grade

### 8. Demo Readiness Criteria

The codebase still needs an explicit threshold for what counts as “working.”

Without that, it is easy to confuse passing tests with usable performance.

A workable prototype should meet a bar like this on a real-image benchmark:

- most usable photos produce at least one meaningful identifier
- barcode-first images usually resolve correctly
- non-barcode images sometimes resolve correctly through fallback without excessive false positives
- misses are honest and diagnosable
- confident wrong answers are uncommon

## Suggested Next Steps

The highest-value next steps are:

1. Fix scan metadata so it reflects actual marketplace attempts and skip reasons.
2. Update documentation and `.env.example` to match the current code paths.
3. Build a small real-photo benchmark set and baseline report.
4. Tune confidence and OCR extraction against that benchmark.
5. Re-run end-to-end handoff validation with saved proof artifacts.

## Bottom Line

This repository is close to a solid prototype platform, but not yet a dependable real-world product.

The main gap is not basic plumbing anymore. The main gap is reliability on real photos, honest ranking under weak evidence, and a clean operator contract.
