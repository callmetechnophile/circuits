"""M6 tests: deterministic policy, cross-client E2E, backup/restore, rate limits, & p95 latency."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.app import create_app
from ecb.config import Settings
from ecb.domain.enums import EntityType, HandoffStatus, OperationType, RecordState, Role, TestStatus
from ecb.domain.exceptions import PolicyDeniedError
from ecb.domain.models import (
    ContextRecordCreate,
    DecisionCreate,
    DecisionTransition,
    ExperimentCreate,
    HandoffCreate,
    HandoffStatusUpdate,
    ImplementationReportCreate,
    ProjectCreate,
    SpecificationCreate,
    SpecificationTransition,
    TestRunCreate,
)
from ecb.policies.engine import evaluate_policy
from ecb.security.context import CallerContext
from ecb.services.container import build_container
from ecb.synchronization.engine import InProcessCloudTransport


def test_deterministic_policy_matrix() -> None:
    proj_id = "11111111-1111-1111-1111-111111111111"
    other_id = "22222222-2222-2222-2222-222222222222"

    reader = CallerContext(
        "r", roles=frozenset({Role.READER}), allowed_project_ids=frozenset({proj_id})
    )
    agent = CallerContext(
        "a", roles=frozenset({Role.AGENT}), allowed_project_ids=frozenset({proj_id})
    )
    maintainer = CallerContext(
        "m", roles=frozenset({Role.MAINTAINER}), allowed_project_ids=frozenset({proj_id})
    )
    admin = CallerContext("adm", roles=frozenset({Role.ADMIN}), is_admin=True)

    # Cross-project always denied for non-admins
    assert not evaluate_policy(
        agent, entity_type=EntityType.HANDOFF, operation=OperationType.CREATE, project_id=other_id
    ).allowed
    # Reader cannot mutate
    assert not evaluate_policy(
        reader,
        entity_type=EntityType.CONTEXT_RECORD,
        operation=OperationType.CREATE,
        project_id=proj_id,
    ).allowed
    # Agent autonomous writes permitted
    assert evaluate_policy(
        agent,
        entity_type=EntityType.IMPLEMENTATION_REPORT,
        operation=OperationType.CREATE,
        project_id=proj_id,
    ).allowed
    assert evaluate_policy(
        agent, entity_type=EntityType.TEST_RUN, operation=OperationType.CREATE, project_id=proj_id
    ).allowed
    assert evaluate_policy(
        agent,
        entity_type=EntityType.SPECIFICATION,
        operation=OperationType.CREATE,
        project_id=proj_id,
        target_state=RecordState.PROPOSED,
    ).allowed
    # Agent CANNOT approve, freeze, supersede, or manage credentials
    assert not evaluate_policy(
        agent,
        entity_type=EntityType.DECISION,
        operation=OperationType.TRANSITION,
        project_id=proj_id,
        current_state=RecordState.PROPOSED,
        target_state=RecordState.APPROVED,
    ).allowed
    assert not evaluate_policy(
        agent,
        entity_type=EntityType.DECISION,
        operation=OperationType.SUPERSEDE,
        project_id=proj_id,
        current_state=RecordState.FROZEN,
    ).allowed
    assert not evaluate_policy(
        agent, entity_type=EntityType.CLIENT_CREDENTIAL, operation=OperationType.REVOKE
    ).allowed
    # Maintainer may approve/freeze, but CANNOT revoke credentials
    assert evaluate_policy(
        maintainer,
        entity_type=EntityType.DECISION,
        operation=OperationType.TRANSITION,
        project_id=proj_id,
        current_state=RecordState.PROPOSED,
        target_state=RecordState.FROZEN,
    ).allowed
    assert not evaluate_policy(
        maintainer, entity_type=EntityType.CLIENT_CREDENTIAL, operation=OperationType.REVOKE
    ).allowed
    # Nobody can edit FROZEN record in place (not even admin!)
    assert not evaluate_policy(
        admin,
        entity_type=EntityType.DECISION,
        operation=OperationType.UPDATE,
        project_id=proj_id,
        current_state=RecordState.FROZEN,
    ).allowed


def test_end_to_end_cross_client_sync_review_intelligence_and_backup(
    tmp_path: Path, admin_caller: CallerContext
) -> None:
    local_db = tmp_path / "local_e2e.db"
    cloud_db = tmp_path / "cloud_e2e.db"
    backup_db = tmp_path / "local_backup.db"
    local_url = f"sqlite:///{local_db.as_posix()}"
    cloud_url = f"sqlite:///{cloud_db.as_posix()}"

    local = build_container(Settings(database_url=local_url, node_mode="local"))
    cloud = build_container(Settings(database_url=cloud_url, node_mode="cloud"))
    try:
        # Register project as admin, create agent & maintainer identities
        proj = local.projects.register(
            admin_caller, ProjectCreate(slug="e2e-circuits", name="E2E CIRCUITS")
        )
        maintainer = CallerContext(
            client_id="maintainer-1",
            origin="local",
            roles=frozenset({Role.MAINTAINER}),
            allowed_project_ids=frozenset({proj.id}),
        )
        agent = CallerContext(
            client_id="antigravity-agent",
            origin="stdio",
            roles=frozenset({Role.AGENT}),
            allowed_project_ids=frozenset({proj.id}),
        )

        # Agent proposes spec & decision autonomously
        spec = local.specs.create(
            agent,
            SpecificationCreate(
                project_id=proj.id,
                key="SPEC-E2E",
                title="E2E Pipeline",
                body="Autonomous coordination spec.",
                state=RecordState.PROPOSED,
            ),
        )
        dec = local.decisions.create(
            agent,
            DecisionCreate(
                project_id=proj.id,
                key="ADR-E2E",
                title="Use Policy Engine",
                rationale="Deterministic authority checks",
                state=RecordState.PROPOSED,
            ),
        )
        # Agent CANNOT approve/freeze its own proposal
        with pytest.raises(PolicyDeniedError):
            local.specs.transition(
                agent,
                spec.id,
                SpecificationTransition(expected_revision=1, target_state=RecordState.APPROVED),
            )
        with pytest.raises(PolicyDeniedError):
            local.decisions.transition(
                agent,
                dec.id,
                DecisionTransition(expected_revision=1, target_state=RecordState.APPROVED),
            )

        # Maintainer approves & freezes decision
        spec = local.specs.transition(
            maintainer,
            spec.id,
            SpecificationTransition(expected_revision=1, target_state=RecordState.APPROVED),
        )
        dec = local.decisions.transition(
            maintainer,
            dec.id,
            DecisionTransition(expected_revision=1, target_state=RecordState.APPROVED),
        )
        dec = local.decisions.transition(
            maintainer,
            dec.id,
            DecisionTransition(expected_revision=2, target_state=RecordState.FROZEN),
        )

        # Create handoff -> agent marks IN_PROGRESS -> publishes report, test run, experiment
        handoff = local.coordination.create_handoff(
            maintainer,
            HandoffCreate(
                project_id=proj.id,
                title="Implement E2E module",
                summary="Deliver tested implementation.",
                spec_ids=[spec.id],
                decision_ids=[dec.id],
                acceptance_criteria=["Tests pass", "Audit complete"],
            ),
        )
        handoff = local.coordination.update_handoff_status(
            agent,
            handoff.id,
            HandoffStatusUpdate(
                expected_revision=1, status=HandoffStatus.IN_PROGRESS, note="Starting work"
            ),
        )
        report = local.coordination.publish_report(
            agent,
            ImplementationReportCreate(
                project_id=proj.id,
                handoff_id=handoff.id,
                title="E2E Implementation Report",
                summary="Completed module.",
                commit_sha="deadbeef",
                branch="main",
                changed_files=["ecb/policies/engine.py"],
                verification_summary="All unit/integration tests passed.",
            ),
        )
        local.coordination.publish_test_run(
            agent,
            TestRunCreate(
                project_id=proj.id,
                report_id=report.id,
                suite_name="pytest-e2e",
                command="pytest -v",
                status=TestStatus.PASSED,
                passed_count=50,
                failed_count=0,
                duration_ms=1200.0,
                commit_sha="deadbeef",
            ),
        )
        local.coordination.publish_experiment(
            agent,
            ExperimentCreate(
                project_id=proj.id,
                title="Latency Probe",
                hypothesis="SQLite FTS5 p95 < 300ms",
                evidence_kind="measured",
                commit_sha="deadbeef",
                results={"sample_size": 50},
            ),
        )
        handoff = local.coordination.update_handoff_status(
            agent,
            handoff.id,
            HandoffStatusUpdate(
                expected_revision=2, status=HandoffStatus.COMPLETED, note="Verified"
            ),
        )

        # Commit provenance lookup (no shell execution)
        lookup = local.coordination.commit_lookup(agent, proj.id, "deadbeef")
        assert len(lookup["reports"]) == 1
        assert len(lookup["test_runs"]) == 1
        assert len(lookup["experiments"]) == 1

        # Aggregated project state & deterministic review
        state = local.coordination.project_state_summary(agent, proj.id)
        assert state["decisions"]["frozen"] == 1
        assert state["handoffs"]["completed"] == 1
        assert state["test_runs"]["passed"] == 1

        review = local.coordination.architecture_review(agent, proj.id)
        assert "not verified facts" in review["disclaimer"].lower()
        for f in review["findings"]:
            assert "SUGGESTION" in f["classification"]

        # Contradiction detection clean on valid single active key
        contradictions = local.intelligence.detect_contradictions(agent, proj.id)
        assert contradictions["contradictions"] == []

        # Sync local -> cloud and verify another client reads it from cloud
        transport = InProcessCloudTransport(cloud.sync.inbox, admin_caller)
        summary = local.sync.trigger(admin_caller, transport, ignore_backoff=True)
        assert summary.acknowledged >= 10
        assert summary.conflicts == 0

        cloud_reader = CallerContext(
            client_id="remote-reader",
            origin="http",
            roles=frozenset({Role.READER}),
            allowed_project_ids=frozenset({proj.id}),
        )
        assert cloud.projects.get(cloud_reader, proj.id).slug == "e2e-circuits"
        assert cloud.decisions.get(cloud_reader, dec.id).state == RecordState.FROZEN

        # Audit trail covers all mutations
        audit_events = local.audit.query(admin_caller, project_id=proj.id, limit=200)
        assert len(audit_events) >= 12

        # SQLite online backup + integrity check + restore verification
        src = sqlite3.connect(str(local_db))
        dst = sqlite3.connect(str(backup_db))
        try:
            src.backup(dst)
            integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
            assert integrity == "ok"
        finally:
            dst.close()
            src.close()

        restored_url = f"sqlite:///{backup_db.as_posix()}"
        restored = build_container(Settings(database_url=restored_url, node_mode="local"))
        try:
            assert restored.projects.get(admin_caller, proj.id).slug == "e2e-circuits"
            assert restored.decisions.get(admin_caller, dec.id).state == RecordState.FROZEN
        finally:
            restored.close()
    finally:
        local.close()
        cloud.close()


def test_http_rate_limiting_and_admin_revocation(
    sqlite_url: str, admin_caller: CallerContext
) -> None:
    container = build_container(
        Settings(
            database_url=sqlite_url,
            node_mode="cloud",
            auth_enabled=True,
            rate_limit_per_minute=3,
            allowed_hosts="127.0.0.1,localhost,testserver",
        )
    )
    try:
        _, key_admin = container.auth.issue_credential(
            admin_caller, client_id="adm-rl", label="Admin", is_admin=True
        )
        _, key_user = container.auth.issue_credential(
            admin_caller, client_id="usr-rl", label="User", is_admin=False
        )
        app = create_app(
            container.settings,
            container=container,
            mount_mcp=False,
            allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        )
        with TestClient(app) as client:
            h_user = {"Authorization": f"Bearer {key_user}"}
            h_admin = {"Authorization": f"Bearer {key_admin}"}
            assert client.get("/api/v1/projects", headers=h_user).status_code == 200
            assert client.get("/api/v1/projects", headers=h_user).status_code == 200
            assert client.get("/api/v1/projects", headers=h_user).status_code == 200
            r_limited = client.get("/api/v1/projects", headers=h_user)
            assert r_limited.status_code == 429
            assert r_limited.json()["error"]["code"] == "RATE_LIMITED"

            # Admin revokes user via API; non-admin cannot revoke
            r_forbidden = client.post("/api/v1/admin/credentials/adm-rl/revoke", headers=h_user)
            assert r_forbidden.status_code == 429 or r_forbidden.status_code == 403
            r_rev = client.post("/api/v1/admin/credentials/usr-rl/revoke", headers=h_admin)
            assert r_rev.status_code == 200
            assert r_rev.json()["is_revoked"] is True

            # Verify READER caller cannot mutate DRAFT spec or decision or bind workspace
            reader = CallerContext(
                client_id="ro-audit",
                origin="test",
                roles=frozenset({Role.READER}),
                allowed_project_ids=frozenset(),
            )
            proj = container.projects.register(
                admin_caller, ProjectCreate(slug="ro-guard", name="RO Guard")
            )
            spec = container.specs.create(
                admin_caller,
                SpecificationCreate(
                    project_id=proj.id, key="SPEC-RO", title="Draft", body="Original"
                ),
            )
            dec = container.decisions.create(
                admin_caller,
                DecisionCreate(
                    project_id=proj.id, key="ADR-RO", title="Draft", rationale="Original"
                ),
            )
            scoped_reader = reader.with_project(proj.id)
            from ecb.domain.models import DecisionUpdate, SpecificationUpdate, WorkspaceCreate

            with pytest.raises(PolicyDeniedError):
                container.specs.update(
                    scoped_reader, spec.id, SpecificationUpdate(expected_revision=1, body="Hack")
                )
            with pytest.raises(PolicyDeniedError):
                container.decisions.update(
                    scoped_reader,
                    dec.id,
                    DecisionUpdate(expected_revision=1, rationale="Hack"),
                )
            with pytest.raises(PolicyDeniedError):
                container.projects.register_workspace(
                    scoped_reader,
                    WorkspaceCreate(project_id=proj.id, name="ro-ws", local_path="D:/ro/hack"),
                )
    finally:
        container.close()


def test_measure_local_context_retrieval_p95(sqlite_url: str, admin_caller: CallerContext) -> None:
    container = build_container(Settings(database_url=sqlite_url, node_mode="local"))
    try:
        proj = container.projects.register(
            admin_caller, ProjectCreate(slug="perf-proj", name="Perf Test")
        )
        for i in range(40):
            container.context.publish(
                admin_caller,
                ContextRecordCreate(
                    project_id=proj.id,
                    key=f"note/{i}",
                    title=f"Architecture Note {i}",
                    content=f"Radar signal processing filter bank stage {i} specification.",
                    category="architecture",
                ),
            )
        latencies_ms: list[float] = []
        for _ in range(30):
            t0 = time.perf_counter()
            ranked = container.intelligence.ranked_search(
                admin_caller, proj.id, "radar filter bank", limit=10
            )
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert len(ranked) == 10
        latencies_ms.sort()
        p95_ms = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
        print(f"MEASURED_LOCAL_CONTEXT_SEARCH_P95_MS={p95_ms:.3f}")
        assert p95_ms < 300.0
    finally:
        container.close()
