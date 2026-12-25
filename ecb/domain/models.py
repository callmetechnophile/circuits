"""Pydantic boundary schemas and domain DTOs for all ECB entities."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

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

SCHEMA_VERSION = "1.0"


def utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def new_uuid() -> str:
    """Generate a new canonical UUID4 string."""
    return str(uuid4())


def _validate_uuid_str(value: str) -> str:
    parsed = UUID(value)
    return str(parsed)


class DomainModel(BaseModel):
    """Base configuration for all ECB domain DTOs."""

    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Project & Workspace
# ---------------------------------------------------------------------------


class ProjectCreate(DomainModel):
    slug: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    repo_url: str | None = Field(default=None, max_length=500)
    default_branch: str = Field(default="main", min_length=1, max_length=120)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdate(DomainModel):
    expected_revision: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    repo_url: str | None = Field(default=None, max_length=500)
    default_branch: str | None = Field(default=None, min_length=1, max_length=120)
    metadata: dict[str, Any] | None = None
    is_archived: bool | None = None


class ProjectDTO(DomainModel):
    id: str
    slug: str
    name: str
    description: str
    repo_url: str | None
    default_branch: str
    metadata: dict[str, Any]
    revision: int
    is_archived: bool
    schema_version: str
    created_at: datetime
    updated_at: datetime


class WorkspaceCreate(DomainModel):
    project_id: str
    name: str = Field(min_length=1, max_length=200)
    local_path: str = Field(min_length=1, max_length=1000)
    repo_identity: str | None = Field(default=None, max_length=500)
    host_label: str = Field(default="local", max_length=120)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class WorkspaceDTO(DomainModel):
    id: str
    project_id: str
    name: str
    local_path: str
    repo_identity: str | None
    host_label: str
    metadata: dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Specifications
# ---------------------------------------------------------------------------


class SpecificationCreate(DomainModel):
    project_id: str
    key: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=200_000)
    state: RecordState = RecordState.DRAFT
    tags: list[str] = Field(default_factory=list, max_length=50)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class SpecificationUpdate(DomainModel):
    expected_revision: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = Field(default=None, min_length=1, max_length=200_000)
    tags: list[str] | None = Field(default=None, max_length=50)
    metadata: dict[str, Any] | None = None


class SpecificationTransition(DomainModel):
    expected_revision: int = Field(ge=1)
    target_state: RecordState
    reason: str = Field(default="", max_length=1000)


class SpecificationSupersede(DomainModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=200_000)
    new_state: RecordState = RecordState.PROPOSED
    reason: str = Field(min_length=1, max_length=2000)
    tags: list[str] | None = Field(default=None, max_length=50)
    metadata: dict[str, Any] | None = None


class SpecificationDTO(DomainModel):
    id: str
    project_id: str
    lineage_id: str
    key: str
    title: str
    body: str
    state: RecordState
    revision: int
    supersedes_id: str | None
    superseded_by_id: str | None
    tags: list[str]
    metadata: dict[str, Any]
    author_client_id: str
    origin: str
    schema_version: str
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Decisions
# ---------------------------------------------------------------------------


class DecisionCreate(DomainModel):
    project_id: str
    key: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")
    title: str = Field(min_length=1, max_length=300)
    rationale: str = Field(min_length=1, max_length=200_000)
    consequences: str = Field(default="", max_length=100_000)
    state: RecordState = RecordState.DRAFT
    tags: list[str] = Field(default_factory=list, max_length=50)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class DecisionUpdate(DomainModel):
    expected_revision: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    rationale: str | None = Field(default=None, min_length=1, max_length=200_000)
    consequences: str | None = Field(default=None, max_length=100_000)
    tags: list[str] | None = Field(default=None, max_length=50)
    metadata: dict[str, Any] | None = None


class DecisionTransition(DomainModel):
    expected_revision: int = Field(ge=1)
    target_state: RecordState
    reason: str = Field(default="", max_length=1000)


class DecisionSupersede(DomainModel):
    title: str = Field(min_length=1, max_length=300)
    rationale: str = Field(min_length=1, max_length=200_000)
    consequences: str = Field(default="", max_length=100_000)
    new_state: RecordState = RecordState.PROPOSED
    reason: str = Field(min_length=1, max_length=2000)
    tags: list[str] | None = Field(default=None, max_length=50)
    metadata: dict[str, Any] | None = None


class DecisionDTO(DomainModel):
    id: str
    project_id: str
    lineage_id: str
    key: str
    title: str
    rationale: str
    consequences: str
    state: RecordState
    revision: int
    supersedes_id: str | None
    superseded_by_id: str | None
    tags: list[str]
    metadata: dict[str, Any]
    author_client_id: str
    origin: str
    schema_version: str
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Context Records (versioned append-revision records)
# ---------------------------------------------------------------------------


class ContextRecordCreate(DomainModel):
    project_id: str
    key: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=200_000)
    category: str = Field(default="note", min_length=1, max_length=60)
    tags: list[str] = Field(default_factory=list, max_length=50)
    metadata: dict[str, Any] = Field(default_factory=dict)
    provenance_ref: str | None = Field(default=None, max_length=500)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class ContextRecordRevise(DomainModel):
    expected_revision: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=200_000)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    tags: list[str] | None = Field(default=None, max_length=50)
    metadata: dict[str, Any] | None = None
    provenance_ref: str | None = Field(default=None, max_length=500)


class ContextRecordDTO(DomainModel):
    id: str
    project_id: str
    lineage_id: str
    key: str
    title: str
    content: str
    category: str
    revision: int
    is_latest: bool
    tags: list[str]
    metadata: dict[str, Any]
    provenance_ref: str | None
    author_client_id: str
    origin: str
    schema_version: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Handoffs, Implementation Reports, Test Runs, Experiments
# ---------------------------------------------------------------------------


class HandoffCreate(DomainModel):
    project_id: str
    title: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=50_000)
    target_client: str = Field(default="antigravity", min_length=1, max_length=120)
    spec_ids: list[str] = Field(default_factory=list)
    decision_ids: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class HandoffStatusUpdate(DomainModel):
    expected_revision: int = Field(ge=1)
    status: HandoffStatus
    note: str = Field(default="", max_length=2000)


class HandoffDTO(DomainModel):
    id: str
    project_id: str
    title: str
    summary: str
    status: HandoffStatus
    target_client: str
    spec_ids: list[str]
    decision_ids: list[str]
    acceptance_criteria: list[str]
    metadata: dict[str, Any]
    revision: int
    author_client_id: str
    origin: str
    schema_version: str
    created_at: datetime
    updated_at: datetime


class ImplementationReportCreate(DomainModel):
    project_id: str
    handoff_id: str | None = None
    title: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=100_000)
    commit_sha: str | None = Field(default=None, max_length=64)
    branch: str | None = Field(default=None, max_length=200)
    changed_files: list[str] = Field(default_factory=list)
    verification_summary: str = Field(default="", max_length=50_000)
    known_limitations: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class ImplementationReportDTO(DomainModel):
    id: str
    project_id: str
    handoff_id: str | None
    title: str
    summary: str
    commit_sha: str | None
    branch: str | None
    changed_files: list[str]
    verification_summary: str
    known_limitations: list[str]
    metadata: dict[str, Any]
    revision: int
    author_client_id: str
    origin: str
    schema_version: str
    created_at: datetime


class TestRunCreate(DomainModel):
    project_id: str
    report_id: str | None = None
    suite_name: str = Field(min_length=1, max_length=200)
    command: str = Field(min_length=1, max_length=2000)
    status: TestStatus
    passed_count: int = Field(default=0, ge=0)
    failed_count: int = Field(default=0, ge=0)
    skipped_count: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0.0, ge=0.0)
    commit_sha: str | None = Field(default=None, max_length=64)
    output_excerpt: str = Field(default="", max_length=50_000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class TestRunDTO(DomainModel):
    id: str
    project_id: str
    report_id: str | None
    suite_name: str
    command: str
    status: TestStatus
    passed_count: int
    failed_count: int
    skipped_count: int
    duration_ms: float
    commit_sha: str | None
    output_excerpt: str
    metadata: dict[str, Any]
    author_client_id: str
    origin: str
    schema_version: str
    created_at: datetime


class ExperimentCreate(DomainModel):
    project_id: str
    title: str = Field(min_length=1, max_length=300)
    hypothesis: str = Field(min_length=1, max_length=50_000)
    methodology: str = Field(default="", max_length=50_000)
    parameters: dict[str, Any] = Field(default_factory=dict)
    results: dict[str, Any] = Field(default_factory=dict)
    evidence_kind: str = Field(
        default="simulated", pattern=r"^(simulated|measured|inferred|speculative)$"
    )
    commit_sha: str | None = Field(default=None, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _check_project_id = field_validator("project_id")(_validate_uuid_str)


class ExperimentDTO(DomainModel):
    id: str
    project_id: str
    title: str
    hypothesis: str
    methodology: str
    parameters: dict[str, Any]
    results: dict[str, Any]
    evidence_kind: str
    commit_sha: str | None
    metadata: dict[str, Any]
    author_client_id: str
    origin: str
    schema_version: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Sync Events, Audit Events, Credentials, Memberships
# ---------------------------------------------------------------------------


class SyncEventDTO(DomainModel):
    event_id: str
    schema_version: str
    project_id: str
    origin_client_id: str
    entity_type: EntityType
    entity_id: str
    operation: OperationType
    entity_revision: int
    payload_hash: str
    payload: dict[str, Any]
    status: SyncStatus
    retry_count: int
    last_error: str | None
    next_retry_at: datetime | None
    acknowledged_at: datetime | None
    created_at: datetime


class AuditEventDTO(DomainModel):
    id: str
    project_id: str | None
    actor_client_id: str
    origin: str
    entity_type: EntityType
    entity_id: str
    operation: OperationType
    entity_revision: int | None
    provenance: dict[str, Any]
    created_at: datetime


class ConflictDTO(DomainModel):
    id: str
    project_id: str
    entity_type: EntityType
    entity_id: str
    local_event_id: str | None
    local_revision: int | None
    remote_revision: int | None
    reason: str
    local_payload: dict[str, Any]
    remote_payload: dict[str, Any]
    status: ConflictStatus
    resolution_note: str | None
    resolved_by_client_id: str | None
    resolved_at: datetime | None
    created_at: datetime


class ClientCredentialDTO(DomainModel):
    id: str
    client_id: str
    label: str
    key_prefix: str
    is_admin: bool
    is_revoked: bool
    revoked_at: datetime | None
    created_at: datetime
    last_used_at: datetime | None


class ProjectMembershipDTO(DomainModel):
    id: str
    project_id: str
    client_id: str
    role: Role
    created_at: datetime
