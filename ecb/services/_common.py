"""Shared helpers for atomic audit and outbox recording inside services."""

from __future__ import annotations

from typing import Any

from ecb.domain.enums import EntityType, OperationType, SyncStatus
from ecb.domain.models import (
    SCHEMA_VERSION,
    AuditEventDTO,
    SyncEventDTO,
    new_uuid,
    utc_now,
)
from ecb.events import compute_payload_hash
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext


def record_mutation(
    uow: UnitOfWork,
    caller: CallerContext,
    *,
    project_id: str | None,
    entity_type: EntityType,
    entity_id: str,
    operation: OperationType,
    entity_revision: int | None,
    provenance: dict[str, Any] | None = None,
    outbox_payload: dict[str, Any] | None = None,
    emit_outbox: bool = False,
) -> AuditEventDTO:
    """Append an immutable audit event in the active SurrealDB transaction.

    Cloud synchronization outbox emission is retired (default `emit_outbox=False`).
    """
    now = utc_now()
    prov = dict(provenance or {})
    if caller.request_id:
        prov.setdefault("request_id", caller.request_id)
    audit = AuditEventDTO(
        id=new_uuid(),
        project_id=project_id,
        actor_client_id=caller.client_id,
        origin=caller.origin,
        entity_type=entity_type,
        entity_id=entity_id,
        operation=operation,
        entity_revision=entity_revision,
        provenance=prov,
        created_at=now,
    )
    saved_audit = uow.audit.append(audit)

    if emit_outbox and project_id is not None and outbox_payload is not None:
        sync_event = SyncEventDTO(
            event_id=new_uuid(),
            schema_version=SCHEMA_VERSION,
            project_id=project_id,
            origin_client_id=caller.client_id,
            entity_type=entity_type,
            entity_id=entity_id,
            operation=operation,
            entity_revision=entity_revision or 1,
            payload_hash=compute_payload_hash(outbox_payload),
            payload=dict(outbox_payload),
            status=SyncStatus.PENDING,
            retry_count=0,
            last_error=None,
            next_retry_at=None,
            acknowledged_at=None,
            created_at=now,
        )
        uow.sync_events.append(sync_event)

    return saved_audit
