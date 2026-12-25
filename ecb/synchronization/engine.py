"""Transactional outbox/inbox synchronization engine for local SQLite <-> cloud DB nodes."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol

import httpx

from contracts.schemas import EventEnvelope
from ecb.domain.enums import (
    ConflictStatus,
    EntityType,
    HandoffStatus,
    OperationType,
    RecordState,
    SyncStatus,
    TestStatus,
)
from ecb.domain.models import (
    ConflictDTO,
    ContextRecordDTO,
    DecisionDTO,
    ExperimentDTO,
    HandoffDTO,
    ImplementationReportDTO,
    ProjectDTO,
    SpecificationDTO,
    SyncEventDTO,
    TestRunDTO,
    WorkspaceDTO,
    new_uuid,
    utc_now,
)
from ecb.domain.state_machine import IMMUTABLE_RECORD_STATES
from ecb.events import compute_payload_hash
from ecb.logging import log_event, redact_string
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext
from ecb.services._common import record_mutation

_logger = logging.getLogger("ecb.sync")

_APPEND_ONLY_ENTITIES = frozenset(
    {EntityType.IMPLEMENTATION_REPORT, EntityType.TEST_RUN, EntityType.EXPERIMENT}
)
_GOVERNED_ENTITIES = frozenset({EntityType.SPECIFICATION, EntityType.DECISION})


class IngestOutcome(StrEnum):
    ACKNOWLEDGED = "ACKNOWLEDGED"
    DUPLICATE = "DUPLICATE"
    CONFLICT = "CONFLICT"
    OUT_OF_ORDER = "OUT_OF_ORDER"
    REJECTED = "REJECTED"


@dataclass(frozen=True, slots=True)
class IngestResult:
    event_id: str
    outcome: IngestOutcome
    message: str
    conflict_id: str | None = None


@dataclass(slots=True)
class SyncRunSummary:
    attempted: int = 0
    acknowledged: int = 0
    duplicates: int = 0
    conflicts: int = 0
    retried: int = 0
    dead_lettered: int = 0
    out_of_order: int = 0
    duration_ms: float = 0.0
    errors: list[str] = field(default_factory=list)


class SyncTransport(Protocol):
    """Abstract transport delivering an EventEnvelope to the cloud ingestion endpoint."""

    def deliver(self, envelope: EventEnvelope) -> IngestResult: ...


def event_to_envelope(ev: SyncEventDTO) -> EventEnvelope:
    """Convert a persisted outbox SyncEventDTO into a versioned wire EventEnvelope."""
    return EventEnvelope(
        event_id=ev.event_id,
        schema_version=ev.schema_version,
        project_id=ev.project_id,
        origin_client_id=ev.origin_client_id,
        entity_type=ev.entity_type,
        entity_id=ev.entity_id,
        operation=ev.operation,
        entity_revision=ev.entity_revision,
        created_at=ev.created_at,
        payload_hash=ev.payload_hash,
        payload=dict(ev.payload),
    )


def _parse_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val
    if isinstance(val, str):
        return datetime.fromisoformat(val)
    return utc_now()


class CloudInboxProcessor:
    """Idempotent, revision-aware cloud ingestion processor backed by `sync_inbox`."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def ingest(self, caller: CallerContext, envelope: EventEnvelope) -> IngestResult:
        """Process one incoming EventEnvelope atomically with idempotency & conflict checks."""
        started = time.perf_counter()

        # Verify caller authorization for the target project (except project CREATE by admin).
        if not (
            envelope.entity_type == EntityType.PROJECT
            and envelope.operation == OperationType.CREATE
            and caller.is_admin
        ) and not caller.can_access_project(envelope.project_id):
            return IngestResult(
                event_id=envelope.event_id,
                outcome=IngestOutcome.REJECTED,
                message=f"Client '{caller.client_id}' is not authorized for project "
                f"'{envelope.project_id}'.",
            )

        # Verify deterministic payload integrity hash.
        computed_hash = compute_payload_hash(envelope.payload)
        if computed_hash != envelope.payload_hash:
            return IngestResult(
                event_id=envelope.event_id,
                outcome=IngestOutcome.REJECTED,
                message="Payload hash mismatch; event rejected to prevent corruption.",
            )

        now = utc_now()
        with self._uow_factory() as uow:
            # Import ORM inbox model locally to keep processor coupled only to persistence session.
            from adapters.persistence.orm import SyncInboxORM

            existing_inbox = uow.session.get(SyncInboxORM, envelope.event_id)  # type: ignore[attr-defined]
            if existing_inbox is not None:
                return IngestResult(
                    event_id=envelope.event_id,
                    outcome=IngestOutcome.DUPLICATE,
                    message="Event already processed (idempotent duplicate).",
                )

            result = self._apply_with_policy(uow, envelope, now)

            if result.outcome != IngestOutcome.OUT_OF_ORDER:
                inbox_row = SyncInboxORM(
                    event_id=envelope.event_id,
                    schema_version=envelope.schema_version,
                    project_id=envelope.project_id,
                    origin_client_id=envelope.origin_client_id,
                    entity_type=envelope.entity_type.value,
                    entity_id=envelope.entity_id,
                    operation=envelope.operation.value,
                    entity_revision=envelope.entity_revision,
                    payload_hash=envelope.payload_hash,
                    status=result.outcome.value,
                    processed_at=now,
                )
                uow.session.add(inbox_row)  # type: ignore[attr-defined]
                if result.outcome in (IngestOutcome.ACKNOWLEDGED, IngestOutcome.CONFLICT):
                    record_mutation(
                        uow,
                        caller,
                        project_id=envelope.project_id,
                        entity_type=envelope.entity_type,
                        entity_id=envelope.entity_id,
                        operation=OperationType.SYNC_INGEST,
                        entity_revision=envelope.entity_revision,
                        provenance={
                            "event_id": envelope.event_id,
                            "origin_client_id": envelope.origin_client_id,
                            "source_operation": envelope.operation.value,
                            "ingest_outcome": result.outcome.value,
                            "conflict_id": result.conflict_id,
                        },
                        emit_outbox=False,
                    )
            uow.commit()

        log_event(
            _logger,
            logging.INFO,
            f"sync ingest {envelope.entity_type.value} -> {result.outcome.value}",
            request_id=caller.request_id,
            event_id=envelope.event_id,
            project_id=envelope.project_id,
            client_id=caller.client_id,
            operation=f"sync_ingest:{envelope.entity_type.value}:{envelope.operation.value}",
            result=result.outcome.value,
            duration_ms=(time.perf_counter() - started) * 1000.0,
        )
        return result

    def _record_conflict(
        self,
        uow: UnitOfWork,
        envelope: EventEnvelope,
        *,
        local_revision: int | None,
        remote_revision: int | None,
        reason: str,
        remote_payload: dict[str, Any],
        now: datetime,
    ) -> IngestResult:
        conflict = ConflictDTO(
            id=new_uuid(),
            project_id=envelope.project_id,
            entity_type=envelope.entity_type,
            entity_id=envelope.entity_id,
            local_event_id=envelope.event_id,
            local_revision=local_revision,
            remote_revision=remote_revision,
            reason=reason,
            local_payload=dict(envelope.payload),
            remote_payload=dict(remote_payload),
            status=ConflictStatus.OPEN,
            resolution_note=None,
            resolved_by_client_id=None,
            resolved_at=None,
            created_at=now,
        )
        saved = uow.conflicts.create(conflict)
        return IngestResult(
            event_id=envelope.event_id,
            outcome=IngestOutcome.CONFLICT,
            message=reason,
            conflict_id=saved.id,
        )

    def _apply_with_policy(
        self, uow: UnitOfWork, envelope: EventEnvelope, now: datetime
    ) -> IngestResult:
        et = envelope.entity_type
        p = envelope.payload

        if et == EntityType.PROJECT:
            existing_proj = uow.projects.get_by_id(envelope.entity_id)
            if existing_proj is None:
                uow.projects.create(ProjectDTO.model_validate(p))
                return IngestResult(
                    envelope.event_id, IngestOutcome.ACKNOWLEDGED, "Project synced."
                )
            if envelope.entity_revision == existing_proj.revision:
                if (
                    compute_payload_hash(existing_proj.model_dump(mode="json"))
                    == envelope.payload_hash
                ):
                    return IngestResult(
                        envelope.event_id, IngestOutcome.DUPLICATE, "Identical project revision."
                    )
                return self._record_conflict(
                    uow,
                    envelope,
                    local_revision=envelope.entity_revision,
                    remote_revision=existing_proj.revision,
                    reason="Divergent concurrent project update at same revision.",
                    remote_payload=existing_proj.model_dump(mode="json"),
                    now=now,
                )
            if envelope.entity_revision > existing_proj.revision + 1:
                return IngestResult(
                    envelope.event_id,
                    IngestOutcome.OUT_OF_ORDER,
                    f"Out-of-order project revision {envelope.entity_revision} "
                    f"(cloud has {existing_proj.revision}).",
                )
            if envelope.entity_revision <= existing_proj.revision:
                return self._record_conflict(
                    uow,
                    envelope,
                    local_revision=envelope.entity_revision,
                    remote_revision=existing_proj.revision,
                    reason="Stale project revision conflict.",
                    remote_payload=existing_proj.model_dump(mode="json"),
                    now=now,
                )
            uow.projects.update(ProjectDTO.model_validate(p), existing_proj.revision)
            return IngestResult(envelope.event_id, IngestOutcome.ACKNOWLEDGED, "Project updated.")

        if et == EntityType.WORKSPACE:
            existing_ws = uow.workspaces.get_by_id(envelope.entity_id)
            if existing_ws is None:
                uow.workspaces.create(WorkspaceDTO.model_validate(p))
            return IngestResult(envelope.event_id, IngestOutcome.ACKNOWLEDGED, "Workspace synced.")

        if et == EntityType.CONTEXT_RECORD:
            existing_ctx = uow.context.get_by_id(envelope.entity_id)
            if existing_ctx is not None:
                return IngestResult(
                    envelope.event_id, IngestOutcome.ACKNOWLEDGED, "Context record already present."
                )
            dto_ctx = ContextRecordDTO.model_validate(p)
            latest = uow.context.get_latest_by_key(dto_ctx.project_id, dto_ctx.key)
            # Preserve both versions; record conflict if content diverges at same revision.
            if (
                latest is not None
                and latest.revision == dto_ctx.revision
                and latest.content != dto_ctx.content
            ):
                return self._record_conflict(
                    uow,
                    envelope,
                    local_revision=dto_ctx.revision,
                    remote_revision=latest.revision,
                    reason="Concurrent divergent context record revision.",
                    remote_payload=latest.model_dump(mode="json"),
                    now=now,
                )
            if latest is not None and dto_ctx.revision > latest.revision:
                uow.context.mark_not_latest(latest.id)
            elif latest is not None and dto_ctx.revision < latest.revision:
                # Stale historical revision must not displace the current latest marker.
                dto_ctx = dto_ctx.model_copy(update={"is_latest": False})
            uow.context.create(dto_ctx)
            return IngestResult(envelope.event_id, IngestOutcome.ACKNOWLEDGED, "Context synced.")

        if et in _GOVERNED_ENTITIES:
            return self._apply_governed_entity(uow, envelope, now)

        if et == EntityType.HANDOFF:
            dto_h = HandoffDTO.model_validate(
                {**p, "status": HandoffStatus(p.get("status", "OPEN"))}
            )
            existing_h = uow.handoffs.get_by_id(dto_h.id)
            if existing_h is None:
                uow.handoffs.create(dto_h)
                return IngestResult(
                    envelope.event_id, IngestOutcome.ACKNOWLEDGED, "Handoff synced."
                )
            if dto_h.revision <= existing_h.revision:
                if dto_h.status == existing_h.status and dto_h.revision == existing_h.revision:
                    return IngestResult(
                        envelope.event_id, IngestOutcome.DUPLICATE, "Identical handoff revision."
                    )
                return self._record_conflict(
                    uow,
                    envelope,
                    local_revision=dto_h.revision,
                    remote_revision=existing_h.revision,
                    reason="Concurrent or stale handoff revision conflict.",
                    remote_payload=existing_h.model_dump(mode="json"),
                    now=now,
                )
            if dto_h.revision > existing_h.revision + 1:
                return IngestResult(
                    envelope.event_id,
                    IngestOutcome.OUT_OF_ORDER,
                    f"Out-of-order handoff revision {dto_h.revision} "
                    f"(cloud has {existing_h.revision}).",
                )
            uow.handoffs.update(dto_h, existing_h.revision)
            return IngestResult(envelope.event_id, IngestOutcome.ACKNOWLEDGED, "Handoff updated.")

        if et in _APPEND_ONLY_ENTITIES:
            # Append-only evidence coexists safely without last-write-wins conflicts.
            if et == EntityType.IMPLEMENTATION_REPORT:
                if uow.reports.get_by_id(envelope.entity_id) is None:
                    uow.reports.create(ImplementationReportDTO.model_validate(p))
            elif et == EntityType.TEST_RUN:
                if uow.test_runs.get_by_id(envelope.entity_id) is None:
                    uow.test_runs.create(
                        TestRunDTO.model_validate(
                            {**p, "status": TestStatus(p.get("status", "PASSED"))}
                        )
                    )
            elif (
                et == EntityType.EXPERIMENT
                and uow.experiments.get_by_id(envelope.entity_id) is None
            ):
                uow.experiments.create(ExperimentDTO.model_validate(p))
            return IngestResult(
                envelope.event_id, IngestOutcome.ACKNOWLEDGED, f"Append-only {et.value} synced."
            )

        return IngestResult(
            envelope.event_id,
            IngestOutcome.ACKNOWLEDGED,
            f"Event recorded for entity type '{et.value}'.",
        )

    def _apply_governed_entity(
        self, uow: UnitOfWork, envelope: EventEnvelope, now: datetime
    ) -> IngestResult:
        """Apply specification/decision sync events WITHOUT last-write-wins or frozen overwrites."""
        is_spec = envelope.entity_type == EntityType.SPECIFICATION
        p = envelope.payload
        dto: SpecificationDTO | DecisionDTO = (
            SpecificationDTO.model_validate({**p, "state": RecordState(p.get("state", "DRAFT"))})
            if is_spec
            else DecisionDTO.model_validate({**p, "state": RecordState(p.get("state", "DRAFT"))})
        )
        repo = uow.specifications if is_spec else uow.decisions
        existing = repo.get_by_id(dto.id)

        if existing is None:
            # Explicit supersede creates a new revision row; mark prior row superseded if present.
            if envelope.operation == OperationType.SUPERSEDE and dto.supersedes_id:
                prior = repo.get_by_id(dto.supersedes_id)
                if prior is not None and prior.state != RecordState.SUPERSEDED:
                    repo.mark_superseded(prior.id, dto.id, prior.revision, now)
            repo.create(dto)  # type: ignore[arg-type]
            return IngestResult(
                envelope.event_id,
                IngestOutcome.ACKNOWLEDGED,
                f"{envelope.entity_type.value} created via sync.",
            )

        # NEVER overwrite a frozen/immutable record in place via sync!
        if existing.state in IMMUTABLE_RECORD_STATES:
            if existing.revision == dto.revision and existing.state == dto.state:
                return IngestResult(
                    envelope.event_id,
                    IngestOutcome.DUPLICATE,
                    f"Identical immutable {envelope.entity_type.value} revision.",
                )
            return self._record_conflict(
                uow,
                envelope,
                local_revision=dto.revision,
                remote_revision=existing.revision,
                reason=f"Cannot overwrite immutable {envelope.entity_type.value} in state "
                f"'{existing.state.value}'. Explicit supersession required.",
                remote_payload=existing.model_dump(mode="json"),
                now=now,
            )

        if dto.revision == existing.revision:
            # Detect divergent concurrent edits at same revision (never LWW).
            existing_hash = compute_payload_hash(existing.model_dump(mode="json"))
            if existing_hash == envelope.payload_hash:
                return IngestResult(
                    envelope.event_id,
                    IngestOutcome.DUPLICATE,
                    "Identical revision already stored.",
                )
            return self._record_conflict(
                uow,
                envelope,
                local_revision=dto.revision,
                remote_revision=existing.revision,
                reason=f"Divergent {envelope.entity_type.value} revision conflict "
                "(last-write-wins disabled).",
                remote_payload=existing.model_dump(mode="json"),
                now=now,
            )

        if dto.revision > existing.revision + 1:
            return IngestResult(
                envelope.event_id,
                IngestOutcome.OUT_OF_ORDER,
                f"Out-of-order {envelope.entity_type.value} revision {dto.revision} "
                f"(cloud has {existing.revision}).",
            )

        if dto.revision < existing.revision:
            return self._record_conflict(
                uow,
                envelope,
                local_revision=dto.revision,
                remote_revision=existing.revision,
                reason=f"Stale {envelope.entity_type.value} revision {dto.revision} "
                f"< cloud revision {existing.revision}.",
                remote_payload=existing.model_dump(mode="json"),
                now=now,
            )

        repo.update_in_place(dto, existing.revision)  # type: ignore[arg-type]
        return IngestResult(
            envelope.event_id,
            IngestOutcome.ACKNOWLEDGED,
            f"{envelope.entity_type.value} advanced to revision {dto.revision}.",
        )


