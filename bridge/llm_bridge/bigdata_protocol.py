from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Callable, Literal

SERVICE_UUID = "de5bf728-d711-4e47-af26-65e3012a5dc7"
NOTIFY_CHARACTERISTIC_UUID = "de5bf729-d711-4e47-af26-65e3012a5dc7"
WRITE_CHARACTERISTIC_UUID = "de5bf72a-d711-4e47-af26-65e3012a5dc7"

FRAME_START = 0xBC
FRAME_HEADER_SIZE = 6
GLASSES_CONTROL_FAMILY = 0x02

# Confirmed outer command ids from current notes.
CMD_GLASSES_CONTROL = 0x41
CMD_BATTERY = 0x42
CMD_HEARTBEAT = 0x45

# Inferred placeholders kept isolated so later captures can override them
# without changing scanner-api call sites.
CMD_DEVICE_INFO = 0x43
CMD_CLASSIC_BLUETOOTH = 0x2E

GLASSES_CONTROL_DATA_TYPE_WORK_TYPE = 0x01
GLASSES_CONTROL_DATA_TYPE_MEDIA_COUNTS = 0x04
GLASSES_CONTROL_DATA_TYPE_P2P_IP = 0x03
GLASSES_CONTROL_DATA_TYPE_P2P_ERROR = 0x09

TRANSFER_MODE_SUBCOMMAND = bytes((0x02, 0x01, 0x04))
MEDIA_COUNTS_SUBCOMMAND = bytes((0x02, 0x04))
RESET_P2P_SUBCOMMAND = bytes((0x02, 0x01, 0x0F))

CRCFunc = Callable[[bytes], int]
ByteOrder = Literal["little", "big"]


@dataclass(frozen=True)
class CommandSpec:
    name: str
    command: int
    confirmed: bool
    note: str = ""


@dataclass(frozen=True)
class BigDataFrame:
    command: int
    payload: bytes
    crc: int
    crc_valid: bool | None = None

    def to_bytes(self, *, crc_byteorder: ByteOrder = "little") -> bytes:
        if len(self.payload) > 0xFFFF:
            raise ValueError("payload exceeds 65535-byte frame limit")
        header = bytes((FRAME_START, self.command)) + len(self.payload).to_bytes(2, "little")
        return header + self.crc.to_bytes(2, crc_byteorder) + self.payload


@dataclass(frozen=True)
class BatteryResponse:
    status: int | None
    battery_percent: int | None
    is_charging: bool | None
    raw_payload: bytes


@dataclass(frozen=True)
class ClassicBluetoothResponse:
    status: int | None
    mac_address: str
    device_name: str
    raw_payload: bytes


@dataclass(frozen=True)
class MediaCounts:
    photo_count: int | None
    video_count: int | None
    extra_counts: tuple[int, ...]
    raw_payload: bytes


@dataclass(frozen=True)
class GlassesControlResponse:
    family: int
    data_type: int | None
    kind: str
    work_type: int | None
    p2p_ip: str | None
    media_counts: MediaCounts | None
    raw_payload: bytes


COMMAND_SPECS: dict[str, CommandSpec] = {
    "battery": CommandSpec(
        name="battery",
        command=CMD_BATTERY,
        confirmed=True,
        note="Observed in protocol notes as big-data command 0x42.",
    ),
    "device_info": CommandSpec(
        name="device_info",
        command=CMD_DEVICE_INFO,
        confirmed=True,
        note="Observed in protocol notes as big-data command 0x43.",
    ),
    "classic_bluetooth": CommandSpec(
        name="classic_bluetooth",
        command=CMD_CLASSIC_BLUETOOTH,
        confirmed=True,
        note="Observed in protocol notes as big-data command 0x2E / 46.",
    ),
    "glasses_control": CommandSpec(
        name="glasses_control",
        command=CMD_GLASSES_CONTROL,
        confirmed=True,
        note="Observed in protocol notes as big-data command 0x41.",
    ),
    "heartbeat": CommandSpec(
        name="heartbeat",
        command=CMD_HEARTBEAT,
        confirmed=True,
        note="Observed in protocol notes as big-data command 0x45.",
    ),
}


