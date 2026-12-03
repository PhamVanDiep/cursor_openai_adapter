# Repository Guidelines

## Project Structure

`cursor_openai_adapter/` contains the local FastAPI service for OpenAI-compatible text and JSON requests. `app.py` defines HTTP routes and server-sent events, `protocol.py` handles request and response validation, `backend.py` wraps the Cursor SDK, and `__main__.py` is the Windows-friendly CLI entry point. Keep route behavior consistent across `/v1` and `/api/v1`. Tests live in `tests/`. Dependencies and tooling settings live in `pyproject.toml` and `uv.lock`.

## Development Commands

Use Python 3.12 or newer and run these commands from the repository root.

- `uv sync --locked` installs the locked runtime and development dependencies.
- `uv run --locked --no-env-file python -m cursor_openai_adapter --prompt-key` starts the service at `127.0.0.1:8787` and reads the Cursor key from a hidden prompt.
- `uv run --locked --no-env-file python -m pytest -q` runs the full test suite. Append `tests/test_api.py` to focus on HTTP behavior.
- `uv run --locked --no-env-file ruff check .` runs lint checks.

## Coding Style

Use four-space indentation, `snake_case` for modules and functions, and `PascalCase` for classes. Follow the existing type annotations at the HTTP and SDK boundaries. Ruff targets Python 3.12 with a configured line length of 110 characters.

## Testing

Name pytest modules `test_*.py` and test functions `test_<behavior>`. Use the OpenAI Python client and fake backend in `tests/test_api.py` to verify HTTP responses, streaming, and errors. Use the monkeypatched SDK transport in `tests/test_cursor_backend.py` for SDK lifecycle changes. Keep automated tests independent of live credentials.

## Commits and Pull Requests

Use short, imperative commit subjects. In pull requests, summarize the behavior change, list the checks you ran, and link the issue when available. For API changes, include a sample request and the expected response or error.

## Local Credentials

Supply `CURSOR_API_KEY` through the environment for unattended runs. Use the separate `ADAPTER_API_KEY` to require Bearer authentication on adapter routes. Keep both keys out of source and test fixtures.
