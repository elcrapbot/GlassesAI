# IMG_3801 Retrieval Blocker

## Original Funnel Failure

Before retrieval-funnel instrumentation, the run looked like:

- search pages loaded
- no parser outcomes
- no detail-page evidence
- final result mostly OCR-only

That made it unclear whether the loss was:
- bad queries
- bad search selectors
- parser weakness
- or site blocking

## What The New Funnel Showed

Real run artifacts:

- [run07 final result](/home/daniel/GlassesAI/product_swarm/data/IMG_3801-6a0d8ea09b-run07/final_result.json)
- [run08 retrieval funnel](/home/daniel/GlassesAI/product_swarm/data/IMG_3801-6a0d8ea09b-run08/retrieval_funnel_summary.json)
- [run08 browser validation](/home/daniel/GlassesAI/product_swarm/data/IMG_3801-6a0d8ea09b-run08/browser_validation_summary.json)
- [run08 log](/home/daniel/GlassesAI/product_swarm/data/IMG_3801-6a0d8ea09b-run08/logs/job.jsonl)

Key findings:

- `amazon_engine`
  - search pages loaded
  - `raw_result_links_found = 0`
  - no candidate pages loaded
  - no parser attempts

- `china_engine`
  - search pages loaded
  - `raw_result_links_found = 0`
  - no candidate pages loaded
  - no parser attempts

- `generic_web_engine`
  - did load search pages
  - initially harvested search-engine shell links, not product links
  - detail loads reached DuckDuckGo internal pages, not retailer/product pages

## Hard External Evidence

Out-of-sandbox fetch evidence:

- Amazon search returned HTTP `503` with automated-access language:
  - `To discuss automated access to Amazon data please contact...`
  - this is not product-result markup

- DuckDuckGo HTML returned an anomaly challenge page:
  - `Unfortunately, bots use DuckDuckGo too.`
  - this is not normal search-result markup

- Taobao direct fetch timed out from this environment during probing

## Conclusion

The remaining blocker for `IMG_3801.JPG` is now sharply evidenced:

1. browser lifecycle is working
2. query generation is no longer the primary ambiguity
3. candidate loss is dominated by public-site search blocking / challenge pages / non-result markup

Repo-side parsing is no longer the first-order issue for this image.

## Safe Next Step

If retrieval quality work continues, the next highest-value move is:

- add alternative public search surfaces that are less challenge-heavy from this environment
- or add human-reviewed/search-artifact capture for blocked pages

Do not spend the next cycle pretending Amazon/Taobao/DDG result parsing is the main issue until a search page with real result markup is available.
