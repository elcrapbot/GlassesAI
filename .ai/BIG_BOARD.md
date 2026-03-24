# Big Board

As of last heartbeat: 2026-03-24 11:36:50 EDT

## Status Key

- `RED`: code or review work not done
- `YELLOW`: partial, unverified, or known gaps/errors remain
- `GREEN`: tested without error and performs the task as currently engineered

## Active Work Rule

- Every heartbeat must declare one `RED` or `YELLOW` board task as the active work target.
- `GREEN` tasks are not valid heartbeat targets unless they regress back to `YELLOW`.
- If a session cannot name a `RED` or `YELLOW` task, it is off-plan.
- Any AI may downgrade a status with a written reason.
- Only a different AI may upgrade a status, and only during magic hour with a written reason.
- If no `RED` or `YELLOW` tasks remain, declare magic hour.

## Agent Roles

- Codex: builder and delivery owner
- Gemini: architecture and feasibility reviewer
- Qwen: independent code/runtime reviewer

## Workstream Board

| Workstream | System Status | Codex | Gemini | Qwen | Evidence |
| --- | --- | --- | --- | --- | --- |
| Review workflow control | GREEN | GREEN | GREEN | GREEN | Review artifacts exist for Gemini and Qwen; wrappers and headless paths verified |
| Shared state / heartbeat / watchdog | GREEN | GREEN | RED | RED | ai-status, ai-log, ai-heartbeat, ai-watchdog, EXECUTION_BOARD.md, WATCHDOG.md |
| Bridge to scanner handoff seam | GREEN | GREEN | YELLOW | YELLOW | Local handoff works; contract cleanup milestone still pending |
| Scanner core path | GREEN | GREEN | YELLOW | YELLOW | Local scanner smoke passes; still conservative and incomplete |
| Multi-item crop proposal | YELLOW | YELLOW | YELLOW | YELLOW | Works, but M2 crop quality/dedup milestone is still open |
| Barcode extraction | YELLOW | YELLOW | RED | RED | Barcode path exists, but glasses-photo usefulness and correctness remain open |
| OCR extraction | YELLOW | YELLOW | YELLOW | RED | Placeholder OCR exists; Gemini reviewed route feasibility; production OCR not done |
| Local lookup path | GREEN | GREEN | RED | RED | Local catalog lookup exists and runs |
| Retailer candidate search | GREEN | GREEN | YELLOW | RED | Amazon/Walmart/Costco Google image candidate generation exists; no exact-match guarantee by design |
| Confidence routing for downstream analysis | GREEN | GREEN | YELLOW | RED | analysis_candidates and top-level further_analysis implemented |
| Price normalization | GREEN | GREEN | RED | RED | current_price, regular_price, sale_price, promo flags implemented and smoke-safe |
| Test photo retailer pricing and Saturday buy formula | RED | RED | RED | RED | Run a real photo from Test Photos, see which items populate Amazon/Costco/Walmart prices, then apply Saturday bins-cost plus 20 equals half retail decision rule |
| Real retailer price scraping | RED | RED | RED | RED | Not implemented yet |
| High-value identifier route from OCR labels | RED | RED | YELLOW | RED | Gemini recommended it on real photo; code not implemented yet |
| Crop deduplication fix (M2) | RED | RED | YELLOW | YELLOW | Review finding exists; fix not landed |
| Handoff contract clarification (M3) | RED | RED | YELLOW | YELLOW | Review finding exists; code/docs not aligned yet |
| Async scan offload (M4) | RED | RED | YELLOW | YELLOW | Review finding exists; not implemented yet |
| Barcode normalization hardening (M5) | RED | RED | YELLOW | YELLOW | Review finding exists; tests/fix not landed |
| Core scanner tests (M6) | RED | RED | RED | RED | Only smoke coverage exists |
| Bridge tests and protocol cleanup (M7) | RED | RED | RED | RED | Still pending |
| Final review loop after fixes (M8) | RED | RED | RED | RED | Future milestone, not current state |
| Final production handoff package (M9) | RED | RED | RED | RED | Future milestone, not current state |

## Milestone View

| Milestone | Due | Status | Color | Meaning |
| --- | --- | --- | --- | --- |
| M1 | 2026-03-16 | completed | GREEN | Completed and verified |
| M2 | 2026-03-17 | in_progress | YELLOW | Active but not closed |
| M3 | 2026-03-18 | pending | RED | Not done |
| M4 | 2026-03-19 | pending | RED | Not done |
| M5 | 2026-03-20 | pending | RED | Not done |
| M6 | 2026-03-21 | pending | RED | Not done |
| M7 | 2026-03-22 | pending | RED | Not done |
| M8 | 2026-03-23 | pending | RED | Not done |
| M9 | 2026-03-24 | pending | RED | Not done |

## Biggest Difference From The Original Architecture File

- contour cropper instead of YOLO
- placeholder OCR instead of production OCR
- local catalog + Google retailer candidate search instead of PA-API / Go-UPC / Barcode Lookup stack
- working coordination and review tooling that did not exist in the original note

## Current Whip

- Delivery owner: Codex
- Review pressure: Gemini and Qwen
- Foreman mechanism: `EXECUTION_BOARD.md`, `WATCHDOG.md`, `HEARTBEAT.md`, `MAGIC_HOUR.md`, `BIG_BOARD_STATE.tsv`, and `ai-watchdog`

## Active Outcome

- Task: [YELLOW] Multi-item crop proposal
- Progress: semantic_validation_passed
- Definition of done: Crops from a cluttered test image are produced consistently enough that the proposal is no longer only a partial route.
- Next action: cmd: cd scanner-api && .venv/bin/python scan_file.py "../Test Photos/IMG_3810.jpg" > ../.ai/proofs/multi_item_crop_proposal_scan.txt 2>&1
- Assigned worker: ops
- Latest artifact: .ai/proofs/multi_item_crop_proposal_scan.txt
- Stage reached: stage_c_evidence_backed_decision_passed
- Missing signals: none
- Latest validation: pass
- Blocker: none
- Recommended next action: none
