from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from app.models import Candidate
from app.utils.text import extract_brand_guess, extract_model_fragments

PRICE_RE = re.compile(r"[$€£]\s?\d[\d,.]*")


def normalize_candidate(
    *,
    engine: str,
    source: str,
    crop_id: str,
    query: str,
    title: str | None,
    url: str | None,
    image_url: str | None,
    price: str | None,
    brand: str | None,
    model: str | None,
    raw_confidence: float,
    raw: dict[str, object],
) -> Candidate:
    title_text = (title or "").strip() or source
    parsed_brand = brand or extract_brand_guess(title_text)
    parsed_model = model or _first_model(title_text)
    parsed_price = price or _first_price(title_text) or _first_price(str(raw))
    return Candidate(
        engine=engine,
        source=source,
        crop_id=crop_id,
        query=query,
        title=title_text,
        url=url,
        image_url=image_url,
        price=parsed_price,
        brand=parsed_brand,
        model=parsed_model,
        raw_confidence=round(raw_confidence, 3),
        signals={
            "ocr_overlap": 0.0,
            "model_overlap": 0.0,
            "brand_match": 0.0,
            "image_similarity": 0.0,
            "cross_engine_support": 0.0,
            "url_quality": 0.0,
            "browser_support": 0.0,
            "token_support": 0.0,
        },
        raw=raw,
    )


def domain_for_url(url: str | None) -> str:
    if not url:
        return "unknown"
    parsed = urlparse(url)
    return parsed.netloc.lower()


async def first_text(page: Any, selectors: list[str]) -> str | None:
    """Return the first non-empty text match for a selector list."""
    for selector in selectors:
        locator = page.locator(selector)
        if await locator.count():
            value = (await locator.first.inner_text()).strip()
            if value:
                return value
    return None


async def first_attr(page: Any, selectors: list[str], attr: str) -> str | None:
    """Return the first non-empty attribute value for a selector list."""
    for selector in selectors:
        locator = page.locator(selector)
        if await locator.count():
            value = await locator.first.get_attribute(attr)
            if value:
                return value
    return None


def _first_price(text: str) -> str | None:
    match = PRICE_RE.search(text)
    return match.group(0) if match else None


def _first_model(text: str) -> str | None:
    fragments = extract_model_fragments(text)
    return fragments[0] if fragments else None


def normalize_result_url(href: str | None, *, base_url: str | None = None) -> str | None:
    if not href:
        return None
    candidate = href.strip()
    if not candidate:
        return None
    if base_url:
        candidate = urljoin(base_url, candidate)
    parsed = urlparse(candidate)
    if parsed.netloc.endswith("duckduckgo.com"):
        qs = parse_qs(parsed.query)
        uddg = qs.get("uddg")
        if uddg:
            return unquote(uddg[0])
    if candidate.startswith("http://") or candidate.startswith("https://"):
        return candidate
    return None


def is_product_like_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path.lower()
    if "amazon." in host:
        return "/dp/" in path or "/gp/product/" in path
    if "jd.com" in host:
        return "item.jd.com" in host or "/item/" in path
    if "taobao.com" in host or "tmall.com" in host:
        return "item.taobao.com" in host or "detail.tmall.com" in host or "/item/" in path
    return any(token in path for token in ("/product/", "/products/", "/item/", "/dp/"))
