from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
import uuid
from collections import Counter
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, aclosing, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.fernet import Fernet
from cursor_sdk.errors import CursorSDKError
from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.routing import APIRoute

from .admin import mount_admin
from .backend import Backend, BackendError, Completion, CursorBackend, Usage
from .protocol import ChatRequest, ProtocolError
from .store import ClientRoute, Store


@dataclass(frozen=True, slots=True)
class Settings:
    cursor_key: str = field(default="", repr=False)
    adapter_key: str | None = field(default=None, repr=False)
    models: tuple[str, ...] = ()
    timeout: float = 180
    concurrency: int = 2
    db_path: str = ":memory:"
    encryption_key: bytes | None = field(default=None, repr=False)
    admin_password: str = field(default="", repr=False)
    secure_cookie: bool = False
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1")
    admin_dist: Path = field(default_factory=lambda: Path(__file__).with_name("admin_dist"))


BackendFactory = Callable[[str], AbstractAsyncContextManager[Backend]]
logger = logging.getLogger(__name__)


class Traffic:
    def __init__(self, maximum: int):
        self.maximum = maximum
        self.active = 0
        self.streams = 0
        self.accounts: Counter[int] = Counter()
        self.clients: Counter[int] = Counter()

    def reserve(self, route: ClientRoute, streamed: bool):
        if (
            self.active >= self.maximum
            or self.accounts[route.account_id] >= route.account_limit
            or self.clients[route.client_id] >= route.client_limit
        ):
            raise ProtocolError("Concurrent request limit reached.", status=429, code="rate_limit_exceeded")
        self.active += 1
        self.streams += int(streamed)
        self.accounts[route.account_id] += 1
        self.clients[route.client_id] += 1

    def release(self, route: ClientRoute, streamed: bool):
        self.active -= 1
        self.streams -= int(streamed)
        self.accounts[route.account_id] -= 1
        self.clients[route.client_id] -= 1


@dataclass(slots=True)
class RequestResult:
    status: int = 499
    usage: Usage | None = None


