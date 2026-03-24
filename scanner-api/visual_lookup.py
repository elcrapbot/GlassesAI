from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
from pathlib import Path
from typing import Any
from urllib import error, parse, request

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

GOOGLE_LENS_ENDPOINT = "https://serpapi.com/search.json"
BING_VISUAL_ENDPOINT = "https://api.bing.microsoft.com/v7.0/images/visualsearch"
REQUEST_TIMEOUT_SECONDS = 10
VISUAL_LOOKUP_CACHE_DIR = Path(__file__).resolve().parent / "data" / "visual_lookup_cache"


def encode_image_to_base64(image_path: str) -> str:
    raw = Path(image_path).read_bytes()
    encoded = base64.b64encode(raw).decode("ascii")
    suffix = Path(image_path).suffix.lower()
    mime_type = "image/png" if suffix == ".png" else "image/jpeg"
    return f"data:{mime_type};base64,{encoded}"


def search_google_lens(image_path: str) -> dict[str, object]:
    api_key = os.getenv("SERPAPI_API_KEY", "").strip()
    if not api_key:
        return _empty_result("google_lens", "missing_serpapi_key")

    cache_key = _build_cache_key("google_lens", image_path)
    cached = _read_cached_result(cache_key)
    if cached is not None:
        return cached

    image_url = os.getenv("VISUAL_LOOKUP_IMAGE_URL", "").strip()
    params: dict[str, str] = {
        "engine": "google_lens",
        "api_key": api_key,
    }
    if image_url:
        params["url"] = image_url
    else:
        try:
            params["image_data"] = encode_image_to_base64(image_path)
        except Exception as exc:
            return _empty_result("google_lens", f"image_encode_failed:{type(exc).__name__}")

    try:
        payload = _request_json(
            f"{GOOGLE_LENS_ENDPOINT}?{parse.urlencode(params)}",
            headers={},
            method="GET",
        )
    except _RateLimitedError:
        return _empty_result("google_lens", "rate_limited")
    except _VisualLookupError as exc:
        return _empty_result("google_lens", exc.reason)

    matches: list[dict[str, object]] = []
    raw_matches = payload.get("visual_matches")
    if isinstance(raw_matches, list):
        for index, item in enumerate(raw_matches, start=1):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            matches.append(
                {
                    "title": title,
                    "link": _optional_str(item.get("link")),
                    "thumbnail": _optional_str(item.get("thumbnail")),
                    "rank": index,
                    "rank_score": _rank_score(index),
                }
            )
    if not matches:
        result = _empty_result("google_lens", "no_matches")
        _write_cached_result(cache_key, result)
        return result
    result = _build_normalized_result("google_lens", matches, "ok")
    _write_cached_result(cache_key, result)
    return result


def search_bing_visual(image_path: str) -> dict[str, object]:
    api_key = os.getenv("BING_VISUAL_KEY", "").strip()
    if not api_key:
        return _empty_result("bing_visual", "missing_bing_visual_key")

    cache_key = _build_cache_key("bing_visual", image_path)
    cached = _read_cached_result(cache_key)
    if cached is not None:
        return cached

    boundary = "codex-visual-lookup-boundary"
    try:
        image_bytes = Path(image_path).read_bytes()
    except Exception as exc:
        return _empty_result("bing_visual", f"image_read_failed:{type(exc).__name__}")

    body = (
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="image"; filename="lookup.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode("utf-8")
        + image_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )

    try:
        payload = _request_json(
            BING_VISUAL_ENDPOINT,
            headers={
                "Ocp-Apim-Subscription-Key": api_key,
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            method="POST",
            data=body,
        )
    except _RateLimitedError:
        return _empty_result("bing_visual", "rate_limited")
    except _VisualLookupError as exc:
        return _empty_result("bing_visual", exc.reason)

    matches: list[dict[str, object]] = []
    tags = payload.get("tags")
    if isinstance(tags, list):
        for tag in tags:
            if not isinstance(tag, dict):
                continue
            actions = tag.get("actions")
            if not isinstance(actions, list):
                continue
            for action in actions:
                if not isinstance(action, dict):
                    continue
                action_type = str(action.get("actionType") or "")
                if action_type not in {"VisualSearch", "ProductVisualSearch"}:
                    continue
                data = action.get("data") or action.get("value")
                if not isinstance(data, list):
                    continue
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("name") or item.get("title") or "").strip()
                    if not title:
                        continue
                    matches.append(
                        {
                            "title": title,
                            "link": _optional_str(
                                item.get("hostPageUrl") or item.get("webSearchUrl")
                            ),
                            "thumbnail": _optional_str(
                                item.get("thumbnailUrl") or item.get("imageUrl")
                            ),
                            "rank": len(matches) + 1,
                            "rank_score": _rank_score(len(matches) + 1),
                        }
                    )
    if not matches:
        result = _empty_result("bing_visual", "no_matches")
        _write_cached_result(cache_key, result)
        return result
    result = _build_normalized_result("bing_visual", matches, "ok")
    _write_cached_result(cache_key, result)
    return result


