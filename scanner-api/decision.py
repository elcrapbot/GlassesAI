from __future__ import annotations

from typing import Any

DAY_THRESHOLDS = {
    "saturday": 60,
    "sunday": 45,
    "monday": 35,
    "default": 50,
}


async def make_decision(
    candidate: dict[str, object],
    price_results: object,
    identifiers: dict[str, object],
    day: str = "default",
) -> dict[str, object]:
    del price_results, identifiers
    threshold = DAY_THRESHOLDS.get(day.lower(), DAY_THRESHOLDS["default"])
    confidence = _to_float(candidate.get("confidence", 0))
    value = _to_float(candidate.get("estimated_value", 0))
    name = candidate.get("product_name") or "Unknown item"
    if confidence >= 0.85 and value >= threshold:
        return {
            "action": "hit",
            "speech": f"Hit. {int(value)} dollars.",
            "detail": f"Top match: {name}, {int(value)} dollars, high confidence.",
        }
    if confidence >= 0.65 and value >= threshold * 1.3:
        return {
            "action": "possible",
            "speech": "Possible hit.",
            "detail": f"Possible match: {name}, estimated {int(value)} dollars.",
        }
    return {"action": "skip", "speech": None, "detail": None}


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
