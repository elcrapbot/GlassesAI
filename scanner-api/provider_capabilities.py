from __future__ import annotations

PROVIDER_CAPABILITY_MATRIX: dict[str, dict[str, object]] = {
    "amazon": {
        "status": "real",
        "type": "retailer_api",
        "strengths": ["brand/model lookup", "barcode lookup", "priced offers when configured"],
        "constraints": ["credentials required", "marketplace listings can be noisy"],
    },
    "walmart": {
        "status": "real",
        "type": "marketplace_api",
        "strengths": ["brand/model search", "offer comparison", "priced listings when configured"],
        "constraints": ["credentials required", "marketplace quality varies by seller"],
    },
    "serpapi_google_lens": {
        "status": "real",
        "type": "external_visual_lookup",
        "strengths": ["visual corroboration", "fallback on cluttered scenes"],
        "constraints": ["API key required", "visual-only matches remain advisory"],
    },
    "bing_visual": {
        "status": "real",
        "type": "external_visual_lookup",
        "strengths": ["visual corroboration", "fallback when Lens is unavailable"],
        "constraints": ["API key required", "response quality varies"],
    },
    "local_visual_retrieval": {
        "status": "placeholder",
        "type": "local_visual",
        "strengths": ["reserved only"],
        "constraints": ["disabled by default", "not part of active retrieval strategy"],
    },
}
