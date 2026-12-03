from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.fernet import Fernet

from .backend import Usage
from .protocol import ProtocolError


@dataclass(frozen=True, slots=True)
class ClientRoute:
    client_id: int
    account_id: int
    key: str = field(repr=False)
    models: tuple[str, ...]
    account_limit: int
    client_limit: int


def key_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def __init__(self, db: sqlite3.Connection, cipher: Fernet):
        self.db = db
        self.cipher = cipher
        self.next_cleanup = 0

    @classmethod
    @contextmanager
    def open(cls, location: str, encryption_key: bytes):
        cipher = Fernet(encryption_key)
        if location != ":memory:":
            Path(location).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(location)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, credential BLOB NOT NULL,
                    models TEXT NOT NULL, max_parallel INTEGER NOT NULL, enabled INTEGER NOT NULL,
                    checked_at INTEGER, check_status TEXT, revision INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, account_id INTEGER NOT NULL
                        REFERENCES accounts(id), models TEXT NOT NULL, max_parallel INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS client_keys (
                    id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id),
                    digest TEXT NOT NULL UNIQUE, prefix TEXT NOT NULL, created_at INTEGER NOT NULL,
                    expires_at INTEGER, revoked_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, at INTEGER NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS requests (
                    at INTEGER NOT NULL, client_id INTEGER NOT NULL REFERENCES clients(id),
                    account_id INTEGER NOT NULL REFERENCES accounts(id), status INTEGER NOT NULL,
                    latency INTEGER NOT NULL, tokens INTEGER, streamed INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS requests_at ON requests(at);
                CREATE INDEX IF NOT EXISTS requests_client_at ON requests(client_id, at);
            """)
            with db:
                marker = db.execute("SELECT value FROM settings WHERE name = 'encryption'").fetchone()
                if marker:
                    cipher.decrypt(marker["value"])
                else:
                    db.execute("INSERT INTO settings VALUES ('encryption', ?)", (cipher.encrypt(b"adapter"),))
            yield cls(db, cipher)
        finally:
            db.close()

    def audit(self, action: str, target: str) -> None:
        self.db.execute(
            "INSERT INTO audit(at, action, target) VALUES (?, ?, ?)", (int(time.time()), action, target)
        )

    def import_legacy(self, cursor_key: str, adapter_key: str | None, models: tuple[str, ...], limit: int):
        with self.db:
            if not cursor_key or self.db.execute("SELECT 1 FROM settings WHERE name = 'legacy'").fetchone():
                return
            account = self.db.execute(
                "INSERT INTO accounts(name, credential, models, max_parallel, enabled) VALUES (?, ?, ?, ?, 1)",
                ("Mặc định", self.cipher.encrypt(cursor_key.encode()), json.dumps(models), limit),
            ).lastrowid
            if adapter_key:
                client = self.db.execute(
                    "INSERT INTO clients(name, account_id, models, max_parallel) VALUES (?, ?, ?, ?)",
                    ("Client mặc định", account, json.dumps(models), limit),
                ).lastrowid
                self.db.execute(
                    "INSERT INTO client_keys(client_id, digest, prefix, created_at) VALUES (?, ?, ?, ?)",
                    (client, key_hash(adapter_key), "legacy", int(time.time())),
                )
            self.db.execute("INSERT INTO settings VALUES ('legacy', 'imported')")
            self.audit("legacy.imported", "Mặc định")

    @staticmethod
    def models(value: str) -> tuple[str, ...]:
        return tuple(json.loads(value))

    def authenticate(self, secret: str) -> ClientRoute:
        row = self.db.execute(
            """
            SELECT c.id AS client_id, c.models AS client_models, c.max_parallel AS client_limit,
                   a.id AS account_id, a.models, a.max_parallel AS account_limit, a.enabled, a.credential
            FROM client_keys k JOIN clients c ON c.id = k.client_id
            JOIN accounts a ON a.id = c.account_id
            WHERE k.digest = ? AND k.revoked_at IS NULL AND (k.expires_at IS NULL OR k.expires_at > ?)
        """,
            (key_hash(secret), int(time.time())),
        ).fetchone()
        if row is None:
            raise ProtocolError("Invalid adapter API key.", status=401, code="invalid_api_key")
        if not row["enabled"]:
            raise ProtocolError(
                "The configured Cursor account is disabled.", status=503, code="account_disabled"
            )
        account_models = self.models(row["models"])
        client_models = self.models(row["client_models"])
        models = (
            tuple(model for model in client_models if model in account_models)
            if account_models and client_models
            else account_models or client_models
        )
        if client_models and account_models and not models:
            raise ProtocolError(
                "No models are available for this client.", status=503, code="no_available_models"
            )
        return ClientRoute(
            row["client_id"],
            row["account_id"],
            self.cipher.decrypt(row["credential"]).decode(),
            models,
            row["account_limit"],
            row["client_limit"],
        )

    def account(self, account_id: int) -> sqlite3.Row:
        row = self.db.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None:
            raise ProtocolError("Cursor account not found.", status=404, code="account_not_found")
        return row

    def account_key(self, account_id: int) -> tuple[str, int]:
        row = self.account(account_id)
        return self.cipher.decrypt(row["credential"]).decode(), row["revision"]

    def accounts(self) -> list[dict]:
        return [
            {**dict(row), "models": self.models(row["models"]), "enabled": bool(row["enabled"])}
            for row in self.db.execute("""
                SELECT id, name, models, max_parallel, enabled, checked_at, check_status
                FROM accounts ORDER BY id
            """)
        ]

    def save_account(
        self,
        account_id: int | None,
        name: str,
        maximum: int,
        enabled: bool,
        key: str | None,
        models: tuple[str, ...],
        revision: int | None,
    ) -> int:
        with self.db:
            if self.db.execute(
                "SELECT 1 FROM accounts WHERE name = ? AND id != ?", (name, account_id or 0)
            ).fetchone():
                raise ProtocolError("This account name is already used.", status=409, code="duplicate_name")
            if account_id is None:
                assert key is not None
                account_id = self.db.execute(
                    """
                    INSERT INTO accounts(name, credential, models, max_parallel, enabled, checked_at, check_status)
                    VALUES (?, ?, ?, ?, ?, ?, 'ok')
                """,
                    (
                        name,
                        self.cipher.encrypt(key.encode()),
                        json.dumps(models),
                        maximum,
                        enabled,
                        int(time.time()),
                    ),
                ).lastrowid
                self.audit("account.created", name)
            else:
                current = self.account(account_id)
                if current["revision"] != revision:
                    raise ProtocolError(
                        "Account changed. Reload and retry.", status=409, code="account_changed"
                    )
                self.db.execute(
                    """
                    UPDATE accounts SET name = ?, max_parallel = ?, enabled = ?, revision = revision + 1 WHERE id = ?
                """,
                    (name, maximum, enabled, account_id),
                )
                if key is not None:
                    self.db.execute(
                        """
                        UPDATE accounts SET credential = ?, models = ?, checked_at = ?, check_status = 'ok'
                        WHERE id = ?
                    """,
                        (self.cipher.encrypt(key.encode()), json.dumps(models), int(time.time()), account_id),
                    )
                self.audit("account.rotated" if key else "account.updated", name)
        assert account_id is not None
        return account_id

    def set_check(self, account_id: int, revision: int, status: str, models: tuple[str, ...] = ()):
        with self.db:
            if self.account(account_id)["revision"] != revision:
                raise ProtocolError("Account changed. Reload and retry.", status=409, code="account_changed")
            self.db.execute(
                """
                UPDATE accounts SET checked_at = ?, check_status = ?, models = CASE WHEN ? = 'ok' THEN ? ELSE models END,
                       revision = revision + 1
                WHERE id = ?
            """,
                (int(time.time()), status, status, json.dumps(models), account_id),
            )

    def clients(self) -> list[dict]:
        keys: dict[int, list[dict]] = {}
        for row in self.db.execute("""
            SELECT id, client_id, prefix, created_at, expires_at, revoked_at FROM client_keys ORDER BY id DESC
        """):
            keys.setdefault(row["client_id"], []).append(dict(row))
        return [
            {**dict(row), "models": self.models(row["models"]), "keys": keys.get(row["id"], [])}
            for row in self.db.execute("""
                SELECT c.id, c.name, c.account_id, c.models, c.max_parallel,
                       (SELECT MAX(r.at) FROM requests r WHERE r.client_id = c.id) AS last_used
                FROM clients c ORDER BY c.id
            """)
        ]

    def client(self, client_id: int) -> sqlite3.Row:
        row = self.db.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        if row is None:
            raise ProtocolError("Client not found.", status=404, code="client_not_found")
        return row

    def save_client(
        self, client_id: int | None, name: str, account_id: int, models: tuple[str, ...], maximum: int
    ):
        with self.db:
            available = self.models(self.account(account_id)["models"])
            if available and any(model not in available for model in models):
                raise ProtocolError(
                    "Select models available to this account.", status=400, code="invalid_models"
                )
            if self.db.execute(
                "SELECT 1 FROM clients WHERE name = ? AND id != ?", (name, client_id or 0)
            ).fetchone():
                raise ProtocolError("This client name is already used.", status=409, code="duplicate_name")
            if client_id is None:
                client_id = self.db.execute(
                    "INSERT INTO clients(name, account_id, models, max_parallel) VALUES (?, ?, ?, ?)",
                    (name, account_id, json.dumps(models), maximum),
                ).lastrowid
                self.audit("client.created", name)
            else:
                self.client(client_id)
                self.db.execute(
                    "UPDATE clients SET name = ?, account_id = ?, models = ?, max_parallel = ? WHERE id = ?",
                    (name, account_id, json.dumps(models), maximum, client_id),
                )
                self.audit("client.updated", name)
        return client_id

    def issue_key(self, client_id: int, days: int | None) -> str:
        now = int(time.time())
        secret = "adp_" + secrets.token_urlsafe(32)
        with self.db:
            client = self.client(client_id)
            self.db.execute(
                """
                INSERT INTO client_keys(client_id, digest, prefix, created_at, expires_at) VALUES (?, ?, ?, ?, ?)
            """,
                (client_id, key_hash(secret), secret[:12], now, now + days * 86400 if days else None),
            )
            self.audit("key.issued", client["name"])
        return secret

    def revoke_key(self, client_id: int, key_id: int):
        with self.db:
            client = self.client(client_id)
            result = self.db.execute(
                """
                UPDATE client_keys SET revoked_at = ? WHERE id = ? AND client_id = ? AND revoked_at IS NULL
            """,
                (int(time.time()), key_id, client_id),
            )
            if result.rowcount:
                self.audit("key.revoked", client["name"])
            elif not self.db.execute(
                "SELECT 1 FROM client_keys WHERE id = ? AND client_id = ?", (key_id, client_id)
            ).fetchone():
                raise ProtocolError("Client key not found.", status=404, code="key_not_found")

    def record(self, route: ClientRoute, status: int, started: float, usage: Usage | None, streamed: bool):
        now = int(time.time())
        with self.db:
            if now >= self.next_cleanup:
                self.db.execute("DELETE FROM requests WHERE at < ?", (now - 7 * 86400,))
                self.next_cleanup = now + 3600
            self.db.execute(
                "INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    now,
                    route.client_id,
                    route.account_id,
                    status,
                    round((time.monotonic() - started) * 1000),
                    usage.total_tokens if usage else None,
                    streamed,
                ),
            )

    def overview(self) -> dict:
        since = int(time.time()) - 86400
        summary = "COUNT(*) AS requests, COALESCE(SUM(status >= 400), 0) AS errors"
        totals = self.db.execute(
            f"""
            SELECT {summary}, ROUND(AVG(latency)) AS latency, SUM(tokens) AS tokens
            FROM requests WHERE at >= ?
        """,
            (since,),
        ).fetchone()
        hours = self.db.execute(
            """
            SELECT at / 3600 AS hour, COUNT(*) AS requests
            FROM requests WHERE at / 3600 > ? GROUP BY hour
        """,
            (int(time.time()) // 3600 - 24,),
        )
        return {
            **dict(totals),
            "hours": [dict(row) for row in hours],
            "accounts": [
                dict(row)
                for row in self.db.execute(
                    f"""
                SELECT a.id, a.name, {summary} FROM requests r JOIN accounts a ON a.id = r.account_id
                WHERE r.at >= ? GROUP BY a.id ORDER BY requests DESC LIMIT 25
            """,
                    (since,),
                )
            ],
            "clients": [
                dict(row)
                for row in self.db.execute(
                    f"""
                SELECT c.id, c.name, {summary} FROM requests r JOIN clients c ON c.id = r.client_id
                WHERE r.at >= ? GROUP BY c.id ORDER BY requests DESC LIMIT 25
            """,
                    (since,),
                )
            ],
        }

    def history(self) -> list[dict]:
        return [
            {**dict(row), "actor": "bootstrap" if row["action"] == "legacy.imported" else "admin"}
            for row in self.db.execute("SELECT id, at, action, target FROM audit ORDER BY id DESC LIMIT 100")
        ]