def get_command_spec(name: str) -> CommandSpec:
    try:
        return COMMAND_SPECS[name]
    except KeyError as exc:
        raise KeyError(f"unknown command spec: {name}") from exc


def unresolved_command_specs() -> tuple[CommandSpec, ...]:
    return tuple(spec for spec in COMMAND_SPECS.values() if not spec.confirmed)


def crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def build_frame(
    command: int,
    payload: bytes = b"",
    *,
    crc_func: CRCFunc = crc16_ccitt_false,
    include_start_in_crc: bool = False,
    crc_byteorder: ByteOrder = "little",
) -> bytes:
    if len(payload) > 0xFFFF:
        raise ValueError("payload exceeds 65535-byte frame limit")
    if not payload:
        crc = 0xFFFF
    else:
        crc = crc_func(payload)
    return BigDataFrame(command=command, payload=payload, crc=crc).to_bytes(
        crc_byteorder=crc_byteorder
    )


def parse_frame(
    data: bytes,
    *,
    validate_crc: bool = False,
    crc_func: CRCFunc = crc16_ccitt_false,
    include_start_in_crc: bool = False,
    crc_byteorder: ByteOrder = "little",
) -> BigDataFrame:
    if len(data) < FRAME_HEADER_SIZE:
        raise ValueError("frame is shorter than the header")
    if data[0] != FRAME_START:
        raise ValueError(f"invalid frame start byte: 0x{data[0]:02X}")
    payload_length = int.from_bytes(data[2:4], "little")
    expected_length = FRAME_HEADER_SIZE + payload_length
    if len(data) != expected_length:
        raise ValueError(
            f"frame length mismatch: expected {expected_length} bytes, got {len(data)}"
        )
    crc = int.from_bytes(data[4:6], crc_byteorder)
    payload = data[6:]
    crc_valid = None
    if validate_crc:
        expected_crc = 0xFFFF if not payload else crc_func(payload)
        crc_valid = crc == expected_crc
    return BigDataFrame(command=data[1], payload=payload, crc=crc, crc_valid=crc_valid)


def build_battery_request() -> bytes:
    return build_frame(COMMAND_SPECS["battery"].command, b"\x00\x00")


def build_device_info_request(command: int = CMD_DEVICE_INFO) -> bytes:
    return build_frame(command, b"\x00\x00")


def build_classic_bluetooth_request(command: int = CMD_CLASSIC_BLUETOOTH) -> bytes:
    return build_frame(command, b"\x00")


def build_glasses_control_request(subcommand: bytes) -> bytes:
    return build_frame(COMMAND_SPECS["glasses_control"].command, subcommand)


def build_transfer_mode_request() -> bytes:
    return build_glasses_control_request(TRANSFER_MODE_SUBCOMMAND)


def build_media_counts_request() -> bytes:
    return build_glasses_control_request(MEDIA_COUNTS_SUBCOMMAND)


def build_reset_p2p_request() -> bytes:
    return build_glasses_control_request(RESET_P2P_SUBCOMMAND)


def build_heartbeat_request(sequence: int = 0x00, keepalive_flag: int = 0x01) -> bytes:
    if not 0 <= sequence <= 0xFF:
        raise ValueError("sequence must fit in one byte")
    if not 0 <= keepalive_flag <= 0xFF:
        raise ValueError("keepalive_flag must fit in one byte")
    return build_frame(COMMAND_SPECS["heartbeat"].command, bytes((sequence, keepalive_flag)))


def parse_battery_response(frame_or_payload: bytes | BigDataFrame) -> BatteryResponse:
    payload = _coerce_payload(frame_or_payload)
    if len(payload) == 2:
        return BatteryResponse(
            status=None,
            battery_percent=payload[0],
            is_charging=bool(payload[1]),
            raw_payload=payload,
        )
    if len(payload) >= 3:
        return BatteryResponse(
            status=payload[0],
            battery_percent=payload[1],
            is_charging=bool(payload[2]),
            raw_payload=payload,
        )
    return BatteryResponse(
        status=None,
        battery_percent=None,
        is_charging=None,
        raw_payload=payload,
    )


