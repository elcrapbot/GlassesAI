from __future__ import annotations

import json
from pathlib import Path

from app.config import Settings
from app.engines.generic_web_engine import _is_search_engine_url
from app.engines.parser_utils import is_product_like_url, normalize_result_url
from app.models import CropEvidence
from app.query_builder import build_queries
from app.retrieval_funnel import build_retrieval_funnel_summary
from app.utils.text import clean_ocr_text, extract_keywords, product_type_hint


def test_clean_ocr_text_preserves_product_terms() -> None:
    raw = "ACNE CONTROL acne 6 ody, ash og salicyhe sort re ream"
    cleaned = clean_ocr_text(raw)
    assert "ACNE" in cleaned
    assert "CONTROL" in cleaned
    assert "salicyhe" in cleaned
    assert "ream" in cleaned


def test_query_builder_prefers_clean_keywords_for_noisy_ocr(tmp_path: Path) -> None:
    settings = Settings(output_dir=tmp_path, sqlite_path=tmp_path / "jobs.db")
    evidence = CropEvidence(
        crop_id="crop_001",
        ocr_text=clean_ocr_text("ACNE CONTROL acne 6 ody, ash og salicyhe sort re ream"),
        ocr_confidence=0.47,
        model_fragments=[],
        brand_guess="Acne",
        visual_caption="Acne blue tall package",
        colors=["blue"],
        category_hint="acne treatment",
        phash="abc",
        notes=[],
    )
    queries = build_queries(evidence, settings)
    payloads = [query.query for query in queries]
    assert any("ACNE CONTROL" in query for query in payloads)
    assert any("acne treatment" in query.lower() or "salicylic" in query.lower() or "salicyhe" in query.lower() for query in payloads)


def test_normalize_result_url_decodes_duckduckgo_redirect() -> None:
    href = "/l/?uddg=https%3A%2F%2Fexample.com%2Fproduct"
    assert normalize_result_url(href, base_url="https://duckduckgo.com/?q=test") == "https://example.com/product"


def test_is_product_like_url_filters_amazon_nav_urls() -> None:
    assert is_product_like_url("https://www.amazon.com/dp/B000TEST12")
    assert is_product_like_url("https://www.amazon.com/gp/product/B000TEST12")
    assert not is_product_like_url("https://www.amazon.com/gp/cart/view.html?ref_=nav_cart")
    assert not is_product_like_url("https://www.amazon.com/gp/css/order-history?ref_=nav_orders_first")


def test_generic_search_engine_url_filter_rejects_shell_pages() -> None:
    assert _is_search_engine_url("https://duckduckgo.com/", current_host="html.duckduckgo.com") is True
    assert _is_search_engine_url("https://html.duckduckgo.com/html/", current_host="html.duckduckgo.com") is True
    assert _is_search_engine_url("https://example.com/product", current_host="html.duckduckgo.com") is False


def test_retrieval_funnel_summary_aggregates_search_dropoff(tmp_path: Path) -> None:
    job_dir = tmp_path / "job"
    logs_dir = job_dir / "logs"
    logs_dir.mkdir(parents=True)
    (logs_dir / "job.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"event": "crop_ready", "crop_id": "crop_001", "query_count": 4}),
                json.dumps({"event": "engine_start", "crop_id": "crop_001", "engine": "generic_web_engine"}),
                json.dumps({"event": "page_load_outcome", "crop_id": "crop_001", "engine": "generic_web_engine", "phase": "search", "outcome": "loaded"}),
                json.dumps(
                    {
                        "event": "result_links_harvested",
                        "crop_id": "crop_001",
                        "engine": "generic_web_engine",
                        "query": "acne control wash",
                        "phase": "search",
                        "raw_result_links_found": 3,
                        "links_kept_after_rerank": 2,
                        "raw_result_links_preview": ["https://example.com/a"],
                        "kept_links_preview": ["https://example.com/a"],
                    }
                ),
                json.dumps({"event": "parser_outcome", "crop_id": "crop_001", "engine": "generic_web_engine", "outcome": "failure", "reason": "parser_no_title"}),
                json.dumps({"event": "engine_ok", "crop_id": "crop_001", "engine": "generic_web_engine", "candidate_count": 0}),
                json.dumps({"event": "crop_end", "crop_id": "crop_001", "candidate_count": 0}),
            ]
        ),
        encoding="utf-8",
    )
    summary = build_retrieval_funnel_summary(job_dir)
    engine = summary["crops"]["crop_001"]["engines"]["generic_web_engine"]
    assert summary["crops"]["crop_001"]["queries_generated"] == 4
    assert engine["search_pages_loaded"] == 1
    assert engine["raw_result_links_found"] == 3
    assert engine["links_kept_after_rerank"] == 2
    assert engine["parser_failures"] == 1


def test_keyword_and_product_type_hints_are_stable() -> None:
    text = clean_ocr_text("ACNE control body wash salicyhe")
    assert "acne" in extract_keywords(text)
    assert product_type_hint(text) in {"body wash", "salicylic treatment", "acne treatment"}
