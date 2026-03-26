from pathlib import Path

from app.config import Settings
from app.engines.browser_use import SearchResultReranker, classify_page_state
from app.engines.navigation_utils import goto_with_retries, select_navigation_targets
from app.engines.selectors import selectors_for
from app.logging_utils import JsonLogger


def test_classify_page_state_detects_blocked_page() -> None:
    status, reason = classify_page_state(
        title="Robot Check",
        url="https://example.invalid/sorry?captcha=1",
        interactive_count=1,
        body_text="Please verify you are a human.",
    )
    assert status == "blocked"
    assert reason == "authorization_or_bot_gate"


def test_classify_page_state_detects_empty_results() -> None:
    status, reason = classify_page_state(
        title="Search Results",
        url="https://example.invalid/search",
        interactive_count=0,
        body_text="No results found for your query.",
    )
    assert status == "dead_end"
    assert reason == "no_results_page"


def test_select_navigation_targets_dedupes_and_skips_attempted() -> None:
    settings = Settings()
    attempted = {"https://b.example/item".lower()}
    urls = [
        "https://a.example/item/1",
        "https://b.example/item",
        "https://a.example/item/1",
        "https://amazon.com/dp/123",
    ]
    selected = select_navigation_targets(query="kettle", urls=urls, settings=settings, attempted_urls=attempted)
    assert "https://b.example/item" not in selected
    assert len(selected) <= settings.max_pages_per_query
    assert len(selected) == len(set(item.lower() for item in selected))


def test_reranker_prefers_product_like_urls() -> None:
    reranker = SearchResultReranker()
    ranked = reranker.rerank(
        query="kettle",
        urls=["https://example.com/about", "https://amazon.com/dp/123", "https://walmart.com/product/abc"],
        site_hints=("amazon.com", "walmart.com", "ebay.com"),
        limit=3,
    )
    assert ranked[0] in {"https://amazon.com/dp/123", "https://walmart.com/product/abc"}


def test_selectors_for_returns_copy() -> None:
    selectors = selectors_for("amazon", "title")
    selectors.append("mutated")
    assert "mutated" not in selectors_for("amazon", "title")


def test_selectors_for_falls_back_to_generic_when_missing() -> None:
    assert selectors_for("amazon", "search_box")
    assert selectors_for("unknown-site", "title") == selectors_for("generic", "title")


def test_goto_with_retries_logs_retry_and_success(tmp_path: Path) -> None:
    logger = JsonLogger(tmp_path / "job.jsonl")

    class FakePage:
        def __init__(self) -> None:
            self.calls = 0

        async def goto(self, url: str, wait_until: str, timeout: int) -> None:
            del url, wait_until, timeout
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("slow")

    result = __import__("asyncio").run(
        goto_with_retries(
            page=FakePage(),
            url="https://example.invalid/item",
            timeout_ms=1000,
            retries=1,
            logger=logger,
            crop_id="crop-1",
            engine="generic_web_engine",
            query="kettle",
            phase="detail",
        )
    )
    assert result is True
    logged = (tmp_path / "job.jsonl").read_text(encoding="utf-8")
    assert "navigation_retry" in logged
    assert '"outcome": "loaded"' in logged
