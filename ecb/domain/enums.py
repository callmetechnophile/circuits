"""Enumerations for ECB domain entities, states, operations, and roles."""

from __future__ import annotations

from enum import StrEnum


class RecordState(StrEnum):
    """Lifecycle states for specifications, decisions, and versioned records."""

    DRAFT = "DRAFT"
    PROPOSED = "PROPOSED"
    APPROVED = "APPROVED"
    FROZEN = "FROZEN"
    SUPERSEDED = "SUPERSEDED"
    REJECTED = "REJECTED"
    ARCHIVED = "ARCHIVED"


class HandoffStatus(StrEnum):
    """Lifecycle states for implementation handoffs."""

    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TestStatus(StrEnum):
    """Outcome states for recorded test runs."""

    PASSED = "PASSED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    ERROR = "ERROR"
    NOT_RUN = "NOT_RUN"


class EntityType(StrEnum):
    """Canonical entity types tracked by ECB audit and sync events."""

    PROJECT = "project"
    WORKSPACE = "workspace"
    SPECIFICATION = "specification"
    DECISION = "decision"
    CONTEXT_RECORD = "context_record"
    HANDOFF = "handoff"
    IMPLEMENTATION_REPORT = "implementation_report"
    TEST_RUN = "test_run"
    EXPERIMENT = "experiment"
    ARCHITECTURE_REVIEW = "architecture_review"
    SYNC_EVENT = "sync_event"
    CONFLICT = "conflict"
    CLIENT_CREDENTIAL = "client_credential"
    PROJECT_MEMBERSHIP = "project_membership"


class OperationType(StrEnum):
    """Mutation operation types recorded in audit logs and outbox events."""

    CREATE = "CREATE"
    UPDATE = "UPDATE"
    TRANSITION = "TRANSITION"
    SUPERSEDE = "SUPERSEDE"
    ARCHIVE = "ARCHIVE"
    REVOKE = "REVOKE"
    RESOLVE = "RESOLVE"
    SYNC_INGEST = "SYNC_INGEST"
    IMPORT = "IMPORT"
    EXPORT = "EXPORT"


class SyncStatus(StrEnum):
    """Status of a transactional outbox/inbox synchronization event."""

    PENDING = "PENDING"
    IN_FLIGHT = "IN_FLIGHT"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RETRYING = "RETRYING"
    DEAD_LETTER = "DEAD_LETTER"
    CONFLICT = "CONFLICT"


class ConflictStatus(StrEnum):
    """Resolution state of a synchronization or Git conflict."""

    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class Role(StrEnum):
    """Project-scoped and global caller roles."""

    ADMIN = "admin"
    MAINTAINER = "maintainer"
    AGENT = "agent"
    READER = "reader"
