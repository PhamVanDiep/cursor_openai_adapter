from __future__ import annotations

import asyncio
import hmac
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass, field

from cursor_sdk.errors import CursorSDKError
from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from .backend import Backend, BackendError, Completion, CursorBackend, Usage
from .protocol import ChatRequest, ProtocolError


@dataclass(frozen=True, slots=True)
class Settings:
    cursor_key: str = field(repr=False)
    adapter_key: str | None = field(default=None, repr=False)
    models: tuple[str, ...] = ()
    timeout: float = 180
    concurrency: int = 2


def backend_error(error: Exception) -> ProtocolError:
    if isinstance(error, ProtocolError):
        return error
    if isinstance(error, TimeoutError):
        return ProtocolError("Cursor request timed out.", status=504, code="upstream_timeout")
    if isinstance(error, BackendError):
        return ProtocolError(str(error), status=502, code="upstream_error")
    if isinstance(error, CursorSDKError):
        match error.status_code:
            case 401 | 403:
                return ProtocolError(
                    "Cursor rejected the configured key or its permissions.",
                    status=502,
                    code="upstream_authentication_error",
                )
            case 404:
                return ProtocolError(
                    "Cursor could not find the requested resource.", status=404, code="model_not_found"
                )
            case 429:
                return ProtocolError("Cursor rate limit reached.", status=429, code="rate_limit_exceeded")
            case 408 | 504:
                return ProtocolError("Cursor request timed out.", status=504, code="upstream_timeout")
    return ProtocolError("The Cursor SDK request failed.", status=502, code="upstream_error")


def event(payload: dict | str) -> str:
    data = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return f"data: {data}\n\n"


def chat_meta(model: str) -> dict:
    return {"id": "chatcmpl-" + uuid.uuid4().hex, "created": int(time.time()), "model": model}


def chunk(meta: dict, delta: dict, finish: str | None = None, *, with_usage: bool = False) -> str:
    payload = {
        **meta,
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish, "logprobs": None}],
    }
    if with_usage:
        payload["usage"] = None
    return event(payload)


def stream_end(meta: dict, usage: Usage | None, include_usage: bool) -> list[str]:
    frames = [chunk(meta, {}, "stop", with_usage=include_usage)]
    if include_usage and usage is not None:
        frames.append(
            event({**meta, "object": "chat.completion.chunk", "choices": [], "usage": usage.as_openai()})
        )
    frames.append(event("[DONE]"))
    return frames


def create_app(settings: Settings, backend: Backend | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.slots = asyncio.Semaphore(settings.concurrency)
        if backend is not None:
            application.state.backend = backend
            yield
        else:
            async with CursorBackend.start(settings.cursor_key, settings.timeout) as cursor:
                application.state.backend = cursor
                yield

    app = FastAPI(title="Cursor OpenAI Adapter", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    router = APIRouter()

    @app.exception_handler(ProtocolError)
    async def handle_protocol_error(_: Request, error: ProtocolError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
        return JSONResponse(error.payload(), status_code=error.status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"] if part != "body")
        invalid = ProtocolError(first["msg"], param=location or None)
        return JSONResponse(invalid.payload(), status_code=invalid.status)

    def authorize(request: Request) -> None:
        if settings.adapter_key is None:
            return
        scheme, _, provided = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(
            provided.encode("utf-8"), settings.adapter_key.encode("utf-8")
        ):
            raise ProtocolError("Invalid adapter API key.", status=401, code="invalid_api_key")

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    async def model_ids() -> list[str]:
        if settings.models:
            return list(settings.models)
        try:
            async with asyncio.timeout(settings.timeout):
                return await app.state.backend.list_models()
        except (CursorSDKError, BackendError, TimeoutError) as exc:
            raise backend_error(exc) from exc

    def model_record(model: str) -> dict[str, str | int]:
        return {"id": model, "object": "model", "created": 0, "owned_by": "cursor"}

    @router.get("/models")
    async def list_models(request: Request):
        authorize(request)
        return {"object": "list", "data": [model_record(model) for model in await model_ids()]}

    @router.get("/models/{model:path}")
    async def get_model(model: str, request: Request):
        authorize(request)
        if model not in await model_ids():
            raise ProtocolError("Unknown Cursor model.", status=404, code="model_not_found", param="model")
        return model_record(model)

    async def complete(body: ChatRequest) -> Completion:
        try:
            async with (
                asyncio.timeout(settings.timeout),
                app.state.slots,
                app.state.backend.run(body.model, body.prompt()) as run,
            ):
                result = await run.finish()
        except (CursorSDKError, BackendError, TimeoutError) as exc:
            raise backend_error(exc) from exc
        if not result.text.strip():
            raise backend_error(BackendError("Cursor returned an empty completion."))
        return Completion(body.format(result.text), result.usage)

    async def buffered_stream(meta: dict, result: Completion, usage: bool) -> AsyncIterator[str]:
        yield chunk(meta, {"role": "assistant", "content": ""}, with_usage=usage)
        if result.text:
            yield chunk(meta, {"content": result.text}, with_usage=usage)
        for frame in stream_end(meta, result.usage, usage):
            yield frame

    async def live_stream(meta: dict, body: ChatRequest, usage: bool) -> AsyncIterator[str]:
        try:
            async with (
                asyncio.timeout(settings.timeout),
                app.state.slots,
                app.state.backend.run(body.model, body.prompt()) as run,
            ):
                yield chunk(meta, {"role": "assistant", "content": ""}, with_usage=usage)
                streamed = []
                async with aclosing(run.iter_text()) as tokens:
                    async for token in tokens:
                        if token:
                            streamed.append(token)
                            yield chunk(meta, {"content": token}, with_usage=usage)
                result = await run.finish()
                prefix = "".join(streamed)
                if result.text.startswith(prefix):
                    tail = result.text[len(prefix) :]
                    if tail:
                        yield chunk(meta, {"content": tail}, with_usage=usage)
                if not prefix.strip() and not result.text.strip():
                    raise BackendError("Cursor returned an empty completion.")
            for frame in stream_end(meta, result.usage, usage):
                yield frame
        except (CursorSDKError, BackendError, TimeoutError) as exc:
            yield event(backend_error(exc).payload())
            yield event("[DONE]")

    @router.post("/chat/completions")
    async def chat(body: ChatRequest, request: Request):
        authorize(request)
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise ProtocolError(
                "Chat requests require application/json.", status=415, code="unsupported_media_type"
            )
        if settings.models and body.model not in settings.models:
            raise ProtocolError("Unknown Cursor model.", status=404, code="model_not_found", param="model")
        meta = chat_meta(body.model)
        if body.stream:
            usage = bool(body.stream_options and body.stream_options.include_usage)
            source = (
                buffered_stream(meta, await complete(body), usage)
                if body.buffered
                else live_stream(meta, body, usage)
            )
            return StreamingResponse(
                source,
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        result = await complete(body)
        payload = {
            **meta,
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": result.text},
                    "finish_reason": "stop",
                    "logprobs": None,
                }
            ],
        }
        if result.usage is not None:
            payload["usage"] = result.usage.as_openai()
        return payload

    app.include_router(router, prefix="/v1")
    app.include_router(router, prefix="/api/v1", include_in_schema=False)
    return app
