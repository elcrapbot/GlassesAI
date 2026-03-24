from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib import error, request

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


@dataclass(frozen=True)
class AmazonLegacyCredentials:
    access_key: str
    secret_key: str
    partner_tag: str
    region: str
    host: str


class AmazonProvider(MarketplaceProvider):
    provider_name = "amazon"

    def __init__(self) -> None:
        self._legacy = _build_legacy_adapter()

    def is_configured(self) -> bool:
        return _provider_enabled("ENABLE_AMAZON_PROVIDER") and self._legacy is not None

    def search_product(
        self,
        query: str,
        *,
        brand: str | None = None,
        upc: str | None = None,
        model: str | None = None,
    ) -> list[NormalizedProduct]:
        if self._legacy is None:
            return []
        return self._legacy.search_product(query, brand=brand, upc=upc, model=model)

    def get_product_details(self, product_id: str) -> NormalizedProduct | None:
        if self._legacy is None:
            return None
        return self._legacy.get_product_details(product_id)


class _AmazonLegacyPaapiAdapter:
    def __init__(self, credentials: AmazonLegacyCredentials) -> None:
        self._credentials = credentials

    def search_product(
        self,
        query: str,
        *,
        brand: str | None = None,
        upc: str | None = None,
        model: str | None = None,
    ) -> list[NormalizedProduct]:
        keywords = " ".join(part for part in [upc, brand, model, query] if clean_text(part))
        payload = {
            "Keywords": keywords[:160],
            "PartnerTag": self._credentials.partner_tag,
            "PartnerType": "Associates",
            "Marketplace": _amazon_marketplace(self._credentials.host),
            "SearchIndex": "All",
            "ItemCount": 5,
            "Resources": _resources(),
        }
        response = self._request("SearchItems", payload)
        items = response.get("SearchResult", {}).get("Items")
        if not isinstance(items, list):
            raise ProviderMalformedResponseError("amazon_search_missing_items")
        return [
            _normalize_amazon_item(item, query=query, brand=brand, upc=upc, model=model)
            for item in items
            if isinstance(item, dict)
        ]

    def get_product_details(self, product_id: str) -> NormalizedProduct | None:
        payload = {
            "ItemIds": [product_id],
            "PartnerTag": self._credentials.partner_tag,
            "PartnerType": "Associates",
            "Marketplace": _amazon_marketplace(self._credentials.host),
            "Resources": _resources(),
        }
        response = self._request("GetItems", payload)
        items = response.get("ItemsResult", {}).get("Items")
        if not isinstance(items, list) or not items:
            return None
        item = items[0]
        if not isinstance(item, dict):
            return None
        return _normalize_amazon_item(item, query=clean_text(product_id) or product_id)

    def _request(self, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        path = f"/paapi5/{operation.lower()}"
        target = f"com.amazon.paapi5.v1.ProductAdvertisingAPIv1.{operation}"
        canonical_headers = (
            "content-encoding:amz-1.0\n"
            "content-type:application/json; charset=utf-8\n"
            f"host:{self._credentials.host}\n"
            f"x-amz-date:{amz_date}\n"
            f"x-amz-target:{target}\n"
        )
        signed_headers = "content-encoding;content-type;host;x-amz-date;x-amz-target"
        payload_hash = hashlib.sha256(body).hexdigest()
        canonical_request = "\n".join(
            [
                "POST",
                path,
                "",
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        credential_scope = (
            f"{date_stamp}/{self._credentials.region}/ProductAdvertisingAPI/aws4_request"
        )
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signing_key = _get_signature_key(
            self._credentials.secret_key,
            date_stamp,
            self._credentials.region,
            "ProductAdvertisingAPI",
        )
        signature = hmac.new(
            signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        authorization = (
            "AWS4-HMAC-SHA256 "
            f"Credential={self._credentials.access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, "
            f"Signature={signature}"
        )
        req = request.Request(
            f"https://{self._credentials.host}{path}",
            data=body,
            method="POST",
            headers={
                "content-encoding": "amz-1.0",
                "content-type": "application/json; charset=utf-8",
                "host": self._credentials.host,
                "x-amz-date": amz_date,
                "x-amz-target": target,
                "Authorization": authorization,
            },
        )
        try:
            with request.urlopen(req, timeout=10.0) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            raise ProviderMalformedResponseError(f"amazon_http_{exc.code}") from exc
        except error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise ProviderTimeoutError("amazon_timeout") from exc
            raise ProviderMalformedResponseError("amazon_request_failed") from exc
        except TimeoutError as exc:
            raise ProviderTimeoutError("amazon_timeout") from exc
        if not isinstance(payload, dict):
            raise ProviderMalformedResponseError("amazon_invalid_payload")
        return payload


def _build_legacy_adapter() -> _AmazonLegacyPaapiAdapter | None:
    access_key = os.getenv("AMAZON_ACCESS_KEY", "").strip()
    secret_key = os.getenv("AMAZON_SECRET_KEY", "").strip()
    partner_tag = os.getenv("AMAZON_PARTNER_TAG", "").strip()
    region = os.getenv("AMAZON_REGION", "us-east-1").strip() or "us-east-1"
    host = os.getenv("AMAZON_HOST", "webservices.amazon.com").strip() or "webservices.amazon.com"
    if not access_key or not secret_key or not partner_tag:
        return None
    return _AmazonLegacyPaapiAdapter(
        AmazonLegacyCredentials(
            access_key=access_key,
            secret_key=secret_key,
            partner_tag=partner_tag,
            region=region,
            host=host,
        )
    )


def _provider_enabled(env_name: str) -> bool:
    return os.getenv(env_name, "").strip().lower() in {"1", "true", "yes", "on"}


def _normalize_amazon_item(
    item: dict[str, Any],
    *,
    query: str,
    brand: str | None = None,
    upc: str | None = None,
    model: str | None = None,
) -> NormalizedProduct:
    asin = clean_text(item.get("ASIN")) or ""
    detail_page_url = clean_text(item.get("DetailPageURL"))
    item_info = item.get("ItemInfo") if isinstance(item.get("ItemInfo"), dict) else {}
    title = (
        clean_text(
            ((item_info.get("Title") or {}) if isinstance(item_info, dict) else {}).get(
                "DisplayValue"
            )
        )
        or asin
    )
    byline = item_info.get("ByLineInfo") if isinstance(item_info, dict) else {}
    item_brand = clean_text(
        ((byline.get("Brand") or {}) if isinstance(byline, dict) else {}).get("DisplayValue")
    )
    model_number = clean_text(
        ((item_info.get("ManufactureInfo") or {}) if isinstance(item_info, dict) else {}).get(
            "Model"
        )
    )
    images = item.get("Images") if isinstance(item.get("Images"), dict) else {}
    primary = images.get("Primary") if isinstance(images, dict) else {}
    large = primary.get("Large") if isinstance(primary, dict) else {}
    image_url = clean_text(large.get("URL"))
    offers = item.get("OffersV2") if isinstance(item.get("OffersV2"), dict) else item.get("Offers")
    listing = _first_listing(offers)
    price = to_float(
        ((listing.get("Price") or {}) if isinstance(listing, dict) else {}).get("Amount")
    )
    currency = clean_text(
        ((listing.get("Price") or {}) if isinstance(listing, dict) else {}).get("Currency")
    )
    availability = clean_text(
        ((listing.get("Availability") or {}) if isinstance(listing, dict) else {}).get("Message")
    )
    customer_reviews = (
        item.get("CustomerReviews") if isinstance(item.get("CustomerReviews"), dict) else {}
    )
    rating = (
        to_float((customer_reviews.get("StarRating") or {}).get("Value"))
        if isinstance(customer_reviews, dict)
        else None
    )
    review_count = (
        to_int(customer_reviews.get("Count")) if isinstance(customer_reviews, dict) else None
    )
    confidence = confidence_from_match(
        query=query, title=title, brand=brand or item_brand, model=model or model_number, upc=upc
    )
    return NormalizedProduct(
        provider="amazon",
        provider_product_id=asin,
        title=title,
        brand=item_brand,
        price=price,
        currency=currency,
        image_url=image_url,
        product_url=detail_page_url,
        rating=rating,
        review_count=review_count,
        availability=availability,
        upc=upc,
        model=model_number,
        confidence=confidence,
        raw_response=item,
    )


def _first_listing(offers: object) -> dict[str, Any]:
    if not isinstance(offers, dict):
        return {}
    listings = offers.get("Listings")
    if isinstance(listings, list) and listings and isinstance(listings[0], dict):
        return listings[0]
    return {}


def _resources() -> list[str]:
    return [
        "Images.Primary.Large",
        "ItemInfo.ByLineInfo",
        "ItemInfo.ManufactureInfo",
        "ItemInfo.Title",
        "OffersV2.Listings.Availability.Message",
        "OffersV2.Listings.Price",
    ]


def _amazon_marketplace(host: str) -> str:
    return (
        "www.amazon.com"
        if host.endswith(".com")
        else f"https://{host.replace('webservices.', 'www.')}"
    )


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _get_signature_key(key: str, date_stamp: str, region_name: str, service_name: str) -> bytes:
    k_date = _sign(("AWS4" + key).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region_name)
    k_service = _sign(k_region, service_name)
    return _sign(k_service, "aws4_request")