class TrackedStream(StreamingResponse):
    def __init__(self, source: AsyncGenerator[str], finish: Callable[[], None]):
        super().__init__(
            source,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
        self.source = source
        self.finish = finish

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                await self.source.aclose()
            finally:
                self.finish()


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


def create_app(
    settings: Settings,
    backend: Backend | None = None,
    *,
    backend_factory: BackendFactory | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def check_backend(key: str):
        if backend_factory:
            async with backend_factory(key) as selected:
                yield selected
        elif backend:
            yield backend
        else:
            async with CursorBackend.start(key, settings.timeout) as selected:
                yield selected

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if settings.db_path != ":memory:" and not settings.encryption_key:
            raise RuntimeError("Persistent storage requires an encryption key.")
        cipher_key = settings.encryption_key or Fernet.generate_key()
        with Store.open(settings.db_path, cipher_key) as store:
            store.import_legacy(
                settings.cursor_key, settings.adapter_key, settings.models, settings.concurrency
            )
            application.state.store = store
            application.state.traffic = Traffic(settings.concurrency)
            application.state.check_backend = check_backend
            async with AsyncExitStack() as stack:
                lock = asyncio.Lock()
                bridges: dict[int, CursorBackend] = {}

                @asynccontextmanager
                async def backend_for(route: ClientRoute):
                    if backend is not None or backend_factory is not None:
                        async with check_backend(route.key) as selected:
                            yield selected
                        return
                    async with lock:
                        if route.account_id not in bridges:
                            bridges[route.account_id] = await stack.enter_async_context(
                                CursorBackend.start(route.key, settings.timeout)
                            )
                    yield bridges[route.account_id].with_key(route.key)

                application.state.backend_for = backend_for
                yield

    app = FastAPI(
        title="Cursor OpenAI Adapter",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    class AuthorizedRoute(APIRoute):
        def get_route_handler(self):
            handler = super().get_route_handler()

            async def authorized(request: Request):
                scheme, _, provided = request.headers.get("authorization", "").partition(" ")
                if scheme.lower() != "bearer" or not provided or len(provided) > 2048:
                    raise ProtocolError("Invalid adapter API key.", status=401, code="invalid_api_key")
                request.state.client = app.state.store.authenticate(provided)
                return await handler(request)

            return authorized

    router = APIRouter(route_class=AuthorizedRoute)

    @app.exception_handler(ProtocolError)
    async def handle_protocol_error(_: Request, error: ProtocolError) -> JSONResponse:
        headers = {"Cache-Control": "no-store"}
        if error.code == "invalid_api_key":
            headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse(error.payload(), status_code=error.status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"] if part != "body")
        invalid = ProtocolError(first["msg"], param=location or None)
        return JSONResponse(invalid.payload(), status_code=invalid.status)

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def ready() -> dict[str, str]:
        app.state.store.db.execute("SELECT 1").fetchone()
        return {"status": "ready"}

    async def model_ids(route: ClientRoute) -> list[str]:
        if route.models:
            return list(route.models)
        try:
            async with asyncio.timeout(settings.timeout), app.state.backend_for(route) as selected:
                return await selected.list_models()
        except (CursorSDKError, BackendError, TimeoutError) as exc:
            raise backend_error(exc) from exc

    def model_record(model: str) -> dict[str, str | int]:
        return {"id": model, "object": "model", "created": 0, "owned_by": "cursor"}

    @router.get("/models")
    async def list_models(request: Request):
        return {
            "object": "list",
            "data": [model_record(model) for model in await model_ids(request.state.client)],
        }

    @router.get("/models/{model:path}")
    async def get_model(model: str, request: Request):
        if model not in await model_ids(request.state.client):
            raise ProtocolError("Unknown Cursor model.", status=404, code="model_not_found", param="model")
        return model_record(model)

    async def complete(body: ChatRequest, route: ClientRoute) -> Completion:
        try:
            async with (
                asyncio.timeout(settings.timeout),
                app.state.backend_for(route) as selected,
                selected.run(body.model, body.prompt()) as run,
            ):
                result = await run.finish()
        except (CursorSDKError, BackendError, TimeoutError) as exc:
            raise backend_error(exc) from exc
        if not result.text.strip():
            raise backend_error(BackendError("Cursor returned an empty completion."))
        return Completion(body.format(result.text), result.usage)

    async def buffered_stream(meta: dict, result: Completion, usage: bool) -> AsyncGenerator[str]:
        yield chunk(meta, {"role": "assistant", "content": ""}, with_usage=usage)
        if result.text:
            yield chunk(meta, {"content": result.text}, with_usage=usage)
        for frame in stream_end(meta, result.usage, usage):
            yield frame

    async def live_stream(
        meta: dict,
        body: ChatRequest,
        route: ClientRoute,
        usage: bool,
        outcome: RequestResult,
    ) -> AsyncGenerator[str]:
        try:
            async with (
                asyncio.timeout(settings.timeout),
                app.state.backend_for(route) as selected,
                selected.run(body.model, body.prompt()) as run,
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
            outcome.status = 200
            outcome.usage = result.usage
            for frame in stream_end(meta, result.usage, usage):
                yield frame
        except (CursorSDKError, BackendError, TimeoutError) as exc:
            error = backend_error(exc)
            outcome.status = error.status
            yield event(error.payload())
            yield event("[DONE]")

    @router.post("/chat/completions")
    async def chat(body: ChatRequest, request: Request):
        route = request.state.client
        outcome = RequestResult()
        started = time.monotonic()
        meta = chat_meta(body.model)

        def record():
            try:
                app.state.store.record(route, outcome.status, started, outcome.usage, body.stream)
            except sqlite3.Error:
                logger.error("Could not record request metrics for %s", meta["id"])

        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise ProtocolError(
                "Chat requests require application/json.", status=415, code="unsupported_media_type"
            )
        if route.models and body.model not in route.models:
            outcome.status = 404
            record()
            raise ProtocolError("Unknown Cursor model.", status=404, code="model_not_found", param="model")
        traffic = app.state.traffic
        try:
            traffic.reserve(route, body.stream)
        except ProtocolError as error:
            outcome.status = error.status
            record()
            raise

        def finish():
            traffic.release(route, body.stream)
            record()

        if body.stream and not body.buffered:
            usage = bool(body.stream_options and body.stream_options.include_usage)
            return TrackedStream(live_stream(meta, body, route, usage, outcome), finish)
        defer_finish = False
        try:
            result = await complete(body, route)
            outcome.status = 200
            outcome.usage = result.usage
            if body.stream:
                usage = bool(body.stream_options and body.stream_options.include_usage)
                response = TrackedStream(buffered_stream(meta, result, usage), finish)
                defer_finish = True
                return response
        except ProtocolError as error:
            outcome.status = error.status
            raise
        finally:
            if not defer_finish:
                finish()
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
    if settings.admin_password:
        mount_admin(
            app, settings.admin_password, settings.secure_cookie, settings.admin_dist, settings.timeout
        )
    return app