class InProcessCloudTransport:
    """In-process SyncTransport connecting a local node directly to a cloud CloudInboxProcessor."""

    def __init__(self, processor: CloudInboxProcessor, caller: CallerContext) -> None:
        self._processor = processor
        self._caller = caller

    def deliver(self, envelope: EventEnvelope) -> IngestResult:
        return self._processor.ingest(self._caller, envelope)


class HttpCloudTransport:
    """HTTP SyncTransport posting EventEnvelopes to a remote ECB cloud node."""

    def __init__(self, base_url: str, api_key: str, *, timeout_s: float = 15.0) -> None:
        self._url = f"{base_url.rstrip('/')}/api/v1/sync/ingest"
        self._api_key = api_key
        self._timeout_s = timeout_s

    def deliver(self, envelope: EventEnvelope) -> IngestResult:
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        with httpx.Client(timeout=self._timeout_s) as client:
            resp = client.post(self._url, json=envelope.model_dump(mode="json"), headers=headers)
            resp.raise_for_status()
            data = resp.json()
            return IngestResult(
                event_id=data["event_id"],
                outcome=IngestOutcome(data["outcome"]),
                message=data.get("message", ""),
                conflict_id=data.get("conflict_id"),
            )


class LocalSyncWorker:
    """Drains the local outbox with bounded exponential backoff and dead-letter protection."""

    def __init__(
        self,
        local_uow_factory: Callable[[], UnitOfWork],
        *,
        max_retries: int = 5,
        base_backoff_s: float = 1.0,
        max_backoff_s: float = 60.0,
    ) -> None:
        self._local_uow_factory = local_uow_factory
        self._max_retries = max_retries
        self._base_backoff_s = base_backoff_s
        self._max_backoff_s = max_backoff_s

    def run_once(
        self,
        transport: SyncTransport,
        *,
        project_id: str | None = None,
        limit: int = 100,
        ignore_backoff: bool = False,
        now: datetime | None = None,
    ) -> SyncRunSummary:
        started = time.perf_counter()
        current_time = now or utc_now()
        summary = SyncRunSummary()

        with self._local_uow_factory() as uow:
            pending = uow.sync_events.list_pending(project_id=project_id, limit=limit)

        for ev in pending:
            if (
                not ignore_backoff
                and ev.next_retry_at is not None
                and ev.next_retry_at > current_time
            ):
                continue

            summary.attempted += 1
            envelope = event_to_envelope(ev)
            try:
                res = transport.deliver(envelope)
            except Exception as exc:
                self._record_failure(ev, redact_string(str(exc)), current_time, summary)
                continue

            with self._local_uow_factory() as uow:
                if res.outcome in (IngestOutcome.ACKNOWLEDGED, IngestOutcome.DUPLICATE):
                    uow.sync_events.update_status(
                        ev.event_id,
                        SyncStatus.ACKNOWLEDGED,
                        acknowledged_at=current_time,
                    )
                    if res.outcome == IngestOutcome.ACKNOWLEDGED:
                        summary.acknowledged += 1
                    else:
                        summary.duplicates += 1
                elif res.outcome == IngestOutcome.CONFLICT:
                    uow.sync_events.update_status(
                        ev.event_id,
                        SyncStatus.CONFLICT,
                        last_error=res.message,
                        acknowledged_at=current_time,
                    )
                    summary.conflicts += 1
                elif res.outcome == IngestOutcome.OUT_OF_ORDER:
                    self._mark_retry_in_uow(uow, ev, res.message, current_time, summary)
                    summary.out_of_order += 1
                else:
                    uow.sync_events.update_status(
                        ev.event_id,
                        SyncStatus.DEAD_LETTER,
                        retry_count=ev.retry_count + 1,
                        last_error=res.message,
                    )
                    summary.dead_lettered += 1
                uow.commit()

        summary.duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
        return summary

    def _record_failure(
        self,
        ev: SyncEventDTO,
        error_msg: str,
        current_time: datetime,
        summary: SyncRunSummary,
    ) -> None:
        summary.errors.append(f"{ev.event_id}: {error_msg}")
        with self._local_uow_factory() as uow:
            self._mark_retry_in_uow(uow, ev, error_msg, current_time, summary)
            uow.commit()

    def _mark_retry_in_uow(
        self,
        uow: UnitOfWork,
        ev: SyncEventDTO,
        error_msg: str,
        current_time: datetime,
        summary: SyncRunSummary,
    ) -> None:
        next_retry = ev.retry_count + 1
        if next_retry >= self._max_retries:
            uow.sync_events.update_status(
                ev.event_id,
                SyncStatus.DEAD_LETTER,
                retry_count=next_retry,
                last_error=error_msg,
                next_retry_at=None,
            )
            summary.dead_lettered += 1
            return
        delay = min(self._base_backoff_s * (2 ** (next_retry - 1)), self._max_backoff_s)
        uow.sync_events.update_status(
            ev.event_id,
            SyncStatus.RETRYING,
            retry_count=next_retry,
            last_error=error_msg,
            next_retry_at=current_time + timedelta(seconds=delay),
        )
        summary.retried += 1
