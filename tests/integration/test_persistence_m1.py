"""Integration tests for M1 persistence, isolation, immutability, search, audit, and restarts."""

from __future__ import annotations

import pytest

from adapters.surrealdb import SurrealDatabase, apply_surrealdb_schema
from ecb.config import Settings
from ecb.domain.enums import EntityType, OperationType, RecordState, Role
from ecb.domain.exceptions import (
    AuthorizationError,
    ConflictError,
    ImmutableRecordError,
    InvalidTransitionError,
)
from ecb.domain.models import (
    ContextRecordCreate,
    ContextRecordRevise,
    DecisionCreate,
    DecisionSupersede,
    DecisionTransition,
    DecisionUpdate,
    ProjectCreate,
    ProjectUpdate,
    SpecificationCreate,
    SpecificationSupersede,
    SpecificationTransition,
    SpecificationUpdate,
    WorkspaceCreate,
)
from ecb.security.context import CallerContext
from ecb.services.audit_service import AuditService
from ecb.services.context_service import ContextService
from ecb.services.decision_service import DecisionService
from ecb.services.project_service import ProjectService
from ecb.services.spec_service import SpecificationService


def test_migration_creates_all_required_tables(surreal_db: SurrealDatabase) -> None:
    rows = surreal_db.query_rows("INFO FOR DB;")
    tables = set((rows[0].get("tables") or {}).keys()) if rows else set()
    expected = {
        "projects",
        "workspaces",
        "specifications",
        "decisions",
        "context_records",
        "handoffs",
        "implementation_reports",
        "test_runs",
        "experiments",
        "sync_events",
        "sync_inbox",
        "sync_conflicts",
        "audit_events",
        "client_credentials",
        "project_memberships",
    }
    assert expected.issubset(tables)


def test_migration_is_idempotent(surreal_db: SurrealDatabase) -> None:
    apply_surrealdb_schema(surreal_db)
    apply_surrealdb_schema(surreal_db)


def test_project_registration_isolation_and_audit(uow_factory, admin_caller: CallerContext) -> None:
    projects = ProjectService(uow_factory)
    context = ContextService(uow_factory)
    audit = AuditService(uow_factory)

    p1 = projects.register(
        admin_caller, ProjectCreate(slug="alpha", name="Alpha Project", description="First")
    )
    p2 = projects.register(
        admin_caller, ProjectCreate(slug="beta", name="Beta Project", description="Second")
    )

    caller_alpha = CallerContext(
        client_id="client-alpha",
        origin="test",
        roles=frozenset({Role.AGENT}),
        allowed_project_ids=frozenset({p1.id}),
    )

    assert [p.id for p in projects.list_projects(caller_alpha)] == [p1.id]
    assert projects.get(caller_alpha, p1.id).slug == "alpha"

    with pytest.raises(AuthorizationError):
        projects.get(caller_alpha, p2.id)

    c1 = context.publish(
        caller_alpha,
        ContextRecordCreate(
            project_id=p1.id,
            key="arch/notes",
            title="Alpha Notes",
            content="Radar Doppler processing uses matched filters.",
            tags=["radar", "dsp"],
        ),
    )
    c2 = context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=p2.id,
            key="arch/notes",
            title="Beta Notes",
            content="Secret Beta Doppler design must never leak to Alpha.",
        ),
    )

    with pytest.raises(AuthorizationError):
        context.get(caller_alpha, c2.id)
    with pytest.raises(AuthorizationError):
        context.search(caller_alpha, p2.id, "Doppler")
    with pytest.raises(AuthorizationError):
        context.publish(
            caller_alpha,
            ContextRecordCreate(
                project_id=p2.id, key="illegal", title="Nope", content="Cross-project write"
            ),
        )

    hits = context.search(caller_alpha, p1.id, "Doppler")
    assert [h.id for h in hits] == [c1.id]

    alpha_events = audit.query(caller_alpha, project_id=p1.id)
    assert any(e.entity_id == c1.id and e.operation == OperationType.CREATE for e in alpha_events)
    with pytest.raises(AuthorizationError):
        audit.query(caller_alpha, project_id=p2.id)

    # Duplicate slug rejected
    with pytest.raises(ConflictError):
        projects.register(admin_caller, ProjectCreate(slug="alpha", name="Duplicate"))

    # Optimistic concurrency on project update
    updated = projects.update(
        admin_caller, p1.id, ProjectUpdate(expected_revision=1, description="Updated")
    )
    assert updated.revision == 2
    with pytest.raises(ConflictError):
        projects.update(admin_caller, p1.id, ProjectUpdate(expected_revision=1, name="Stale"))

    # Workspace binding rejects cross-project duplicate path
    projects.register_workspace(
        admin_caller,
        WorkspaceCreate(project_id=p1.id, name="ws-alpha", local_path="D:/work/alpha"),
    )
    with pytest.raises(ConflictError):
        projects.register_workspace(
            admin_caller,
            WorkspaceCreate(project_id=p2.id, name="ws-beta", local_path="D:/work/alpha"),
        )


