"""Tests for M5 deterministic GitHub artifact export/import, conflict checks, and redaction."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx
import pytest

from adapters.github.client import GitHubArtifactAdapter, GitHubConfig
from ecb.config import Settings
from ecb.domain.enums import RecordState
from ecb.domain.exceptions import AuthorizationError, ConflictError, ValidationDomainError
from ecb.domain.models import (
    DecisionCreate,
    DecisionTransition,
    ImplementationReportDTO,
    ProjectCreate,
    SpecificationCreate,
    SpecificationTransition,
    new_uuid,
    utc_now,
)
from ecb.exchange.artifacts import (
    LocalArtifactMirror,
    export_decision,
    export_implementation_report,
    export_specification,
    parse_artifact_markdown,
)
from ecb.security.context import CallerContext
from ecb.services.container import build_container


def test_deterministic_export_redaction_and_idempotent_import(
    sqlite_url: str, admin_caller: CallerContext, tmp_path: Path
) -> None:
    container = build_container(Settings(database_url=sqlite_url, node_mode="local"))
    try:
        proj = container.projects.register(
            admin_caller, ProjectCreate(slug="circuits", name="CIRCUITS")
        )
        fake_token = "ghp_" + "X" * 30
        spec = container.specs.create(
            admin_caller,
            SpecificationCreate(
                project_id=proj.id,
                key="SPEC-M5",
                title="Mirroring Spec",
                body=f"Never leak token={fake_token}",
            ),
        )
        # Draft spec must NOT be exported by default
        with pytest.raises(ValidationDomainError):
            export_specification(spec, project_slug=proj.slug)

        spec = container.specs.transition(
            admin_caller,
            spec.id,
            SpecificationTransition(expected_revision=1, target_state=RecordState.PROPOSED),
        )
        spec = container.specs.transition(
            admin_caller,
            spec.id,
            SpecificationTransition(expected_revision=2, target_state=RecordState.APPROVED),
        )

        art1 = export_specification(spec, project_slug=proj.slug, event_id="evt-123")
        art2 = export_specification(spec, project_slug=proj.slug, event_id="evt-123")
        assert art1.markdown == art2.markdown  # Byte-for-byte deterministic
        assert fake_token not in art1.markdown
        assert "[REDACTED]" in art1.markdown

        # Decision export
        dec = container.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=proj.id,
                key="ADR-M5",
                title="Use GitHub Mirror",
                rationale="ChatGPT fallback without native MCP",
            ),
        )
        dec = container.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
        )
        dec = container.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=2, target_state=RecordState.APPROVED),
        )
        d_art = export_decision(dec, project_slug=proj.slug)
        assert d_art.relative_path.startswith("ecb-artifacts/circuits/decisions/")

        # Implementation report with commit provenance
        report = ImplementationReportDTO(
            id=new_uuid(),
            project_id=proj.id,
            handoff_id=None,
            title="M5 Report",
            summary="Implemented artifact exchange.",
            commit_sha="abc1234",
            branch="main",
            changed_files=["ecb/exchange/artifacts.py"],
            verification_summary="pytest passed",
            known_limitations=["Live GitHub API not called in unit tests"],
            metadata={},
            revision=1,
            author_client_id="antigravity",
            origin="local",
            schema_version="1.0",
            created_at=utc_now(),
        )
        r_art = export_implementation_report(report, project_slug=proj.slug)
        assert "abc1234" in r_art.markdown

        # Write idempotently, re-import, detect tampering, detect concurrent edit
        mirror = LocalArtifactMirror(tmp_path)
        p1 = mirror.write(art1)
        p2 = mirror.write(art1)
        assert p1 == p2
        meta, _ = mirror.read(art1.relative_path)
        assert meta.record_id == spec.id
        assert meta.event_id == "evt-123"

        # Tampered content fails checksum verification
        with pytest.raises(ValidationDomainError):
            parse_artifact_markdown(art1.markdown + "\ntampered line\n")

        # Concurrent modification without matching expected_sha256 raises ConflictError
        p1.write_text("concurrent external change\n", encoding="utf-8")
        with pytest.raises(ConflictError):
            mirror.write(art1)
        assert p1.read_text(encoding="utf-8") == "concurrent external change\n"
    finally:
        container.close()


def test_github_adapter_permissions_conflicts_and_safe_defaults() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and "/contents/ecb-artifacts/a.md" in request.url.path:
            payload = {
                "path": "ecb-artifacts/a.md",
                "sha": "sha-1",
                "content": base64.b64encode(b"hello").decode("ascii"),
            }
            return httpx.Response(200, json=payload)
        if request.method == "PUT" and "/contents/forbidden.md" in request.url.path:
            return httpx.Response(403, json={"message": "Resource not accessible"})
        if request.method == "PUT" and "/contents/conflict.md" in request.url.path:
            return httpx.Response(409, json={"message": "sha does not match"})
        if request.method == "POST" and request.url.path.endswith("/pulls"):
            return httpx.Response(201, json={"number": 42, "html_url": "https://example/pr/42"})
        return httpx.Response(404, json={"message": "Not Found"})

    transport = httpx.MockTransport(_handler)

    # Disabled-by-default push/PR guards
    ro = GitHubArtifactAdapter(
        GitHubConfig(repo="org/repo", token="test-only", allow_push=False, allow_pr=False),
        transport=transport,
    )
    fetched = ro.get_file("ecb-artifacts/a.md")
    assert fetched is not None and fetched.content == "hello"
    with pytest.raises(AuthorizationError):
        ro.put_file("ecb-artifacts/a.md", "new", message="blocked")
    with pytest.raises(AuthorizationError):
        ro.create_pull_request(title="t", body="b", head="feat")

    # Enabled push handles 403 permission error & 409 SHA conflict safely
    rw = GitHubArtifactAdapter(
        GitHubConfig(repo="org/repo", token="test-only", allow_push=True, allow_pr=True),
        transport=transport,
    )
    with pytest.raises(AuthorizationError):
        rw.put_file("forbidden.md", "x", message="m")
    with pytest.raises(ConflictError):
        rw.put_file("conflict.md", "x", message="m", expected_sha="old-sha")
    pr = rw.create_pull_request(title="ECB Report", body="Summary", head="ecb/report-1")
    assert json.loads(json.dumps(pr))["number"] == 42
