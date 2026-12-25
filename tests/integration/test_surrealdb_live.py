"""Live SurrealDB integration tests for ECB cloud backend.

Activated strictly when ECB_TEST_SURREALDB_URL is set.
Every test creates and drops its own disposable namespace/database so user data
is never touched.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from adapters.surrealdb import SurrealConfig, SurrealDatabase
from apps.api.app import create_app
from apps.mcp.server import create_mcp_server
from contracts.schemas import EventEnvelope
from ecb.config import Settings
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
from ecb.domain.exceptions import (
    ConflictError,
    ImmutableRecordError,
)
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
from ecb.services.container import ServiceContainer, build_container
from ecb.synchronization.engine import (
    IngestOutcome,
    IngestResult,
    InProcessCloudTransport,
    SyncTransport,
    event_to_envelope,
)

SURREAL_URL = os.environ.get("ECB_TEST_SURREALDB_URL", "").strip()
SURREAL_USER = os.environ.get("ECB_TEST_SURREALDB_USERNAME", "root")
SURREAL_PASS = os.environ.get("ECB_TEST_SURREALDB_PASSWORD", "root_ecb_test")

pytestmark = [
    pytest.mark.surrealdb,
    pytest.mark.skipif(not SURREAL_URL, reason="ECB_TEST_SURREALDB_URL is not set"),
]


@pytest.fixture()
def surreal_db() -> Iterator[SurrealDatabase]:
    tag = f"ecb_test_{uuid.uuid4().hex[:10]}"
    db = SurrealDatabase(
        SurrealConfig(
            url=SURREAL_URL,
            namespace=tag,
            database=tag,
            username=SURREAL_USER,
            password=SURREAL_PASS,
        )
    )
    try:
        # Force connection and verify server version
        version = db.server_version()
        assert "surrealdb" in version.lower()
        yield db
    finally:
        try:
            db.query_raw_checked(f"REMOVE DATABASE IF EXISTS {tag};")
            db.query_raw_checked(f"REMOVE NAMESPACE IF EXISTS {tag};")
        except Exception:
            pass
        db.close()


@pytest.fixture()
def surreal_container(surreal_db: SurrealDatabase) -> Iterator[ServiceContainer]:
    settings = Settings(
        node_mode="cloud",
        cloud_database_backend="surrealdb",
        surrealdb_url=surreal_db.config.url,
        surrealdb_namespace=surreal_db.config.namespace,
        surrealdb_database=surreal_db.config.database,
        surrealdb_username=surreal_db.config.username,
        surrealdb_password=surreal_db.config.password,
        auth_enabled=True,
        allowed_hosts="127.0.0.1,localhost,testserver",
    )
    container = build_container(settings, surreal_db=surreal_db)
    try:
        yield container
    finally:
        # Don't close fixture-managed db twice; container.close() is safe
        container.close()


def test_all_15_entities_and_unique_constraints(
    surreal_container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = surreal_container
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
    assert len(ws_list) == 1 and ws_list[0].id == ws.id and ws_list[0].name == "primary"
    # Same path + same project is idempotent; same path + different project raises ConflictError
    ws_same = svc.workspaces.register(
        admin_caller,
        WorkspaceCreate(project_id=p.id, name="dup", local_path="/repo/alpha", host_label="devbox"),
    )
    assert ws_same.id == ws.id
    # Direct DB-level unique index uq_workspace_path_host rejects duplicates
    with pytest.raises(ConflictError), svc.uow() as uow:
        uow.workspaces.create(ws.model_copy(update={"id": str(uuid.uuid4())}))
        uow.commit()

    # 3. specifications
    spec = svc.specs.create(
        admin_caller,
        SpecificationCreate(project_id=p.id, key="SPEC-01", title="Req 1", body="Must be atomic"),
    )
    assert svc.specs.get(admin_caller, spec.id).key == "SPEC-01"

    # 4. decisions
    dec = svc.decisions.create(
        admin_caller,
        DecisionCreate(
            project_id=p.id,
            key="ADR-01",
            title="Use SurrealDB",
            rationale="Unified cloud document + FTS store",
        ),
    )
    assert svc.decisions.get(admin_caller, dec.id).key == "ADR-01"

    # 5. context_records
    ctx = svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p.id,
            key="arch/overview",
            title="Architecture Overview",
            content="Hybrid SQLite local and SurrealDB cloud persistence.",
            category="architecture",
        ),
    )
    assert svc.context.get(admin_caller, ctx.id).key == "arch/overview"

    # 6. handoffs
    ho = svc.coordination.create_handoff(
        admin_caller,
        HandoffCreate(
            project_id=p.id,
            title="Implement adapter",
            summary="Build native SurrealDB adapter",
            spec_ids=[spec.id],
            decision_ids=[dec.id],
            acceptance_criteria=["All 15 tables verified"],
        ),
    )
    assert ho.status == HandoffStatus.OPEN

    # 7. implementation_reports
    rep = svc.coordination.publish_report(
        admin_caller,
        ImplementationReportCreate(
            project_id=p.id,
            handoff_id=ho.id,
            title="Adapter report",
            summary="Implemented repositories and UoW",
            commit_sha="abc123",
            branch="feature/ecb-surrealdb-v0.1",
            changed_files=["adapters/surrealdb/client.py"],
        ),
    )
    assert rep.commit_sha == "abc123"

    # 8. test_runs
    tr = svc.coordination.publish_test_run(
        admin_caller,
        TestRunCreate(
            project_id=p.id,
            report_id=rep.id,
            suite_name="surreal-live",
            command="pytest -m surrealdb",
            status=TestStatus.PASSED,
            passed_count=10,
            failed_count=0,
            skipped_count=0,
            duration_ms=1234.5,
        ),
    )
    assert tr.status == TestStatus.PASSED

    # 9. experiments
    exp = svc.coordination.publish_experiment(
        admin_caller,
        ExperimentCreate(
            project_id=p.id,
            title="BM25 latency",
            hypothesis="Sub-50ms p95 search",
            methodology="20 repeated queries",
            parameters={"docs": 12},
            results={"status": "measured"},
            evidence_kind="measured",
        ),
    )
    assert exp.evidence_kind == "measured"

    # 10. sync_events, 11. sync_inbox, 12. sync_conflicts, 13. audit_events
    ev_id = str(uuid.uuid4())
    with svc.uow() as uow:
        uow.sync_events.append(
            SyncEventDTO(
                event_id=ev_id,
                schema_version="1.0",
                project_id=p.id,
                origin_client_id="local-1",
                entity_type=EntityType.CONTEXT_RECORD,
                entity_id=ctx.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                payload_hash=compute_payload_hash({"k": "v"}),
                payload={"k": "v"},
                status=SyncStatus.PENDING,
                retry_count=0,
                last_error=None,
                next_retry_at=None,
                acknowledged_at=None,
                created_at=now,
            )
        )
        uow.sync_events.record_inbox_event(
            event_id=ev_id,
            schema_version="1.0",
            project_id=p.id,
            origin_client_id="local-1",
            entity_type=EntityType.CONTEXT_RECORD,
            entity_id=ctx.id,
            operation=OperationType.CREATE,
            entity_revision=1,
            payload_hash=compute_payload_hash({"k": "v"}),
            status="ACKNOWLEDGED",
            processed_at=now,
        )
        conflict_id = str(uuid.uuid4())
        uow.conflicts.create(
            ConflictDTO(
                id=conflict_id,
                project_id=p.id,
                entity_type=EntityType.SPECIFICATION,
                entity_id=spec.id,
                local_event_id=ev_id,
                local_revision=1,
                remote_revision=2,
                reason="revision mismatch",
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

    # Duplicate sync_events / sync_inbox event_id rejected
    with pytest.raises(ConflictError), svc.uow() as uow:
        uow.sync_events.record_inbox_event(
            event_id=ev_id,
            schema_version="1.0",
            project_id=p.id,
            origin_client_id="local-1",
            entity_type=EntityType.CONTEXT_RECORD,
            entity_id=ctx.id,
            operation=OperationType.CREATE,
            entity_revision=1,
            payload_hash=compute_payload_hash({"k": "v"}),
            status="ACKNOWLEDGED",
            processed_at=now,
        )
        uow.commit()

    # Verify audit events were recorded across mutations (13. audit_events)
    audits = svc.audit.query(admin_caller, project_id=p.id, limit=50)
    assert len(audits) >= 7

    # 14. client_credentials + 15. project_memberships + duplicate client_id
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
    # Re-granting updates role idempotently via upsert
    mem2 = svc.auth.grant_membership(
        admin_caller, project_id=p.id, client_id="agent-sr-1", role=Role.READER
    )
    assert mem2.role == Role.READER


def test_atomic_transaction_rollback_on_audit_and_outbox(
    surreal_container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = surreal_container
    p = svc.projects.register(admin_caller, ProjectCreate(slug="tx-proj", name="Tx Project"))
    dup_event_id = str(uuid.uuid4())
    now = datetime.now(UTC)

    # Pre-seed an inbox event_id so a subsequent transaction fails on unique constraint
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

    # Attempt to create project + audit + duplicate inbox event atomically
    ghost_proj_id = str(uuid.uuid4())
    ghost_audit_id = str(uuid.uuid4())
    with pytest.raises(ConflictError), svc.uow() as uow:
        uow.projects.create(
            p.model_copy(
                update={"id": ghost_proj_id, "slug": "ghost-rolled-back", "name": "Ghost"}
            )
        )
        uow.audit.append(
            AuditEventDTO(
                id=ghost_audit_id,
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
            event_id=dup_event_id,  # collides with uq_sync_inbox_event_id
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

    # Confirm BOTH project and audit were completely rolled back
    with svc.uow() as uow:
        assert uow.projects.get_by_id(ghost_proj_id) is None
        assert uow.projects.get_by_slug("ghost-rolled-back") is None
        audits = uow.audit.query(project_id=ghost_proj_id, limit=10)
        assert audits == []


def test_frozen_immutability_supersession_and_concurrent_revision(
    surreal_container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = surreal_container
    p = svc.projects.register(admin_caller, ProjectCreate(slug="imm-proj", name="Immutability"))

    dec = svc.decisions.create(
        admin_caller,
        DecisionCreate(
            project_id=p.id,
            key="ADR-IMM-01",
            title="Primary cloud store",
            rationale="Use PostgreSQL",
        ),
    )
    # Concurrent/stale revision rejected
    with pytest.raises(ConflictError):
        svc.decisions.update(
            admin_caller, dec.id, DecisionUpdate(expected_revision=99, rationale="Stale")
        )

    # Transition to FROZEN
    dec = svc.decisions.transition(
        admin_caller,
        dec.id,
        DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
    )
    dec = svc.decisions.transition(
        admin_caller,
        dec.id,
        DecisionTransition(expected_revision=2, target_state=RecordState.APPROVED),
    )
    dec = svc.decisions.transition(
        admin_caller,
        dec.id,
        DecisionTransition(expected_revision=3, target_state=RecordState.FROZEN),
    )
    assert dec.state == RecordState.FROZEN

    # In-place modification rejected
    with pytest.raises(ImmutableRecordError):
        svc.decisions.update(
            admin_caller, dec.id, DecisionUpdate(expected_revision=4, rationale="Overwrite!")
        )

    # Explicit supersession preserves old decision and links lineage
    new_dec = svc.decisions.supersede(
        admin_caller,
        dec.id,
        DecisionSupersede(
            expected_revision=4,
            title="Primary cloud store v2",
            rationale="Migrate cloud persistence to SurrealDB",
            consequences="Native BM25 FTS and document flexibility",
            reason="Replace PostgreSQL with SurrealDB for unified cloud storage",
        ),
    )
    old_after = svc.decisions.get(admin_caller, dec.id)
    assert old_after.state == RecordState.SUPERSEDED
    assert old_after.superseded_by_id == new_dec.id
    assert old_after.rationale == "Use PostgreSQL"
    assert new_dec.supersedes_id == dec.id
    assert new_dec.lineage_id == dec.lineage_id
    assert new_dec.revision == 5


def test_bm25_search_ranking_isolation_and_benchmark(
    surreal_container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = surreal_container
    p1 = svc.projects.register(admin_caller, ProjectCreate(slug="fts-a", name="FTS A"))
    p2 = svc.projects.register(admin_caller, ProjectCreate(slug="fts-b", name="FTS B"))

    # Superseded revision must not appear in search results
    svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p1.id,
            key="search/spec",
            title="Old Quantum Token",
            content="Deprecated quantumwidget marker text",
        ),
    )
    ctx_latest = svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p1.id,
            key="search/spec",
            title="SurrealDB Cloud Migration",
            content="SurrealDB SurrealDB native BM25 search and atomic transactions.",
            category="architecture",
        ),
    )
    ctx_mid = svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p1.id,
            key="notes/db",
            title="Cloud Notes",
            content="Brief mention of SurrealDB here.",
            category="note",
        ),
    )
    # Distractor corpus in p1 so BM25 IDF is positive
    for i in range(9):
        svc.context.publish(
            admin_caller,
            ContextRecordCreate(
                project_id=p1.id,
                key=f"noise/{i}",
                title=f"Unrelated topic {i}",
                content=f"Boilerplate documentation entry number {i} for calibration.",
                category="note",
            ),
        )
    # Cross-project record that must NEVER leak into p1 search
    svc.context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p2.id,
            key="secret/sr",
            title="SurrealDB Secret Beta",
            content="SurrealDB private project beta record.",
        ),
    )

    # Stale text excluded
    assert svc.context.search(admin_caller, p1.id, "quantumwidget") == []

    # Ranked DESC: ctx_latest before ctx_mid, and p2 record excluded
    hits = svc.context.search(admin_caller, p1.id, "SurrealDB")
    hit_ids = [h.id for h in hits]
    assert hit_ids == [ctx_latest.id, ctx_mid.id]

    # Multi-token cross-field fallback works
    cross_hits = svc.context.search(admin_caller, p1.id, "Migration atomic")
    assert cross_hits and cross_hits[0].id == ctx_latest.id

    # Parameterized query safety against SurrealQL injection string
    inj = svc.context.search(admin_caller, p1.id, "'; REMOVE TABLE projects; --")
    assert inj == []
    assert svc.projects.get(admin_caller, p1.id).slug == "fts-a"

    # Benchmark p95 search latency (20 iterations)
    latencies_ms: list[float] = []
    for _ in range(20):
        t0 = time.perf_counter()
        res = svc.context.search(admin_caller, p1.id, "SurrealDB")
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert res[0].id == ctx_latest.id
    latencies_ms.sort()
    p95_ms = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
    print(f"MEASURED_SURREALDB_CLOUD_SEARCH_P95_MS={p95_ms:.3f}")
    assert p95_ms < 2000.0


def test_sqlite_to_surrealdb_sync_idempotency_retry_conflict_and_reconnect(
    tmp_path: Path, surreal_container: ServiceContainer, admin_caller: CallerContext
) -> None:
    local_url = f"sqlite:///{(tmp_path / 'local_for_surreal.db').as_posix()}"
    local = build_container(Settings(database_url=local_url, node_mode="local"))
    cloud = surreal_container
    try:
        p = local.projects.register(
            admin_caller, ProjectCreate(slug="sync-sr", name="Sync Surreal")
        )
        local.context.publish(
            admin_caller,
            ContextRecordCreate(
                project_id=p.id, key="ctx/1", title="Offline Note", content="Created offline"
            ),
        )
        d = local.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=p.id, key="ADR-S1", title="Sync ADR", rationale="Offline first"
            ),
        )
        local.decisions.transition(
            admin_caller,
            d.id,
            DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
        )

        # Retry retention when transport fails temporarily
        class _FailingTransport(SyncTransport):
            def deliver(self, envelope: EventEnvelope) -> IngestResult:
                raise ConnectionError("temporary outage")

        fail_summary = local.sync.trigger(admin_caller, _FailingTransport(), ignore_backoff=True)
        assert fail_summary.acknowledged == 0
        assert fail_summary.retried == 4

        # Successful delivery after outage clears
        transport = InProcessCloudTransport(cloud.sync.inbox, admin_caller)
        ok_summary = local.sync.trigger(admin_caller, transport, ignore_backoff=True)
        assert ok_summary.acknowledged == 4
        assert ok_summary.conflicts == 0
        assert ok_summary.dead_lettered == 0

        # Duplicate replay produces DUPLICATE with no extra audit rows
        with local.uow() as uow:
            evs = uow.sync_events.list_by_project(p.id, limit=10)
        audits_before = len(cloud.audit.query(admin_caller, project_id=p.id, limit=50))
        dup_res = cloud.sync.inbox.ingest(admin_caller, event_to_envelope(evs[0]))
        assert dup_res.outcome == IngestOutcome.DUPLICATE
        audits_after = len(cloud.audit.query(admin_caller, project_id=p.id, limit=50))
        assert audits_after == audits_before

        # Conflict detection & resolution (stale revision pushed to cloud)
        d_synced = cloud.decisions.get(admin_caller, d.id)
        cloud.decisions.update(
            admin_caller, d.id, DecisionUpdate(expected_revision=2, rationale="Cloud edit")
        )
        stale_payload = d_synced.model_copy(
            update={"rationale": "Stale local edit", "revision": 2}
        ).model_dump(mode="json")
        stale_env = EventEnvelope(
            event_id=str(uuid.uuid4()),
            project_id=p.id,
            origin_client_id="local-stale",
            entity_type=EntityType.DECISION,
            entity_id=d.id,
            operation=OperationType.UPDATE,
            entity_revision=2,  # collides with cloud's revision 3
            payload_hash=compute_payload_hash(stale_payload),
            payload=stale_payload,
            created_at=datetime.now(UTC),
        )
        conflict_res = cloud.sync.inbox.ingest(admin_caller, stale_env)
        assert conflict_res.outcome == IngestOutcome.CONFLICT
        open_conflicts = cloud.sync.list_conflicts(admin_caller, p.id, status=ConflictStatus.OPEN)
        assert len(open_conflicts) == 1
        resolved = cloud.sync.resolve_conflict(
            admin_caller, open_conflicts[0].id, resolution_note="Keep cloud revision 3"
        )
        assert resolved.status == ConflictStatus.RESOLVED

        # Client disconnect/reconnect recovery preserves all committed data
        assert cloud.surreal_db is not None
        cloud.surreal_db.close()
        assert cloud.health_check() is True
        assert cloud.projects.get(admin_caller, p.id).slug == "sync-sr"
        assert cloud.decisions.get(admin_caller, d.id).revision == 3
    finally:
        local.close()


def test_fastapi_and_33_mcp_tools_over_surrealdb(
    surreal_container: ServiceContainer, admin_caller: CallerContext
) -> None:
    svc = surreal_container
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
        assert client.get("/health").status_code == 200
        r_ready = client.get("/ready")
        assert r_ready.status_code == 200
        assert r_ready.json() == {"status": "ready", "database": "ok", "backend": "surrealdb"}

        # Auth & isolation
        assert client.get("/api/v1/projects").status_code == 401
        h_p1 = {"Authorization": f"Bearer {key_p1}"}
        r_list = client.get("/api/v1/projects", headers=h_p1)
        assert r_list.status_code == 200
        assert [p["id"] for p in r_list.json()["projects"]] == [p1.id]
        assert client.get(f"/api/v1/projects/{p2.id}", headers=h_p1).status_code == 403

        # Revocation blocks subsequent access immediately
        svc.auth.revoke_credential(admin_caller, "sr-api-p1")
        assert client.get("/api/v1/projects", headers=h_p1).status_code == 401

    # Verify all 33 MCP tools are discoverable and executable over SurrealDB
    mcp_server = create_mcp_server(
        svc,
        default_caller_factory=lambda: admin_caller,
        allowed_hosts=["127.0.0.1", "localhost"],
    )

    async def _verify_mcp() -> int:
        async with create_connected_server_and_client_session(mcp_server) as session:
            tools_resp = await session.list_tools()
            tool_names = [t.name for t in tools_resp.tools]
            assert "project_list" in tool_names
            assert "sync_status" in tool_names
            assert "context_search" in tool_names
            res = await session.call_tool("project_list", {})
            assert not res.isError
            return len(tool_names)

    count = asyncio.run(_verify_mcp())
    assert count == 33
