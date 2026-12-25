"""Native SurrealDB repository implementations matching ECB UnitOfWork protocols."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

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

if TYPE_CHECKING:
    from adapters.surrealdb.uow import SurrealUnitOfWork

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _fmt_dt(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).isoformat()
    return dt.astimezone(UTC).isoformat()


def _parse_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=UTC)
    if isinstance(val, str):
        parsed = datetime.fromisoformat(val)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    return datetime.now(UTC)


def _parse_dt_opt(val: Any) -> datetime | None:
    if val is None:
        return None
    return _parse_dt(val)


def _doc_id(row: dict[str, Any]) -> str:
    if "entity_id" in row and row["entity_id"] is not None:
        return str(row["entity_id"])
    raw = row.get("id")
    if raw is not None and hasattr(raw, "record_id"):
        return str(raw.record_id)
    if isinstance(raw, str) and ":" in raw:
        return raw.split(":", 1)[1].strip("⟨⟩")
    return str(raw)


def _to_project(row: dict[str, Any]) -> ProjectDTO:
    return ProjectDTO(
        id=_doc_id(row),
        slug=row["slug"],
        name=row["name"],
        description=row.get("description", ""),
        repo_url=row.get("repo_url"),
        default_branch=row.get("default_branch", "main"),
        metadata=dict(row.get("metadata") or {}),
        revision=int(row["revision"]),
        is_archived=bool(row.get("is_archived", False)),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
        updated_at=_parse_dt(row["updated_at"]),
    )


def _to_workspace(row: dict[str, Any]) -> WorkspaceDTO:
    return WorkspaceDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        name=row["name"],
        local_path=row["local_path"],
        repo_identity=row.get("repo_identity"),
        host_label=row.get("host_label", "local"),
        metadata=dict(row.get("metadata") or {}),
        is_active=bool(row.get("is_active", True)),
        created_at=_parse_dt(row["created_at"]),
        updated_at=_parse_dt(row["updated_at"]),
    )


def _to_spec(row: dict[str, Any]) -> SpecificationDTO:
    return SpecificationDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        lineage_id=row["lineage_id"],
        key=row["key"],
        title=row["title"],
        body=row["body"],
        state=RecordState(row["state"]),
        revision=int(row["revision"]),
        supersedes_id=row.get("supersedes_id"),
        superseded_by_id=row.get("superseded_by_id"),
        tags=list(row.get("tags") or []),
        metadata=dict(row.get("metadata") or {}),
        author_client_id=row["author_client_id"],
        origin=row.get("origin", "cloud"),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
        updated_at=_parse_dt(row["updated_at"]),
    )


def _to_decision(row: dict[str, Any]) -> DecisionDTO:
    return DecisionDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        lineage_id=row["lineage_id"],
        key=row["key"],
        title=row["title"],
        rationale=row["rationale"],
        consequences=row.get("consequences", ""),
        state=RecordState(row["state"]),
        revision=int(row["revision"]),
        supersedes_id=row.get("supersedes_id"),
        superseded_by_id=row.get("superseded_by_id"),
        tags=list(row.get("tags") or []),
        metadata=dict(row.get("metadata") or {}),
        author_client_id=row["author_client_id"],
        origin=row.get("origin", "cloud"),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
        updated_at=_parse_dt(row["updated_at"]),
    )


def _to_context(row: dict[str, Any]) -> ContextRecordDTO:
    return ContextRecordDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        lineage_id=row["lineage_id"],
        key=row["key"],
        title=row["title"],
        content=row["content"],
        category=row.get("category", "note"),
        revision=int(row["revision"]),
        is_latest=bool(row.get("is_latest", True)),
        tags=list(row.get("tags") or []),
        metadata=dict(row.get("metadata") or {}),
        provenance_ref=row.get("provenance_ref"),
        author_client_id=row["author_client_id"],
        origin=row.get("origin", "cloud"),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_handoff(row: dict[str, Any]) -> HandoffDTO:
    return HandoffDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        title=row["title"],
        summary=row["summary"],
        status=HandoffStatus(row["status"]),
        target_client=row.get("target_client", "antigravity"),
        spec_ids=list(row.get("spec_ids") or []),
        decision_ids=list(row.get("decision_ids") or []),
        acceptance_criteria=list(row.get("acceptance_criteria") or []),
        metadata=dict(row.get("metadata") or {}),
        revision=int(row["revision"]),
        author_client_id=row["author_client_id"],
        origin=row.get("origin", "cloud"),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
        updated_at=_parse_dt(row["updated_at"]),
    )


def _to_report(row: dict[str, Any]) -> ImplementationReportDTO:
    return ImplementationReportDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        handoff_id=row.get("handoff_id"),
        title=row["title"],
        summary=row["summary"],
        commit_sha=row.get("commit_sha"),
        branch=row.get("branch"),
        changed_files=list(row.get("changed_files") or []),
        verification_summary=row.get("verification_summary", ""),
        known_limitations=list(row.get("known_limitations") or []),
        metadata=dict(row.get("metadata") or {}),
        revision=int(row.get("revision", 1)),
        author_client_id=row["author_client_id"],
        origin=row.get("origin", "cloud"),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_test_run(row: dict[str, Any]) -> TestRunDTO:
    return TestRunDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        report_id=row.get("report_id"),
        suite_name=row["suite_name"],
        command=row["command"],
        status=TestStatus(row["status"]),
        passed_count=int(row.get("passed_count", 0)),
        failed_count=int(row.get("failed_count", 0)),
        skipped_count=int(row.get("skipped_count", 0)),
        duration_ms=float(row.get("duration_ms", 0.0)),
        commit_sha=row.get("commit_sha"),
        output_excerpt=row.get("output_excerpt", ""),
        metadata=dict(row.get("metadata") or {}),
        author_client_id=row["author_client_id"],
        origin=row.get("origin", "cloud"),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_experiment(row: dict[str, Any]) -> ExperimentDTO:
    return ExperimentDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        title=row["title"],
        hypothesis=row["hypothesis"],
        methodology=row.get("methodology", ""),
        parameters=dict(row.get("parameters") or {}),
        results=dict(row.get("results") or {}),
        evidence_kind=row.get("evidence_kind", "simulated"),
        commit_sha=row.get("commit_sha"),
        metadata=dict(row.get("metadata") or {}),
        author_client_id=row["author_client_id"],
        origin=row.get("origin", "cloud"),
        schema_version=row.get("schema_version", "1.0"),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_sync_event(row: dict[str, Any]) -> SyncEventDTO:
    return SyncEventDTO(
        event_id=row["event_id"],
        schema_version=row.get("schema_version", "1.0"),
        project_id=row["project_id"],
        origin_client_id=row["origin_client_id"],
        entity_type=EntityType(row["entity_type"]),
        entity_id=row["entity_id"],
        operation=OperationType(row["operation"]),
        entity_revision=int(row["entity_revision"]),
        payload_hash=row["payload_hash"],
        payload=dict(row.get("payload") or {}),
        status=SyncStatus(row["status"]),
        retry_count=int(row.get("retry_count", 0)),
        last_error=row.get("last_error"),
        next_retry_at=_parse_dt_opt(row.get("next_retry_at")),
        acknowledged_at=_parse_dt_opt(row.get("acknowledged_at")),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_audit(row: dict[str, Any]) -> AuditEventDTO:
    return AuditEventDTO(
        id=_doc_id(row),
        project_id=row.get("project_id"),
        actor_client_id=row["actor_client_id"],
        origin=row["origin"],
        entity_type=EntityType(row["entity_type"]),
        entity_id=row["entity_id"],
        operation=OperationType(row["operation"]),
        entity_revision=(
            int(row["entity_revision"]) if row.get("entity_revision") is not None else None
        ),
        provenance=dict(row.get("provenance") or {}),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_conflict(row: dict[str, Any]) -> ConflictDTO:
    return ConflictDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        entity_type=EntityType(row["entity_type"]),
        entity_id=row["entity_id"],
        local_event_id=row.get("local_event_id"),
        local_revision=int(row["local_revision"])
        if row.get("local_revision") is not None
        else None,
        remote_revision=int(row["remote_revision"])
        if row.get("remote_revision") is not None
        else None,
        reason=row["reason"],
        local_payload=dict(row.get("local_payload") or {}),
        remote_payload=dict(row.get("remote_payload") or {}),
        status=ConflictStatus(row["status"]),
        resolution_note=row.get("resolution_note"),
        resolved_by_client_id=row.get("resolved_by_client_id"),
        resolved_at=_parse_dt_opt(row.get("resolved_at")),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_credential(row: dict[str, Any]) -> tuple[ClientCredentialDTO, str]:
    dto = ClientCredentialDTO(
        id=_doc_id(row),
        client_id=row["client_id"],
        label=row["label"],
        key_prefix=row["key_prefix"],
        is_admin=bool(row.get("is_admin", False)),
        is_revoked=bool(row.get("is_revoked", False)),
        revoked_at=_parse_dt_opt(row.get("revoked_at")),
        created_at=_parse_dt(row["created_at"]),
        last_used_at=_parse_dt_opt(row.get("last_used_at")),
    )
    return dto, str(row["key_hash"])


def _to_membership(row: dict[str, Any]) -> ProjectMembershipDTO:
    return ProjectMembershipDTO(
        id=_doc_id(row),
        project_id=row["project_id"],
        client_id=row["client_id"],
        role=Role(row["role"]),
        created_at=_parse_dt(row["created_at"]),
    )


class SurrealProjectRepository:
    TABLE = "projects"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def _doc(self, dto: ProjectDTO) -> dict[str, Any]:
        return {
            "entity_id": dto.id,
            "slug": dto.slug,
            "name": dto.name,
            "description": dto.description,
            "repo_url": dto.repo_url,
            "default_branch": dto.default_branch,
            "metadata": dict(dto.metadata),
            "revision": dto.revision,
            "is_archived": dto.is_archived,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
            "updated_at": _fmt_dt(dto.updated_at),
        }

    def create(self, dto: ProjectDTO) -> ProjectDTO:
        doc = self._doc(dto)
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, project_id: str) -> ProjectDTO | None:
        row = self._uow.get_row(self.TABLE, project_id)
        return _to_project(row) if row is not None else None

    def get_by_slug(self, slug: str) -> ProjectDTO | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM projects WHERE slug = $slug LIMIT 1;", {"slug": slug}
        )
        return _to_project(rows[0]) if rows else None

    def list_accessible(self, allowed_ids: frozenset[str] | None) -> list[ProjectDTO]:
        if allowed_ids is not None:
            if not allowed_ids:
                return []
            rows = self._uow.db.query_rows(
                "SELECT * FROM projects WHERE entity_id IN $ids ORDER BY created_at ASC;",
                {"ids": sorted(allowed_ids)},
            )
        else:
            rows = self._uow.db.query_rows("SELECT * FROM projects ORDER BY created_at ASC;")
        return [_to_project(r) for r in rows]

    def update(self, dto: ProjectDTO, expected_revision: int) -> ProjectDTO:
        patch = {
            "name": dto.name,
            "description": dto.description,
            "repo_url": dto.repo_url,
            "default_branch": dto.default_branch,
            "metadata": dict(dto.metadata),
            "revision": dto.revision,
            "is_archived": dto.is_archived,
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_revision_update(self.TABLE, dto.id, expected_revision, patch)
        return dto


class SurrealWorkspaceRepository:
    TABLE = "workspaces"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: WorkspaceDTO) -> WorkspaceDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "name": dto.name,
            "local_path": dto.local_path,
            "repo_identity": dto.repo_identity,
            "host_label": dto.host_label,
            "metadata": dict(dto.metadata),
            "is_active": dto.is_active,
            "created_at": _fmt_dt(dto.created_at),
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, workspace_id: str) -> WorkspaceDTO | None:
        row = self._uow.get_row(self.TABLE, workspace_id)
        return _to_workspace(row) if row is not None else None

    def list_by_project(self, project_id: str) -> list[WorkspaceDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM workspaces WHERE project_id = $pid ORDER BY created_at ASC;",
            {"pid": project_id},
        )
        return [_to_workspace(r) for r in rows]

    def find_by_path(self, local_path: str) -> WorkspaceDTO | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM workspaces WHERE local_path = $path AND is_active = true LIMIT 1;",
            {"path": local_path},
        )
        return _to_workspace(rows[0]) if rows else None

    def find_by_repo_identity(self, repo_identity: str) -> WorkspaceDTO | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM workspaces WHERE repo_identity = $repo AND is_active = true LIMIT 1;",
            {"repo": repo_identity},
        )
        return _to_workspace(rows[0]) if rows else None

    def list_accessible(self, allowed_project_ids: frozenset[str] | None) -> list[WorkspaceDTO]:
        if allowed_project_ids is not None:
            if not allowed_project_ids:
                return []
            rows = self._uow.db.query_rows(
                "SELECT * FROM workspaces WHERE project_id IN $pids ORDER BY created_at ASC;",
                {"pids": sorted(allowed_project_ids)},
            )
        else:
            rows = self._uow.db.query_rows("SELECT * FROM workspaces ORDER BY created_at ASC;")
        return [_to_workspace(r) for r in rows]


class SurrealSpecificationRepository:
    TABLE = "specifications"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: SpecificationDTO) -> SpecificationDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "lineage_id": dto.lineage_id,
            "key": dto.key,
            "title": dto.title,
            "body": dto.body,
            "state": dto.state.value,
            "revision": dto.revision,
            "supersedes_id": dto.supersedes_id,
            "superseded_by_id": dto.superseded_by_id,
            "tags": list(dto.tags),
            "metadata": dict(dto.metadata),
            "author_client_id": dto.author_client_id,
            "origin": dto.origin,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, spec_id: str) -> SpecificationDTO | None:
        row = self._uow.get_row(self.TABLE, spec_id)
        return _to_spec(row) if row is not None else None

    def get_latest_by_key(self, project_id: str, key: str) -> SpecificationDTO | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM specifications WHERE project_id = $pid AND key = $k "
            "ORDER BY revision DESC, created_at DESC LIMIT 1;",
            {"pid": project_id, "k": key},
        )
        return _to_spec(rows[0]) if rows else None

    def list_by_project(
        self, project_id: str, *, state: RecordState | None = None
    ) -> list[SpecificationDTO]:
        if state is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM specifications WHERE project_id = $pid AND state = $st "
                "ORDER BY key ASC, revision DESC;",
                {"pid": project_id, "st": state.value},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM specifications WHERE project_id = $pid "
                "ORDER BY key ASC, revision DESC;",
                {"pid": project_id},
            )
        return [_to_spec(r) for r in rows]

    def list_history(self, project_id: str, lineage_id: str) -> list[SpecificationDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM specifications WHERE project_id = $pid AND lineage_id = $lid "
            "ORDER BY revision ASC;",
            {"pid": project_id, "lid": lineage_id},
        )
        return [_to_spec(r) for r in rows]

    def update_in_place(self, dto: SpecificationDTO, expected_revision: int) -> SpecificationDTO:
        patch = {
            "title": dto.title,
            "body": dto.body,
            "state": dto.state.value,
            "revision": dto.revision,
            "tags": list(dto.tags),
            "metadata": dict(dto.metadata),
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_revision_update(self.TABLE, dto.id, expected_revision, patch)
        return dto

    def mark_superseded(
        self, spec_id: str, superseded_by_id: str, expected_revision: int, updated_at: datetime
    ) -> SpecificationDTO:
        patch = {
            "state": RecordState.SUPERSEDED.value,
            "superseded_by_id": superseded_by_id,
            "updated_at": _fmt_dt(updated_at),
        }
        self._uow.stage_revision_update(self.TABLE, spec_id, expected_revision, patch)
        existing = self.get_by_id(spec_id)
        if existing is not None:
            return existing.model_copy(
                update={
                    "state": RecordState.SUPERSEDED,
                    "superseded_by_id": superseded_by_id,
                    "updated_at": updated_at,
                }
            )
        raise RuntimeError(f"Specification '{spec_id}' missing during supersede.")


class SurrealDecisionRepository:
    TABLE = "decisions"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: DecisionDTO) -> DecisionDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "lineage_id": dto.lineage_id,
            "key": dto.key,
            "title": dto.title,
            "rationale": dto.rationale,
            "consequences": dto.consequences,
            "state": dto.state.value,
            "revision": dto.revision,
            "supersedes_id": dto.supersedes_id,
            "superseded_by_id": dto.superseded_by_id,
            "tags": list(dto.tags),
            "metadata": dict(dto.metadata),
            "author_client_id": dto.author_client_id,
            "origin": dto.origin,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, decision_id: str) -> DecisionDTO | None:
        row = self._uow.get_row(self.TABLE, decision_id)
        return _to_decision(row) if row is not None else None

    def get_latest_by_key(self, project_id: str, key: str) -> DecisionDTO | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM decisions WHERE project_id = $pid AND key = $k "
            "ORDER BY revision DESC, created_at DESC LIMIT 1;",
            {"pid": project_id, "k": key},
        )
        return _to_decision(rows[0]) if rows else None

    def list_by_project(
        self, project_id: str, *, state: RecordState | None = None
    ) -> list[DecisionDTO]:
        if state is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM decisions WHERE project_id = $pid AND state = $st "
                "ORDER BY key ASC, revision DESC;",
                {"pid": project_id, "st": state.value},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM decisions WHERE project_id = $pid ORDER BY key ASC, revision DESC;",
                {"pid": project_id},
            )
        return [_to_decision(r) for r in rows]

    def list_history(self, project_id: str, lineage_id: str) -> list[DecisionDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM decisions WHERE project_id = $pid AND lineage_id = $lid "
            "ORDER BY revision ASC;",
            {"pid": project_id, "lid": lineage_id},
        )
        return [_to_decision(r) for r in rows]

    def update_in_place(self, dto: DecisionDTO, expected_revision: int) -> DecisionDTO:
        patch = {
            "title": dto.title,
            "rationale": dto.rationale,
            "consequences": dto.consequences,
            "state": dto.state.value,
            "revision": dto.revision,
            "tags": list(dto.tags),
            "metadata": dict(dto.metadata),
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_revision_update(self.TABLE, dto.id, expected_revision, patch)
        return dto

    def mark_superseded(
        self, decision_id: str, superseded_by_id: str, expected_revision: int, updated_at: datetime
    ) -> DecisionDTO:
        patch = {
            "state": RecordState.SUPERSEDED.value,
            "superseded_by_id": superseded_by_id,
            "updated_at": _fmt_dt(updated_at),
        }
        self._uow.stage_revision_update(self.TABLE, decision_id, expected_revision, patch)
        existing = self.get_by_id(decision_id)
        if existing is not None:
            return existing.model_copy(
                update={
                    "state": RecordState.SUPERSEDED,
                    "superseded_by_id": superseded_by_id,
                    "updated_at": updated_at,
                }
            )
        raise RuntimeError(f"Decision '{decision_id}' missing during supersede.")


class SurrealContextRepository:
    TABLE = "context_records"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: ContextRecordDTO) -> ContextRecordDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "lineage_id": dto.lineage_id,
            "key": dto.key,
            "title": dto.title,
            "content": dto.content,
            "category": dto.category,
            "revision": dto.revision,
            "is_latest": dto.is_latest,
            "tags": list(dto.tags),
            "metadata": dict(dto.metadata),
            "provenance_ref": dto.provenance_ref,
            "author_client_id": dto.author_client_id,
            "origin": dto.origin,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, record_id: str) -> ContextRecordDTO | None:
        row = self._uow.get_row(self.TABLE, record_id)
        return _to_context(row) if row is not None else None

    def get_latest_by_key(self, project_id: str, key: str) -> ContextRecordDTO | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM context_records "
            "WHERE project_id = $pid AND key = $k AND is_latest = true "
            "ORDER BY revision DESC LIMIT 1;",
            {"pid": project_id, "k": key},
        )
        return _to_context(rows[0]) if rows else None

    def mark_not_latest(self, record_id: str) -> None:
        self._uow.stage_merge(self.TABLE, record_id, {"is_latest": False})

    def list_latest(
        self, project_id: str, *, category: str | None = None, limit: int = 100
    ) -> list[ContextRecordDTO]:
        if category is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM context_records "
                "WHERE project_id = $pid AND is_latest = true AND category = $cat "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "cat": category, "lim": limit},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM context_records "
                "WHERE project_id = $pid AND is_latest = true "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "lim": limit},
            )
        return [_to_context(r) for r in rows]

    def list_history(self, project_id: str, lineage_id: str) -> list[ContextRecordDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM context_records WHERE project_id = $pid AND lineage_id = $lid "
            "ORDER BY revision ASC;",
            {"pid": project_id, "lid": lineage_id},
        )
        return [_to_context(r) for r in rows]

    def search(
        self, project_id: str, query: str, *, category: str | None = None, limit: int = 20
    ) -> list[ContextRecordDTO]:
        cleaned = query.strip()
        if not cleaned:
            return self.list_latest(project_id, category=category, limit=limit)

        tokens = _TOKEN_RE.findall(cleaned)
        if tokens:
            safe_q = " ".join(tokens)
            cat_clause = "AND category = $cat " if category is not None else ""
            params: dict[str, Any] = {"pid": project_id, "q": safe_q, "lim": limit}
            if category is not None:
                params["cat"] = category
            # SurrealDB BM25 scores are higher = more relevant; sort DESC deterministically.
            rows = self._uow.db.query_rows(
                "SELECT *, "
                "(search::score(1) + search::score(2) + search::score(3)) AS _score "
                "FROM context_records "
                f"WHERE project_id = $pid AND is_latest = true {cat_clause}"
                "AND (title @1@ $q OR content @2@ $q OR key @3@ $q) "
                "ORDER BY _score DESC, created_at DESC, entity_id ASC LIMIT $lim;",
                params,
            )
            if rows:
                return [_to_context(r) for r in rows]

            # Cross-field / partial-term BM25 fallback for multi-token queries
            unique_tokens = list(dict.fromkeys(tokens))[:8]
            if len(unique_tokens) > 1:
                or_terms: list[str] = []
                score_terms: list[str] = []
                or_params: dict[str, Any] = {"pid": project_id, "lim": limit}
                if category is not None:
                    or_params["cat"] = category
                ref = 1
                for i, tok in enumerate(unique_tokens):
                    pname = f"t{i}"
                    or_params[pname] = tok
                    or_terms.append(f"title @{ref}@ ${pname}")
                    score_terms.append(f"search::score({ref})")
                    ref += 1
                    or_terms.append(f"content @{ref}@ ${pname}")
                    score_terms.append(f"search::score({ref})")
                    ref += 1
                    or_terms.append(f"key @{ref}@ ${pname}")
                    score_terms.append(f"search::score({ref})")
                    ref += 1
                rows_or = self._uow.db.query_rows(
                    f"SELECT *, ({' + '.join(score_terms)}) AS _score "
                    "FROM context_records "
                    f"WHERE project_id = $pid AND is_latest = true {cat_clause}"
                    f"AND ({' OR '.join(or_terms)}) "
                    "ORDER BY _score DESC, created_at DESC, entity_id ASC LIMIT $lim;",
                    or_params,
                )
                if rows_or:
                    return [_to_context(r) for r in rows_or]

        # Deterministic substring fallback for punctuation-only or non-stemmed queries
        lowered = cleaned.lower()
        cat_clause = "AND category = $cat " if category is not None else ""
        params2: dict[str, Any] = {"pid": project_id, "needle": lowered, "lim": limit}
        if category is not None:
            params2["cat"] = category
        rows2 = self._uow.db.query_rows(
            "SELECT * FROM context_records "
            f"WHERE project_id = $pid AND is_latest = true {cat_clause}"
            "AND (string::contains(string::lowercase(title), $needle) "
            "OR string::contains(string::lowercase(content), $needle) "
            "OR string::contains(string::lowercase(key), $needle)) "
            "ORDER BY created_at DESC LIMIT $lim;",
            params2,
        )
        return [_to_context(r) for r in rows2]


class SurrealHandoffRepository:
    TABLE = "handoffs"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: HandoffDTO) -> HandoffDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "title": dto.title,
            "summary": dto.summary,
            "status": dto.status.value,
            "target_client": dto.target_client,
            "spec_ids": list(dto.spec_ids),
            "decision_ids": list(dto.decision_ids),
            "acceptance_criteria": list(dto.acceptance_criteria),
            "metadata": dict(dto.metadata),
            "revision": dto.revision,
            "author_client_id": dto.author_client_id,
            "origin": dto.origin,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, handoff_id: str) -> HandoffDTO | None:
        row = self._uow.get_row(self.TABLE, handoff_id)
        return _to_handoff(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, status: HandoffStatus | None = None
    ) -> list[HandoffDTO]:
        if status is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM handoffs WHERE project_id = $pid AND status = $st "
                "ORDER BY created_at DESC;",
                {"pid": project_id, "st": status.value},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM handoffs WHERE project_id = $pid ORDER BY created_at DESC;",
                {"pid": project_id},
            )
        return [_to_handoff(r) for r in rows]

    def update(self, dto: HandoffDTO, expected_revision: int) -> HandoffDTO:
        patch = {
            "status": dto.status.value,
            "metadata": dict(dto.metadata),
            "revision": dto.revision,
            "updated_at": _fmt_dt(dto.updated_at),
        }
        self._uow.stage_revision_update(self.TABLE, dto.id, expected_revision, patch)
        return dto


class SurrealImplementationReportRepository:
    TABLE = "implementation_reports"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: ImplementationReportDTO) -> ImplementationReportDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "handoff_id": dto.handoff_id,
            "title": dto.title,
            "summary": dto.summary,
            "commit_sha": dto.commit_sha,
            "branch": dto.branch,
            "changed_files": list(dto.changed_files),
            "verification_summary": dto.verification_summary,
            "known_limitations": list(dto.known_limitations),
            "metadata": dict(dto.metadata),
            "revision": dto.revision,
            "author_client_id": dto.author_client_id,
            "origin": dto.origin,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, report_id: str) -> ImplementationReportDTO | None:
        row = self._uow.get_row(self.TABLE, report_id)
        return _to_report(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, limit: int = 100
    ) -> list[ImplementationReportDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM implementation_reports WHERE project_id = $pid "
            "ORDER BY created_at DESC LIMIT $lim;",
            {"pid": project_id, "lim": limit},
        )
        return [_to_report(r) for r in rows]


class SurrealTestRunRepository:
    TABLE = "test_runs"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: TestRunDTO) -> TestRunDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "report_id": dto.report_id,
            "suite_name": dto.suite_name,
            "command": dto.command,
            "status": dto.status.value,
            "passed_count": dto.passed_count,
            "failed_count": dto.failed_count,
            "skipped_count": dto.skipped_count,
            "duration_ms": dto.duration_ms,
            "commit_sha": dto.commit_sha,
            "output_excerpt": dto.output_excerpt,
            "metadata": dict(dto.metadata),
            "author_client_id": dto.author_client_id,
            "origin": dto.origin,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, test_run_id: str) -> TestRunDTO | None:
        row = self._uow.get_row(self.TABLE, test_run_id)
        return _to_test_run(row) if row is not None else None

    def list_by_project(
        self, project_id: str, *, status: TestStatus | None = None, limit: int = 100
    ) -> list[TestRunDTO]:
        if status is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM test_runs WHERE project_id = $pid AND status = $st "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "st": status.value, "lim": limit},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM test_runs WHERE project_id = $pid "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "lim": limit},
            )
        return [_to_test_run(r) for r in rows]


class SurrealExperimentRepository:
    TABLE = "experiments"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: ExperimentDTO) -> ExperimentDTO:
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "title": dto.title,
            "hypothesis": dto.hypothesis,
            "methodology": dto.methodology,
            "parameters": dict(dto.parameters),
            "results": dict(dto.results),
            "evidence_kind": dto.evidence_kind,
            "commit_sha": dto.commit_sha,
            "metadata": dict(dto.metadata),
            "author_client_id": dto.author_client_id,
            "origin": dto.origin,
            "schema_version": dto.schema_version,
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, experiment_id: str) -> ExperimentDTO | None:
        row = self._uow.get_row(self.TABLE, experiment_id)
        return _to_experiment(row) if row is not None else None

    def list_by_project(self, project_id: str, *, limit: int = 100) -> list[ExperimentDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM experiments WHERE project_id = $pid "
            "ORDER BY created_at DESC LIMIT $lim;",
            {"pid": project_id, "lim": limit},
        )
        return [_to_experiment(r) for r in rows]


class SurrealAuditRepository:
    TABLE = "audit_events"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def append(self, dto: AuditEventDTO) -> AuditEventDTO:
        doc = {
            "entity_id": dto.entity_id,
            "audit_id": dto.id,
            "project_id": dto.project_id,
            "actor_client_id": dto.actor_client_id,
            "origin": dto.origin,
            "entity_type": dto.entity_type.value,
            "operation": dto.operation.value,
            "entity_revision": dto.entity_revision,
            "provenance": dict(dto.provenance),
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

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
        clauses: list[str] = []
        params: dict[str, Any] = {"lim": limit}
        if project_id is not None:
            clauses.append("project_id = $pid")
            params["pid"] = project_id
        elif allowed_project_ids is not None:
            if not allowed_project_ids:
                return []
            clauses.append("project_id IN $pids")
            params["pids"] = sorted(allowed_project_ids)
        if entity_type is not None:
            clauses.append("entity_type = $et")
            params["et"] = entity_type.value
        if entity_id is not None:
            clauses.append("entity_id = $eid")
            params["eid"] = entity_id
        if actor_client_id is not None:
            clauses.append("actor_client_id = $actor")
            params["actor"] = actor_client_id
        if operation is not None:
            clauses.append("operation = $op")
            params["op"] = operation.value
        where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
        rows = self._uow.db.query_rows(
            f"SELECT * FROM audit_events {where}ORDER BY created_at DESC LIMIT $lim;", params
        )
        results: list[AuditEventDTO] = []
        for r in rows:
            audit_id = str(r.get("audit_id") or _doc_id(r))
            results.append(
                AuditEventDTO(
                    id=audit_id,
                    project_id=r.get("project_id"),
                    actor_client_id=r["actor_client_id"],
                    origin=r["origin"],
                    entity_type=EntityType(r["entity_type"]),
                    entity_id=r["entity_id"],
                    operation=OperationType(r["operation"]),
                    entity_revision=(
                        int(r["entity_revision"]) if r.get("entity_revision") is not None else None
                    ),
                    provenance=dict(r.get("provenance") or {}),
                    created_at=_parse_dt(r["created_at"]),
                )
            )
        return results


class SurrealSyncEventRepository:
    TABLE = "sync_events"
    INBOX_TABLE = "sync_inbox"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def append(self, dto: SyncEventDTO) -> SyncEventDTO:
        doc = {
            "event_id": dto.event_id,
            "schema_version": dto.schema_version,
            "project_id": dto.project_id,
            "origin_client_id": dto.origin_client_id,
            "entity_type": dto.entity_type.value,
            "entity_id": dto.entity_id,
            "operation": dto.operation.value,
            "entity_revision": dto.entity_revision,
            "payload_hash": dto.payload_hash,
            "payload": dict(dto.payload),
            "status": dto.status.value,
            "retry_count": dto.retry_count,
            "last_error": dto.last_error,
            "next_retry_at": _fmt_dt(dto.next_retry_at),
            "acknowledged_at": _fmt_dt(dto.acknowledged_at),
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.event_id, doc)
        return dto

    def get_by_event_id(self, event_id: str) -> SyncEventDTO | None:
        row = self._uow.get_row(self.TABLE, event_id)
        return _to_sync_event(row) if row is not None else None

    def has_inbox_event(self, event_id: str) -> bool:
        return self._uow.get_row(self.INBOX_TABLE, event_id) is not None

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
        doc = {
            "event_id": event_id,
            "schema_version": schema_version,
            "project_id": project_id,
            "origin_client_id": origin_client_id,
            "entity_type": entity_type.value,
            "entity_id": entity_id,
            "operation": operation.value,
            "entity_revision": entity_revision,
            "payload_hash": payload_hash,
            "status": status,
            "processed_at": _fmt_dt(processed_at),
        }
        self._uow.stage_create(self.INBOX_TABLE, event_id, doc)

    def list_pending(
        self, *, project_id: str | None = None, limit: int = 100
    ) -> list[SyncEventDTO]:
        if project_id is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM sync_events WHERE project_id = $pid "
                "AND status IN ['PENDING', 'RETRYING'] ORDER BY created_at ASC LIMIT $lim;",
                {"pid": project_id, "lim": limit},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM sync_events WHERE status IN ['PENDING', 'RETRYING'] "
                "ORDER BY created_at ASC LIMIT $lim;",
                {"lim": limit},
            )
        return [_to_sync_event(r) for r in rows]

    def list_by_project(
        self, project_id: str, *, status: SyncStatus | None = None, limit: int = 100
    ) -> list[SyncEventDTO]:
        if status is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM sync_events WHERE project_id = $pid AND status = $st "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "st": status.value, "lim": limit},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM sync_events WHERE project_id = $pid "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "lim": limit},
            )
        return [_to_sync_event(r) for r in rows]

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
        existing = self.get_by_event_id(event_id)
        if existing is None:
            from ecb.domain.exceptions import NotFoundError

            raise NotFoundError(f"SyncEvent '{event_id}' not found.")
        patch: dict[str, Any] = {
            "status": status.value,
            "next_retry_at": _fmt_dt(next_retry_at),
        }
        if retry_count is not None:
            patch["retry_count"] = retry_count
        if last_error is not None:
            patch["last_error"] = last_error
        if acknowledged_at is not None:
            patch["acknowledged_at"] = _fmt_dt(acknowledged_at)
        self._uow.stage_merge(self.TABLE, event_id, patch)
        return existing.model_copy(
            update={
                "status": status,
                "retry_count": retry_count if retry_count is not None else existing.retry_count,
                "last_error": last_error if last_error is not None else existing.last_error,
                "next_retry_at": next_retry_at,
                "acknowledged_at": (
                    acknowledged_at if acknowledged_at is not None else existing.acknowledged_at
                ),
            }
        )


class SurrealConflictRepository:
    TABLE = "sync_conflicts"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: ConflictDTO) -> ConflictDTO:
        doc = {
            "entity_id": dto.entity_id,
            "conflict_id": dto.id,
            "project_id": dto.project_id,
            "entity_type": dto.entity_type.value,
            "local_event_id": dto.local_event_id,
            "local_revision": dto.local_revision,
            "remote_revision": dto.remote_revision,
            "reason": dto.reason,
            "local_payload": dict(dto.local_payload),
            "remote_payload": dict(dto.remote_payload),
            "status": dto.status.value,
            "resolution_note": dto.resolution_note,
            "resolved_by_client_id": dto.resolved_by_client_id,
            "resolved_at": _fmt_dt(dto.resolved_at),
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_id(self, conflict_id: str) -> ConflictDTO | None:
        row = self._uow.get_row(self.TABLE, conflict_id)
        if row is None:
            return None
        row_copy = dict(row)
        row_copy["conflict_id"] = row_copy.get("conflict_id") or conflict_id
        return self._to_dto(row_copy)

    def _to_dto(self, r: dict[str, Any]) -> ConflictDTO:
        return ConflictDTO(
            id=str(r.get("conflict_id") or _doc_id(r)),
            project_id=r["project_id"],
            entity_type=EntityType(r["entity_type"]),
            entity_id=r["entity_id"],
            local_event_id=r.get("local_event_id"),
            local_revision=(
                int(r["local_revision"]) if r.get("local_revision") is not None else None
            ),
            remote_revision=(
                int(r["remote_revision"]) if r.get("remote_revision") is not None else None
            ),
            reason=r["reason"],
            local_payload=dict(r.get("local_payload") or {}),
            remote_payload=dict(r.get("remote_payload") or {}),
            status=ConflictStatus(r["status"]),
            resolution_note=r.get("resolution_note"),
            resolved_by_client_id=r.get("resolved_by_client_id"),
            resolved_at=_parse_dt_opt(r.get("resolved_at")),
            created_at=_parse_dt(r["created_at"]),
        )

    def list_by_project(
        self, project_id: str, *, status: ConflictStatus | None = None, limit: int = 100
    ) -> list[ConflictDTO]:
        if status is not None:
            rows = self._uow.db.query_rows(
                "SELECT * FROM sync_conflicts WHERE project_id = $pid AND status = $st "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "st": status.value, "lim": limit},
            )
        else:
            rows = self._uow.db.query_rows(
                "SELECT * FROM sync_conflicts WHERE project_id = $pid "
                "ORDER BY created_at DESC LIMIT $lim;",
                {"pid": project_id, "lim": limit},
            )
        return [self._to_dto(r) for r in rows]

    def update(self, dto: ConflictDTO) -> ConflictDTO:
        patch = {
            "status": dto.status.value,
            "resolution_note": dto.resolution_note,
            "resolved_by_client_id": dto.resolved_by_client_id,
            "resolved_at": _fmt_dt(dto.resolved_at),
        }
        self._uow.stage_merge(self.TABLE, dto.id, patch)
        return dto


class SurrealCredentialRepository:
    TABLE = "client_credentials"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def create(self, dto: ClientCredentialDTO, key_hash: str) -> ClientCredentialDTO:
        doc = {
            "entity_id": dto.id,
            "client_id": dto.client_id,
            "label": dto.label,
            "key_prefix": dto.key_prefix,
            "key_hash": key_hash,
            "is_admin": dto.is_admin,
            "is_revoked": dto.is_revoked,
            "revoked_at": _fmt_dt(dto.revoked_at),
            "created_at": _fmt_dt(dto.created_at),
            "last_used_at": _fmt_dt(dto.last_used_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get_by_client_id(self, client_id: str) -> tuple[ClientCredentialDTO, str] | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM client_credentials WHERE client_id = $cid LIMIT 1;", {"cid": client_id}
        )
        return _to_credential(rows[0]) if rows else None

    def get_by_key_hash(self, key_hash: str) -> tuple[ClientCredentialDTO, str] | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM client_credentials WHERE key_hash = $kh LIMIT 1;", {"kh": key_hash}
        )
        return _to_credential(rows[0]) if rows else None

    def revoke(self, client_id: str, revoked_at: datetime) -> ClientCredentialDTO:
        found = self.get_by_client_id(client_id)
        if found is None:
            from ecb.domain.exceptions import NotFoundError

            raise NotFoundError(f"Client credential '{client_id}' not found.")
        dto, _ = found
        self._uow.stage_merge(
            self.TABLE, dto.id, {"is_revoked": True, "revoked_at": _fmt_dt(revoked_at)}
        )
        return dto.model_copy(update={"is_revoked": True, "revoked_at": revoked_at})

    def touch_last_used(self, client_id: str, used_at: datetime) -> None:
        found = self.get_by_client_id(client_id)
        if found is not None:
            dto, _ = found
            self._uow.stage_merge(self.TABLE, dto.id, {"last_used_at": _fmt_dt(used_at)})


class SurrealMembershipRepository:
    TABLE = "project_memberships"

    def __init__(self, uow: SurrealUnitOfWork) -> None:
        self._uow = uow

    def upsert(self, dto: ProjectMembershipDTO) -> ProjectMembershipDTO:
        existing = self.get(dto.project_id, dto.client_id)
        if existing is not None:
            self._uow.stage_merge(self.TABLE, existing.id, {"role": dto.role.value})
            return existing.model_copy(update={"role": dto.role})
        doc = {
            "entity_id": dto.id,
            "project_id": dto.project_id,
            "client_id": dto.client_id,
            "role": dto.role.value,
            "created_at": _fmt_dt(dto.created_at),
        }
        self._uow.stage_create(self.TABLE, dto.id, doc)
        return dto

    def get(self, project_id: str, client_id: str) -> ProjectMembershipDTO | None:
        rows = self._uow.db.query_rows(
            "SELECT * FROM project_memberships "
            "WHERE project_id = $pid AND client_id = $cid LIMIT 1;",
            {"pid": project_id, "cid": client_id},
        )
        return _to_membership(rows[0]) if rows else None

    def list_for_client(self, client_id: str) -> list[ProjectMembershipDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM project_memberships WHERE client_id = $cid;", {"cid": client_id}
        )
        return [_to_membership(r) for r in rows]

    def list_for_project(self, project_id: str) -> list[ProjectMembershipDTO]:
        rows = self._uow.db.query_rows(
            "SELECT * FROM project_memberships WHERE project_id = $pid;", {"pid": project_id}
        )
        return [_to_membership(r) for r in rows]
