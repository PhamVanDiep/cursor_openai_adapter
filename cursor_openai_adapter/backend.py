from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

from cursor_sdk import AgentOptions, AsyncClient, AsyncRun, LocalAgentOptions


@dataclass(frozen=True, slots=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int

    def as_openai(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    usage: Usage | None = None


class BackendError(Exception):
    """A run finished without a usable result."""


class Run(Protocol):
    def iter_text(self) -> AsyncIterator[str]: ...

    async def finish(self) -> Completion: ...


class Backend(Protocol):
    async def list_models(self) -> list[str]: ...

    def run(self, model: str, prompt: str) -> AbstractAsyncContextManager[Run]: ...


class CursorRun:
    def __init__(self, run: AsyncRun):
        self._run = run

    def iter_text(self) -> AsyncIterator[str]:
        return self._run.iter_text()

    async def finish(self) -> Completion:
        result = await self._run.wait()
        if result.status != "finished":
            raise BackendError("Cursor did not finish the completion.")
        usage = result.usage
        return Completion(
            text=result.result or "",
            usage=Usage(usage.input_tokens, usage.output_tokens, usage.total_tokens) if usage else None,
        )


class CursorBackend:
    def __init__(self, client: AsyncClient, key: str, workspace: Path):
        self._client = client
        self._key = key
        self._workspace = workspace

    def with_key(self, key: str) -> CursorBackend:
        return CursorBackend(self._client, key, self._workspace)

    @classmethod
    @asynccontextmanager
    async def start(cls, key: str, timeout: float) -> AsyncIterator[CursorBackend]:
        with TemporaryDirectory(prefix="cursor-openai-adapter-") as directory:
            workspace = Path(directory) / "workspace"
            workspace.mkdir()
            client = await AsyncClient.launch_bridge(
                workspace=str(workspace),
                state_root=str(Path(directory) / "state"),
                host="127.0.0.1",
                client_timeout=timeout,
                max_retries=0,
                allow_api_key_env_fallback=False,
            )
            async with client:
                yield cls(client, key, workspace)

    async def list_models(self) -> list[str]:
        models = await self._client.models.list(api_key=self._key)
        return sorted({model.id for model in models})

    @asynccontextmanager
    async def run(self, model: str, prompt: str) -> AsyncIterator[Run]:
        local = LocalAgentOptions(cwd=str(self._workspace), setting_sources=["project"])
        agent = await self._client.agents.create(
            AgentOptions(
                model=model,
                api_key=self._key,
                local=local,
                tools=[],
                disallowed_tools=["mcp", "task"],
            )
        )
        async with agent:
            run = await agent.send(prompt)
            try:
                yield CursorRun(run)
            finally:
                if run.status == "running":
                    with suppress(Exception):
                        await run.cancel()
