from __future__ import annotations

import argparse
import getpass
import math
import os
import sys
from pathlib import Path

import uvicorn
from cryptography.fernet import Fernet

from .app import Settings, create_app


def secret(name: str) -> str:
    value = os.getenv(name, "").strip()
    file = os.getenv(f"{name}_FILE")
    if value and file:
        raise ValueError(f"Set only one of {name} and {name}_FILE.")
    if file:
        try:
            return Path(file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ValueError(f"Could not read {name}_FILE.") from exc
    return value


def encryption_key(database: Path) -> bytes:
    configured = secret("ADAPTER_ENCRYPTION_KEY")
    if configured:
        key = configured.encode()
        try:
            Fernet(key)
        except ValueError as exc:
            raise ValueError("ADAPTER_ENCRYPTION_KEY must be a valid Fernet key.") from exc
        return key
    if sys.platform != "win32":
        raise ValueError("Set ADAPTER_ENCRYPTION_KEY or ADAPTER_ENCRYPTION_KEY_FILE.")

    from keyring.backends.Windows import WinVaultKeyring

    vault = WinVaultKeyring()
    service = "Cursor OpenAI Adapter"
    account = str(database.resolve()).casefold()
    existing = vault.get_password(service, account)
    if existing:
        return existing.encode()
    if database.exists():
        raise ValueError("The encryption key for this database is missing. Restore the original key.")
    generated = Fernet.generate_key()
    vault.set_password(service, account, generated.decode())
    return generated


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Serve Cursor behind an OpenAI-compatible API and admin console."
    )
    parser.add_argument("--host", default=os.getenv("ADAPTER_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.getenv("ADAPTER_PORT", "8787"))
    parser.add_argument("--timeout", type=float, default=180, help="Maximum seconds per Cursor request.")
    parser.add_argument(
        "--concurrency",
        type=int,
        default=os.getenv("ADAPTER_CONCURRENCY", "2"),
        help="Maximum parallel Cursor runs (default: ADAPTER_CONCURRENCY or 2).",
    )
    parser.add_argument("--prompt-key", action="store_true", help="Read CURSOR_API_KEY from a hidden prompt.")
    parser.add_argument(
        "--prompt-admin", action="store_true", help="Read the admin password from a hidden prompt."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=os.getenv(
            "ADAPTER_DB",
            str(Path(os.getenv("LOCALAPPDATA") or Path.home()) / "cursor-openai-adapter" / "adapter.db"),
        ),
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.concurrency <= 0:
        parser.error("--timeout and --concurrency must be positive")

    try:
        key = getpass.getpass("Cursor API key: ").strip() if args.prompt_key else secret("CURSOR_API_KEY")
        adapter_key = secret("ADAPTER_API_KEY")
        password = (
            getpass.getpass("Admin password: ").strip()
            if args.prompt_admin
            else secret("ADAPTER_ADMIN_PASSWORD")
        )
        if password and not 16 <= len(password) <= 2048:
            parser.error("The admin password must be between 16 and 2048 characters.")
        if not password and not (key and adapter_key):
            parser.error("Configure an admin password or provide both legacy API keys.")
        cipher_key = encryption_key(args.db)
    except ValueError as exc:
        parser.error(str(exc))
    models = tuple(dict.fromkeys(v.strip() for v in os.getenv("CURSOR_MODELS", "").split(",") if v.strip()))
    allowed_hosts = tuple(
        dict.fromkeys(
            (
                "localhost",
                "127.0.0.1",
                *(v.strip() for v in os.getenv("ADAPTER_ALLOWED_HOSTS", "").split(",") if v.strip()),
            )
        )
    )
    if "*" in allowed_hosts:
        parser.error("ADAPTER_ALLOWED_HOSTS must list explicit hostnames.")
    packaged = Path(__file__).with_name("admin_dist")
    local = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    settings = Settings(
        cursor_key=key,
        adapter_key=adapter_key or None,
        models=models,
        timeout=args.timeout,
        concurrency=args.concurrency,
        db_path=str(args.db),
        encryption_key=cipher_key,
        admin_password=password,
        secure_cookie=os.getenv("ADAPTER_SECURE_COOKIE") == "1",
        allowed_hosts=allowed_hosts,
        admin_dist=packaged if packaged.is_dir() else local,
    )
    uvicorn.run(
        create_app(settings),
        host=args.host,
        port=args.port,
        access_log=False,
        proxy_headers=False,
        timeout_graceful_shutdown=30,
    )


if __name__ == "__main__":
    main()
