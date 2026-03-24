from __future__ import annotations

import json
import os
import socket
import uuid
from pathlib import Path
from typing import Any
from urllib import error, parse, request

from dotenv import load_dotenv
from marketplace_providers import (
    MarketplaceProvider,
    ProviderMalformedResponseError,
    ProviderTimeoutError,
    clean_text,
    confidence_from_match,
    to_float,
    to_int,
)
from marketplace_types import NormalizedProduct

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

WALMART_BASE_URL = "https://marketplace.walmartapis.com"


class WalmartProvider(MarketplaceProvider):
    provider_name = "walmart"

    def is_configured(self) -> bool:
        return _provider_enabled("ENABLE_WALMART_PROVIDER") and bool(
            os.getenv("WALMART_API_KEY", "").strip()
        )

    def search_product(
        self,
        query: str,
        *,
        brand: str | None = None,
        upc: str | None = None,
        model: str | None = None,
    ) -> list[NormalizedProduct]:
        if not self.is_configured():
            return []
        params: dict[str, str] = {}
        if upc:
            params["upc"] = upc
        elif query:
            params["query"] = query
        elif model:
            params["query"] = model
        response = self._request_json("/v3/items/walmart/search", params=params)
        items = response.get("items")
        if not isinstance(items, list):
            raise ProviderMalformedResponseError("walmart_search_missing_items")
        return [
            _normalize_walmart_item(item, query=query, brand=brand, upc=upc, model=model)
            for item in items
            if isinstance(item, dict)
        ]

    def get_product_details(self, product_id: str) -> NormalizedProduct | None:
        if not self.is_configured():
            return None
        response = self._request_json(f"/v3/items/{parse.quote(product_id)}")
        if not isinstance(response, dict):
            return None
        item = (
            response.get("ItemResponse")
            if isinstance(response.get("ItemResponse"), dict)
            else response
        )
        if not isinstance(item, dict):
            return None
        return _normalize_walmart_item(item, query=product_id)

    def _request_json(self, path: str, *, params: dict[str, str] | None = None) -> dict[str, Any]:
        url = f"{WALMART_BASE_URL}{path}"
        if params:
            url = f"{url}?{parse.urlencode(params)}"
        req = request.Request(
            url,
            headers=_build_headers(),
            method="GET",
        )
        try:
            with request.urlopen(req, timeout=10.0) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            raise ProviderMalformedResponseError(f"walmart_http_{exc.code}") from exc
        except error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise ProviderTimeoutError("walmart_timeout") from exc
            raise ProviderMalformedResponseError("walmart_request_failed") from exc
        except TimeoutError as exc:
            raise ProviderTimeoutError("walmart_timeout") from exc
        if not isinstance(payload, dict):
            raise ProviderMalformedResponseError("walmart_invalid_payload")
        return payload


def _build_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "WM_SEC.ACCESS_TOKEN": os.getenv("WALMART_API_KEY", "").strip(),
        "WM_QOS.CORRELATION_ID": str(uuid.uuid4()),
    }
    consumer_id = os.getenv("WALMART_CONSUMER_ID", "").strip()
    if consumer_id:
        headers["WM_CONSUMER.ID"] = consumer_id
    return headers


def _provider_enabled(env_name: str) -> bool:
    return os.getenv(env_name, "").strip().lower() in {"1", "true", "yes", "on"}


def _normalize_walmart_item(
    item: dict[str, Any],
    *,
    query: str,
    brand: str | None = None,
    upc: str | None = None,
    model: str | None = None,
) -> NormalizedProduct:
    product_id = clean_text(item.get("itemId") or item.get("usItemId") or item.get("sku")) or ""
    title = (
        clean_text(item.get("productName") or item.get("name") or item.get("title")) or product_id
    )
    item_brand = clean_text(item.get("brand") or item.get("brandName"))
    price_info = item.get("price") if isinstance(item.get("price"), dict) else {}
    image_info = item.get("images") if isinstance(item.get("images"), list) else []
    first_image = image_info[0] if image_info and isinstance(image_info[0], dict) else {}
    availability = clean_text(item.get("availabilityStatus") or item.get("publishedStatus"))
    currency = clean_text(price_info.get("currency") or item.get("currency"))
    price = to_float(price_info.get("amount") or item.get("price"))
    rating = to_float(item.get("averageRating") or item.get("customerRating"))
    review_count = to_int(item.get("numberOfReviews") or item.get("reviewCount"))
    model_number = clean_text(item.get("modelNumber") or item.get("model"))
    item_upc = clean_text(item.get("upc") or item.get("gtin"))
    product_url = clean_text(item.get("productUrl") or item.get("canonicalUrl"))
    image_url = clean_text(
        first_image.get("url") or item.get("primaryImageUrl") or item.get("imageUrl")
    )
    confidence = confidence_from_match(
        query=query,
        title=title,
        brand=brand or item_brand,
        model=model or model_number,
        upc=upc or item_upc,
    )
    return NormalizedProduct(
        provider="walmart",
        provider_product_id=product_id,
        title=title,
        brand=item_brand,
        price=price,
        currency=currency,
        image_url=image_url,
        product_url=product_url,
        rating=rating,
        review_count=review_count,
        availability=availability,
        upc=item_upc,
        model=model_number,
        confidence=confidence,
        raw_response=item,
    )
