from __future__ import annotations

import argparse
import json
import sys

from .providers import ProviderError
from .service import run_query


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Query the LLM bridge")
    parser.add_argument("--prompt", required=True, help="User prompt text")
    parser.add_argument("--image", help="Absolute or relative path to an image file")
    parser.add_argument("--image-url", help="Remote image URL")
    parser.add_argument("--system-prompt", help="Optional system prompt")
    parser.add_argument("--json", action="store_true", help="Emit full JSON result")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = run_query(
            args.prompt,
            image_path=args.image,
            image_url=args.image_url,
            system_prompt=args.system_prompt,
        )
    except ProviderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result.raw, indent=2))
    else:
        print(result.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
