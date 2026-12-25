"""SQLAlchemy repository implementations shared across SQLite and PostgreSQL."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, desc, func, or_, select, text, update
from sqlalchemy.orm import Session

from adapters.persistence.orm import (
    AuditEventORM,
    ClientCredentialORM,
    ConflictORM,
    ContextRecordORM,
    DecisionORM,
    ExperimentORM,
    HandoffORM,
    ImplementationReportORM,
    ProjectMembershipORM,
    ProjectORM,
    SpecificationORM,
    SyncEventORM,
    SyncInboxORM,
    TestRunORM,
    WorkspaceORM,
)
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
from ecb.domain.exceptions import ConflictError, NotFoundError
from ecb.domain.models import (
    AuditEventDTO,
    ClientCredentialDTO,
    ConflictDTO,
    ContextRecordDTO,
    DecisionDTO,
    ExperimentDTO,
    HandoffDTO,
    ImplementationReportDTO,
    ProjectDTO,
    ProjectMembershipDTO,
    SpecificationDTO,
    SyncEventDTO,
    TestRunDTO,
    WorkspaceDTO,
)

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _to_project_dto(row: ProjectORM) -> ProjectDTO:
    return ProjectDTO(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        repo_url=row.repo_url,
        default_branch=row.default_branch,
        metadata=dict(row.metadata_json or {}),
        revision=row.revision,
        is_archived=row.is_archived,
        schema_version=row.schema_version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_workspace_dto(row: WorkspaceORM) -> WorkspaceDTO:
    return WorkspaceDTO(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        local_path=row.local_path,
        repo_identity=row.repo_identity,
        host_label=row.host_label,
        metadata=dict(row.metadata_json or {}),
        is_active=row.is_active,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_spec_dto(row: SpecificationORM) -> SpecificationDTO:
    return SpecificationDTO(
        id=row.id,
        project_id=row.project_id,
        lineage_id=row.lineage_id,
        key=row.key,
        title=row.title,
        body=row.body,
        state=RecordState(row.state),
        revision=row.revision,
        supersedes_id=row.supersedes_id,
        superseded_by_id=row.superseded_by_id,
        tags=list(row.tags or []),
        metadata=dict(row.metadata_json or {}),
        author_client_id=row.author_client_id,
        origin=row.origin,
        schema_version=row.schema_version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_decision_dto(row: DecisionORM) -> DecisionDTO:
    return DecisionDTO(
        id=row.id,
        project_id=row.project_id,
        lineage_id=row.lineage_id,
        key=row.key,
        title=row.title,
        rationale=row.rationale,
        consequences=row.consequences,
        state=RecordState(row.state),
        revision=row.revision,
        supersedes_id=row.supersedes_id,
        superseded_by_id=row.superseded_by_id,
        tags=list(row.tags or []),
        metadata=dict(row.metadata_json or {}),
        author_client_id=row.author_client_id,
        origin=row.origin,
        schema_version=row.schema_version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_context_dto(row: ContextRecordORM) -> ContextRecordDTO:
    return ContextRecordDTO(
        id=row.id,
        project_id=row.project_id,
        lineage_id=row.lineage_id,
        key=row.key,
        title=row.title,
        content=row.content,
        category=row.category,
        revision=row.revision,
        is_latest=row.is_latest,
        tags=list(row.tags or []),
        metadata=dict(row.metadata_json or {}),
        provenance_ref=row.provenance_ref,
        author_client_id=row.author_client_id,
        origin=row.origin,
        schema_version=row.schema_version,
        created_at=row.created_at,
    )


def _to_handoff_dto(row: HandoffORM) -> HandoffDTO:
    return HandoffDTO(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        summary=row.summary,
        status=HandoffStatus(row.status),
        target_client=row.target_client,
        spec_ids=list(row.spec_ids or []),
        decision_ids=list(row.decision_ids or []),
        acceptance_criteria=list(row.acceptance_criteria or []),
        metadata=dict(row.metadata_json or {}),
        revision=row.revision,
        author_client_id=row.author_client_id,
        origin=row.origin,
        schema_version=row.schema_version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_report_dto(row: ImplementationReportORM) -> ImplementationReportDTO:
    return ImplementationReportDTO(
        id=row.id,
        project_id=row.project_id,
        handoff_id=row.handoff_id,
        title=row.title,
        summary=row.summary,
        commit_sha=row.commit_sha,
        branch=row.branch,
        changed_files=list(row.changed_files or []),
        verification_summary=row.verification_summary,
        known_limitations=list(row.known_limitations or []),
        metadata=dict(row.metadata_json or {}),
        revision=row.revision,
        author_client_id=row.author_client_id,
        origin=row.origin,
        schema_version=row.schema_version,
        created_at=row.created_at,
    )


def _to_test_run_dto(row: TestRunORM) -> TestRunDTO:
    return TestRunDTO(
        id=row.id,
        project_id=row.project_id,
        report_id=row.report_id,
        suite_name=row.suite_name,
        command=row.command,
        status=TestStatus(row.status),
        passed_count=row.passed_count,
        failed_count=row.failed_count,
        skipped_count=row.skipped_count,
        duration_ms=row.duration_ms,
        commit_sha=row.commit_sha,
        output_excerpt=row.output_excerpt,
        metadata=dict(row.metadata_json or {}),
        author_client_id=row.author_client_id,
        origin=row.origin,
        schema_version=row.schema_version,
        created_at=row.created_at,
    )


def _to_experiment_dto(row: ExperimentORM) -> ExperimentDTO:
    return ExperimentDTO(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        hypothesis=row.hypothesis,
        methodology=row.methodology,
        parameters=dict(row.parameters or {}),
        results=dict(row.results or {}),
        evidence_kind=row.evidence_kind,
        commit_sha=row.commit_sha,
        metadata=dict(row.metadata_json or {}),
        author_client_id=row.author_client_id,
        origin=row.origin,
        schema_version=row.schema_version,
        created_at=row.created_at,
    )


def _to_sync_event_dto(row: SyncEventORM) -> SyncEventDTO:
    return SyncEventDTO(
        event_id=row.event_id,
        schema_version=row.schema_version,
        project_id=row.project_id,
        origin_client_id=row.origin_client_id,
        entity_type=EntityType(row.entity_type),
        entity_id=row.entity_id,
        operation=OperationType(row.operation),
        entity_revision=row.entity_revision,
        payload_hash=row.payload_hash,
        payload=dict(row.payload or {}),
        status=SyncStatus(row.status),
        retry_count=row.retry_count,
        last_error=row.last_error,
        next_retry_at=row.next_retry_at,
        acknowledged_at=row.acknowledged_at,
        created_at=row.created_at,
    )


def _to_audit_dto(row: AuditEventORM) -> AuditEventDTO:
    return AuditEventDTO(
        id=row.id,
        project_id=row.project_id,
        actor_client_id=row.actor_client_id,
        origin=row.origin,
        entity_type=EntityType(row.entity_type),
        entity_id=row.entity_id,
        operation=OperationType(row.operation),
        entity_revision=row.entity_revision,
        provenance=dict(row.provenance or {}),
        created_at=row.created_at,
    )


def _to_conflict_dto(row: ConflictORM) -> ConflictDTO:
    return ConflictDTO(
        id=row.id,
        project_id=row.project_id,
        entity_type=EntityType(row.entity_type),
        entity_id=row.entity_id,
        local_event_id=row.local_event_id,
        local_revision=row.local_revision,
        remote_revision=row.remote_revision,
        reason=row.reason,
        local_payload=dict(row.local_payload or {}),
        remote_payload=dict(row.remote_payload or {}),
        status=ConflictStatus(row.status),
        resolution_note=row.resolution_note,
        resolved_by_client_id=row.resolved_by_client_id,
        resolved_at=row.resolved_at,
        created_at=row.created_at,
    )


def _to_credential_dto(row: ClientCredentialORM) -> ClientCredentialDTO:
    return ClientCredentialDTO(
        id=row.id,
        client_id=row.client_id,
        label=row.label,
        key_prefix=row.key_prefix,
        is_admin=row.is_admin,
        is_revoked=row.is_revoked,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )


def _to_membership_dto(row: ProjectMembershipORM) -> ProjectMembershipDTO:
    return ProjectMembershipDTO(
        id=row.id,
        project_id=row.project_id,
        client_id=row.client_id,
        role=Role(row.role),
        created_at=row.created_at,
    )


class SqlAlchemyProjectRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: ProjectDTO) -> ProjectDTO:
        row = ProjectORM(
            id=dto.id,
            slug=dto.slug,
            name=dto.name,
            description=dto.description,
            repo_url=dto.repo_url,
            default_branch=dto.default_branch,
            metadata_json=dict(dto.metadata),
            revision=dto.revision,
            is_archived=dto.is_archived,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
            updated_at=dto.updated_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_project_dto(row)

    def get_by_id(self, project_id: str) -> ProjectDTO | None:
        row = self._session.get(ProjectORM, project_id)
        return _to_project_dto(row) if row is not None else None

    def get_by_slug(self, slug: str) -> ProjectDTO | None:
        stmt = select(ProjectORM).where(ProjectORM.slug == slug)
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_project_dto(row) if row is not None else None

    def list_accessible(self, allowed_ids: frozenset[str] | None) -> list[ProjectDTO]:
        stmt = select(ProjectORM).order_by(ProjectORM.created_at.asc())
        if allowed_ids is not None:
            if not allowed_ids:
                return []
            stmt = stmt.where(ProjectORM.id.in_(sorted(allowed_ids)))
        return [_to_project_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def update(self, dto: ProjectDTO, expected_revision: int) -> ProjectDTO:
        stmt = (
            update(ProjectORM)
            .where(ProjectORM.id == dto.id, ProjectORM.revision == expected_revision)
            .values(
                name=dto.name,
                description=dto.description,
                repo_url=dto.repo_url,
                default_branch=dto.default_branch,
                metadata_json=dict(dto.metadata),
                revision=dto.revision,
                is_archived=dto.is_archived,
                updated_at=dto.updated_at,
            )
        )
        res = cast(CursorResult[Any], self._session.execute(stmt))
        if res.rowcount == 0:
            raise ConflictError(
                f"Project '{dto.id}' revision conflict; expected revision {expected_revision}."
            )
        updated = self._session.get(ProjectORM, dto.id)
        if updated is None:
            raise NotFoundError(f"Project '{dto.id}' not found.")
        return _to_project_dto(updated)


class SqlAlchemyWorkspaceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: WorkspaceDTO) -> WorkspaceDTO:
        row = WorkspaceORM(
            id=dto.id,
            project_id=dto.project_id,
            name=dto.name,
            local_path=dto.local_path,
            repo_identity=dto.repo_identity,
            host_label=dto.host_label,
            metadata_json=dict(dto.metadata),
            is_active=dto.is_active,
            created_at=dto.created_at,
            updated_at=dto.updated_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_workspace_dto(row)

    def get_by_id(self, workspace_id: str) -> WorkspaceDTO | None:
        row = self._session.get(WorkspaceORM, workspace_id)
        return _to_workspace_dto(row) if row is not None else None

    def list_by_project(self, project_id: str) -> list[WorkspaceDTO]:
        stmt = (
            select(WorkspaceORM)
            .where(WorkspaceORM.project_id == project_id)
            .order_by(WorkspaceORM.created_at.asc())
        )
        return [_to_workspace_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def find_by_path(self, local_path: str) -> WorkspaceDTO | None:
        stmt = select(WorkspaceORM).where(
            WorkspaceORM.local_path == local_path, WorkspaceORM.is_active.is_(True)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_workspace_dto(row) if row is not None else None

    def find_by_repo_identity(self, repo_identity: str) -> WorkspaceDTO | None:
        stmt = select(WorkspaceORM).where(
            WorkspaceORM.repo_identity == repo_identity, WorkspaceORM.is_active.is_(True)
        )
        row = self._session.execute(stmt).scalars().first()
        return _to_workspace_dto(row) if row is not None else None

    def list_accessible(self, allowed_project_ids: frozenset[str] | None) -> list[WorkspaceDTO]:
        stmt = select(WorkspaceORM).order_by(WorkspaceORM.created_at.asc())
        if allowed_project_ids is not None:
            if not allowed_project_ids:
                return []
            stmt = stmt.where(WorkspaceORM.project_id.in_(sorted(allowed_project_ids)))
        return [_to_workspace_dto(r) for r in self._session.execute(stmt).scalars().all()]


class SqlAlchemySpecificationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: SpecificationDTO) -> SpecificationDTO:
        row = SpecificationORM(
            id=dto.id,
            project_id=dto.project_id,
            lineage_id=dto.lineage_id,
            key=dto.key,
            title=dto.title,
            body=dto.body,
            state=dto.state.value,
            revision=dto.revision,
            supersedes_id=dto.supersedes_id,
            superseded_by_id=dto.superseded_by_id,
            tags=list(dto.tags),
            metadata_json=dict(dto.metadata),
            author_client_id=dto.author_client_id,
            origin=dto.origin,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
            updated_at=dto.updated_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_spec_dto(row)

    def get_by_id(self, spec_id: str) -> SpecificationDTO | None:
        row = self._session.get(SpecificationORM, spec_id)
        return _to_spec_dto(row) if row is not None else None

    def get_latest_by_key(self, project_id: str, key: str) -> SpecificationDTO | None:
        stmt = (
            select(SpecificationORM)
            .where(SpecificationORM.project_id == project_id, SpecificationORM.key == key)
            .order_by(desc(SpecificationORM.revision), desc(SpecificationORM.created_at))
            .limit(1)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_spec_dto(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, state: RecordState | None = None
    ) -> list[SpecificationDTO]:
        stmt = select(SpecificationORM).where(SpecificationORM.project_id == project_id)
        if state is not None:
            stmt = stmt.where(SpecificationORM.state == state.value)
        stmt = stmt.order_by(SpecificationORM.key.asc(), desc(SpecificationORM.revision))
        return [_to_spec_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def list_history(self, project_id: str, lineage_id: str) -> list[SpecificationDTO]:
        stmt = (
            select(SpecificationORM)
            .where(
                SpecificationORM.project_id == project_id,
                SpecificationORM.lineage_id == lineage_id,
            )
            .order_by(SpecificationORM.revision.asc())
        )
        return [_to_spec_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def update_in_place(self, dto: SpecificationDTO, expected_revision: int) -> SpecificationDTO:
        stmt = (
            update(SpecificationORM)
            .where(
                SpecificationORM.id == dto.id,
                SpecificationORM.project_id == dto.project_id,
                SpecificationORM.revision == expected_revision,
            )
            .values(
                title=dto.title,
                body=dto.body,
                state=dto.state.value,
                revision=dto.revision,
                tags=list(dto.tags),
                metadata_json=dict(dto.metadata),
                updated_at=dto.updated_at,
            )
        )
        res = cast(CursorResult[Any], self._session.execute(stmt))
        if res.rowcount == 0:
            raise ConflictError(
                f"Specification '{dto.id}' revision conflict; "
                f"expected revision {expected_revision}."
            )
        updated = self._session.get(SpecificationORM, dto.id)
        if updated is None:
            raise NotFoundError(f"Specification '{dto.id}' not found.")
        return _to_spec_dto(updated)

    def mark_superseded(
        self, spec_id: str, superseded_by_id: str, expected_revision: int, updated_at: datetime
    ) -> SpecificationDTO:
        # Only updates state and forward supersession link; content remains untouched.
        stmt = (
            update(SpecificationORM)
            .where(SpecificationORM.id == spec_id, SpecificationORM.revision == expected_revision)
            .values(
                state=RecordState.SUPERSEDED.value,
                superseded_by_id=superseded_by_id,
                updated_at=updated_at,
            )
        )
        res = cast(CursorResult[Any], self._session.execute(stmt))
        if res.rowcount == 0:
            raise ConflictError(
                f"Specification '{spec_id}' revision conflict; "
                f"expected revision {expected_revision}."
            )
        updated = self._session.get(SpecificationORM, spec_id)
        if updated is None:
            raise NotFoundError(f"Specification '{spec_id}' not found.")
        return _to_spec_dto(updated)


class SqlAlchemyDecisionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: DecisionDTO) -> DecisionDTO:
        row = DecisionORM(
            id=dto.id,
            project_id=dto.project_id,
            lineage_id=dto.lineage_id,
            key=dto.key,
            title=dto.title,
            rationale=dto.rationale,
            consequences=dto.consequences,
            state=dto.state.value,
            revision=dto.revision,
            supersedes_id=dto.supersedes_id,
            superseded_by_id=dto.superseded_by_id,
            tags=list(dto.tags),
            metadata_json=dict(dto.metadata),
            author_client_id=dto.author_client_id,
            origin=dto.origin,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
            updated_at=dto.updated_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_decision_dto(row)

    def get_by_id(self, decision_id: str) -> DecisionDTO | None:
        row = self._session.get(DecisionORM, decision_id)
        return _to_decision_dto(row) if row is not None else None

    def get_latest_by_key(self, project_id: str, key: str) -> DecisionDTO | None:
        stmt = (
            select(DecisionORM)
            .where(DecisionORM.project_id == project_id, DecisionORM.key == key)
            .order_by(desc(DecisionORM.revision), desc(DecisionORM.created_at))
            .limit(1)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_decision_dto(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, state: RecordState | None = None
    ) -> list[DecisionDTO]:
        stmt = select(DecisionORM).where(DecisionORM.project_id == project_id)
        if state is not None:
            stmt = stmt.where(DecisionORM.state == state.value)
        stmt = stmt.order_by(DecisionORM.key.asc(), desc(DecisionORM.revision))
        return [_to_decision_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def list_history(self, project_id: str, lineage_id: str) -> list[DecisionDTO]:
        stmt = (
            select(DecisionORM)
            .where(
                DecisionORM.project_id == project_id,
                DecisionORM.lineage_id == lineage_id,
            )
            .order_by(DecisionORM.revision.asc())
        )
        return [_to_decision_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def update_in_place(self, dto: DecisionDTO, expected_revision: int) -> DecisionDTO:
        stmt = (
            update(DecisionORM)
            .where(
                DecisionORM.id == dto.id,
                DecisionORM.project_id == dto.project_id,
                DecisionORM.revision == expected_revision,
            )
            .values(
                title=dto.title,
                rationale=dto.rationale,
                consequences=dto.consequences,
                state=dto.state.value,
                revision=dto.revision,
                tags=list(dto.tags),
                metadata_json=dict(dto.metadata),
                updated_at=dto.updated_at,
            )
        )
        res = cast(CursorResult[Any], self._session.execute(stmt))
        if res.rowcount == 0:
            raise ConflictError(
                f"Decision '{dto.id}' revision conflict; expected revision {expected_revision}."
            )
        updated = self._session.get(DecisionORM, dto.id)
        if updated is None:
            raise NotFoundError(f"Decision '{dto.id}' not found.")
        return _to_decision_dto(updated)

    def mark_superseded(
        self, decision_id: str, superseded_by_id: str, expected_revision: int, updated_at: datetime
    ) -> DecisionDTO:
        # Only updates state and forward supersession link; content remains untouched.
        stmt = (
            update(DecisionORM)
            .where(DecisionORM.id == decision_id, DecisionORM.revision == expected_revision)
            .values(
                state=RecordState.SUPERSEDED.value,
                superseded_by_id=superseded_by_id,
                updated_at=updated_at,
            )
        )
        res = cast(CursorResult[Any], self._session.execute(stmt))
        if res.rowcount == 0:
            raise ConflictError(
                f"Decision '{decision_id}' revision conflict; "
                f"expected revision {expected_revision}."
            )
        updated = self._session.get(DecisionORM, decision_id)
        if updated is None:
            raise NotFoundError(f"Decision '{decision_id}' not found.")
        return _to_decision_dto(updated)


class SqlAlchemyContextRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _dialect_name(self) -> str:
        bind = self._session.get_bind()
        return bind.dialect.name if bind is not None else "sqlite"

    def _has_sqlite_fts(self) -> bool:
        if self._dialect_name() != "sqlite":
            return False
        res = self._session.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='context_records_fts'")
        ).first()
        return res is not None

    def create(self, dto: ContextRecordDTO) -> ContextRecordDTO:
        row = ContextRecordORM(
            id=dto.id,
            project_id=dto.project_id,
            lineage_id=dto.lineage_id,
            key=dto.key,
            title=dto.title,
            content=dto.content,
            category=dto.category,
            revision=dto.revision,
            is_latest=dto.is_latest,
            tags=list(dto.tags),
            metadata_json=dict(dto.metadata),
            provenance_ref=dto.provenance_ref,
            author_client_id=dto.author_client_id,
            origin=dto.origin,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        if self._has_sqlite_fts():
            self._session.execute(
                text(
                    "INSERT INTO context_records_fts "
                    "(record_id, project_id, key, title, content, category, tags) "
                    "VALUES (:record_id, :project_id, :key, :title, :content, :category, :tags)"
                ),
                {
                    "record_id": dto.id,
                    "project_id": dto.project_id,
                    "key": dto.key,
                    "title": dto.title,
                    "content": dto.content,
                    "category": dto.category,
                    "tags": " ".join(dto.tags),
                },
            )
        return _to_context_dto(row)

    def get_by_id(self, record_id: str) -> ContextRecordDTO | None:
        row = self._session.get(ContextRecordORM, record_id)
        return _to_context_dto(row) if row is not None else None

    def get_latest_by_key(self, project_id: str, key: str) -> ContextRecordDTO | None:
        stmt = (
            select(ContextRecordORM)
            .where(
                ContextRecordORM.project_id == project_id,
                ContextRecordORM.key == key,
                ContextRecordORM.is_latest.is_(True),
            )
            .order_by(desc(ContextRecordORM.revision))
            .limit(1)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_context_dto(row) if row is not None else None

    def mark_not_latest(self, record_id: str) -> None:
        self._session.execute(
            update(ContextRecordORM).where(ContextRecordORM.id == record_id).values(is_latest=False)
        )

    def list_latest(
        self, project_id: str, *, category: str | None = None, limit: int = 100
    ) -> list[ContextRecordDTO]:
        stmt = select(ContextRecordORM).where(
            ContextRecordORM.project_id == project_id,
            ContextRecordORM.is_latest.is_(True),
        )
        if category is not None:
            stmt = stmt.where(ContextRecordORM.category == category)
        stmt = stmt.order_by(desc(ContextRecordORM.created_at)).limit(limit)
        return [_to_context_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def list_history(self, project_id: str, lineage_id: str) -> list[ContextRecordDTO]:
        stmt = (
            select(ContextRecordORM)
            .where(
                ContextRecordORM.project_id == project_id,
                ContextRecordORM.lineage_id == lineage_id,
            )
            .order_by(ContextRecordORM.revision.asc())
        )
        return [_to_context_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def search(
        self, project_id: str, query: str, *, category: str | None = None, limit: int = 20
    ) -> list[ContextRecordDTO]:
        cleaned = query.strip()
        if not cleaned:
            return self.list_latest(project_id, category=category, limit=limit)

        dialect = self._dialect_name()
        if dialect == "postgresql":
            document = func.concat_ws(
                " ",
                ContextRecordORM.key,
                ContextRecordORM.title,
                ContextRecordORM.content,
                ContextRecordORM.category,
            )
            ts_vec = func.to_tsvector("english", document)
            ts_query = func.plainto_tsquery("english", cleaned)
            stmt = select(ContextRecordORM).where(
                ContextRecordORM.project_id == project_id,
                ContextRecordORM.is_latest.is_(True),
                ts_vec.op("@@")(ts_query),
            )
            if category is not None:
                stmt = stmt.where(ContextRecordORM.category == category)
            stmt = stmt.order_by(desc(func.ts_rank(ts_vec, ts_query))).limit(limit)
            return [_to_context_dto(r) for r in self._session.execute(stmt).scalars().all()]

        if self._has_sqlite_fts():
            tokens = _FTS_TOKEN_RE.findall(cleaned)
            if tokens:
                match_expr = " AND ".join(f'"{tok}"*' for tok in tokens)
                params: dict[str, Any] = {
                    "project_id": project_id,
                    "match_expr": match_expr,
                    "limit": limit,
                }
                category_sql = ""
                if category is not None:
                    category_sql = "AND c.category = :category"
                    params["category"] = category
                rows = self._session.execute(
                    text(
                        f"""
                        SELECT c.id
                        FROM context_records_fts f
                        JOIN context_records c ON c.id = f.record_id
                        WHERE f.project_id = :project_id
                          AND c.project_id = :project_id
                          AND c.is_latest = 1
                          AND context_records_fts MATCH :match_expr
                          {category_sql}
                        ORDER BY bm25(context_records_fts)
                        LIMIT :limit
                        """
                    ),
                    params,
                ).fetchall()
                if rows:
                    ids = [r[0] for r in rows]
                    orm_rows = {
                        r.id: r
                        for r in self._session.execute(
                            select(ContextRecordORM).where(
                                ContextRecordORM.id.in_(ids),
                                ContextRecordORM.project_id == project_id,
                            )
                        )
                        .scalars()
                        .all()
                    }
                    return [_to_context_dto(orm_rows[i]) for i in ids if i in orm_rows]

        # Portable LIKE fallback (used when FTS5 is absent or query has punctuation only).
        pattern = f"%{cleaned}%"
        stmt = select(ContextRecordORM).where(
            ContextRecordORM.project_id == project_id,
            ContextRecordORM.is_latest.is_(True),
            or_(
                ContextRecordORM.key.ilike(pattern),
                ContextRecordORM.title.ilike(pattern),
                ContextRecordORM.content.ilike(pattern),
                ContextRecordORM.category.ilike(pattern),
            ),
        )
        if category is not None:
            stmt = stmt.where(ContextRecordORM.category == category)
        stmt = stmt.order_by(desc(ContextRecordORM.created_at)).limit(limit)
        return [_to_context_dto(r) for r in self._session.execute(stmt).scalars().all()]


class SqlAlchemyHandoffRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: HandoffDTO) -> HandoffDTO:
        row = HandoffORM(
            id=dto.id,
            project_id=dto.project_id,
            title=dto.title,
            summary=dto.summary,
            status=dto.status.value,
            target_client=dto.target_client,
            spec_ids=list(dto.spec_ids),
            decision_ids=list(dto.decision_ids),
            acceptance_criteria=list(dto.acceptance_criteria),
            metadata_json=dict(dto.metadata),
            revision=dto.revision,
            author_client_id=dto.author_client_id,
            origin=dto.origin,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
            updated_at=dto.updated_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_handoff_dto(row)

    def get_by_id(self, handoff_id: str) -> HandoffDTO | None:
        row = self._session.get(HandoffORM, handoff_id)
        return _to_handoff_dto(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, status: HandoffStatus | None = None
    ) -> list[HandoffDTO]:
        stmt = select(HandoffORM).where(HandoffORM.project_id == project_id)
        if status is not None:
            stmt = stmt.where(HandoffORM.status == status.value)
        stmt = stmt.order_by(desc(HandoffORM.created_at))
        return [_to_handoff_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def update(self, dto: HandoffDTO, expected_revision: int) -> HandoffDTO:
        stmt = (
            update(HandoffORM)
            .where(
                HandoffORM.id == dto.id,
                HandoffORM.project_id == dto.project_id,
                HandoffORM.revision == expected_revision,
            )
            .values(
                status=dto.status.value,
                metadata_json=dict(dto.metadata),
                revision=dto.revision,
                updated_at=dto.updated_at,
            )
        )
        res = cast(CursorResult[Any], self._session.execute(stmt))
        if res.rowcount == 0:
            raise ConflictError(
                f"Handoff '{dto.id}' revision conflict; expected revision {expected_revision}."
            )
        updated = self._session.get(HandoffORM, dto.id)
        if updated is None:
            raise NotFoundError(f"Handoff '{dto.id}' not found.")
        return _to_handoff_dto(updated)


class SqlAlchemyImplementationReportRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: ImplementationReportDTO) -> ImplementationReportDTO:
        row = ImplementationReportORM(
            id=dto.id,
            project_id=dto.project_id,
            handoff_id=dto.handoff_id,
            title=dto.title,
            summary=dto.summary,
            commit_sha=dto.commit_sha,
            branch=dto.branch,
            changed_files=list(dto.changed_files),
            verification_summary=dto.verification_summary,
            known_limitations=list(dto.known_limitations),
            metadata_json=dict(dto.metadata),
            revision=dto.revision,
            author_client_id=dto.author_client_id,
            origin=dto.origin,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_report_dto(row)

    def get_by_id(self, report_id: str) -> ImplementationReportDTO | None:
        row = self._session.get(ImplementationReportORM, report_id)
        return _to_report_dto(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, limit: int = 100
    ) -> list[ImplementationReportDTO]:
        stmt = (
            select(ImplementationReportORM)
            .where(ImplementationReportORM.project_id == project_id)
            .order_by(desc(ImplementationReportORM.created_at))
            .limit(limit)
        )
        return [_to_report_dto(r) for r in self._session.execute(stmt).scalars().all()]


class SqlAlchemyTestRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: TestRunDTO) -> TestRunDTO:
        row = TestRunORM(
            id=dto.id,
            project_id=dto.project_id,
            report_id=dto.report_id,
            suite_name=dto.suite_name,
            command=dto.command,
            status=dto.status.value,
            passed_count=dto.passed_count,
            failed_count=dto.failed_count,
            skipped_count=dto.skipped_count,
            duration_ms=dto.duration_ms,
            commit_sha=dto.commit_sha,
            output_excerpt=dto.output_excerpt,
            metadata_json=dict(dto.metadata),
            author_client_id=dto.author_client_id,
            origin=dto.origin,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_test_run_dto(row)

    def get_by_id(self, test_run_id: str) -> TestRunDTO | None:
        row = self._session.get(TestRunORM, test_run_id)
        return _to_test_run_dto(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, status: TestStatus | None = None, limit: int = 100
    ) -> list[TestRunDTO]:
        stmt = select(TestRunORM).where(TestRunORM.project_id == project_id)
        if status is not None:
            stmt = stmt.where(TestRunORM.status == status.value)
        stmt = stmt.order_by(desc(TestRunORM.created_at)).limit(limit)
        return [_to_test_run_dto(r) for r in self._session.execute(stmt).scalars().all()]


class SqlAlchemyExperimentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: ExperimentDTO) -> ExperimentDTO:
        row = ExperimentORM(
            id=dto.id,
            project_id=dto.project_id,
            title=dto.title,
            hypothesis=dto.hypothesis,
            methodology=dto.methodology,
            parameters=dict(dto.parameters),
            results=dict(dto.results),
            evidence_kind=dto.evidence_kind,
            commit_sha=dto.commit_sha,
            metadata_json=dict(dto.metadata),
            author_client_id=dto.author_client_id,
            origin=dto.origin,
            schema_version=dto.schema_version,
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_experiment_dto(row)

    def get_by_id(self, experiment_id: str) -> ExperimentDTO | None:
        row = self._session.get(ExperimentORM, experiment_id)
        return _to_experiment_dto(row) if row is not None else None

    def list_by_project(self, project_id: str, *, limit: int = 100) -> list[ExperimentDTO]:
        stmt = (
            select(ExperimentORM)
            .where(ExperimentORM.project_id == project_id)
            .order_by(desc(ExperimentORM.created_at))
            .limit(limit)
        )
        return [_to_experiment_dto(r) for r in self._session.execute(stmt).scalars().all()]


class SqlAlchemyAuditRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, dto: AuditEventDTO) -> AuditEventDTO:
        row = AuditEventORM(
            id=dto.id,
            project_id=dto.project_id,
            actor_client_id=dto.actor_client_id,
            origin=dto.origin,
            entity_type=dto.entity_type.value,
            entity_id=dto.entity_id,
            operation=dto.operation.value,
            entity_revision=dto.entity_revision,
            provenance=dict(dto.provenance),
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_audit_dto(row)

    def query(
        self,
        *,
        project_id: str | None = None,
        allowed_project_ids: frozenset[str] | None = None,
        entity_type: EntityType | None = None,
        entity_id: str | None = None,
        actor_client_id: str | None = None,
        operation: OperationType | None = None,
        limit: int = 100,
    ) -> list[AuditEventDTO]:
        stmt = select(AuditEventORM)
        if project_id is not None:
            stmt = stmt.where(AuditEventORM.project_id == project_id)
        elif allowed_project_ids is not None:
            if not allowed_project_ids:
                return []
            stmt = stmt.where(AuditEventORM.project_id.in_(sorted(allowed_project_ids)))
        if entity_type is not None:
            stmt = stmt.where(AuditEventORM.entity_type == entity_type.value)
        if entity_id is not None:
            stmt = stmt.where(AuditEventORM.entity_id == entity_id)
        if actor_client_id is not None:
            stmt = stmt.where(AuditEventORM.actor_client_id == actor_client_id)
        if operation is not None:
            stmt = stmt.where(AuditEventORM.operation == operation.value)
        stmt = stmt.order_by(desc(AuditEventORM.created_at)).limit(limit)
        return [_to_audit_dto(r) for r in self._session.execute(stmt).scalars().all()]


class SqlAlchemySyncEventRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, dto: SyncEventDTO) -> SyncEventDTO:
        row = SyncEventORM(
            event_id=dto.event_id,
            schema_version=dto.schema_version,
            project_id=dto.project_id,
            origin_client_id=dto.origin_client_id,
            entity_type=dto.entity_type.value,
            entity_id=dto.entity_id,
            operation=dto.operation.value,
            entity_revision=dto.entity_revision,
            payload_hash=dto.payload_hash,
            payload=dict(dto.payload),
            status=dto.status.value,
            retry_count=dto.retry_count,
            last_error=dto.last_error,
            next_retry_at=dto.next_retry_at,
            acknowledged_at=dto.acknowledged_at,
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_sync_event_dto(row)

    def get_by_event_id(self, event_id: str) -> SyncEventDTO | None:
        row = self._session.get(SyncEventORM, event_id)
        return _to_sync_event_dto(row) if row is not None else None

    def has_inbox_event(self, event_id: str) -> bool:
        return self._session.get(SyncInboxORM, event_id) is not None

    def record_inbox_event(
        self,
        *,
        event_id: str,
        schema_version: str,
        project_id: str,
        origin_client_id: str,
        entity_type: EntityType,
        entity_id: str,
        operation: OperationType,
        entity_revision: int,
        payload_hash: str,
        status: str,
        processed_at: datetime,
    ) -> None:
        self._session.add(
            SyncInboxORM(
                event_id=event_id,
                schema_version=schema_version,
                project_id=project_id,
                origin_client_id=origin_client_id,
                entity_type=entity_type.value,
                entity_id=entity_id,
                operation=operation.value,
                entity_revision=entity_revision,
                payload_hash=payload_hash,
                status=status,
                processed_at=processed_at,
            )
        )
        self._session.flush()

    def list_pending(
        self, *, project_id: str | None = None, limit: int = 100
    ) -> list[SyncEventDTO]:
        stmt = select(SyncEventORM).where(
            SyncEventORM.status.in_([SyncStatus.PENDING.value, SyncStatus.RETRYING.value])
        )
        if project_id is not None:
            stmt = stmt.where(SyncEventORM.project_id == project_id)
        stmt = stmt.order_by(SyncEventORM.created_at.asc()).limit(limit)
        return [_to_sync_event_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def list_by_project(
        self, project_id: str, *, status: SyncStatus | None = None, limit: int = 100
    ) -> list[SyncEventDTO]:
        stmt = select(SyncEventORM).where(SyncEventORM.project_id == project_id)
        if status is not None:
            stmt = stmt.where(SyncEventORM.status == status.value)
        stmt = stmt.order_by(desc(SyncEventORM.created_at)).limit(limit)
        return [_to_sync_event_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def update_status(
        self,
        event_id: str,
        status: SyncStatus,
        *,
        retry_count: int | None = None,
        last_error: str | None = None,
        next_retry_at: datetime | None = None,
        acknowledged_at: datetime | None = None,
    ) -> SyncEventDTO:
        row = self._session.get(SyncEventORM, event_id)
        if row is None:
            raise NotFoundError(f"SyncEvent '{event_id}' not found.")
        row.status = status.value
        if retry_count is not None:
            row.retry_count = retry_count
        if last_error is not None:
            row.last_error = last_error
        row.next_retry_at = next_retry_at
        if acknowledged_at is not None:
            row.acknowledged_at = acknowledged_at
        self._session.flush()
        return _to_sync_event_dto(row)


class SqlAlchemyConflictRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: ConflictDTO) -> ConflictDTO:
        row = ConflictORM(
            id=dto.id,
            project_id=dto.project_id,
            entity_type=dto.entity_type.value,
            entity_id=dto.entity_id,
            local_event_id=dto.local_event_id,
            local_revision=dto.local_revision,
            remote_revision=dto.remote_revision,
            reason=dto.reason,
            local_payload=dict(dto.local_payload),
            remote_payload=dict(dto.remote_payload),
            status=dto.status.value,
            resolution_note=dto.resolution_note,
            resolved_by_client_id=dto.resolved_by_client_id,
            resolved_at=dto.resolved_at,
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_conflict_dto(row)

    def get_by_id(self, conflict_id: str) -> ConflictDTO | None:
        row = self._session.get(ConflictORM, conflict_id)
        return _to_conflict_dto(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, status: ConflictStatus | None = None, limit: int = 100
    ) -> list[ConflictDTO]:
        stmt = select(ConflictORM).where(ConflictORM.project_id == project_id)
        if status is not None:
            stmt = stmt.where(ConflictORM.status == status.value)
        stmt = stmt.order_by(desc(ConflictORM.created_at)).limit(limit)
        return [_to_conflict_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def update(self, dto: ConflictDTO) -> ConflictDTO:
        row = self._session.get(ConflictORM, dto.id)
        if row is None:
            raise NotFoundError(f"Conflict '{dto.id}' not found.")
        row.status = dto.status.value
        row.resolution_note = dto.resolution_note
        row.resolved_by_client_id = dto.resolved_by_client_id
        row.resolved_at = dto.resolved_at
        self._session.flush()
        return _to_conflict_dto(row)


class SqlAlchemyCredentialRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, dto: ClientCredentialDTO, key_hash: str) -> ClientCredentialDTO:
        row = ClientCredentialORM(
            id=dto.id,
            client_id=dto.client_id,
            label=dto.label,
            key_prefix=dto.key_prefix,
            key_hash=key_hash,
            is_admin=dto.is_admin,
            is_revoked=dto.is_revoked,
            revoked_at=dto.revoked_at,
            created_at=dto.created_at,
            last_used_at=dto.last_used_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_credential_dto(row)

    def get_by_client_id(self, client_id: str) -> tuple[ClientCredentialDTO, str] | None:
        stmt = select(ClientCredentialORM).where(ClientCredentialORM.client_id == client_id)
        row = self._session.execute(stmt).scalar_one_or_none()
        return (_to_credential_dto(row), row.key_hash) if row is not None else None

    def get_by_key_hash(self, key_hash: str) -> tuple[ClientCredentialDTO, str] | None:
        stmt = select(ClientCredentialORM).where(ClientCredentialORM.key_hash == key_hash)
        row = self._session.execute(stmt).scalar_one_or_none()
        return (_to_credential_dto(row), row.key_hash) if row is not None else None

    def revoke(self, client_id: str, revoked_at: datetime) -> ClientCredentialDTO:
        stmt = select(ClientCredentialORM).where(ClientCredentialORM.client_id == client_id)
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is None:
            raise NotFoundError(f"Client credential '{client_id}' not found.")
        row.is_revoked = True
        row.revoked_at = revoked_at
        self._session.flush()
        return _to_credential_dto(row)

    def touch_last_used(self, client_id: str, used_at: datetime) -> None:
        self._session.execute(
            update(ClientCredentialORM)
            .where(ClientCredentialORM.client_id == client_id)
            .values(last_used_at=used_at)
        )


class SqlAlchemyMembershipRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert(self, dto: ProjectMembershipDTO) -> ProjectMembershipDTO:
        stmt = select(ProjectMembershipORM).where(
            ProjectMembershipORM.project_id == dto.project_id,
            ProjectMembershipORM.client_id == dto.client_id,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is not None:
            row.role = dto.role.value
            self._session.flush()
            return _to_membership_dto(row)
        row = ProjectMembershipORM(
            id=dto.id,
            project_id=dto.project_id,
            client_id=dto.client_id,
            role=dto.role.value,
            created_at=dto.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_membership_dto(row)

    def get(self, project_id: str, client_id: str) -> ProjectMembershipDTO | None:
        stmt = select(ProjectMembershipORM).where(
            ProjectMembershipORM.project_id == project_id,
            ProjectMembershipORM.client_id == client_id,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_membership_dto(row) if row is not None else None

    def list_for_client(self, client_id: str) -> list[ProjectMembershipDTO]:
        stmt = select(ProjectMembershipORM).where(ProjectMembershipORM.client_id == client_id)
        return [_to_membership_dto(r) for r in self._session.execute(stmt).scalars().all()]

    def list_for_project(self, project_id: str) -> list[ProjectMembershipDTO]:
        stmt = select(ProjectMembershipORM).where(ProjectMembershipORM.project_id == project_id)
        return [_to_membership_dto(r) for r in self._session.execute(stmt).scalars().all()]
