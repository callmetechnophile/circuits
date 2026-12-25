"""Versioned contract envelope and schema registry."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ecb.domain.enums import EntityType, OperationType
from ecb.domain.models import (
    SCHEMA_VERSION,
    AuditEventDTO,
    ContextRecordDTO,
    DecisionDTO,
    ExperimentDTO,
    HandoffDTO,
    ImplementationReportDTO,
    ProjectDTO,
    SpecificationDTO,
    TestRunDTO,
    WorkspaceDTO,
)


class EventEnvelope(BaseModel):
    """Versioned event envelope for transactional outbox/inbox synchronization."""

    model_config = ConfigDict(frozen=True)

    event_id: str
    schema_version: str = SCHEMA_VERSION
    project_id: str
    origin_client_id: str
    entity_type: EntityType
    entity_id: str
    operation: OperationType
    entity_revision: int = Field(ge=1)
    created_at: datetime
    payload_hash: str = Field(min_length=64, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)


CONTRACT_MODELS: dict[str, type[BaseModel]] = {
    "project": ProjectDTO,
    "workspace": WorkspaceDTO,
    "specification": SpecificationDTO,
    "decision": DecisionDTO,
    "context_record": ContextRecordDTO,
    "handoff": HandoffDTO,
    "implementation_report": ImplementationReportDTO,
    "test_run": TestRunDTO,
    "experiment": ExperimentDTO,
    "audit_event": AuditEventDTO,
    "event_envelope": EventEnvelope,
}


def export_json_schemas() -> dict[str, dict[str, Any]]:
    """Return JSON schemas for all versioned ECB external contracts."""
    return {name: model.model_json_schema() for name, model in CONTRACT_MODELS.items()}
