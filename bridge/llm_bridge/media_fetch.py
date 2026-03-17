from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast
from urllib.parse import quote

MEDIA_CONFIG_PATH = "/files/media.config"
MEDIA_FILE_PREFIX = "/files/"
IMAGE_EXTENSIONS = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".avi", ".m4v", ".mkv", ".mov", ".mp4", ".webm"}


@dataclass(frozen=True)
class MediaConfigEntry:
    filename: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class MediaCandidate:
    entry: MediaConfigEntry
    index: int
    media_kind: str
    extension: str
    timestamp: datetime | None
    sequence: int | None

    @property
    def filename(self) -> str:
        return self.entry.filename


@dataclass(frozen=True)
class MediaSelection:
    candidate: MediaCandidate
    reason: str

    @property
    def entry(self) -> MediaConfigEntry:
        return self.candidate.entry

    @property
    def filename(self) -> str:
        return self.candidate.filename


def normalize_media_host(host_or_base_url: str) -> str:
    value = host_or_base_url.strip().rstrip("/")
    if not value:
        raise ValueError("host_or_base_url must be non-empty")
    if value.startswith(("http://", "https://")):
        return value
    return f"http://{value}"


def media_config_url(host_or_base_url: str) -> str:
    return normalize_media_host(host_or_base_url) + MEDIA_CONFIG_PATH


def media_file_url(host_or_base_url: str, filename: str) -> str:
    safe_name = sanitize_media_filename(filename)
    return normalize_media_host(host_or_base_url) + MEDIA_FILE_PREFIX + quote(safe_name)


def fetch_media_config(host_or_base_url: str, *, timeout: float = 10.0) -> str:
    with urllib.request.urlopen(media_config_url(host_or_base_url), timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def parse_media_config(document: str) -> list[MediaConfigEntry]:
    stripped = document.strip()
    if not stripped:
        return []
    if stripped[0] in "[{":
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None
        else:
            return _parse_json_config(parsed)

    entries: list[MediaConfigEntry] = []
    for line in document.splitlines():
        candidate = line.strip()
        if not candidate or candidate.startswith("#"):
            continue
        parts = tuple(
            part.strip()
            for part in candidate.replace("\t", ",").split(",")
            if part.strip()
        )
        filename = _select_filename(parts)
        if filename:
            entries.append(MediaConfigEntry(filename=filename, fields=parts))
    return entries


def list_media_candidates(entries: list[MediaConfigEntry]) -> list[MediaCandidate]:
    return [_build_candidate(entry, index) for index, entry in enumerate(entries)]


def list_image_candidates(entries: list[MediaConfigEntry]) -> list[MediaCandidate]:
    return [
        candidate
        for candidate in list_media_candidates(entries)
        if candidate.media_kind == "image"
    ]


def select_newest_image_candidate(entries: list[MediaConfigEntry]) -> MediaSelection:
    image_candidates = list_image_candidates(entries)
    if not image_candidates:
        raise LookupError("media.config does not contain any image candidates")
    selected = max(image_candidates, key=_candidate_sort_key)
    reason_parts = []
    if selected.timestamp is not None:
        reason_parts.append(f"timestamp={selected.timestamp.isoformat()}")
    if selected.sequence is not None:
        reason_parts.append(f"sequence={selected.sequence}")
    if not reason_parts:
        reason_parts.append("fallback=config_order")
    return MediaSelection(
        candidate=selected,
        reason="selected newest image candidate via " + ", ".join(reason_parts),
    )


def download_media_file(
    host_or_base_url: str,
    filename: str,
    *,
    destination: str | Path | None = None,
    timeout: float = 30.0,
) -> bytes | Path:
    url = media_file_url(host_or_base_url, filename)
    with urllib.request.urlopen(url, timeout=timeout) as response:
        content = response.read()
    if destination is None:
        return content
    target = _resolve_download_path(destination, filename)
    return _atomic_write_bytes(target, content)


def download_selected_media(
    host_or_base_url: str,
    selection: MediaSelection,
    *,
    destination: str | Path,
    timeout: float = 30.0,
) -> Path:
    result = download_media_file(
        host_or_base_url,
        selection.filename,
        destination=destination,
        timeout=timeout,
    )
    if not isinstance(result, Path):
        raise TypeError("download_selected_media expected a filesystem destination")
    return result


def sanitize_media_filename(filename: str) -> str:
    path = Path(filename)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("filename must stay within the remote /files namespace")
    cleaned = path.name.strip()
    if not cleaned:
        raise ValueError("filename must be non-empty")
    return cleaned


def _parse_json_config(parsed: object) -> list[MediaConfigEntry]:
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list):
        return []
    entries: list[MediaConfigEntry] = []
    for item in parsed:
        if isinstance(item, dict):
            name = item.get("filename") or item.get("name") or item.get("path")
            if isinstance(name, str) and name.strip():
                fields = tuple(f"{key}={value}" for key, value in item.items())
                entries.append(
                    MediaConfigEntry(
                        filename=sanitize_media_filename(name),
                        fields=fields,
                    )
                )
        elif isinstance(item, str) and item.strip():
            entries.append(
                MediaConfigEntry(
                    filename=sanitize_media_filename(item),
                    fields=(item.strip(),),
                )
            )
    return entries


