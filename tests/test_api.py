from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi.testclient import TestClient
from openai import OpenAI

from cursor_openai_adapter.app import Settings, create_app
from cursor_openai_adapter.backend import BackendError, Completion, Usage


class FakeRun:
    def __init__(self, parts: tuple[str, ...], *, fail: bool = False):
        self.parts = parts
        self.fail = fail

    async def iter_text(self) -> AsyncIterator[str]:
        for part in self.parts:
            yield part

    async def finish(self) -> Completion:
        if self.fail:
            raise BackendError("Cursor did not finish the completion.")
        return Completion("".join(self.parts), Usage(12, 3, 15))


class FakeBackend:
    def __init__(self, *parts: str, fail: bool = False):
        self.parts = parts or ("Xin ", "chào")
        self.fail = fail
        self.requests = []

    async def list_models(self) -> list[str]:
        return ["composer-2.5", "grok-4.7"]

    @asynccontextmanager
    async def run(self, model: str, prompt: str):
        self.requests.append((model, prompt))
        yield FakeRun(self.parts, fail=self.fail)


def make_client(backend: FakeBackend, *, adapter_key: str | None = None, **kwargs) -> TestClient:
    settings = Settings(cursor_key="Dev_Only_Cursor_Key", adapter_key=adapter_key or "test-client-key", **kwargs)
    headers = {} if adapter_key else {"Authorization": "Bearer test-client-key"}
    return TestClient(create_app(settings, backend), base_url="http://127.0.0.1", headers=headers)


MESSAGES = [{"role": "user", "content": "Chào bằng tiếng Việt"}]


def test_openai_client_models_and_completion():
    backend = FakeBackend()
    with make_client(backend, adapter_key="Dev_Only_Adapter_Key") as transport:
        sdk = OpenAI(
            base_url="http://127.0.0.1/api/v1",
            api_key="Dev_Only_Adapter_Key",
            http_client=transport,
            max_retries=0,
        )
        assert [model.id for model in sdk.models.list().data] == ["composer-2.5", "grok-4.7"]
        assert sdk.models.retrieve("grok-4.7").owned_by == "cursor"
        response = sdk.chat.completions.create(
            model="grok-4.7",
            messages=[{"role": "system", "content": "Hãy trả lời ngắn."}, *MESSAGES],
        )
        assert response.model == "grok-4.7"
        assert response.choices[0].message.content == "Xin chào"
        assert response.usage.total_tokens == 15
    assert backend.requests[0][0] == "grok-4.7"
    assert '"role": "system"' in backend.requests[0][1]


def test_openai_client_streaming_and_usage():
    with make_client(FakeBackend()) as transport:
        sdk = OpenAI(base_url="http://127.0.0.1/v1", api_key="test-client-key", http_client=transport, max_retries=0)
        frames = list(
            sdk.chat.completions.create(
                model="composer-2.5",
                messages=MESSAGES,
                stream=True,
                stream_options={"include_usage": True},
            )
        )
    assert frames[0].choices[0].delta.role == "assistant"
    assert [frame.choices[0].delta.content for frame in frames[1:3]] == ["Xin ", "chào"]
    assert frames[3].choices[0].finish_reason == "stop"
    assert frames[4].choices == []
    assert frames[4].usage.total_tokens == 15
    assert len({frame.id for frame in frames}) == 1


def test_json_schema_validates_and_normalizes_buffered_stream():
    backend = FakeBackend('```json\n{"count": 2}\n```')
    format_spec = {
        "type": "json_schema",
        "json_schema": {
            "name": "count",
            "strict": True,
            "schema": {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]},
        },
    }
    with make_client(backend) as transport:
        body = {"model": "composer-2.5", "messages": MESSAGES, "response_format": format_spec, "stream": True}
        response = transport.post("/v1/chat/completions", json=body)
    frames = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: {")
    ]
    assert response.status_code == 200
    assert frames[1]["choices"][0]["delta"]["content"] == '{"count":2}'
    assert response.text.endswith("data: [DONE]\n\n")
    assert "JSON must match this schema" in backend.requests[0][1]


def test_invalid_model_response_returns_openai_error():
    with make_client(FakeBackend("invalid json")) as transport:
        response = transport.post(
            "/v1/chat/completions",
            json={
                "model": "composer-2.5",
                "messages": MESSAGES,
                "response_format": {"type": "json_object"},
            },
        )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "invalid_response_format"


def test_remote_schema_references_and_tools_are_rejected_before_run():
    backend = FakeBackend()
    with make_client(backend) as transport:
        body = {"model": "composer-2.5", "messages": MESSAGES}
        tools = transport.post(
            "/v1/chat/completions",
            json={
                **body,
                "tools": [{"type": "function", "function": {"name": "lookup"}}],
            },
        )
        schema = transport.post(
            "/v1/chat/completions",
            json={
                **body,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "external",
                        "schema": {"$ref": "https://example.invalid/schema"},
                    },
                },
            },
        )
    assert tools.status_code == 400
    assert schema.status_code == 400
    assert backend.requests == []


def test_adapter_auth_and_configured_model_allowlist():
    backend = FakeBackend()
    with make_client(backend, adapter_key="Dev_Only_Adapter_Key", models=("composer-2.5",)) as transport:
        assert transport.get("/v1/models").status_code == 401
        headers = {"Authorization": "Bearer Dev_Only_Adapter_Key"}
        assert [item["id"] for item in transport.get("/v1/models", headers=headers).json()["data"]] == [
            "composer-2.5"
        ]
        unknown = transport.post(
            "/v1/chat/completions",
            headers=headers,
            json={
                "model": "not-selected",
                "messages": MESSAGES,
            },
        )
        assert unknown.status_code == 404
        assert unknown.json()["error"]["code"] == "model_not_found"
    assert backend.requests == []


def test_stop_sequence_and_streaming_error_shape():
    with make_client(FakeBackend("before<stop>after")) as transport:
        response = transport.post(
            "/v1/chat/completions",
            json={
                "model": "composer-2.5",
                "messages": MESSAGES,
                "stop": "<stop>",
            },
        )
    assert response.json()["choices"][0]["message"]["content"] == "before"

    with make_client(FakeBackend("partial", fail=True)) as transport:
        error = transport.post(
            "/v1/chat/completions",
            json={
                "model": "composer-2.5",
                "messages": MESSAGES,
                "stream": True,
            },
        )
    assert '"code": "upstream_error"' in error.text
    assert error.text.endswith("data: [DONE]\n\n")
