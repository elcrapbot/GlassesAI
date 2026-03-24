# Missing Pieces To A Workable Product

## Current State

The codebase is past the "barely wired prototype" stage.

The scanner pipeline now has:

- scan support helpers split out of `scan_core.py`
- marketplace runtime, query planning, and provider lookup logic split out of `retailer_search.py`
- marketplace enrichment integrated into the scan flow
- bridge and scanner paths that pass current smoke and unit coverage
- green local validation for Ruff, mypy, and the `scanner-api` test suite

That means the main missing work is no longer basic plumbing. The remaining gaps are reliability, calibration, operational clarity, and product proof on real images.

## What A Workable Product Must Do

A workable product should reliably turn a real photo into one of these outcomes:

- correct product identification with enough evidence to act on it
- plausible candidate identification with honest uncertainty
- explicit, diagnosable failure when evidence is insufficient

That requires more than "the code runs." It requires the system to:

- recover useful signal from messy photos
- rank conflicting candidates conservatively
- avoid false confident matches
- expose enough metadata to debug behavior
- produce repeatable proof that the outputs are useful

## Missing Pieces

### 1. Real-Photo Reliability

This is still the largest gap.

The system needs stronger performance on ordinary, imperfect product photos:

- partial or degraded barcodes
- glare, blur, curved packaging, and weak framing
- multiple objects in one image
- low-information crops where fallback retrieval can drift

What is still needed:

- a fixed benchmark set of real product photos
- expected outcomes per image
- repeatable measurement for barcode hit rate, OCR usefulness, retrieval usefulness, and final decision quality
- tuning against that benchmark instead of mostly synthetic or unit fixtures

### 2. Confidence And Decision Calibration

The pipeline can now gather evidence from barcode, OCR, visual retrieval, and marketplace enrichment, but the final ranking logic is still heuristic-heavy.

Current risk areas:

- title-based marketplace matches can still look stronger than they should
- visual candidates may appear persuasive without corroborating identifiers
- candidate confidence and final decision confidence are still too close conceptually
- weak evidence can still combine into overconfident `possible` outcomes

What is still needed:

- stricter promotion rules for non-barcode matches
- clearer separation between retrieval confidence and decision confidence
- regression tests aimed at false positives, not only happy paths
- calibration using real-photo benchmark results

### 3. OCR Interpretation And Identifier Extraction

OCR extraction is present, but turning OCR into dependable product identity is still incomplete.

Missing strength:

- reliable brand extraction
- reliable model extraction
- filtering of junk OCR fragments
- normalization of repeated, partial, or noisy tokens
- clearer distinction between useful packaging text and incidental text

What is still needed:

- better identifier extraction rules
- benchmark-backed OCR usefulness checks
- more regression coverage for noisy OCR cases

### 4. Marketplace And Price Trustworthiness

Marketplace enrichment now has cleaner internal structure, but that does not make it product-grade evidence.

Remaining concerns:

- provider results may be near-matches rather than the exact item
- title similarity is not identity proof
- price data can be stale, promotional, conditional, or variant-specific
- provider availability and cache behavior can influence output shape

What is still needed:

- conservative rules for when marketplace results can influence the decision
- stronger identity checks before trusting price as product truth
- explicit policy for advisory-only vs decision-grade marketplace evidence
- more tests around near-match and misleading price cases

### 5. Operational Metadata And Output Honesty

The system now exposes more enrichment state, but the product still needs better operational honesty end to end.

What still matters:

- outputs should clearly say when enrichment was skipped and why
- counters should reflect real attempted work, not theoretical paths
- cache hit, live lookup, and provider failure behavior should be obvious in artifacts
- decision evidence should stay specific enough for debugging

What is still needed:

- proof artifacts from real runs
- review of metadata fields against actual scanner behavior
- stable downstream-facing semantics for skip reasons and lookup summaries

### 6. End-To-End Product Validation

Unit coverage is good enough to protect refactors, but that is not the same as product validation.

Missing proof:

- repeated bridge-to-scanner runs on current code and config
- saved real-image handoff artifacts
- a small pass/fail workflow for current demo readiness

What is still needed:

- a repeatable end-to-end evaluation workflow
- artifact capture for before/after tuning comparisons
- a short readiness definition based on real outputs

### 7. Documentation And Operator Contract

Some documentation remains behind the code.

The architecture is cleaner than before, but the operator contract still needs to catch up:

- current env vars and provider requirements need one source of truth
- scanner fallback order and enrichment gates need to be documented
- bridge/scanner handoff expectations need to be described in current terms
- stale references to superseded paths or assumptions should be removed

What is still needed:

- update `README` and scanner docs
- update `.env.example` if it still lags the actual runtime contract
- add a short architecture note for the current scanner module split

## Suggested Next Steps

The highest-value next steps are:

1. Build and baseline a real-photo benchmark set.
2. Tune confidence, OCR extraction, and promotion logic against that benchmark.
3. Capture end-to-end proof artifacts from current bridge-to-scanner runs.
4. Update README, env docs, and architecture notes to match the refactored code.
5. Add regression tests for false positives and misleading marketplace matches.

## Bottom Line

This repository is now a cleaner and better-tested prototype platform than it was before the refactors.

What is still missing is not core wiring. What is still missing is dependable real-photo behavior, calibrated decision quality, operator-facing clarity, and proof that the full path is useful outside controlled tests.
