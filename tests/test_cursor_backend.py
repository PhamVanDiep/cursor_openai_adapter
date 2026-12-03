from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from cursor_sdk import AsyncClient

from cursor_openai_adapter.backend import CursorBackend


def test_cursor_backend_through_official_sdk(monkeypatch):
    calls = []
    completion = {
        "runId": "run-test",
        "agentId": "agent-test",
        "status": "finished",
        "result": "OK",
        "usage": {"inputTokens": 7, "outputTokens": 1},
    }

    async def unary(_service, method, request):
        calls.append((method, request))
        if method == "CreateAgent":
            return {"agentId": "agent-test", "model": {"id": "grok-4.7"}}
        assert method == "CloseAgent"
        return {}

    async def stream(_service, method, request):
        calls.append((method, request))
        assert method == "Send"

        async def events():
            yield {"result": {"result": completion}}

        return events()

    async def invoke(workspace: Path):
        async with AsyncClient.connect("http://127.0.0.1:9", auth_token="Dev_Only_Bridge_Key") as sdk:
            monkeypatch.setattr(sdk._transport, "unary", unary)
            monkeypatch.setattr(sdk._transport, "stream", stream)
            backend = CursorBackend(sdk, "Dev_Only_Cursor_Key", workspace)
            async with backend.run("grok-4.7", "Say OK.") as run:
                result = await run.finish()
            assert result.text == "OK"
            assert result.usage.total_tokens == 8

    with TemporaryDirectory(prefix="cursor-adapter-backend-test-") as directory:
        workspace = Path(directory)
        asyncio.run(invoke(workspace))

    assert [method for method, _ in calls] == ["CreateAgent", "Send", "CloseAgent"]
    options = calls[0][1]["options"]
    assert options["model"]["id"] == "grok-4.7"
    assert options["apiKey"] == "Dev_Only_Cursor_Key"
    assert options["local"]["cwd"] == [str(workspace)]
    assert options["local"]["settingSources"] == ["SETTING_SOURCE_PROJECT"]
    assert options["tools"].get("names", []) == []
    assert options["disallowedTools"] == ["mcp", "task"]
    assert calls[1][1]["message"]["text"] == "Say OK."
