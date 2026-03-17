# Seven Day Plan

## Goal

Ship a practical first working product for real-world bin-store photos in 7 days.

The product goal is not perfect pricing. The near-term goal is:

- ingest a real cluttered photo
- slice it into plausible product candidates
- identify likely products using image/text cues
- return ranked candidate results without crashing

## Delivery Strategy

Use the three-model split aggressively:

- Codex = primary builder and integrator
- Gemini CLI = research and architectural reviewer
- Qwen = independent audit, chain verification, and bug hunter

## Day 1

- verify Gemini CLI auth on the live shell
- verify Qwen review on the live shell
- baseline the current code with one committed snapshot
- run the current scanner on real bin-store photos and record failures

Exit condition:

- both external review tools are runnable from the host shell
- one real-world failure set is captured

## Day 2

- improve crop generation for cluttered scenes
- add crop ranking for likely retail products
- filter obvious junk regions

Exit condition:

- candidate crops from messy bin photos are visibly better than current contour fallback

## Day 3

- add brand/text-first extraction path
- improve OCR hooks for partial packaging text
- produce multi-candidate identity output rather than single-hit logic

Exit condition:

- one cluttered image returns several plausible product candidates

## Day 4

- add Gemini crop description pass
- for each top crop, request:
  - brand
  - product type
  - visible text
  - packaging cues
- store structured candidate descriptions

Exit condition:

- Gemini can describe the best crops in a way that helps identification

## Day 5

- add image-search adapter seam
- build candidate merge logic:
  - OCR
  - barcode if available
  - Gemini description
  - image-search result

Exit condition:

- one crop can return merged candidate identities with confidence

## Day 6

- run end-to-end on multiple real bin-store photos
- tighten confidence rules
- remove obvious false positives

Exit condition:

- system is usable on a small real photo set without breaking

## Day 7

- harden operator workflow
- finalize review loop
- document what works, what fails, and next risks

Exit condition:

- working demo path from image to ranked candidates

## Immediate Commands On The Live Machine

### Gemini

Run once interactively:

```bash
gemini
```

Complete auth.

Then verify:

```bash
gemini -p "Reply with exactly: GEMINI_OK" --output-format text
```

### Qwen

Verify env and review:

```bash
cd /home/daniel/GlassesAI
source ~/.bashrc
bash .ai/bin/qwen_review.sh
```

### Full review loop

```bash
cd /home/daniel/GlassesAI
bash .ai/bin/ai-status
bash .ai/bin/gemini_review.sh
bash .ai/bin/qwen_review.sh
```

## Priority Engineering Rule

Do not optimize pricing lookup first.

Prioritize:

1. crop quality
2. product-candidate extraction
3. multi-signal identification
4. only then market/value lookup
