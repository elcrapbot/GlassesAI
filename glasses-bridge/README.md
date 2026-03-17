# glasses-bridge

## Purpose

Bridge between HeyCyan glasses and the local scanner backend.

## Responsibilities

- BLE connect and notify
- big-data command writes
- transfer mode entry
- device IP / transfer readiness handling
- media list fetch from `media.config`
- media download
- forwarding selected captures to `scanner-api`

## Initial Scope

V1 focuses on media import, not live streaming and not full assistant replacement.

## Planned Files

- `bridge_cli.py`
- `ble_transport.py`
- `bigdata_protocol.py`
- `transfer_mode.py`
- `media_fetch.py`
- `scanner_client.py`
- `response_flow.py`
