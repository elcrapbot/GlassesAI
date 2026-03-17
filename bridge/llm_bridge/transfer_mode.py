from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from .bigdata_protocol import (
    GLASSES_CONTROL_DATA_TYPE_P2P_ERROR,
    GLASSES_CONTROL_DATA_TYPE_P2P_IP,
    GLASSES_CONTROL_DATA_TYPE_WORK_TYPE,
    GlassesControlResponse,
    build_media_counts_request,
    build_reset_p2p_request,
    build_transfer_mode_request,
    parse_glasses_control_response,
)
from .media_fetch import normalize_media_host


@dataclass(frozen=True)
class TransferStatus:
    ready: bool
    ip_address: str | None
    work_type: int | None
    is_p2p_error: bool
    response: GlassesControlResponse


@dataclass(frozen=True)
class TransferTarget:
    host: str
    base_url: str


def transfer_mode_frame() -> bytes:
    return build_transfer_mode_request()


def media_counts_frame() -> bytes:
    return build_media_counts_request()


def reset_p2p_frame() -> bytes:
    return build_reset_p2p_request()


def parse_transfer_status(frame_or_payload: bytes) -> TransferStatus:
    response = parse_glasses_control_response(frame_or_payload)
    return TransferStatus(
        ready=response.data_type == GLASSES_CONTROL_DATA_TYPE_P2P_IP and bool(response.p2p_ip),
        ip_address=response.p2p_ip,
        work_type=(
            response.work_type
            if response.data_type == GLASSES_CONTROL_DATA_TYPE_WORK_TYPE
            else None
        ),
        is_p2p_error=response.data_type == GLASSES_CONTROL_DATA_TYPE_P2P_ERROR,
        response=response,
    )


def is_transfer_ready(frame_or_payload: bytes) -> bool:
    return parse_transfer_status(frame_or_payload).ready


def is_p2p_error(frame_or_payload: bytes) -> bool:
    return (
        parse_transfer_status(frame_or_payload).response.data_type
        == GLASSES_CONTROL_DATA_TYPE_P2P_ERROR
    )


def resolve_transfer_target(
    host_or_ip: str | None = None,
    *,
    transfer_status: TransferStatus | None = None,
) -> TransferTarget:
    value = host_or_ip or (transfer_status.ip_address if transfer_status else None)
    if not value:
        raise ValueError("host_or_ip or a transfer_status with ip_address is required")
    base_url = normalize_media_host(value)
    parsed = urlsplit(base_url)
    host = parsed.hostname or value.strip()
    return TransferTarget(host=host, base_url=base_url)


def transfer_target_from_frame(frame_or_payload: bytes) -> TransferTarget:
    return resolve_transfer_target(transfer_status=parse_transfer_status(frame_or_payload))
