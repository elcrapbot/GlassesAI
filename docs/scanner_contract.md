# Scanner Contract

## Purpose

Define the stable interface the bridge can rely on when calling `scanner-api`.

## HTTP

### `GET /health`

Returns:

```json
{
  "status": "ok",
  "service": "scanner-api",
  "dependencies": {
    "opencv": true,
    "numpy": true,
    "pyzbar": true,
    "zxingcpp": true,
    "easyocr": false
  }
}
```

### `POST /scan`

Form fields:

- `file`: image upload
- `day`: optional threshold selector

Response shape:

```json
{
  "decisions": [
    {
      "action": "hit|possible|skip",
      "speech": "..."
    }
  ],
  "summary_speech": "...",
  "meta": {
    "error": null,
    "source_name": "image.jpg",
    "width": 1920,
    "height": 1080,
    "crop_count": 3,
    "semantic_stage_reached": "stage_a_meaningful_extraction_failed|stage_b_candidate_retrieval_failed|stage_c_evidence_backed_decision_passed",
    "semantic_passed": false,
    "retrieval_mode": "live|blocked|disabled",
    "reference_corpus_size": 0,
    "day": "default",
    "dependencies": {}
  },
  "crops": [
    {
      "crop_index": 0,
      "crop_box": {"x": 0, "y": 0, "w": 640, "h": 480},
      "crop_source": "contour|fallback_center|fallback_quadrant_0|whole_image",
      "crop_type": "package_front_visual|label_text_heavy|glare_case_item|generic_brown_box|ambiguous",
      "upc": null,
      "barcode_source": null,
      "ocr_confidence": 0.0,
      "ocr_engine": "paddleocr|easyocr|none",
      "crop_quality_score": 0.0,
      "blur_score": 0.0,
      "glare_score": 0.0,
      "quality_blockers": [],
      "visual_candidates": [],
      "visual_signal_strength": 0.0,
      "best_visual_candidate": null,
      "visual_blocker": "reference_corpus_missing",
      "retrieval_failure_reason": "reference_corpus_missing",
      "decision_evidence": [],
      "crop_path": null,
      "decision": {
        "action": "skip",
        "speech": null,
        "detail": null,
        "evidence": []
      }
    }
  ]
}
```

### `POST /scan-handoff`

JSON body:

```json
{
  "schema_version": "scanner-handoff-v1",
  "image_path": "/absolute/path/to/image.jpg",
  "filename": "image.jpg",
  "source_host": "192.0.2.50",
  "source_base_url": "http://192.0.2.50",
  "media_config_url": "http://192.0.2.50/files/media.config",
  "media_file_url": "http://192.0.2.50/files/image.jpg",
  "selection_reason": "selected newest image candidate via fallback=config_order",
  "media_entry_fields": [],
  "candidate_timestamp": null,
  "candidate_sequence": null,
  "downloaded_at": "2026-03-15T20:00:00Z",
  "day": "default"
}
```

Response:

- same shape as `POST /scan`
- plus a top-level `handoff` object echoing the accepted request

## Contract Rules

- `meta.error == null` means the scan ran.
- `meta.error != null` means runtime or decode failure.
- `summary_speech` is the bridge-friendly short summary.
- `crops` contains per-crop diagnostics for debugging and later ranking logic.
- `meta.semantic_passed` is advisory scanner self-report; the `.ai` validator remains the source of truth for task gating.
- `retrieval_mode=blocked` means the visual retrieval path is wired but missing a live corpus or backend.
- `retrieval_failure_reason` and `decision.evidence` are required for honest downstream validation when no candidates are found.
- The bridge should not assume OCR, barcode, or visual retrieval is always populated.
- `POST /scan-handoff` is the preferred bridge endpoint for local-media imports.
