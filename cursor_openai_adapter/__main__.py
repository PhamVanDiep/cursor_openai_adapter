from __future__ import annotations

import argparse
import getpass
import math
import os

import uvicorn

from .app import Settings, create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve Grok Build behind a local OpenAI-compatible API.")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--timeout", type=float, default=180, help="Maximum seconds per Cursor request.")
    parser.add_argument("--concurrency", type=int, default=2, help="Maximum parallel Cursor runs.")
    parser.add_argument("--prompt-key", action="store_true", help="Read CURSOR_API_KEY from a hidden prompt.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.concurrency <= 0:
        parser.error("--timeout and --concurrency must be positive")

    key = (
        getpass.getpass("Cursor API key: ").strip()
        if args.prompt_key
        else os.getenv("CURSOR_API_KEY", "").strip()
    )
    if not key:
        parser.error("Set CURSOR_API_KEY or start with --prompt-key.")
    models = tuple(
        dict.fromkeys(value.strip() for value in os.getenv("CURSOR_MODELS", "").split(",") if value.strip())
    )
    settings = Settings(
        cursor_key=key,
        adapter_key=os.getenv("ADAPTER_API_KEY") or None,
        models=models,
        timeout=args.timeout,
        concurrency=args.concurrency,
    )
    uvicorn.run(create_app(settings), host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
