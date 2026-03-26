from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_project_env() -> None:
    local_env = PROJECT_ROOT / ".env"
    if local_env.exists():
        load_dotenv(local_env)
        return
    discovered = find_dotenv(usecwd=True)
    if discovered:
        load_dotenv(discovered)


_load_project_env()


@dataclass(slots=True)
class ModelPolicy:
    model: str
    fallback_models: tuple[str, ...]
    provider_sort: str


@dataclass(slots=True)
class Settings:
    test_mode: bool = False
    no_network: bool = False
    worker_count: int = 3
    headless: bool = True
    low_resource_mode: bool = True
    nav_timeout_ms: int = 20_000
    search_timeout_ms: int = 30_000
    min_crop_width: int = 80
    min_crop_height: int = 80
    max_crops_per_image: int = 12
    phash_distance_threshold: int = 6
    save_failure_screenshots: bool = True
    save_failure_html: bool = True
    browser_debug_mode: bool = False
    browser_validation_mode: bool = False
    output_dir: Path = Path("./data")
    sqlite_path: Path = Path("./data/jobs.db")
    enable_amazon_engine: bool = True
    enable_china_engine: bool = True
    enable_ocr_engine: bool = True
    enable_generic_web_engine: bool = True
    amazon_region: str = "com"
    taobao_enabled: bool = True
    jd_enabled: bool = True
    ocr_enabled: bool = True
    max_queries_per_crop: int = 8
    max_results_per_engine: int = 4
    max_pages_per_query: int = 3
    retry_count: int = 1
    backtrack_limit: int = 1
    rerank_results_limit: int = 6
    interactive_elements_limit: int = 40
    enable_gatekeeper_vision: bool = False
    enable_openrouter: bool = True
    openrouter_api_key: str = ""
    openrouter_timeout_seconds: int = 60
    openrouter_max_retries: int = 2
    openrouter_retry_backoff_seconds: float = 2.0
    max_llm_calls_per_job: int = 24
    max_llm_calls_per_crop: int = 4
    max_review_calls_per_page: int = 2
    max_code_agent_calls_per_task: int = 3
    max_code_review_calls_per_task: int = 2
    langgraph_enabled: bool = False
    langgraph_interrupt_on_review: bool = True
    langgraph_checkpoint_sqlite_path: Path = Path("./data/langgraph_checkpoints.db")
    orchestrator_policy: ModelPolicy = field(default_factory=lambda: ModelPolicy("openrouter/free", (), "latency"))
    evidence_policy: ModelPolicy = field(default_factory=lambda: ModelPolicy("openrouter/free", (), "latency"))
    query_policy: ModelPolicy = field(default_factory=lambda: ModelPolicy("openrouter/free", (), "latency"))
    fusion_policy: ModelPolicy = field(default_factory=lambda: ModelPolicy("openrouter/free", (), "latency"))
    nav_review_policy: ModelPolicy = field(
        default_factory=lambda: ModelPolicy("mistralai/mistral-small-3.1-24b-instruct:free", ("openrouter/free",), "latency")
    )
    code_patch_policy: ModelPolicy = field(
        default_factory=lambda: ModelPolicy("qwen/qwen3-coder:free", ("openrouter/free",), "throughput")
    )
    code_review_policy: ModelPolicy = field(
        default_factory=lambda: ModelPolicy("qwen/qwen3-coder:free", ("openrouter/free",), "latency")
    )
    general_search_url: str = "https://duckduckgo.com/"
    generic_search_site_hints: tuple[str, ...] = ("amazon.com", "walmart.com", "ebay.com")


