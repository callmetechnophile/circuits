"""Live local SurrealDB integration tests (sole authoritative database).

Uses disposable namespaces on the running local persistent SurrealDB instance
so existing `ecb` data is never modified.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from apps.api.app import create_app
from apps.mcp.server import create_mcp_server
from ecb.domain.enums import (
    ConflictStatus,
    EntityType,
    HandoffStatus,
    OperationType,
    RecordState,
    Role,
    SyncStatus,
    TestStatus,
)
from ecb.domain.exceptions import ConflictError, ImmutableRecordError
from ecb.domain.models import (
    AuditEventDTO,
    ConflictDTO,
    ContextRecordCreate,
    DecisionCreate,
    DecisionSupersede,
    DecisionTransition,
    DecisionUpdate,
    ExperimentCreate,
    HandoffCreate,
    ImplementationReportCreate,
    ProjectCreate,
    SpecificationCreate,
    SyncEventDTO,
    TestRunCreate,
    WorkspaceCreate,
)
from ecb.events import compute_payload_hash
from ecb.security.context import CallerContext
from ecb.services.container import ServiceContainer

pytestmark = [pytest.mark.surrealdb]


def test_all_15_entities_and_unique_constraints(
    container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = container
    now = datetime.now(UTC)

    # 1. projects + unique slug
    p = svc.projects.register(
        admin_caller, ProjectCreate(slug="sr-alpha", name="Surreal Alpha", description="Test")
    )
    assert svc.projects.get(admin_caller, p.id).slug == "sr-alpha"
    with pytest.raises(ConflictError):
        svc.projects.register(admin_caller, ProjectCreate(slug="sr-alpha", name="Duplicate"))

    # 2. workspaces + unique (local_path, host_label)
    ws = svc.workspaces.register(
        admin_caller,
        WorkspaceCreate(
            project_id=p.id,
            name="primary",
            local_path="/repo/alpha",
            host_label="devbox",
            repo_identity="github.com/org/alpha",
        ),
    )
    ws_list = svc.workspaces.list_accessible(admin_caller, project_id=p.id)
    assert len(ws_list) == 1 and ws_list[0].id == ws.id
    ws_same = svc.workspaces.register(
        admin_caller,
        WorkspaceCreate(project_id=p.id, name="dup", local_path="/repo/alpha", host_label="devbox"),
    )
    assert ws_same.id == ws.id
    with pytest.raises(ConflictError), svc.uow() as uow:
        uow.workspaces.create(ws.model_copy(update={"id": str(uuid.uuid4())}))
        uow.commit()

    # 3-9. spec, decision, context, handoff, report, test_run, experiment
    spec = svc.specs.create(
        admin_caller,
        SpecificationCreate(project_id=p.id, key="SPEC-01", title="Req 1", body="Must be atomic"),
    )
    dec = svc.decisions.create(
        admin_caller,
        DecisionCreate(
            project_id=p.id, key="ADR-01", title="Local SurrealDB", rationale="Sole local authority"
        ),
    )
    ctx = svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p.id,
            key="arch/overview",
            title="Architecture Overview",
            content="Local persistent SurrealDB with encrypted Google Drive backups.",
            category="architecture",
        ),
    )
    ho = svc.coordination.create_handoff(
        admin_caller,
        HandoffCreate(
            project_id=p.id,
            title="Verify local backup",
            summary="Encrypted AES-256-GCM export",
            spec_ids=[spec.id],
            decision_ids=[dec.id],
        ),
    )
    assert ho.status == HandoffStatus.OPEN
    rep = svc.coordination.publish_report(
        admin_caller,
        ImplementationReportCreate(
            project_id=p.id, handoff_id=ho.id, title="Report", summary="Done", commit_sha="abc123"
        ),
    )
    tr = svc.coordination.publish_test_run(
        admin_caller,
        TestRunCreate(
            project_id=p.id,
            report_id=rep.id,
            suite_name="local-surreal",
            command="pytest",
            status=TestStatus.PASSED,
            passed_count=10,
            failed_count=0,
            skipped_count=0,
            duration_ms=100.0,
        ),
    )
    assert tr.status == TestStatus.PASSED
    exp = svc.coordination.publish_experiment(
        admin_caller,
        ExperimentCreate(
            project_id=p.id,
            title="BM25 latency",
            hypothesis="Sub-50ms small corpus",
            parameters={"docs": 12},
            results={"status": "measured"},
            evidence_kind="measured",
        ),
    )
    assert exp.evidence_kind == "measured"

    # 10-12. Historical provenance tables remain supported
    ev_id = str(uuid.uuid4())
    with svc.uow() as uow:
        uow.sync_events.append(
            SyncEventDTO(
                event_id=ev_id,
                schema_version="1.0",
                project_id=p.id,
                origin_client_id="local-history",
                entity_type=EntityType.CONTEXT_RECORD,
                entity_id=ctx.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                payload_hash=compute_payload_hash({"k": "v"}),
                payload={"k": "v"},
                status=SyncStatus.ACKNOWLEDGED,
                retry_count=0,
                last_error=None,
                next_retry_at=None,
                acknowledged_at=now,
                created_at=now,
            )
        )
        uow.conflicts.create(
            ConflictDTO(
                id=str(uuid.uuid4()),
                project_id=p.id,
                entity_type=EntityType.SPECIFICATION,
                entity_id=spec.id,
                local_event_id=ev_id,
                local_revision=1,
                remote_revision=2,
                reason="historical conflict",
                local_payload={"body": "local"},
                remote_payload={"body": "remote"},
                status=ConflictStatus.OPEN,
                resolution_note=None,
                resolved_by_client_id=None,
                resolved_at=None,
                created_at=now,
            )
        )
        uow.commit()

    # Ordinary local mutations do NOT emit new cloud outbox rows
    assert svc.sync.status(admin_caller, project_id=p.id)["cloud_sync_retired"] is True
    assert svc.sync.status(admin_caller, project_id=p.id)["counts"]["PENDING"] == 0

    # 13-15. audit_events, client_credentials, project_memberships
    assert len(svc.audit.query(admin_caller, project_id=p.id, limit=50)) >= 7
    cred, _ = svc.auth.issue_credential(
        admin_caller, client_id="agent-sr-1", label="Agent 1", is_admin=False
    )
    assert cred.client_id == "agent-sr-1"
    with pytest.raises(ConflictError):
        svc.auth.issue_credential(admin_caller, client_id="agent-sr-1", label="Dup", is_admin=False)
    mem = svc.auth.grant_membership(
        admin_caller, project_id=p.id, client_id="agent-sr-1", role=Role.AGENT
    )
    assert mem.role == Role.AGENT


def test_atomic_transaction_rollback_on_audit_and_unique_conflict(
    container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = container
    p = svc.projects.register(admin_caller, ProjectCreate(slug="tx-proj", name="Tx Project"))
    dup_event_id = str(uuid.uuid4())
    now = datetime.now(UTC)

    with svc.uow() as uow:
        uow.sync_events.record_inbox_event(
            event_id=dup_event_id,
            schema_version="1.0",
            project_id=p.id,
            origin_client_id="local",
            entity_type=EntityType.PROJECT,
            entity_id=p.id,
            operation=OperationType.UPDATE,
            entity_revision=1,
            payload_hash=compute_payload_hash({"a": 1}),
            status="ACKNOWLEDGED",
            processed_at=now,
        )
        uow.commit()

    ghost_proj_id = str(uuid.uuid4())
    with pytest.raises(ConflictError), svc.uow() as uow:
        uow.projects.create(
            p.model_copy(update={"id": ghost_proj_id, "slug": "ghost-rolled-back", "name": "Ghost"})
        )
        uow.audit.append(
            AuditEventDTO(
                id=str(uuid.uuid4()),
                project_id=ghost_proj_id,
                actor_client_id="admin",
                origin="test",
                entity_type=EntityType.PROJECT,
                entity_id=ghost_proj_id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={},
                created_at=now,
            )
        )
        uow.sync_events.record_inbox_event(
            event_id=dup_event_id,
            schema_version="1.0",
            project_id=p.id,
            origin_client_id="local",
            entity_type=EntityType.PROJECT,
            entity_id=p.id,
            operation=OperationType.UPDATE,
            entity_revision=1,
            payload_hash=compute_payload_hash({"a": 1}),
            status="ACKNOWLEDGED",
            processed_at=now,
        )
        uow.commit()

    with svc.uow() as uow:
        assert uow.projects.get_by_id(ghost_proj_id) is None
        assert uow.audit.query(project_id=ghost_proj_id, limit=10) == []


def test_frozen_immutability_supersession_and_concurrent_revision(
    container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = container
    p = svc.projects.register(admin_caller, ProjectCreate(slug="imm-proj", name="Immutability"))
    dec = svc.decisions.create(
        admin_caller,
        DecisionCreate(project_id=p.id, key="ADR-IMM-01", title="DB", rationale="Old choice"),
    )
    with pytest.raises(ConflictError):
        svc.decisions.update(
            admin_caller, dec.id, DecisionUpdate(expected_revision=99, rationale="Stale")
        )
    for rev, st in ((1, RecordState.PROPOSED), (2, RecordState.APPROVED), (3, RecordState.FROZEN)):
        dec = svc.decisions.transition(
            admin_caller, dec.id, DecisionTransition(expected_revision=rev, target_state=st)
        )
    with pytest.raises(ImmutableRecordError):
        svc.decisions.update(
            admin_caller, dec.id, DecisionUpdate(expected_revision=4, rationale="Overwrite!")
        )
    new_dec = svc.decisions.supersede(
        admin_caller,
        dec.id,
        DecisionSupersede(
            expected_revision=4,
            title="DB v2",
            rationale="Local persistent SurrealDB",
            reason="Retire cloud database architecture",
        ),
    )
    old_after = svc.decisions.get(admin_caller, dec.id)
    assert old_after.state == RecordState.SUPERSEDED
    assert old_after.superseded_by_id == new_dec.id
    assert new_dec.supersedes_id == dec.id
    assert new_dec.revision == 5


def test_bm25_search_ranking_isolation_and_benchmark(
    container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = container
    p1 = svc.projects.register(admin_caller, ProjectCreate(slug="fts-a", name="FTS A"))
    p2 = svc.projects.register(admin_caller, ProjectCreate(slug="fts-b", name="FTS B"))

    svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p1.id, key="search/spec", title="Old", content="Deprecated quantumwidget"
        ),
    )
    ctx_latest = svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p1.id,
            key="search/spec",
            title="SurrealDB Local Persistence",
            content="SurrealDB SurrealDB RocksDB BM25 search and atomic transactions.",
        ),
    )
    ctx_mid = svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p1.id, key="notes/db", title="Notes", content="Brief mention of SurrealDB."
        ),
    )
    for i in range(9):
        svc.context.publish(
            admin_caller,
            ContextRecordCreate(
                project_id=p1.id,
                key=f"noise/{i}",
                title=f"Unrelated topic {i}",
                content=f"Boilerplate documentation entry {i}.",
            ),
        )
    svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p2.id, key="secret/sr", title="SurrealDB Beta", content="SurrealDB private"
        ),
    )

    assert svc.context.search(admin_caller, p1.id, "quantumwidget") == []
    hits = svc.context.search(admin_caller, p1.id, "SurrealDB")
    assert [h.id for h in hits] == [ctx_latest.id, ctx_mid.id]
    assert svc.context.search(admin_caller, p1.id, "'; REMOVE TABLE projects; --") == []

    latencies_ms: list[float] = []
    for _ in range(20):
        t0 = time.perf_counter()
        res = svc.context.search(admin_caller, p1.id, "SurrealDB")
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert res[0].id == ctx_latest.id
    latencies_ms.sort()
    p95_ms = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
    assert p95_ms < 2000.0


def test_fastapi_and_36_mcp_tools_over_local_surrealdb(
    container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = container
    p1 = svc.projects.register(admin_caller, ProjectCreate(slug="api-p1", name="API P1"))
    p2 = svc.projects.register(admin_caller, ProjectCreate(slug="api-p2", name="API P2"))
    _, key_p1 = svc.auth.issue_credential(
        admin_caller, client_id="sr-api-p1", label="P1 Key", is_admin=False
    )
    svc.auth.grant_membership(
        admin_caller, project_id=p1.id, client_id="sr-api-p1", role=Role.AGENT
    )

    app = create_app(
        svc.settings,
        container=svc,
        mount_mcp=True,
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
    )
    with TestClient(app) as client:
        assert client.get("/health").json()["mode"] == "local-only"
        assert client.get("/ready").json() == {
            "status": "ready",
            "database": "ok",
            "backend": "surrealdb",
        }
        # Cloud sync endpoints retired
        assert client.post("/api/v1/sync/ingest", json={}).status_code in (404, 405, 401)
        assert client.post("/api/v1/sync/trigger", json={}).status_code in (404, 405, 401)

        h_p1 = {"Authorization": f"Bearer {key_p1}"}
        assert [
            p["id"] for p in client.get("/api/v1/projects", headers=h_p1).json()["projects"]
        ] == [p1.id]
        assert client.get(f"/api/v1/projects/{p2.id}", headers=h_p1).status_code == 403
        assert client.get("/api/v1/backups", headers=h_p1).status_code == 403
        svc.auth.revoke_credential(admin_caller, "sr-api-p1")
        assert client.get("/api/v1/projects", headers=h_p1).status_code == 401

    mcp_server = create_mcp_server(
        svc,
        default_caller_factory=lambda: admin_caller,
        allowed_hosts=["127.0.0.1", "localhost"],
    )

    async def _verify_mcp() -> list[str]:
        async with create_connected_server_and_client_session(mcp_server) as session:
            tools_resp = await session.list_tools()
            names = [t.name for t in tools_resp.tools]
            res = await session.call_tool("project_list", {})
            assert not res.isError
            return names

    names = asyncio.run(_verify_mcp())
    assert "sync_trigger" not in names
    assert "decision_list" in names
    assert {"backup_create", "backup_list", "backup_verify_restore", "backup_retention"}.issubset(
        names
    )
    assert len(names) == 37