def test_context_revision_history_and_search(uow_factory, admin_caller: CallerContext) -> None:
    projects = ProjectService(uow_factory)
    context = ContextService(uow_factory)

    proj = projects.register(admin_caller, ProjectCreate(slug="ctx-test", name="Context Test"))
    v1 = context.publish(
        admin_caller,
        ContextRecordCreate(
            project_id=proj.id,
            key="protocol/transport",
            title="Transport v1",
            content="Initial transport uses polling fallback.",
            category="architecture",
        ),
    )
    v2 = context.revise(
        admin_caller,
        v1.id,
        ContextRecordRevise(
            expected_revision=1,
            title="Transport v2",
            content="Updated transport uses Streamable HTTP and stdio.",
        ),
    )

    assert v2.revision == 2
    assert v2.lineage_id == v1.lineage_id
    assert v2.is_latest is True

    # Revising stale revision fails
    with pytest.raises(ConflictError):
        context.revise(
            admin_caller, v1.id, ContextRecordRevise(expected_revision=1, content="Stale write")
        )

    hist = context.history(admin_caller, proj.id, "protocol/transport")
    assert [r.revision for r in hist] == [1, 2]
    assert hist[0].is_latest is False
    assert hist[1].is_latest is True

    # Search only returns latest revision
    assert [r.id for r in context.search(admin_caller, proj.id, "Streamable")] == [v2.id]
    assert context.search(admin_caller, proj.id, "polling") == []
    # Punctuation-heavy query does not crash FTS5
    assert isinstance(context.search(admin_caller, proj.id, 'protocol/transport: "HTTP"!'), list)


