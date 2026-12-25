"""Integration tests for PostgreSQL/SQLAlchemy -> SurrealDB repeatable migration utility."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest

from adapters.surrealdb import SurrealConfig, SurrealDatabase
from adapters.surrealdb.migrator import migrate_sqlalchemy_to_surrealdb
from ecb.config import Settings
from ecb.domain.enums import (
    ConflictStatus,
    EntityType,
    OperationType,
    RecordState,
    Role,
    TestStatus,
)
from ecb.domain.models import (
    ConflictDTO,
    ContextRecordCreate,
    DecisionCreate,
    DecisionSupersede,
    DecisionTransition,
    ExperimentCreate,
    HandoffCreate,
    ImplementationReportCreate,
    ProjectCreate,
    SpecificationCreate,
    TestRunCreate,
    WorkspaceCreate,
)
from ecb.security.context import CallerContext
from ecb.services.container import build_container

SURREAL_URL = os.environ.get("ECB_TEST_SURREALDB_URL", "").strip()
SURREAL_USER = os.environ.get("ECB_TEST_SURREALDB_USERNAME", "root")
SURREAL_PASS = os.environ.get("ECB_TEST_SURREALDB_PASSWORD", "root_ecb_test")

pytestmark = [
    pytest.mark.surrealdb,
    pytest.mark.skipif(not SURREAL_URL, reason="ECB_TEST_SURREALDB_URL is not set"),
]


def test_full_15_table_migration_dry_run_apply_idempotent_and_checksums(
    tmp_path: Path, admin_caller: CallerContext
) -> None:
    src_url = f"sqlite:///{(tmp_path / 'mig_source.db').as_posix()}"
    src = build_container(Settings(database_url=src_url, node_mode="local"))
    tag = f"ecb_mig_{uuid.uuid4().hex[:10]}"
    target = SurrealDatabase(
        SurrealConfig(
            url=SURREAL_URL,
            namespace=tag,
            database=tag,
            username=SURREAL_USER,
            password=SURREAL_PASS,
        )
    )
    try:
        # Populate all 15 tables in source DB
        p = src.projects.register(
            admin_caller, ProjectCreate(slug="mig-proj", name="Migration Project")
        )
        src.workspaces.register(
            admin_caller,
            WorkspaceCreate(project_id=p.id, name="ws", local_path="/mig/ws", host_label="h1"),
        )
        spec = src.specs.create(
            admin_caller,
            SpecificationCreate(project_id=p.id, key="SPEC-M1", title="Spec M1", body="Body"),
        )
        dec = src.decisions.create(
            admin_caller,
            DecisionCreate(project_id=p.id, key="ADR-M1", title="Frozen Dec", rationale="Old"),
        )
        dec = src.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
        )
        dec = src.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=2, target_state=RecordState.APPROVED),
        )
        dec = src.decisions.transition(
            admin_caller,
            dec.id,
            DecisionTransition(expected_revision=3, target_state=RecordState.FROZEN),
        )
        dec_v2 = src.decisions.supersede(
            admin_caller,
            dec.id,
            DecisionSupersede(
                expected_revision=4,
                title="New Dec",
                rationale="Migrated",
                reason="Move to SurrealDB",
            ),
        )
        src.context.publish(
            admin_caller,
            ContextRecordCreate(project_id=p.id, key="ctx/m1", title="Ctx M1", content="Hello"),
        )
        ho = src.coordination.create_handoff(
            admin_caller,
            HandoffCreate(project_id=p.id, title="HO", summary="Summary"),
        )
        rep = src.coordination.publish_report(
            admin_caller,
            ImplementationReportCreate(
                project_id=p.id, handoff_id=ho.id, title="Rep", summary="Done"
            ),
        )
        src.coordination.publish_test_run(
            admin_caller,
            TestRunCreate(
                project_id=p.id,
                report_id=rep.id,
                suite_name="unit",
                command="pytest",
                status=TestStatus.PASSED,
                passed_count=5,
                failed_count=0,
                skipped_count=0,
                duration_ms=42.5,
            ),
        )
        src.coordination.publish_experiment(
            admin_caller,
            ExperimentCreate(
                project_id=p.id,
                title="Exp",
                hypothesis="H",
                methodology="M",
                parameters={"k": 1},
                results={"v": 2},
                evidence_kind="measured",
            ),
        )
        src.auth.issue_credential(
            admin_caller, client_id="mig-client", label="Mig Client", is_admin=False
        )
        src.auth.grant_membership(
            admin_caller, project_id=p.id, client_id="mig-client", role=Role.AGENT
        )
        conflict_id = str(uuid.uuid4())
        inbox_id = str(uuid.uuid4())
        now = datetime.now(UTC)
        with src.uow() as uow:
            uow.sync_events.record_inbox_event(
                event_id=inbox_id,
                schema_version="1.0",
                project_id=p.id,
                origin_client_id="mig-client",
                entity_type=EntityType.SPECIFICATION,
                entity_id=spec.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                payload_hash="a" * 64,
                status="ACKNOWLEDGED",
                processed_at=now,
            )
            uow.conflicts.create(
                ConflictDTO(
                    id=conflict_id,
                    project_id=p.id,
                    entity_type=EntityType.SPECIFICATION,
                    entity_id=spec.id,
                    local_event_id=inbox_id,
                    local_revision=1,
                    remote_revision=2,
                    reason="test conflict",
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

        assert src.engine is not None

        # 1. Dry-run reports counts & checksums without writing
        dry = migrate_sqlalchemy_to_surrealdb(src.engine, target, dry_run=True)
        assert dry.ok is True
        assert all(t.destination_count == 0 for t in dry.tables)

        # 2. Live apply migrates all 15 tables with exact canonical checksums
        applied = migrate_sqlalchemy_to_surrealdb(src.engine, target, dry_run=False)
        assert applied.ok is True, f"Migration errors: {applied.errors}"
        for t in applied.tables:
            assert t.source_count > 0, f"Expected fixture rows in {t.table}"
            assert t.migrated_count == t.source_count
            assert t.destination_count == t.source_count
            assert t.checksum_match is True

        # Verify frozen decision & supersession link intact in destination
        dst = build_container(
            Settings(node_mode="cloud", cloud_database_backend="surrealdb"),
            surreal_db=target,
        )
        dst_old = dst.decisions.get(admin_caller, dec.id)
        dst_new = dst.decisions.get(admin_caller, dec_v2.id)
        assert dst_old.state == RecordState.SUPERSEDED
        assert dst_old.superseded_by_id == dec_v2.id
        assert dst_new.supersedes_id == dec.id
        assert dst.sync.list_conflicts(admin_caller, p.id)[0].id == conflict_id

        # 3. Second run is completely idempotent
        rerun = migrate_sqlalchemy_to_surrealdb(src.engine, target, dry_run=False)
        assert rerun.ok is True
        for t in rerun.tables:
            assert t.migrated_count == 0
            assert t.skipped_existing == t.source_count
            assert t.checksum_match is True

        # 4. Source DB was never modified
        dry_after = migrate_sqlalchemy_to_surrealdb(src.engine, target, dry_run=True)
        assert [t.source_checksum for t in dry_after.tables] == [
            t.source_checksum for t in dry.tables
        ]
    finally:
        try:
            target.query_raw_checked(f"REMOVE DATABASE IF EXISTS {tag};")
            target.query_raw_checked(f"REMOVE NAMESPACE IF EXISTS {tag};")
        except Exception:
            pass
        target.close()
        src.close()