def load_settings() -> Settings:
    settings = Settings(
        test_mode=_env_bool("TEST_MODE", False),
        no_network=_env_bool("NO_NETWORK", False),
        worker_count=_env_int("WORKER_COUNT", 3),
        headless=_env_bool("HEADLESS", True),
        low_resource_mode=_env_bool("LOW_RESOURCE_MODE", True),
        nav_timeout_ms=_env_int("NAV_TIMEOUT_MS", 20_000),
        search_timeout_ms=_env_int("SEARCH_TIMEOUT_MS", 30_000),
        min_crop_width=_env_int("MIN_CROP_WIDTH", 80),
        min_crop_height=_env_int("MIN_CROP_HEIGHT", 80),
        max_crops_per_image=_env_int("MAX_CROPS_PER_IMAGE", 12),
        phash_distance_threshold=_env_int("PHASH_DISTANCE_THRESHOLD", 6),
        save_failure_screenshots=_env_bool("SAVE_FAILURE_SCREENSHOTS", True),
        save_failure_html=_env_bool("SAVE_FAILURE_HTML", True),
        browser_debug_mode=_env_bool("BROWSER_DEBUG_MODE", False),
        browser_validation_mode=_env_bool("BROWSER_VALIDATION_MODE", False),
        backtrack_limit=_env_int("BACKTRACK_LIMIT", 1),
        rerank_results_limit=_env_int("RERANK_RESULTS_LIMIT", 6),
        interactive_elements_limit=_env_int("INTERACTIVE_ELEMENTS_LIMIT", 40),
        enable_gatekeeper_vision=_env_bool("ENABLE_GATEKEEPER_VISION", False),
        enable_openrouter=_env_bool("ENABLE_OPENROUTER", True),
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        openrouter_timeout_seconds=_env_int("OPENROUTER_TIMEOUT_SECONDS", 60),
        openrouter_max_retries=_env_int("OPENROUTER_MAX_RETRIES", 2),
        openrouter_retry_backoff_seconds=_env_float("OPENROUTER_RETRY_BACKOFF_SECONDS", 2.0),
        max_llm_calls_per_job=_env_int("MAX_LLM_CALLS_PER_JOB", 24),
        max_llm_calls_per_crop=_env_int("MAX_LLM_CALLS_PER_CROP", 4),
        max_review_calls_per_page=_env_int("MAX_REVIEW_CALLS_PER_PAGE", 2),
        max_code_agent_calls_per_task=_env_int("MAX_CODE_AGENT_CALLS_PER_TASK", 3),
        max_code_review_calls_per_task=_env_int("MAX_CODE_REVIEW_CALLS_PER_TASK", 2),
        langgraph_enabled=_env_bool("LANGGRAPH_ENABLED", False),
        langgraph_interrupt_on_review=_env_bool("LANGGRAPH_INTERRUPT_ON_REVIEW", True),
        langgraph_checkpoint_sqlite_path=Path(os.getenv("LANGGRAPH_CHECKPOINT_SQLITE_PATH", "./data/langgraph_checkpoints.db")).expanduser(),
        output_dir=Path(os.getenv("OUTPUT_DIR", "./data")).expanduser(),
        sqlite_path=Path(os.getenv("SQLITE_PATH", "./data/jobs.db")).expanduser(),
        enable_amazon_engine=_env_bool("ENABLE_AMAZON_ENGINE", True),
        enable_china_engine=_env_bool("ENABLE_CHINA_ENGINE", True),
        enable_ocr_engine=_env_bool("ENABLE_OCR_ENGINE", True),
        enable_generic_web_engine=_env_bool("ENABLE_GENERIC_WEB_ENGINE", True),
        amazon_region=(os.getenv("AMAZON_REGION", "com").strip() or "com"),
        taobao_enabled=_env_bool("TAOBAO_ENABLED", True),
        jd_enabled=_env_bool("JD_ENABLED", True),
        ocr_enabled=_env_bool("OCR_ENABLED", True),
        orchestrator_policy=_model_policy_from_env("ORCHESTRATOR", "openrouter/free", (), "latency"),
        evidence_policy=_model_policy_from_env("EVIDENCE", "openrouter/free", (), "latency"),
        query_policy=_model_policy_from_env("QUERY", "openrouter/free", (), "latency"),
        fusion_policy=_model_policy_from_env("FUSION", "openrouter/free", (), "latency"),
        nav_review_policy=_model_policy_from_env(
            "NAV_REVIEW",
            "mistralai/mistral-small-3.1-24b-instruct:free",
            ("openrouter/free",),
            "latency",
        ),
        code_patch_policy=_model_policy_from_env("CODE_PATCH", "qwen/qwen3-coder:free", ("openrouter/free",), "throughput"),
        code_review_policy=_model_policy_from_env("CODE_REVIEW", "qwen/qwen3-coder:free", ("openrouter/free",), "latency"),
    )
    if settings.low_resource_mode:
        settings.worker_count = min(settings.worker_count, 2)
        settings.max_crops_per_image = min(settings.max_crops_per_image, 8)
        settings.max_pages_per_query = 2
        settings.max_results_per_engine = 3
    if settings.browser_validation_mode:
        settings.browser_debug_mode = True
        settings.worker_count = min(settings.worker_count, 1)
        settings.max_pages_per_query = min(settings.max_pages_per_query, 2)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    settings.langgraph_checkpoint_sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    return settings


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _model_policy_from_env(prefix: str, default_model: str, fallback_models: tuple[str, ...], provider_sort: str) -> ModelPolicy:
    raw_fallback = os.getenv(f"{prefix}_FALLBACK_MODELS", "")
    parsed_fallback = tuple(item.strip() for item in raw_fallback.split(",") if item.strip()) or fallback_models
    resolved_sort = os.getenv(f"{prefix}_PROVIDER_SORT", provider_sort).strip() or provider_sort
    if resolved_sort not in {"latency", "throughput"}:
        resolved_sort = provider_sort
    return ModelPolicy(
        model=os.getenv(f"{prefix}_MODEL", default_model).strip() or default_model,
        fallback_models=parsed_fallback,
        provider_sort=resolved_sort,
    )