def test_spec_and_decision_frozen_immutability_and_supersession(
    uow_factory, admin_caller: CallerContext
) -> None:
    projects = ProjectService(uow_factory)
    specs = SpecificationService(uow_factory)
    decisions = DecisionService(uow_factory)
    audit = AuditService(uow_factory)

    proj = projects.register(admin_caller, ProjectCreate(slug="gov-test", name="Gov Test"))

    # Specification lifecycle
    s1 = specs.create(
        admin_caller,
        SpecificationCreate(
            project_id=proj.id, key="SPEC-001", title="Initial Spec", body="Draft spec body"
        ),
    )
    s1 = specs.update(
        admin_caller, s1.id, SpecificationUpdate(expected_revision=1, body="Edited draft body")
    )
    s1 = specs.transition(
        admin_caller,
        s1.id,
        SpecificationTransition(expected_revision=2, target_state=RecordState.PROPOSED),
    )
    s1 = specs.transition(
        admin_caller,
        s1.id,
        SpecificationTransition(expected_revision=3, target_state=RecordState.APPROVED),
    )
    s1 = specs.transition(
        admin_caller,
        s1.id,
        SpecificationTransition(expected_revision=4, target_state=RecordState.FROZEN),
    )

    with pytest.raises(ImmutableRecordError):
        specs.update(admin_caller, s1.id, SpecificationUpdate(expected_revision=5, body="Tamper!"))

    s2 = specs.supersede(
        admin_caller,
        s1.id,
        SpecificationSupersede(
            title="Revised Spec",
            body="New revision body",
            new_state=RecordState.PROPOSED,
            reason="Requirement update from field test",
        ),
    )
    s1_after = specs.get(admin_caller, s1.id)
    assert s1_after.state == RecordState.SUPERSEDED
    assert s1_after.superseded_by_id == s2.id
    assert s1_after.body == "Edited draft body"
    assert s2.supersedes_id == s1.id
    assert s2.revision == s1.revision + 1

    # Decision lifecycle
    d1 = decisions.create(
        admin_caller,
        DecisionCreate(
            project_id=proj.id,
            key="ADR-001",
            title="Use SQLite locally",
            rationale="Offline-first operation",
            consequences="Requires sync worker",
        ),
    )
    d1 = decisions.transition(
        admin_caller,
        d1.id,
        DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
    )
    d1 = decisions.transition(
        admin_caller,
        d1.id,
        DecisionTransition(expected_revision=2, target_state=RecordState.APPROVED),
    )
    d1 = decisions.transition(
        admin_caller,
        d1.id,
        DecisionTransition(expected_revision=3, target_state=RecordState.FROZEN),
    )

    with pytest.raises(ImmutableRecordError):
        decisions.update(
            admin_caller, d1.id, DecisionUpdate(expected_revision=4, rationale="Silent overwrite")
        )
    with pytest.raises(InvalidTransitionError):
        decisions.transition(
            admin_caller,
            d1.id,
            DecisionTransition(expected_revision=4, target_state=RecordState.SUPERSEDED),
        )

    d2 = decisions.supersede(
        admin_caller,
        d1.id,
        DecisionSupersede(
            title="Use SQLite WAL mode locally",
            rationale="Better concurrent read/write during sync",
            consequences="Produces -wal and -shm files",
            new_state=RecordState.APPROVED,
            reason="Concurrency testing findings",
        ),
    )
    d1_after = decisions.get(admin_caller, d1.id)
    assert d1_after.state == RecordState.SUPERSEDED
    assert d1_after.superseded_by_id == d2.id
    assert d1_after.rationale == "Offline-first operation"
    assert d2.supersedes_id == d1.id

    events = audit.query(admin_caller, project_id=proj.id, limit=50)
    ops = {(e.entity_type, e.operation) for e in events}
    assert (EntityType.SPECIFICATION, OperationType.SUPERSEDE) in ops
    assert (EntityType.DECISION, OperationType.SUPERSEDE) in ops


def test_persistence_survives_engine_restart(
    surreal_settings: Settings, admin_caller: CallerContext
) -> None:
    from adapters.surrealdb import SurrealConfig, make_surreal_uow_factory

    cfg = SurrealConfig(
        url=surreal_settings.surrealdb_url,
        namespace=surreal_settings.surrealdb_namespace,
        database=surreal_settings.surrealdb_database,
        username=surreal_settings.surrealdb_username,
        password=surreal_settings.surrealdb_password,
    )
    db1 = SurrealDatabase(cfg)
    apply_surrealdb_schema(db1)
    try:
        uow1 = make_surreal_uow_factory(db1)
        p = ProjectService(uow1).register(
            admin_caller, ProjectCreate(slug="restart-proj", name="Restart Project")
        )
        c = ContextService(uow1).publish(
            admin_caller,
            ContextRecordCreate(
                project_id=p.id,
                key="persist/check",
                title="Durable record",
                content="Must survive client disconnect and reopen.",
            ),
        )
        d = DecisionService(uow1).create(
            admin_caller,
            DecisionCreate(
                project_id=p.id,
                key="ADR-PERSIST",
                title="Durable ADR",
                rationale="RocksDB durability test",
            ),
        )
    finally:
        db1.close()

    # Reopen a completely fresh SurrealDB client instance against the same DB
    db2 = SurrealDatabase(cfg)
    try:
        uow2 = make_surreal_uow_factory(db2)
        loaded_p = ProjectService(uow2).get(admin_caller, p.id)
        loaded_c = ContextService(uow2).get(admin_caller, c.id)
        loaded_d = DecisionService(uow2).get(admin_caller, d.id)
        assert loaded_p.slug == "restart-proj"
        assert loaded_c.content == "Must survive client disconnect and reopen."
        assert loaded_d.key == "ADR-PERSIST"
        assert loaded_p.created_at.tzinfo is not None
    finally:
        db2.close()
