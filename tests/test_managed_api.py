import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet, InvalidToken
from fastapi.testclient import TestClient

from cursor_openai_adapter import store
from cursor_openai_adapter.app import Settings, create_app
from cursor_openai_adapter.backend import Completion
from tests.serve_e2e import ADMIN_PASSWORD, BASE_KEY, OTHER_KEY, ROTATED_KEY, FakeCursor, fake_backend

ADMIN_HEADERS = {"X-Adapter-Admin": "1"}
API = "/admin/api"
CHAT = {"model": "alpha", "messages": [{"role": "user", "content": "private prompt"}]}


def transport(settings=None, factory=fake_backend):
    return TestClient(
        create_app(settings or Settings(admin_password=ADMIN_PASSWORD), backend_factory=factory),
        base_url="http://127.0.0.1",
    )


def login(client):
    result = client.post(API + "/session", headers=ADMIN_HEADERS, json={"password": ADMIN_PASSWORD})
    assert result.status_code == 200
    return result


def create_account(client, name, key, *, limit=2):
    result = client.post(
        API + "/accounts",
        headers=ADMIN_HEADERS,
        json={
            "name": name,
            "key": key,
            "max_parallel": limit,
        },
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


def create_client(client, name, account, *, models=(), limit=1, expiry=None):
    result = client.post(
        API + "/clients",
        headers=ADMIN_HEADERS,
        json={
            "name": name,
            "account_id": account,
            "models": models,
            "max_parallel": limit,
        },
    )
    assert result.status_code == 201, result.text
    identifier = result.json()["id"]
    result = client.post(
        API + f"/clients/{identifier}/keys",
        headers=ADMIN_HEADERS,
        json={
            "expires_in_days": expiry,
        },
    )
    assert result.status_code == 201, result.text
    assert result.headers["Cache-Control"] == "no-store"
    secret = result.json()["key"]
    return identifier, {"Authorization": f"Bearer {secret}"}


@pytest.mark.parametrize("prefix", ["/v1", "/api/v1"])
def test_unconfigured_service_rejects_anonymous_clients_before_payload_validation(prefix):
    with TestClient(create_app(Settings(cursor_key="")), base_url="http://127.0.0.1") as client:
        response = client.post(f"{prefix}/chat/completions", content="not JSON")
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json()["error"]["code"] == "invalid_api_key"
        assert client.get(f"{prefix}/models").status_code == 401


def test_admin_requires_session_and_csrf_header():
    with transport() as client:
        assert client.get(API + "/dashboard", headers={"Authorization": "Bearer admin"}).status_code == 401
        assert client.post(API + "/session", json={"password": ADMIN_PASSWORD}).status_code == 403
        cookie = login(client).headers["Set-Cookie"]
        assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/admin/api" in cookie
        assert client.post(API + "/accounts", json={"name": "Dev", "key": BASE_KEY}).status_code == 403
        assert client.get(API + "/dashboard").status_code == 200
        assert client.get("/v1/models").status_code == 401
        assert client.delete(API + "/session", headers=ADMIN_HEADERS).status_code == 200
        assert client.get(API + "/dashboard").status_code == 401


def test_routes_clients_to_their_own_account_and_supports_reassignment():
    with transport() as client:
        login(client)
        dev = create_account(client, "Dev", BASE_KEY)
        prod = create_account(client, "Prod", OTHER_KEY)
        agent, dev_headers = create_client(client, "Builder", dev, models=["alpha"])
        _, prod_headers = create_client(client, "Deployer", prod)
        assert [m["id"] for m in client.get("/v1/models", headers=dev_headers).json()["data"]] == ["alpha"]
        assert [m["id"] for m in client.get("/api/v1/models", headers=prod_headers).json()["data"]] == [
            "omega"
        ]
        assert client.post("/v1/chat/completions", headers=prod_headers, json=CHAT).status_code == 404
        completion = client.post("/v1/chat/completions", headers=dev_headers, json=CHAT)
        assert completion.json()["choices"][0]["message"]["content"] == "Response from Dev"
        bad_switch = client.put(
            API + f"/clients/{agent}",
            headers=ADMIN_HEADERS,
            json={
                "name": "Builder",
                "account_id": prod,
                "models": ["alpha"],
            },
        )
        assert bad_switch.status_code == 400
        switch = client.put(
            API + f"/clients/{agent}",
            headers=ADMIN_HEADERS,
            json={
                "name": "Builder",
                "account_id": prod,
                "models": ["omega"],
            },
        )
        assert switch.status_code == 200
        assert (
            client.put(
                API + f"/accounts/{prod}",
                headers=ADMIN_HEADERS,
                json={
                    "name": "Prod",
                    "enabled": False,
                },
            ).status_code
            == 200
        )
        for headers in (dev_headers, prod_headers):
            response = client.get("/v1/models", headers=headers)
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "account_disabled"
        dashboard = client.get(API + "/dashboard").json()
        assert dashboard["overview"]["requests"] == 2
        assert dashboard["overview"]["errors"] == 1
        assert dashboard["overview"]["tokens"] == 8


@pytest.fixture
def database_path():
    with TemporaryDirectory(prefix="cursor-adapter-test-") as directory:
        yield Path(directory) / "adapter.db"


def test_persists_encrypted_credentials_and_revocation_across_restarts(database_path):
    database = database_path
    encryption_key = Fernet.generate_key()
    settings = Settings(
        admin_password=ADMIN_PASSWORD,
        db_path=str(database),
        encryption_key=encryption_key,
        cursor_key=BASE_KEY,
        adapter_key="test-legacy-adapter-key",
        models=("alpha",),
    )
    with transport(settings) as client:
        login(client)
        account = client.get(API + "/dashboard").json()["accounts"][0]["id"]
        agent, headers = create_client(client, "CI", account)
        dashboard = client.get(API + "/dashboard")
        assert BASE_KEY not in dashboard.text
        assert "test-legacy-adapter-key" not in dashboard.text
        assert headers["Authorization"].split()[1] not in dashboard.text
        legacy = dashboard.json()["clients"][0]
        assert (
            client.delete(
                API + f"/clients/{legacy['id']}/keys/{legacy['keys'][0]['id']}", headers=ADMIN_HEADERS
            ).status_code
            == 200
        )

    raw = database.read_bytes()
    assert BASE_KEY.encode() not in raw
    assert headers["Authorization"].split()[1].encode() not in raw
    assert b"test-legacy-adapter-key" not in raw

    with transport(settings) as client:
        legacy_headers = {"Authorization": "Bearer test-legacy-adapter-key"}
        assert client.get("/v1/models", headers=legacy_headers).status_code == 401
        assert client.get("/v1/models", headers=headers).status_code == 200
        login(client)
        saved = client.get(API + "/dashboard").json()
        assert any(item["id"] == agent and item["name"] == "CI" for item in saved["clients"])
        assert any(event["action"] == "key.revoked" for event in saved["history"])

    with (
        pytest.raises(InvalidToken),
        transport(Settings(db_path=str(database), encryption_key=Fernet.generate_key())),
    ):
        pytest.fail("A database must reject the wrong encryption key.")


def test_key_expiry_does_not_invalidate_the_client_or_other_keys(monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(store, "time", SimpleNamespace(time=lambda: now))
    with transport() as client:
        login(client)
        account = create_account(client, "Dev", BASE_KEY)
        agent, first = create_client(client, "Agent", account, expiry=1)
        permanent = client.post(API + f"/clients/{agent}/keys", headers=ADMIN_HEADERS, json={}).json()["key"]
        assert client.get("/v1/models", headers=first).status_code == 200
        now += 86400
        assert client.get("/v1/models", headers=first).status_code == 401
        assert client.get("/v1/models", headers={"Authorization": "Bearer " + permanent}).status_code == 200


def test_inflight_stream_uses_original_key_and_account_limit_during_rotation():
    entered = Event()
    release = Event()

    class BlockedRun:
        async def iter_text(self):
            entered.set()
            await asyncio.to_thread(release.wait, 10)
            yield "Original"

        async def finish(self):
            return Completion("Original")

    class BlockingBackend(FakeCursor):
        @asynccontextmanager
        async def run(self, model, prompt):
            if self.key == BASE_KEY:
                yield BlockedRun()
            else:
                async with super().run(model, prompt) as run:
                    yield run

    @asynccontextmanager
    async def factory(key):
        yield BlockingBackend(key)

    with transport(factory=factory) as client, ThreadPoolExecutor(max_workers=1) as executor:
        login(client)
        account = create_account(client, "Dev", BASE_KEY, limit=1)
        _, first = create_client(client, "First", account)
        _, second = create_client(client, "Second", account)
        streaming = {**CHAT, "stream": True}
        initial = executor.submit(client.post, "/v1/chat/completions", headers=first, json=streaming)
        try:
            assert entered.wait(8)
            assert client.get(API + "/dashboard").json()["overview"]["streams"] == 1
            update = client.put(
                API + f"/accounts/{account}",
                headers=ADMIN_HEADERS,
                json={
                    "name": "Dev",
                    "key": ROTATED_KEY,
                    "max_parallel": 1,
                },
            )
            assert update.status_code == 200
            assert client.post("/api/v1/chat/completions", headers=second, json=streaming).status_code == 429
        finally:
            release.set()
        assert "Original" in initial.result(timeout=8).text
        assert client.get(API + "/dashboard").json()["overview"]["streams"] == 0
        result = client.post("/api/v1/chat/completions", headers=second, json=CHAT)
        assert result.json()["choices"][0]["message"]["content"] == "Response from Rotated"
