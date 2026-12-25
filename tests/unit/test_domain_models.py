"""Unit tests for domain validation, secret redaction, and contract schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contracts.schemas import export_json_schemas
from ecb.domain.models import ContextRecordCreate, ProjectCreate, SpecificationCreate
from ecb.logging import redact_string, redact_value
from ecb.security.context import generate_api_key, verify_api_key


def test_project_slug_validation() -> None:
    valid = ProjectCreate(slug="circuits-core", name="CIRCUITS Core")
    assert valid.slug == "circuits-core"

    with pytest.raises(ValidationError):
        ProjectCreate(slug="INVALID SLUG!", name="Bad")


def test_invalid_uuid_rejected() -> None:
    with pytest.raises(ValidationError):
        ContextRecordCreate(
            project_id="not-a-uuid",
            key="arch/overview",
            title="Overview",
            content="Hello",
        )
    with pytest.raises(ValidationError):
        SpecificationCreate(
            project_id="12345",
            key="SPEC-1",
            title="Spec",
            body="Body",
        )


def test_secret_redaction_and_key_hashing() -> None:
    fake_gh = "ghp_" + "A" * 30
    fake_ecb = "ecb_key_" + "z" * 24
    msg = f"Authorization: Bearer supersecretvalue123456 token={fake_gh} key={fake_ecb}"
    redacted = redact_string(msg)
    assert fake_gh not in redacted
    assert fake_ecb not in redacted
    assert "supersecretvalue123456" not in redacted

    obj = {"api_key": "should-hide", "nested": {"client_secret": "also-hide", "ok": "visible"}}
    cleaned = redact_value(obj)
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["nested"]["client_secret"] == "[REDACTED]"
    assert cleaned["nested"]["ok"] == "visible"

    plaintext, prefix, key_hash = generate_api_key()
    assert plaintext.startswith(prefix)
    assert verify_api_key(plaintext, key_hash) is True
    assert verify_api_key(plaintext + "x", key_hash) is False


def test_contract_json_schemas_exportable() -> None:
    schemas = export_json_schemas()
    for required in (
        "project",
        "workspace",
        "specification",
        "decision",
        "context_record",
        "handoff",
        "implementation_report",
        "test_run",
        "experiment",
        "audit_event",
        "event_envelope",
    ):
        assert required in schemas
        assert schemas[required]["type"] == "object"
