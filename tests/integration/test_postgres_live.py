"""Live PostgreSQL migration, FTS search, isolation, and SQLite->PostgreSQL sync tests.

Activated strictly when ECB_TEST_POSTGRES_URL is set in the environment.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from adapters.postgres import init_postgres_database
from ecb.config import Settings
from ecb.domain.enums import OperationType, RecordState, Role
from ecb.domain.exceptions import AuthorizationError, ImmutableRecordError
from ecb.domain.models import (
    ContextRecordCreate,
    DecisionCreate,
    DecisionTransition,
    DecisionUpdate,
    ProjectCreate,
)
from ecb.security.context import CallerContext
from ecb.services.container import build_container
from ecb.synchronization.engine import IngestOutcome, InProcessCloudTransport, event_to_envelope

PG_URL = os.environ.get("ECB_TEST_POSTGRES_URL", "").strip()

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not PG_URL, reason="ECB_TEST_POSTGRES_URL is not set"),
]


def test_postgres_migrations_fts_immutability_and_sqlite_sync(
    tmp_path: Path, admin_caller: CallerContext
) -> None:
    # Step 1: Verify Alembic migrations create all required tables and run idempotently
    engine = init_postgres_database(PG_URL)
    try:
        tables = set(inspect(engine).get_table_names())
        for tbl in (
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
            "alembic_version",
        ):
            assert tbl in tables
        # Re-run migrations idempotently
        init_postgres_database(PG_URL).dispose()
        # Clean test rows if reusing a disposable test DB
        with engine.begin() as conn:
            for tbl in (
                "audit_events",
                "sync_conflicts",
                "sync_inbox",
                "sync_events",
                "experiments",
                "test_runs",
                "implementation_reports",
                "handoffs",
                "context_records",
                "decisions",
                "specifications",
                "workspaces",
                "project_memberships",
                "client_credentials",
                "projects",
            ):
                conn.execute(text(f"DELETE FROM {tbl}"))
    finally:
        engine.dispose()

    local_url = f"sqlite:///{(tmp_path / 'local_for_pg.db').as_posix()}"
    local = build_container(Settings(database_url=local_url, node_mode="local"))
    pg_cloud = build_container(Settings(database_url=PG_URL, node_mode="cloud"))
    try:
        # Local writes offline
        p1 = local.projects.register(admin_caller, ProjectCreate(slug="pg-alpha", name="PG Alpha"))
        p2 = local.projects.register(admin_caller, ProjectCreate(slug="pg-beta", name="PG Beta"))
        ctx = local.context.publish(
            admin_caller,
            ContextRecordCreate(
                project_id=p1.id,
                key="dsp/doppler",
                title="Doppler Signal Pipeline",
                content="Matched filtering improves radar signal-to-noise ratio.",
                category="architecture",
            ),
        )
        dec = local.decisions.create(
            admin_caller,
            DecisionCreate(
                project_id=p1.id,
                key="ADR-PG-01",
                title="PostgreSQL Cloud Authority",
                rationale="Transactional durability and native full-text search",
            ),
        )
        dec = local.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
        )
        dec = local.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=2, target_state=RecordState.APPROVED),
        )
        dec = local.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=3, target_state=RecordState.FROZEN),
        )

        # Sync SQLite -> live PostgreSQL
        transport = InProcessCloudTransport(pg_cloud.sync.inbox, admin_caller)
        summary = local.sync.trigger(admin_caller, transport, ignore_backoff=True)
        assert summary.acknowledged == 7
        assert summary.conflicts == 0
        assert summary.dead_lettered == 0

        # Duplicate replay to live PostgreSQL is idempotent
        with local.uow() as uow:
            evs = uow.sync_events.list_by_project(p1.id, limit=20)
        assert pg_cloud.sync.inbox.ingest(admin_caller, event_to_envelope(evs[0])).outcome == (
            IngestOutcome.DUPLICATE
        )

        # Verify native PostgreSQL full-text search & measure cloud p95
        latencies_ms: list[float] = []
        for _ in range(20):
            t0 = time.perf_counter()
            hits = pg_cloud.context.search(admin_caller, p1.id, "matched filter radar")
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert [h.id for h in hits] == [ctx.id]
        latencies_ms.sort()
        p95_ms = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
        print(f"MEASURED_POSTGRES_CLOUD_SEARCH_P95_MS={p95_ms:.3f}")
        assert p95_ms < 1000.0

        # Cross-project isolation on PostgreSQL
        alpha_caller = CallerContext(
            client_id="pg-alpha-only",
            origin="http",
            roles=frozenset({Role.AGENT}),
            allowed_project_ids=frozenset({p1.id}),
        )
        with pytest.raises(AuthorizationError):
            pg_cloud.projects.get(alpha_caller, p2.id)

        # Frozen decision immutability on PostgreSQL
        with pytest.raises(ImmutableRecordError):
            pg_cloud.decisions.update(
                admin_caller, dec.id, DecisionUpdate(expected_revision=4, rationale="Tamper!")
            )

        # Cloud ingestion created SYNC_INGEST audit records
        ingest_audits = pg_cloud.audit.query(
            admin_caller, project_id=p1.id, operation=OperationType.SYNC_INGEST, limit=50
        )
        assert len(ingest_audits) >= 6
    finally:
        local.close()
        pg_cloud.close()
