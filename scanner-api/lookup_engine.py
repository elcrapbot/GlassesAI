from __future__ import annotations

from dataclasses import dataclass

from local_cache import get_local_catalog


@dataclass(slots=True)
class PriceResult:
    source_type: str
    source: str
    price: float
    product_name: str
    match_type: str = "unknown"
    confidence: float = 0.0
    page_url: str | None = None
    image_url: str | None = None
    query: str | None = None
    current_price: float | None = None
    regular_price: float | None = None
    sale_price: float | None = None
    price_type: str = "unknown"
    member_only: bool = False
    coupon_required: bool = False
    promo_active: bool | None = None


def build_price_result(
    *,
    source_type: str,
    source: str,
    product_name: str,
    price: object = None,
    current_price: object = None,
    regular_price: object = None,
    sale_price: object = None,
    price_type: str | None = None,
    member_only: bool = False,
    coupon_required: bool = False,
    promo_active: bool | None = None,
    match_type: str = "unknown",
    confidence: float = 0.0,
    page_url: str | None = None,
    image_url: str | None = None,
    query: str | None = None,
) -> PriceResult:
    pricing = normalize_pricing(
        price=price,
        current_price=current_price,
        regular_price=regular_price,
        sale_price=sale_price,
        price_type=price_type,
        member_only=member_only,
        coupon_required=coupon_required,
        promo_active=promo_active,
    )
    return PriceResult(
        source_type=source_type,
        source=source,
        price=pricing["price"],
        product_name=product_name,
        match_type=match_type,
        confidence=confidence,
        page_url=page_url,
        image_url=image_url,
        query=query,
        current_price=pricing["current_price"],
        regular_price=pricing["regular_price"],
        sale_price=pricing["sale_price"],
        price_type=pricing["price_type"],
        member_only=pricing["member_only"],
        coupon_required=pricing["coupon_required"],
        promo_active=pricing["promo_active"],
    )


async def parallel_lookup(identifiers: dict[str, object]) -> list[PriceResult]:
    barcode = _normalize_barcode(identifiers.get("upc"))
    if not barcode:
        return []

    matches: list[PriceResult] = []
    for item in get_local_catalog():
        item_barcode = _normalize_barcode(item.get("barcode"))
        if item_barcode != barcode:
            continue
        matches.append(
            build_price_result(
                source_type="lookup",
                source=str(item.get("source") or "local_catalog"),
                price=_to_float(item.get("price")),
                product_name=str(item.get("product_name") or "Unknown item"),
                match_type=str(item.get("match_type") or "exact_barcode"),
                confidence=_to_confidence(item.get("confidence"), default=1.0),
                price_type="regular",
            )
        )
    return matches


def normalize_pricing(
    *,
    price: object = None,
    current_price: object = None,
    regular_price: object = None,
    sale_price: object = None,
    price_type: str | None = None,
    member_only: bool = False,
    coupon_required: bool = False,
    promo_active: bool | None = None,
) -> dict[str, object]:
    parsed_price = _to_optional_float(price)
    parsed_current = _to_optional_float(current_price)
    parsed_regular = _to_optional_float(regular_price)
    parsed_sale = _to_optional_float(sale_price)
    chosen_type = (price_type or "").strip().lower() or "unknown"

    sale_is_usable = _sale_price_is_usable(
        member_only=member_only,
        coupon_required=coupon_required,
        promo_active=promo_active,
    )

    if parsed_current is not None:
        effective_price = parsed_current
    elif parsed_sale is not None and sale_is_usable:
        effective_price = parsed_sale
        if chosen_type == "unknown":
            chosen_type = "sale"
    elif parsed_regular is not None:
        effective_price = parsed_regular
        if chosen_type in {"unknown", "sale"}:
            chosen_type = "regular"
    else:
        effective_price = parsed_price
        if effective_price is not None and chosen_type == "unknown":
            chosen_type = "regular"

    if parsed_current is None and effective_price is not None:
        parsed_current = effective_price

    if parsed_regular is None and chosen_type == "regular" and effective_price is not None:
        parsed_regular = effective_price

    if parsed_sale is None and chosen_type == "sale" and effective_price is not None:
        parsed_sale = effective_price

    if parsed_sale is not None and not sale_is_usable:
        if member_only:
            chosen_type = "member_only"
        elif coupon_required:
            chosen_type = "coupon_required"

    return {
        "price": effective_price or 0.0,
        "current_price": parsed_current,
        "regular_price": parsed_regular,
        "sale_price": parsed_sale,
        "price_type": chosen_type,
        "member_only": member_only,
        "coupon_required": coupon_required,
        "promo_active": promo_active,
    }


def _sale_price_is_usable(
    *,
    member_only: bool,
    coupon_required: bool,
    promo_active: bool | None,
) -> bool:
    if member_only or coupon_required:
        return False
    if promo_active is False:
        return False
    return True


def _normalize_barcode(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits or None


def _to_float(value: object) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return 0.0
    return 0.0


def _to_optional_float(value: object) -> float | None:
    parsed = _to_float(value)
    if parsed <= 0.0:
        return None
    return parsed


def _to_confidence(value: object, *, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return max(0.0, min(float(value), 1.0))
    if isinstance(value, str):
        text = value.strip().rstrip("%")
        try:
            parsed = float(text)
        except ValueError:
            return default
        if parsed > 1.0:
            parsed /= 100.0
        return max(0.0, min(parsed, 1.0))
    return default
