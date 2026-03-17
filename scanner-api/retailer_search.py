from __future__ import annotations

import asyncio
import json
import os
from urllib.parse import urlencode
from urllib.request import urlopen

from lookup_engine import PriceResult, build_price_result

GOOGLE_CUSTOM_SEARCH_URL = "https://customsearch.googleapis.com/customsearch/v1"
RETAILER_SITES: tuple[tuple[str, str], ...] = (
    ("amazon", "amazon.com"),
    ("walmart", "walmart.com"),
    ("costco", "costco.com"),
)
DEFAULT_RESULTS_PER_SITE = 3


async def search_crop_matches(
    identifiers: dict[str, object],
    *,
    crop_index: int,
    crop_count: int,
) -> list[PriceResult]:
    api_key = os.environ.get("GOOGLE_CUSTOM_SEARCH_KEY")
    search_engine_id = os.environ.get("GOOGLE_CUSTOM_SEARCH_CX")
    if not api_key or not search_engine_id:
        return []

    query = build_crop_query(identifiers, crop_index=crop_index, crop_count=crop_count)
    if not query:
        return []

    tasks = [
        _search_site(
            api_key,
            search_engine_id,
            retailer=retailer,
            site=site,
            query=query,
        )
        for retailer, site in RETAILER_SITES
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    flattened: list[PriceResult] = []
    for result in results:
        if isinstance(result, Exception):
            continue
        flattened.extend(result)
    return flattened


def build_crop_query(
    identifiers: dict[str, object],
    *,
    crop_index: int,
    crop_count: int,
) -> str | None:
    upc = _clean_token(identifiers.get("upc"))
    brand = _clean_token(identifiers.get("brand"))
    model = _clean_token(identifiers.get("model"))
    ocr_text = _clean_ocr_text(identifiers.get("ocr_text"))

    parts: list[str] = []
    if upc:
        parts.append(upc)
    if brand:
        parts.append(brand)
    if model:
        parts.append(model)
    if ocr_text:
        parts.append(ocr_text)

    if not parts:
        return None

    query = " ".join(parts)
    if crop_count > 1:
        query = f"{query} item {crop_index + 1}"
    return query[:180]


async def _search_site(
    api_key: str,
    search_engine_id: str,
    *,
    retailer: str,
    site: str,
    query: str,
) -> list[PriceResult]:
    return await asyncio.to_thread(
        _search_site_sync,
        api_key,
        search_engine_id,
        retailer,
        site,
        query,
    )


def _search_site_sync(
    api_key: str,
    search_engine_id: str,
    retailer: str,
    site: str,
    query: str,
) -> list[PriceResult]:
    params = urlencode(
        {
            "key": api_key,
            "cx": search_engine_id,
            "q": query,
            "searchType": "image",
            "siteSearch": site,
            "num": DEFAULT_RESULTS_PER_SITE,
            "safe": "active",
        }
    )
    request_url = f"{GOOGLE_CUSTOM_SEARCH_URL}?{params}"

    try:
        with urlopen(request_url, timeout=10.0) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return []

    items = payload.get("items")
    if not isinstance(items, list):
        return []

    results: list[PriceResult] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        image = item.get("image")
        page_url = None
        image_url = None
        if isinstance(image, dict):
            page_url = _clean_token(image.get("contextLink"))
        image_url = _clean_token(item.get("link"))
        page_url = page_url or image_url
        title = _clean_token(item.get("title"))
        if not page_url or not title:
            continue
        confidence = _estimate_confidence(query=query, title=title)
        results.append(
            build_price_result(
                source_type="retailer_search",
                source=retailer,
                product_name=title,
                page_url=page_url,
                image_url=image_url,
                query=query,
                match_type="google_image_search",
                confidence=confidence,
            )
        )
    return results


def _clean_token(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).strip().split())
    return text or None


def _clean_ocr_text(value: object, *, max_words: int = 8) -> str | None:
    text = _clean_token(value)
    if not text:
        return None
    filtered_words = [
        word
        for word in text.split()
        if any(ch.isalnum() for ch in word)
    ]
    if not filtered_words:
        return None
    return " ".join(filtered_words[:max_words])


def _estimate_confidence(*, query: str, title: str) -> float:
    query_tokens = set(_tokenize(query))
    title_tokens = set(_tokenize(title))
    if not query_tokens or not title_tokens:
        return 0.0

    overlap = query_tokens.intersection(title_tokens)
    union = query_tokens.union(title_tokens)
    jaccard_similarity = len(overlap) / len(union)

    digit_overlap = sum(token.isdigit() for token in overlap)
    score = 0.15 + (0.65 * jaccard_similarity)
    if digit_overlap:
        score += 0.1

    return max(0.0, min(round(score, 3), 1.0))


def _tokenize(text: str) -> list[str]:
    tokens = []
    for raw in text.lower().split():
        cleaned = "".join(ch for ch in raw if ch.isalnum())
        if cleaned:
            tokens.append(cleaned)
    return tokens
