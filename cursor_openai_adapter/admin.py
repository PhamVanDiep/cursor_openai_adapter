from __future__ import annotations

import asyncio
import hmac
import secrets
import time
from collections import deque
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .protocol import ProtocolError
from .store import key_hash

COOKIE = "cursor_adapter_admin"
SESSION_SECONDS = 8 * 3600
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Secret = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
Limit = Annotated[int, Field(ge=1, le=1000)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Payload):
    password: Secret


class AccountInput(Payload):
    name: Name
    max_parallel: Limit = 2
    enabled: bool = True
    key: Secret | None = None


class ClientInput(Payload):
    name: Name
    account_id: int
    models: list[Name] = Field(default_factory=list, max_length=250)
    max_parallel: Limit = 1


class KeyInput(Payload):
    expires_in_days: Annotated[int, Field(ge=1, le=365)] | None = None


def mount_admin(app: FastAPI, password: str, secure_cookie: bool, dist: Path, timeout: float) -> None:
    if (dist / "assets").is_dir():
        app.mount("/admin/assets", StaticFiles(directory=dist / "assets"), name="admin-assets")

    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/", include_in_schema=False)
    async def index():
        if not (dist / "index.html").is_file():
            raise ProtocolError("Build the admin console first.", status=503, code="admin_assets_missing")
        return FileResponse(
            dist / "index.html",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline';"
                    " connect-src 'self'; img-src 'self'; font-src 'self'; form-action 'self';"
                    " base-uri 'none'; frame-ancestors 'none'"
                ),
            },
        )

    sessions: dict[str, float] = {}
    failures: dict[str, deque[float]] = {}
    router = APIRouter(prefix="/admin/api", include_in_schema=False)

    async def csrf(request: Request):
        if request.headers.get("x-adapter-admin") != "1":
            raise ProtocolError("Missing admin request header.", status=403, code="admin_csrf")

    async def authenticate(request: Request):
        token = key_hash(request.cookies.get(COOKIE, ""))
        if sessions.get(token, 0) <= time.monotonic():
            sessions.pop(token, None)
            raise ProtocolError("Sign in to continue.", status=401, code="admin_unauthorized")
        return token

    @router.post("/session", dependencies=[Depends(csrf)])
    async def login(body: Login, request: Request, response: Response):
        now = time.monotonic()
        address = request.client.host if request.client else "local"
        for expired in [host for host, attempts in failures.items() if attempts[-1] < now - 60]:
            failures.pop(expired)
        attempts = failures.get(address, deque())
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 12:
            raise ProtocolError("Try signing in again in one minute.", status=429, code="admin_rate_limit")
        if not hmac.compare_digest(body.password.encode(), password.encode()):
            attempts.append(now)
            failures[address] = attempts
            raise ProtocolError("Incorrect admin password.", status=401, code="admin_unauthorized")
        failures.pop(address, None)
        for expired in [key for key, expiry in sessions.items() if expiry <= now]:
            sessions.pop(expired)
        sessions.pop(key_hash(request.cookies.get(COOKIE, "")), None)
        if len(sessions) >= 100:
            sessions.pop(next(iter(sessions)))
        token = secrets.token_urlsafe(32)
        sessions[key_hash(token)] = now + SESSION_SECONDS
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_SECONDS,
            path="/admin/api",
            secure=secure_cookie,
            httponly=True,
            samesite="strict",
        )
        response.headers["Cache-Control"] = "no-store"
        return {"user": "admin"}

    @router.get("/session", dependencies=[Depends(authenticate)])
    async def session(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {"user": "admin"}

    @router.delete("/session", dependencies=[Depends(csrf)])
    async def logout(response: Response, token: str = Depends(authenticate)):
        sessions.pop(token, None)
        response.delete_cookie(
            COOKIE, path="/admin/api", secure=secure_cookie, httponly=True, samesite="strict"
        )
        response.headers["Cache-Control"] = "no-store"
        return {"ok": True}

    management = APIRouter(dependencies=[Depends(authenticate)])
    writes = [Depends(csrf)]

    @management.get("/dashboard")
    async def dashboard(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {
            "overview": {
                **app.state.store.overview(),
                "active": app.state.traffic.active,
                "streams": app.state.traffic.streams,
            },
            "accounts": app.state.store.accounts(),
            "clients": app.state.store.clients(),
            "history": app.state.store.history(),
        }

    async def discover(key: str):
        try:
            async with asyncio.timeout(min(timeout, 25)), app.state.check_backend(key) as backend:
                models = tuple(sorted(set(await backend.list_models())))
                if models and all(model and model.splitlines() == [model] for model in models):
                    return models
        except Exception as exc:
            raise ProtocolError(
                "Could not validate the Cursor key or retrieve models.",
                status=502,
                code="account_check_failed",
            ) from exc
        raise ProtocolError("Cursor returned no usable models.", status=502, code="account_check_failed")

    @management.post("/accounts", status_code=201, dependencies=writes)
    async def create_account(body: AccountInput):
        if not body.key:
            raise ProtocolError("A Cursor API key is required.", status=400, code="missing_cursor_key")
        models = await discover(body.key)
        return {
            "id": app.state.store.save_account(
                None,
                body.name,
                body.max_parallel,
                body.enabled,
                body.key,
                models,
                None,
            )
        }

    @management.put("/accounts/{account_id}", dependencies=writes)
    async def update_account(account_id: int, body: AccountInput):
        revision = app.state.store.account(account_id)["revision"]
        models = await discover(body.key) if body.key else ()
        app.state.store.save_account(
            account_id,
            body.name,
            body.max_parallel,
            body.enabled,
            body.key,
            models,
            revision,
        )
        return {"id": account_id}

    @management.post("/accounts/{account_id}/check", dependencies=writes)
    async def check_account(account_id: int):
        key, revision = app.state.store.account_key(account_id)
        try:
            models = await discover(key)
        except ProtocolError:
            app.state.store.set_check(account_id, revision, "error")
            raise
        app.state.store.set_check(account_id, revision, "ok", models)
        return {"models": models}

    @management.post("/clients", status_code=201, dependencies=writes)
    @management.put("/clients/{client_id}", dependencies=writes)
    async def save_client(body: ClientInput, client_id: int | None = None):
        identifier = app.state.store.save_client(
            client_id,
            body.name,
            body.account_id,
            tuple(dict.fromkeys(body.models)),
            body.max_parallel,
        )
        return {"id": identifier}

    @management.post("/clients/{client_id}/keys", status_code=201, dependencies=writes)
    async def issue_key(client_id: int, body: KeyInput, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {"key": app.state.store.issue_key(client_id, body.expires_in_days)}

    @management.delete("/clients/{client_id}/keys/{key_id}", dependencies=writes)
    async def revoke_key(client_id: int, key_id: int):
        app.state.store.revoke_key(client_id, key_id)
        return {"ok": True}

    router.include_router(management)
    app.include_router(router)