def parse_classic_bluetooth_response(
    frame_or_payload: bytes | BigDataFrame,
) -> ClassicBluetoothResponse:
    payload = _coerce_payload(frame_or_payload)
    status: int | None = None
    if len(payload) < 7:
        raise ValueError("classic bluetooth response needs at least six MAC bytes")
    mac_bytes = payload[0:6]
    name_length = payload[6]
    name_bytes = payload[7 : 7 + name_length] if len(payload) >= 7 + name_length else payload[7:]
    device_name = name_bytes.rstrip(b"\x00").decode("utf-8", errors="ignore").strip()
    return ClassicBluetoothResponse(
        status=status,
        mac_address=format_mac_address(mac_bytes),
        device_name=device_name,
        raw_payload=payload,
    )


def parse_glasses_control_response(
    frame_or_payload: bytes | BigDataFrame,
) -> GlassesControlResponse:
    payload = _coerce_payload(frame_or_payload)
    if not payload:
        raise ValueError("glasses control response payload is empty")
    family = payload[0]
    data_type = payload[1] if len(payload) > 1 else None
    body = payload[2:] if len(payload) > 2 else b""
    kind = "unknown"
    work_type: int | None = None
    p2p_ip: str | None = None
    media_counts: MediaCounts | None = None

    if family != GLASSES_CONTROL_FAMILY:
        kind = "non_glasses_control_family"
    elif data_type == GLASSES_CONTROL_DATA_TYPE_WORK_TYPE:
        kind = "work_type"
        work_type = body[0] if body else None
    elif data_type == GLASSES_CONTROL_DATA_TYPE_P2P_IP:
        kind = "p2p_ip"
        p2p_ip = decode_ipv4_value(body)
    elif data_type == GLASSES_CONTROL_DATA_TYPE_MEDIA_COUNTS:
        kind = "media_counts"
        media_counts = parse_media_counts_body(body)
    elif data_type == GLASSES_CONTROL_DATA_TYPE_P2P_ERROR:
        kind = "p2p_error"

    return GlassesControlResponse(
        family=family,
        data_type=data_type,
        kind=kind,
        work_type=work_type,
        p2p_ip=p2p_ip,
        media_counts=media_counts,
        raw_payload=payload,
    )


def parse_media_counts_body(body: bytes) -> MediaCounts:
    if not body:
        return MediaCounts(
            photo_count=None,
            video_count=None,
            extra_counts=(),
            raw_payload=body,
        )
    if len(body) >= 6 and len(body) % 2 == 0:
        values = tuple(int.from_bytes(body[i : i + 2], "little") for i in range(0, len(body), 2))
    else:
        values = tuple(body)
    photo_count = values[0] if values else None
    video_count = values[1] if len(values) > 1 else None
    extra_counts = values[2:] if len(values) > 2 else ()
    return MediaCounts(
        photo_count=photo_count,
        video_count=video_count,
        extra_counts=extra_counts,
        raw_payload=body,
    )


def format_mac_address(raw_mac: bytes) -> str:
    if len(raw_mac) != 6:
        raise ValueError("MAC address must be exactly six bytes")
    return ":".join(f"{byte:02X}" for byte in raw_mac)


def decode_ipv4_value(raw_value: bytes) -> str | None:
    if not raw_value:
        return None
    ascii_value = raw_value.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
    if ascii_value:
        try:
            return str(ipaddress.ip_address(ascii_value))
        except ValueError:
            match = re.search(r"\d+\.\d+\.\d+\.\d+", ascii_value)
            if match:
                return match.group(0)
    if len(raw_value) >= 4:
        dotted_quad = ".".join(str(byte) for byte in raw_value[:4])
        try:
            return str(ipaddress.ip_address(dotted_quad))
        except ValueError:
            return dotted_quad
    return None


def _coerce_payload(frame_or_payload: bytes | BigDataFrame) -> bytes:
    if isinstance(frame_or_payload, BigDataFrame):
        return frame_or_payload.payload
    if frame_or_payload and frame_or_payload[0] == FRAME_START:
        return parse_frame(frame_or_payload).payload
    return bytes(frame_or_payload)


def _is_printable_text(value: str) -> bool:
    return bool(value) and all(character.isprintable() for character in value)
