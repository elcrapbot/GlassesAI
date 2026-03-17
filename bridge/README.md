# Bridge

Minimal Python bridge package for two narrow lanes:

- provider-agnostic LLM routing for text or image prompts
- HeyCyan/GlassesAI big-data protocol helpers for BLE control and media transfer

## Features

- stdlib-only Python implementation
- provider switch via environment
- CLI entrypoint
- JSON HTTP entrypoint
- text and image prompt support
- big-data frame builders and parsers for the glasses bridge
- transfer-mode and media-fetch helpers
- optional BLE transport wrapper that degrades cleanly when `bleak` is absent

## Glasses Protocol Modules

- `llm_bridge.bigdata_protocol`
  - UUID constants
  - `0xBC + cmd + len + CRC16 + payload` frame builder/parser
  - builders for battery, device info, classic Bluetooth/MAC, transfer mode, media counts, reset P2P, heartbeat
  - parsers for battery, classic Bluetooth, and glasses-control responses
- `llm_bridge.transfer_mode`
  - transfer-mode request helpers
  - transfer readiness / P2P error parsing
- `llm_bridge.media_fetch`
  - `/files/media.config` and `/files/<filename>` helpers
  - safe local filename handling
- `llm_bridge.scanner_client`
  - thin async BLE client seam
  - works with an injected transport stub or optional `bleak`

## Protocol Status

Confirmed from the current bridge notes:

- service UUID: `de5bf728-d711-4e47-af26-65e3012a5dc7`
- notify UUID: `de5bf729-d711-4e47-af26-65e3012a5dc7`
- write UUID: `de5bf72a-d711-4e47-af26-65e3012a5dc7`
- outer command family `0x41` for `glassesControl(...)`
- outer command family `0x42` for battery
- outer command family `0x45` for heartbeat
- `glassesControl` subcommands:
  - `[0x02, 0x01, 0x04]` transfer mode
  - `[0x02, 0x04]` media counts query
  - `[0x02, 0x01, 0x0F]` reset P2P
- transfer endpoints:
  - `/files/media.config`
  - `/files/<filename>`

Still unresolved in this workspace:

- exact outer command id for device info
- exact outer command id for classic Bluetooth/MAC
- capture-confirmed CRC variant and byte order

The unresolved command ids are intentionally isolated in
`llm_bridge.bigdata_protocol.COMMAND_SPECS` and can be inspected with
`unresolved_command_specs()`.

## Environment

### Common

- `LLM_PROVIDER=openai|openrouter`
- `LLM_REQUEST_TIMEOUT=120`

### OpenAI

- `OPENAI_API_KEY=...`
- `OPENAI_MODEL=gpt-4.1-mini`

### OpenRouter

- `OPENROUTER_API_KEY=...`
- `OPENROUTER_MODEL=openai/gpt-4.1-mini`
- `OPENROUTER_APP_URL=https://example.com` (optional)
- `OPENROUTER_APP_NAME=GlassesAI` (optional)

## CLI

```bash
python3 -m llm_bridge.cli --prompt "What is in this image?" --image /path/to/image.jpg
python3 -m llm_bridge.cli --prompt "Summarize this scene"
```

## HTTP Server

```bash
python3 -m llm_bridge.server --host 0.0.0.0 --port 8787
```

POST JSON to `/v1/query`:

```json
{
  "prompt": "What is in this image?",
  "image_path": "/absolute/path/to/image.jpg"
}
```

Alternative image fields:

- `image_url`
- `image_data_url`

Health check:

- `GET /healthz`