def _select_filename(parts: tuple[str, ...]) -> str | None:
    for part in parts:
        if "/" in part:
            segment = part.rsplit("/", 1)[-1]
        else:
            segment = part
        if "." not in segment:
            continue
        try:
            return sanitize_media_filename(segment)
        except ValueError:
            continue
    return None


def _build_candidate(entry: MediaConfigEntry, index: int) -> MediaCandidate:
    extension = Path(entry.filename).suffix.lower()
    media_kind = _classify_media_kind(entry, extension)
    timestamp = _extract_timestamp(entry)
    sequence = _extract_sequence(entry.filename)
    return MediaCandidate(
        entry=entry,
        index=index,
        media_kind=media_kind,
        extension=extension,
        timestamp=timestamp,
        sequence=sequence,
    )


def _classify_media_kind(entry: MediaConfigEntry, extension: str) -> str:
    if extension in IMAGE_EXTENSIONS:
        return "image"
    if extension in VIDEO_EXTENSIONS:
        return "video"
    merged = " ".join(entry.fields).lower()
    if "image" in merged or "photo" in merged:
        return "image"
    if "video" in merged:
        return "video"
    return "unknown"


def _extract_timestamp(entry: MediaConfigEntry) -> datetime | None:
    values = (entry.filename,) + entry.fields
    for value in values:
        timestamp = _parse_timestamp_value(value)
        if timestamp is not None:
            return timestamp
    return None


def _parse_timestamp_value(value: str) -> datetime | None:
    match = re.search(
        r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})[Tt _-]?(\d{2})[:._-]?(\d{2})[:._-]?(\d{2})",
        value,
    )
    if match:
        groups = cast(tuple[str, str, str, str, str, str], match.groups())
        return _build_datetime(groups)
    match = re.search(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})", value)
    if match:
        short_groups = cast(tuple[str, str, str], match.groups())
        return _build_datetime(
            (short_groups[0], short_groups[1], short_groups[2], "00", "00", "00")
        )
    return None


def _build_datetime(parts: tuple[str, str, str, str, str, str]) -> datetime | None:
    try:
        year, month, day, hour, minute, second = (int(part) for part in parts)
        return datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None


def _extract_sequence(filename: str) -> int | None:
    match = re.search(r"(\d+)(?!.*\d)", Path(filename).stem)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _candidate_sort_key(candidate: MediaCandidate) -> tuple[float, int, int]:
    timestamp_score = (
        candidate.timestamp.timestamp()
        if candidate.timestamp is not None
        else float("-inf")
    )
    sequence_score = candidate.sequence if candidate.sequence is not None else -1
    return (timestamp_score, sequence_score, candidate.index)


def _resolve_download_path(destination: str | Path, filename: str) -> Path:
    target = Path(destination).expanduser()
    safe_name = sanitize_media_filename(filename)
    if target.exists() and target.is_dir():
        return _dedupe_path(target / safe_name)
    if target.suffix == "":
        target.mkdir(parents=True, exist_ok=True)
        return _dedupe_path(target / safe_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    return _dedupe_path(target)


def _dedupe_path(path: Path) -> Path:
    if not path.exists():
        return path
    counter = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def _atomic_write_bytes(target: Path, content: bytes) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.stem}_",
        suffix=target.suffix,
        dir=str(target.parent),
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.replace(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return target
