from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn

from cursor_openai_adapter.app import Settings, create_app
from cursor_openai_adapter.backend import BackendError, Completion, Usage

ADMIN_PASSWORD = "test-admin-password-only"
BASE_KEY = "fake-cursor-dev"
ROTATED_KEY = "fake-cursor-dev-rotated"
OTHER_KEY = "fake-cursor-other"


class Run:
    def __init__(self, label: str):
        self.label = label

    async def iter_text(self):
        yield "Response from "
        yield self.label

    async def finish(self):
        return Completion("Response from " + self.label, Usage(5, 3, 8))


class FakeCursor:
    def __init__(self, key: str):
        self.key = key

    async def list_models(self):
        match self.key:
            case "fake-cursor-dev" | "fake-cursor-dev-rotated":
                return ["alpha", "beta"]
            case "fake-cursor-other":
                return ["omega"]
            case _:
                raise BackendError("Test upstream rejected the key.")

    @asynccontextmanager
    async def run(self, model: str, prompt: str):
        labels = {BASE_KEY: "Dev", ROTATED_KEY: "Rotated", OTHER_KEY: "Other"}
        yield Run(labels[self.key])


@asynccontextmanager
async def fake_backend(key: str):
    yield FakeCursor(key)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    application = create_app(
        Settings(admin_password=ADMIN_PASSWORD, admin_dist=root / "frontend" / "dist"),
        backend_factory=fake_backend,
    )
    uvicorn.run(application, host="127.0.0.1", port=9878, access_log=False)
