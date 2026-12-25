"""Structured logging with secret redaction for ECB."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

_REDACTED = "[REDACTED]"

_SENSITIVE_KEY_SUBSTRINGS = (
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "authorization",
    "credential",
    "private_key",
    "bearer",
    "cookie",
)

_SECRET_VALUE_PATTERNS = (
    re.compile(r"(gh[pousr]_[A-Za-z0-9_]{20,})"),
    re.compile(r"(github_pat_[A-Za-z0-9_]{20,})"),
    re.compile(r"(sk-[A-Za-z0-9_-]{20,})"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]{12,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(ecb_key_[A-Za-z0-9_-]{12,})"),
)

_OBSERVABILITY_FIELDS = (
    "request_id",
    "event_id",
    "project_id",
    "client_id",
    "operation",
    "result",
    "duration_ms",
)


def redact_string(value: str) -> str:
    """Redact common secret patterns from a string."""
    redacted = value
    for pattern in _SECRET_VALUE_PATTERNS:
        if pattern.groups >= 1 and "bearer" in pattern.pattern.lower():
            redacted = pattern.sub(rf"\1{_REDACTED}", redacted)
        else:
            redacted = pattern.sub(_REDACTED, redacted)
    return redacted


def redact_value(value: Any, key_hint: str = "") -> Any:
    """Recursively redact sensitive keys and secret-like values."""
    lowered = key_hint.lower()
    if any(sub in lowered for sub in _SENSITIVE_KEY_SUBSTRINGS):
        return _REDACTED
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, dict):
        return {k: redact_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(item, key_hint) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item, key_hint) for item in value)
    return value


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with ECB observability fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
        }
        for field_name in _OBSERVABILITY_FIELDS:
            if hasattr(record, field_name):
                payload[field_name] = redact_value(getattr(record, field_name), field_name)
        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload["data"] = redact_value(extra_data)
        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=True)


def configure_logging(level: str = "INFO", json_format: bool = True) -> None:
    """Configure root logger for ECB without duplicate handlers."""
    root = logging.getLogger("ecb")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if root.handlers:
        for handler in root.handlers:
            handler.setLevel(root.level)
        return
    handler = logging.StreamHandler(sys.stderr)
    if json_format:
        handler.setFormatter(StructuredJsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    root.addHandler(handler)
    root.propagate = False


def log_event(
    logger: logging.Logger,
    level: int,
    message: str,
    *,
    request_id: str | None = None,
    event_id: str | None = None,
    project_id: str | None = None,
    client_id: str | None = None,
    operation: str | None = None,
    result: str | None = None,
    duration_ms: float | None = None,
    extra_data: dict[str, Any] | None = None,
) -> None:
    """Emit a structured log record carrying ECB observability fields."""
    extra: dict[str, Any] = {}
    if request_id is not None:
        extra["request_id"] = request_id
    if event_id is not None:
        extra["event_id"] = event_id
    if project_id is not None:
        extra["project_id"] = project_id
    if client_id is not None:
        extra["client_id"] = client_id
    if operation is not None:
        extra["operation"] = operation
    if result is not None:
        extra["result"] = result
    if duration_ms is not None:
        extra["duration_ms"] = round(duration_ms, 3)
    if extra_data is not None:
        extra["extra_data"] = extra_data
    logger.log(level, message, extra=extra)
