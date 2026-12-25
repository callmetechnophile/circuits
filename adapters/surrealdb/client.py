"""Thread-safe blocking SurrealDB client wrapper with atomic multi-statement transactions.

Targets official `surrealdb` Python SDK 2.x verified live against SurrealDB 2.7.0.
Uses multi-statement SurrealQL `BEGIN TRANSACTION; ...; COMMIT TRANSACTION;` blocks
because SurrealDB 2.x does not expose interactive session RPC transactions (those are 3.x).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any

from surrealdb import RecordID, Surreal

from ecb.domain.exceptions import ConflictError
from ecb.logging import redact_string

_logger = logging.getLogger("ecb.surrealdb")


@dataclass(frozen=True, slots=True)
class SurrealConfig:
    url: str
    namespace: str = "ecb"
    database: str = "ecb"
    username: str = ""
    password: str = ""

    def __repr__(self) -> str:
        return (
            f"SurrealConfig(url={self.url!r}, namespace={self.namespace!r}, "
            f"database={self.database!r}, username={self.username!r}, password='[REDACTED]')"
        )


def _extract_error_messages(raw_response: Any) -> list[str]:
    errors: list[str] = []
    if isinstance(raw_response, dict):
        if raw_response.get("error"):
            errors.append(str(raw_response["error"]))
        results = raw_response.get("result")
        if isinstance(results, list):
            for entry in results:
                if isinstance(entry, dict) and entry.get("status") == "ERR":
                    errors.append(str(entry.get("result", "Unknown SurrealDB error")))
    elif isinstance(raw_response, list):
        for entry in raw_response:
            if isinstance(entry, dict) and entry.get("status") == "ERR":
                errors.append(str(entry.get("result", "Unknown SurrealDB error")))
    return errors


def _raise_for_errors(errors: list[str]) -> None:
    if not errors:
        return
    combined = " | ".join(redact_string(e) for e in errors)
    lowered = combined.lower()
    if (
        "already contains" in lowered
        or "already exists" in lowered
        or "conflict" in lowered
        or "revision mismatch" in lowered
    ):
        raise ConflictError(combined)
    raise RuntimeError(f"SurrealDB error: {combined}")


class SurrealDatabase:
    """Thread-safe connection manager for a SurrealDB cloud node."""

    def __init__(self, config: SurrealConfig) -> None:
        if not config.url:
            raise ValueError("ECB_SURREALDB_URL must be set when using SurrealDB backend.")
        self._config = config
        self._lock = threading.RLock()
        self._conn: Any | None = None

    @property
    def config(self) -> SurrealConfig:
        return self._config

    def _connect_locked(self) -> Any:
        if self._conn is not None:
            return self._conn
        conn = Surreal(self._config.url)
        conn.__enter__()
        if self._config.username or self._config.password:
            conn.signin({"username": self._config.username, "password": self._config.password})
        conn.use(self._config.namespace, self._config.database)
        self._conn = conn
        return conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.__exit__(None, None, None)
                except Exception:
                    pass
                finally:
                    self._conn = None

    def server_version(self) -> str:
        with self._lock:
            conn = self._connect_locked()
            return str(conn.version())

    def health_check(self) -> bool:
        try:
            with self._lock:
                conn = self._connect_locked()
                raw = conn.query_raw("RETURN 1;")
                errs = _extract_error_messages(raw)
                return not errs
        except Exception:
            self.close()
            return False

    def query_raw_checked(
        self, surql: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """Execute SurrealQL and raise ConflictError / RuntimeError on any ERR statement."""
        with self._lock:
            try:
                conn = self._connect_locked()
                raw = conn.query_raw(surql, params or {})
            except Exception as exc:
                # Reconnect once on dropped connection
                self.close()
                _logger.warning("surrealdb reconnecting after error: %s", redact_string(str(exc)))
                conn = self._connect_locked()
                raw = conn.query_raw(surql, params or {})
            errors = _extract_error_messages(raw)
            _raise_for_errors(errors)
            results = raw.get("result", []) if isinstance(raw, dict) else raw
            return list(results) if isinstance(results, list) else []

    def query_checked(self, surql: str, params: dict[str, Any] | None = None) -> list[Any]:
        """Return list of result payloads from each statement in `surql`."""
        entries = self.query_raw_checked(surql, params)
        return [e.get("result") if isinstance(e, dict) else e for e in entries]

    def query_rows(self, surql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Execute a single SELECT statement and return its row dicts."""
        payloads = self.query_checked(surql, params)
        if not payloads:
            return []
        first = payloads[-1]
        if isinstance(first, list):
            return [row for row in first if isinstance(row, dict)]
        if isinstance(first, dict):
            return [first]
        return []

    def execute_transaction(
        self, statements: list[str], params: dict[str, Any] | None = None
    ) -> list[Any]:
        """Execute all statements inside a single atomic BEGIN/COMMIT SurrealQL transaction."""
        if not statements:
            return []
        body = "\n".join(stmt if stmt.rstrip().endswith(";") else f"{stmt};" for stmt in statements)
        wrapped = f"BEGIN TRANSACTION;\n{body}\nCOMMIT TRANSACTION;"
        return self.query_checked(wrapped, params)

    @staticmethod
    def record_id(table: str, key: str) -> RecordID:
        return RecordID(table, key)
