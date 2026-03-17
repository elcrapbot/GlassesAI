from __future__ import annotations

import asyncio
import json
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from urllib import error as urllib_error

from .bigdata_protocol import (
    NOTIFY_CHARACTERISTIC_UUID,
    SERVICE_UUID,
    WRITE_CHARACTERISTIC_UUID,
    build_battery_request,
    build_classic_bluetooth_request,
    build_device_info_request,
    build_heartbeat_request,
    build_media_counts_request,
    build_transfer_mode_request,
)
from .media_fetch import (
    MediaSelection,
    download_selected_media,
    fetch_media_config,
    media_config_url,
    media_file_url,
    parse_media_config,
    select_newest_image_candidate,
)
from .transfer_mode import TransferTarget, resolve_transfer_target


class TransportError(RuntimeError):
    pass


@dataclass(frozen=True)
class ScannerHandoff:
    schema_version: str
    image_path: str
    filename: str
    source_host: str
    source_base_url: str
    media_config_url: str
    media_file_url: str
    selection_reason: str
    media_entry_fields: tuple[str, ...]
    candidate_timestamp: str | None
    candidate_sequence: int | None
    downloaded_at: str

    def to_payload(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "image_path": self.image_path,
            "filename": self.filename,
            "source_host": self.source_host,
            "source_base_url": self.source_base_url,
            "media_config_url": self.media_config_url,
            "media_file_url": self.media_file_url,
            "selection_reason": self.selection_reason,
            "media_entry_fields": list(self.media_entry_fields),
            "candidate_timestamp": self.candidate_timestamp,
            "candidate_sequence": self.candidate_sequence,
            "downloaded_at": self.downloaded_at,
        }


@dataclass(frozen=True)
class ScannerSubmissionResult:
    attempted: bool
    delivered: bool
    endpoint: str | None
    status_code: int | None
    response_json: dict[str, object] | None
    response_text: str | None
    error: str | None


@dataclass(frozen=True)
class BridgeWorkflowResult:
    target: TransferTarget
    media_selection: MediaSelection
    local_path: Path
    scanner_handoff: ScannerHandoff
    scanner_submission: ScannerSubmissionResult | None


class ScannerTransport(Protocol):
    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def write(
        self,
        frame: bytes,
        *,
        response_timeout: float | None = None,
    ) -> bytes | None: ...


class ScannerClient:
    def __init__(
        self,
        address: str,
        *,
        service_uuid: str = SERVICE_UUID,
        write_characteristic_uuid: str = WRITE_CHARACTERISTIC_UUID,
        notify_characteristic_uuid: str = NOTIFY_CHARACTERISTIC_UUID,
        transport: ScannerTransport | None = None,
    ) -> None:
        self.address = address
        self.service_uuid = service_uuid
        self.write_characteristic_uuid = write_characteristic_uuid
        self.notify_characteristic_uuid = notify_characteristic_uuid
        self._transport = transport
        self._client: Any | None = None
        self._notifications: asyncio.Queue[bytes] = asyncio.Queue()

    @staticmethod
    def bleak_available() -> bool:
        try:
            import bleak  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            return False
        return True

    async def connect(self) -> None:
        if self._transport is not None:
            await self._transport.connect()
            return
        bleak_client_class = self._load_bleak_client()
        self._client = bleak_client_class(self.address)
        await self._client.connect()
        await self._client.start_notify(self.notify_characteristic_uuid, self._handle_notification)

    async def disconnect(self) -> None:
        if self._transport is not None:
            await self._transport.disconnect()
            return
        if self._client is None:
            return
        await self._client.stop_notify(self.notify_characteristic_uuid)
        await self._client.disconnect()
        self._client = None

    async def request(self, frame: bytes, *, timeout: float | None = 5.0) -> bytes | None:
        if self._transport is not None:
            return await self._transport.write(frame, response_timeout=timeout)
        if self._client is None:
            raise TransportError("client is not connected")
        self._clear_notifications()
        await self._client.write_gatt_char(self.write_characteristic_uuid, frame, response=True)
        if timeout is None:
            return None
        return await asyncio.wait_for(self._notifications.get(), timeout=timeout)

    async def request_battery(self, *, timeout: float | None = 5.0) -> bytes | None:
        return await self.request(build_battery_request(), timeout=timeout)

    async def request_device_info(self, *, timeout: float | None = 5.0) -> bytes | None:
        return await self.request(build_device_info_request(), timeout=timeout)

    async def request_classic_bluetooth(self, *, timeout: float | None = 5.0) -> bytes | None:
        return await self.request(build_classic_bluetooth_request(), timeout=timeout)

    async def enter_transfer_mode(self, *, timeout: float | None = 5.0) -> bytes | None:
        return await self.request(build_transfer_mode_request(), timeout=timeout)

    async def request_media_counts(self, *, timeout: float | None = 5.0) -> bytes | None:
        return await self.request(build_media_counts_request(), timeout=timeout)

    async def heartbeat(
        self,
        *,
        sequence: int = 0x00,
        keepalive_flag: int = 0x01,
        timeout: float | None = 5.0,
    ) -> bytes | None:
        return await self.request(
            build_heartbeat_request(sequence=sequence, keepalive_flag=keepalive_flag),
            timeout=timeout,
        )

    def _handle_notification(self, _: object, data: bytearray) -> None:
        self._notifications.put_nowait(bytes(data))

    def _clear_notifications(self) -> None:
        while not self._notifications.empty():
            try:
                self._notifications.get_nowait()
            except asyncio.QueueEmpty:
                break

    @staticmethod
    def _load_bleak_client():
        try:
            from bleak import BleakClient  # type: ignore[import-not-found]
        except ImportError as exc:
            raise TransportError(
                "bleak is optional; install it or inject a ScannerTransport stub"
            ) from exc
        return BleakClient


