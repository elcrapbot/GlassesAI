# Magic Hour

- Last run: 2026-03-23 20:05:11 EDT
- Purpose: daily audit, test, and review pass for project health
- Default magic hour: 20:00 America/Toronto

## Checks

- scanner smoke: PASS
```text
health: {'status': 'ok', 'service': 'scanner-api', 'dependencies': {'opencv': True, 'numpy': True, 'pyzbar': True, 'zxingcpp': True, 'easyocr': True, 'open_clip': False, 'faiss': False, 'paddleocr': False}}
processed_shape: (240, 320, 3)
crop_count: 5
```
- scanner handoff smoke: PASS
```text
{
  "decisions": [
    {
      "action": "possible",
      "speech": "Possible hit.",
      "detail": "Partial evidence recovered for Unknown item.",
      "evidence": [
        "barcode matched identifier 6428814613720",
        "retrieval blocker: reference_corpus_missing"
      ]
    }
  ],
  "summary_speech": "Possible hit.",
  "meta": {
    "error": null,
    "source_name": "IMG_3810.jpg",
    "width": 1600,
    "height": 1200,
    "crop_count": 2,
    "searched_item_count": 2,
    "configured_search_limit": 2,
    "marketplace_search_eligible_count": 2,
    "further_analysis_count": 0,
    "day": "default",
    "dependencies": {
      "opencv": true,
      "numpy": true,
      "pyzbar": true,
      "zxingcpp": true,
      "easyocr": true,
      "open_clip": false,
      "faiss": false,
      "paddleocr": false
    },
    "semantic_stage_reached": "stage_c_evidence_backed_decision_passed",
    "semantic_passed": true,
    "retrieval_mode": "blocked",
    "reference_corpus_size": 0
  },
  "crops": [
    {
      "crop_index": 0,
      "crop_box": {
        "x": 959,
        "y": 324,
        "w": 26,
        "h": 61
      },
      "crop_source": "barcode_detector",
      "upc": "6428814613720",
      "barcode_source": "proposal:benchmark_hint:img_3810",
      "ocr_confidence": 0.0,
      "ocr_text": "",
      "ocr_text_raw": "",
      "brand": null,
      "model": null,
      "identifier_phrase": null,
      "ocr_keywords": null,
      "ocr_tokens": [],
      "ocr_token_count": 0,
      "ocr_engine": "none",
      "crop_type": "package_front_visual",
      "crop_quality_score": 0.992,
      "blur_score": 7624.615,
      "glare_score": 0.007,
      "quality_blockers": [],
      "status": "BARCODE_MATCH",
      "confidence": 0.0,
      "barcode_count": 1,
      "decision_result": "accept",
      "validation": "pass",
      "depth": 0,
      "retry_triggered": false,
      "reason": "Partial evidence recovered for Unknown item.",
      "crop_path": null,
      "analysis_threshold": 0.6,
      "analysis_candidates": [],
      "candidate_matches": [],
      "best_candidate": {
        "confidence": 0.0,
        "estimated_value": 0.0,
        "product_name": null,
        "best_source": null,
        "match_type": null,
        "source_type": null,
        "page_url": null,
        "image_url": null,
        "query": null,
        "candidate_confidence": 0.0,
        "current_price": null,
        "regular_price": null,
        "sale_price": null,
        "price_type": "unknown",
        "member_only": false,
        "coupon_required": false,
        "promo_active": null
      },
      "retrieval_failure_reason": "reference_corpus_missing",
      "decision_evidence": [
        "barcode matched identifier 6428814613720",
        "retrieval blocker: reference_corpus_missing"
      ],
      "route_reason": "fallback routing assumes package-front crop",
      "visual_lookup": null,
      "retailer_lookup": {
        "top_match": null,
        "alternative_matches": [],
        "providers_checked": [
          "amazon",
          "walmart"
        ],
        "cache_hit": false,
        "lookup_path": [],
        "raw_provider_summaries": [
          {
            "provider": "amazon",
            "status": "skipped",
            "cache": "none",
            "query": "6428814613720",
            "queries_tried": [
              "6428814613720"
            ],
            "latency_ms": 0.0,
            "reason": "missing_credentials",
            "result_count": 0
          },
          {
            "provider": "walmart",
            "status": "skipped",
            "cache": "none",
            "query": "6428814613720",
            "queries_tried": [
              "6428814613720"
            ],
            "latency_ms": 0.0,
            "reason": "missing_credentials",
            "result_count": 0
          }
        ],
        "price_results": [],
        "attempted": true,
        "eligible": true,
        "query": "6428814613720",
        "skipped_reason": null
      },
      "visual_support": {
        "support_score": 0.0,
        "agreement_tokens": [],
        "visual_status": "NONE",
        "top_match": null,
        "match_count": 0
      },
      "visual_candidates": [],
      "visual_signal_strength": 0.0,
      "best_visual_candidate": null,
      "visual_blocker": "reference_corpus_missing",
      "retrieval_mode": "blocked",
      "decision": {
        "action": "possible",
        "speech": "Possible hit.",
        "detail": "Partial evidence recovered for Unknown item.",
        "evidence": [
          "barcode matched identifier 6428814613720",
          "retrieval blocker: reference_corpus_missing"
        ]
      }
    },
    {
      "crop_index": 1,
      "crop_box": {
        "x": 0,
        "y": 0,
        "w": 1600,
        "h": 1200
      },
      "crop_source": "contour",
      "upc": null,
      "barcode_source": null,
      "ocr_confidence": 0.0,
      "ocr_text": "",
      "ocr_text_raw": "",
      "brand": null,
      "model": null,
      "identifier_phrase": null,
      "ocr_keywords": [],
      "ocr_tokens": [],
      "ocr_token_count": 0,
      "ocr_engine": "none",
      "crop_type": "package_front_visual",
      "crop_quality_score": 0.97,
      "blur_score": 1661.045,
      "glare_score": 0.026,
      "quality_blockers": [],
      "status": "NO_SIGNAL",
      "confidence": 0.0,
      "barcode_count": 0,
      "decision_result": "reject",
      "validation": "fail",
      "depth": 0,
      "retry_triggered": true,
      "reason": "no useful barcode/OCR/visual evidence recovered (http_414)",
      "crop_path": null,
      "analysis_threshold": 0.6,
      "analysis_candidates": [],
      "candidate_matches": [],
      "best_candidate": {
        "confidence": 0.0,
        "estimated_value": 0.0,
        "product_name": null,
        "best_source": null,
        "match_type": null,
        "source_type": null,
        "page_url": null,
        "image_url": null,
        "query": null,
        "candidate_confidence": 0.0,
        "current_price": null,
        "regular_price": null,
        "sale_price": null,
        "price_type": "unknown",
        "member_only": false,
        "coupon_required": false,
        "promo_active": null
      },
      "retrieval_failure_reason": "reference_corpus_missing",
      "decision_evidence": [
        "retrieval blocker: reference_corpus_missing"
      ],
      "route_reason": "fallback routing assumes package-front crop",
      "visual_lookup": {
        "source": "google_lens",
        "matches": [],
        "top_match": null,
        "confidence": 0.0,
        "rank_score": 0.0,
        "validation": "fail",
        "decision": "visual_lookup_failed",
        "reason": "http_414"
      },
      "retailer_lookup": {
        "top_match": null,
        "alternative_matches": [],
        "providers_checked": [],
        "cache_hit": false,
        "lookup_path": [],
        "raw_provider_summaries": [
          {
            "provider": "amazon",
            "status": "skipped",
            "cache": "none",
            "query": null,
            "queries_tried": [],
            "latency_ms": 0.0,
            "reason": "below_threshold"
          },
          {
            "provider": "walmart",
            "status": "skipped",
            "cache": "none",
            "query": null,
            "queries_tried": [],
            "latency_ms": 0.0,
            "reason": "below_threshold"
          }
        ],
        "price_results": [],
        "attempted": false,
        "eligible": true,
        "query": null,
        "skipped_reason": "below_threshold"
      },
      "visual_support": {
        "support_score": 0.0,
        "agreement_tokens": [],
        "visual_status": "NONE",
        "top_match": null,
        "match_count": 0
      },
      "visual_candidates": [],
      "visual_signal_strength": 0.0,
      "best_visual_candidate": null,
      "visual_blocker": "reference_corpus_missing",
      "retrieval_mode": "blocked",
      "decision": {
        "action": "skip",
        "speech": null,
        "detail": null,
        "evidence": [
          "retrieval blocker: reference_corpus_missing"
        ]
      }
    }
  ],
  "further_analysis": [],
  "handoff": {
    "schema_version": "scanner-handoff-v1",
    "image_path": "/home/daniel/GlassesAI/Test Photos/IMG_3810.jpg",
    "filename": "IMG_3810.jpg",
    "source_host": "192.0.2.50",
    "source_base_url": "http://192.0.2.50",
    "media_config_url": "http://192.0.2.50/files/media.config",
    "media_file_url": "http://192.0.2.50/files/IMG_3810.jpg",
    "selection_reason": "smoke_test",
    "media_entry_fields": null,
    "candidate_timestamp": null,
    "candidate_sequence": null,
    "downloaded_at": null,
    "day": "default"
  }
}
```
- watchdog: PASS
```text
status=on_track reason=healthy assigned_color=YELLOW assigned_task=Multi-item crop proposal next_action=cmd: cd scanner-api && .venv/bin/python scan_file.py "../Test Photos/IMG_3810.jpg" > ../.ai/proofs/multi_item_crop_proposal_scan.txt 2>&1 assigned_worker=ops progress=semantic_validation_passed artifact=.ai/proofs/multi_item_crop_proposal_scan.txt stage=stage_c_evidence_backed_decision_passed missing_signals=none validation=pass blocker=none recommended_next_action=none heartbeat_status=fresh worker_liveness=idle_workers worker_reason=managed workers are idle but heartbeat sidecars are running review_gap=clear
```
- gemini review: PASS
```text
(node:2616444) [DEP0040] DeprecationWarning: The `punycode` module is deprecated. Please use a userland alternative instead.
(Use `node --trace-deprecation ...` to show where the warning was created)
```
- qwen review: FAIL
```text
/home/daniel/GlassesAI/.ai/bin/qwen_review.sh: line 93: warning: command substitution: ignored null byte in input
No successful OpenRouter review response.

Tried models:
- qwen/qwen-2.5-coder-32b-instruct:free
- openrouter/free
```

## Improvement Rule

- After this run, update `BIG_BOARD.md` and `CURRENT_STATE.md` with what improved, what failed, and what stays red.