def run_visual_lookup(image_path: str) -> dict[str, object]:
    google_result = search_google_lens(image_path)
    google_matches = google_result.get("matches")
    google_rank = _to_float(google_result.get("rank_score"))
    if isinstance(google_matches, list) and google_matches and google_rank >= 0.4:
        return google_result

    bing_result = search_bing_visual(image_path)
    bing_matches = bing_result.get("matches")
    bing_rank = _to_float(bing_result.get("rank_score"))
    if isinstance(bing_matches, list) and bing_matches and bing_rank >= 0.4:
        return bing_result

    if isinstance(bing_matches, list) and bing_matches:
        return bing_result
    if isinstance(google_matches, list) and google_matches:
        return google_result
    if str(bing_result.get("reason") or "") not in {"", "no_matches", "missing_bing_visual_key"}:
        return bing_result
    return google_result


class _VisualLookupError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _RateLimitedError(Exception):
    pass


def _request_json(
    url: str,
    *,
    headers: dict[str, str],
    method: str,
    data: bytes | None = None,
) -> dict[str, Any]:
    req = request.Request(url, headers=headers, method=method, data=data)
    try:
        with request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except error.HTTPError as exc:
        if exc.code == 429:
            raise _RateLimitedError() from exc
        raise _VisualLookupError(f"http_{exc.code}") from exc
    except error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, socket.timeout):
            raise _VisualLookupError("timeout") from exc
        raise _VisualLookupError("request_failed") from exc
    except TimeoutError as exc:
        raise _VisualLookupError("timeout") from exc
    except Exception as exc:
        raise _VisualLookupError(f"request_failed:{type(exc).__name__}") from exc

    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise _VisualLookupError("invalid_json_response") from exc
    if not isinstance(payload, dict):
        raise _VisualLookupError("invalid_response_shape")
    return payload


def _build_normalized_result(
    source: str,
    matches: list[dict[str, object]],
    reason: str,
) -> dict[str, object]:
    top_match = matches[0]["title"] if matches else None
    rank_score = _to_float(matches[0].get("rank_score")) if matches else 0.0
    validation = "pass" if rank_score >= 0.4 else "fail"
    decision = "visual_match_found" if validation == "pass" else "visual_lookup_failed"
    return {
        "source": source,
        "matches": matches,
        "top_match": top_match,
        "confidence": rank_score,
        "rank_score": rank_score,
        "validation": validation,
        "decision": decision,
        "reason": reason,
    }


def _empty_result(source: str, reason: str) -> dict[str, object]:
    return {
        "source": source,
        "matches": [],
        "top_match": None,
        "confidence": 0.0,
        "rank_score": 0.0,
        "validation": "fail",
        "decision": "visual_lookup_failed",
        "reason": reason,
    }


def _optional_str(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def _rank_score(rank: int) -> float:
    if rank == 1:
        return 0.85
    if rank == 2:
        return 0.70
    if rank == 3:
        return 0.55
    return 0.40


def _to_float(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _build_cache_key(source: str, image_path: str) -> str:
    path = Path(image_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return f"{source}_{digest}"


def _cache_path(cache_key: str) -> Path:
    return VISUAL_LOOKUP_CACHE_DIR / f"{cache_key}.json"


def _read_cached_result(cache_key: str) -> dict[str, object] | None:
    path = _cache_path(cache_key)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if isinstance(payload, dict):
        payload["cache_hit"] = True
        return payload
    return None


def _write_cached_result(cache_key: str, result: dict[str, object]) -> None:
    VISUAL_LOOKUP_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    payload = dict(result)
    payload["cache_hit"] = False
    _cache_path(cache_key).write_text(json.dumps(payload, indent=2), encoding="utf-8")
