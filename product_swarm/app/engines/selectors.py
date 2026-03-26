from __future__ import annotations

SEARCH_BOX_SELECTORS = ["input[name='q']", "input[type='search']", "input[name='keyword']"]
SEARCH_RESULT_LINKS = [
    "a[data-testid='result-title-a']",
    ".result__title a[href]",
    ".links_main a[href]",
    "main a[href]",
    ".result a[href]",
    "a[href]",
]

SITE_SELECTORS = {
    "amazon": {
        "search_box": ["#twotabsearchtextbox"],
        "result_links": ["h2 a[href]", ".s-result-item h2 a[href]"],
        "title": ["#productTitle", "title"],
        "price": [".a-price .a-offscreen"],
        "image": ["#landingImage", "meta[property='og:image']"],
        "brand": ["#bylineInfo", "a#bylineInfo"],
    },
    "taobao": {
        "search_box": ["#q", "input[name='q']"],
        "result_links": ["a[href*='item.taobao.com']", "a[href]"],
        "title": ["title", "h1"],
        "price": [".price--Ls68DZ8a", "[class*='price']"],
        "image": ["img", "meta[property='og:image']"],
        "brand": ["title"],
    },
    "jd": {
        "search_box": ["#key", "input[name='keyword']"],
        "result_links": ["a[href*='item.jd.com']", "a[href]"],
        "title": [".sku-name", "title"],
        "price": [".p-price strong", "[class*='price']"],
        "image": ["#spec-img", "meta[property='og:image']"],
        "brand": ["title"],
    },
    "generic": {
        "search_box": SEARCH_BOX_SELECTORS,
        "result_links": SEARCH_RESULT_LINKS,
        "title": ["title", "h1"],
        "price": ["meta[itemprop='price']", "[itemprop='price']"],
        "image": ["meta[property='og:image']"],
        "brand": ["meta[name='brand']", "[itemprop='brand']"],
    },
}


def selectors_for(site: str, key: str) -> list[str]:
    site_mapping = SITE_SELECTORS.get(site, {})
    value = site_mapping.get(key, [])
    if isinstance(value, list) and value:
        return list(value)
    generic_mapping = SITE_SELECTORS.get("generic", {})
    fallback = generic_mapping.get(key, [])
    return list(fallback) if isinstance(fallback, list) else []
