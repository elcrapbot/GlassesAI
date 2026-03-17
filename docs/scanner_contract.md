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
    "day": "default",
    "dependencies": {}
  },
  "crops": [
    {
      "crop_index": 0,
      "upc": null,
      "barcode_source": null,
      "ocr_confidence": 0.0,
      "crop_path": null,
      "decision": {
        "action": "skip",
        "speech": null,
        "detail": null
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
  "source_host": "192.168.2.50",
  "source_base_url": "http://192.168.2.50",
  "media_config_url": "http://192.168.2.50/files/media.config",
  "media_file_url": "http://192.168.2.50/files/image.jpg",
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
- The bridge should not assume OCR or price lookup is always populated in V1.
- `POST /scan-handoff` is the preferred bridge endpoint for local-media imports.
