from __future__ import annotations

from marketplace_providers import clean_text


def build_query_plan(
    identifiers: dict[str, object],
    *,
    crop_index: int,
    crop_count: int,
    best_candidate: dict[str, object] | None = None,
    visual_lookup_result: dict[str, object] | None = None,
) -> list[str]:
    upc = clean_text(identifiers.get("upc"))
    brand = clean_text(identifiers.get("brand"))
    model = clean_text(identifiers.get("model"))
    ocr_text = clean_text(identifiers.get("ocr_text"))
    identifier_phrase = clean_text(identifiers.get("identifier_phrase"))
    best_name = clean_text(best_candidate.get("product_name")) if best_candidate else None
    visual_title = (
        clean_text(visual_lookup_result.get("top_match")) if visual_lookup_result else None
    )

    plan: list[str] = []
    seen: set[str] = set()

    def add_query(*parts: str | None) -> None:
        query = merge_query_parts(parts)
        normalized_query = clean_text(query)
        if not normalized_query:
            return
        if len(normalized_query) > 180:
            normalized_query = normalized_query[:180].rstrip()
        normalized = normalized_query.lower()
        if normalized in seen:
            return
        seen.add(normalized)
        plan.append(normalized_query)

    if upc:
        add_query(upc)
    if brand and model:
        add_query(brand, model)
    if model:
        add_query(model)
    if brand and best_name:
        add_query(brand, best_name)
    if identifier_phrase:
        add_query(identifier_phrase)
    if brand and ocr_text:
        add_query(brand, compact_ocr_phrase(ocr_text))
    if best_name:
        add_query(best_name)
    if visual_title:
        add_query(visual_title)
    if ocr_text:
        add_query(compact_ocr_phrase(ocr_text))

    if crop_count > 1 and not upc and plan:
        suffix = f"item {crop_index + 1}"
        plan = [query if query.endswith(suffix) else f"{query} {suffix}" for query in plan]
    return plan


def compact_ocr_phrase(text: str, *, max_tokens: int = 6) -> str:
    tokens = [token for token in text.split() if token]
    return " ".join(tokens[:max_tokens])


def merge_query_parts(parts: tuple[str | None, ...]) -> str:
    merged: list[str] = []
    seen_phrases: set[str] = set()
    for raw_part in parts:
        part = clean_text(raw_part)
        if not part:
            continue
        lowered = part.lower()
        if lowered in seen_phrases:
            continue
        if merged:
            existing = " ".join(merged).lower()
            if lowered in existing:
                continue
            if existing.endswith(lowered):
                continue
            merged_tokens = existing.split()
            part_tokens = lowered.split()
            if merged_tokens and part_tokens and merged_tokens[-1] == part_tokens[0]:
                part = " ".join(part.split()[1:])
                lowered = part.lower()
                if not part:
                    continue
        seen_phrases.add(lowered)
        merged.append(part)
    return " ".join(merged)