class ScannerBackendClient:
    def __init__(
        self,
        base_url: str,
        *,
        endpoint: str = "/scan-handoff",
        timeout: float = 30.0,
    ) -> None:
        cleaned = base_url.strip().rstrip("/")
        if not cleaned:
            raise ValueError("base_url must be non-empty")
        if not cleaned.startswith(("http://", "https://")):
            cleaned = f"http://{cleaned}"
        normalized_endpoint = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        self.base_url = cleaned
        self.endpoint = normalized_endpoint
        self.timeout = timeout

    @property
    def handoff_url(self) -> str:
        return self.base_url + self.endpoint

    def submit_handoff(self, handoff: ScannerHandoff) -> ScannerSubmissionResult:
        payload = json.dumps(handoff.to_payload()).encode("utf-8")
        request = urllib.request.Request(
            self.handoff_url,
            data=payload,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw_body = response.read().decode("utf-8", errors="replace")
                status_code = getattr(response, "status", None)
        except urllib_error.HTTPError as exc:
            raw_body = exc.read().decode("utf-8", errors="replace")
            return ScannerSubmissionResult(
                attempted=True,
                delivered=False,
                endpoint=self.handoff_url,
                status_code=exc.code,
                response_json=_decode_json_body(raw_body),
                response_text=raw_body or None,
                error=str(exc),
            )
        except urllib_error.URLError as exc:
            return ScannerSubmissionResult(
                attempted=True,
                delivered=False,
                endpoint=self.handoff_url,
                status_code=None,
                response_json=None,
                response_text=None,
                error=str(exc.reason),
            )
        return ScannerSubmissionResult(
            attempted=True,
            delivered=status_code is not None and 200 <= status_code < 300,
            endpoint=self.handoff_url,
            status_code=status_code,
            response_json=_decode_json_body(raw_body),
            response_text=raw_body or None,
            error=None,
        )


def build_scanner_handoff(
    target: TransferTarget,
    media_selection: MediaSelection,
    local_path: str | Path,
) -> ScannerHandoff:
    candidate = media_selection.candidate
    return ScannerHandoff(
        schema_version="scanner-handoff-v1",
        image_path=str(Path(local_path).expanduser().resolve()),
        filename=media_selection.filename,
        source_host=target.host,
        source_base_url=target.base_url,
        media_config_url=media_config_url(target.base_url),
        media_file_url=media_file_url(target.base_url, media_selection.filename),
        selection_reason=media_selection.reason,
        media_entry_fields=media_selection.entry.fields,
        candidate_timestamp=(
            candidate.timestamp.isoformat()
            if candidate.timestamp is not None
            else None
        ),
        candidate_sequence=candidate.sequence,
        downloaded_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )


def bridge_latest_media_to_scanner(
    host_or_ip: str,
    *,
    download_dir: str | Path = "downloads",
    scanner_base_url: str | None = None,
    scanner_endpoint: str = "/scan-handoff",
    fetch_timeout: float = 10.0,
    download_timeout: float = 30.0,
    scanner_timeout: float = 30.0,
    require_scanner: bool = False,
) -> BridgeWorkflowResult:
    target = resolve_transfer_target(host_or_ip)
    config_document = fetch_media_config(target.base_url, timeout=fetch_timeout)
    entries = parse_media_config(config_document)
    media_selection = select_newest_image_candidate(entries)
    local_path = download_selected_media(
        target.base_url,
        media_selection,
        destination=download_dir,
        timeout=download_timeout,
    )
    handoff = build_scanner_handoff(target, media_selection, local_path)

    scanner_submission: ScannerSubmissionResult | None = None
    if scanner_base_url:
        scanner_submission = ScannerBackendClient(
            scanner_base_url,
            endpoint=scanner_endpoint,
            timeout=scanner_timeout,
        ).submit_handoff(handoff)
        if require_scanner and not scanner_submission.delivered:
            raise TransportError(
                "scanner handoff failed: "
                f"{scanner_submission.error or scanner_submission.status_code}"
            )
    elif require_scanner:
        raise TransportError("scanner_base_url is required when require_scanner=True")

    return BridgeWorkflowResult(
        target=target,
        media_selection=media_selection,
        local_path=local_path,
        scanner_handoff=handoff,
        scanner_submission=scanner_submission,
    )


def _decode_json_body(raw_body: str) -> dict[str, object] | None:
    if not raw_body.strip():
        return None
    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict):
        return parsed
    return {"data": parsed}
