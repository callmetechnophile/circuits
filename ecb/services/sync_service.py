"""Read-only provenance inspection and conflict resolution service.

Cloud-to-local database synchronization is RETIRED in the local-first SurrealDB
architecture. Historical `sync_events` and `sync_conflicts` remain inspectable
and conflicts can still be explicitly resolved with an audit trail.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ecb.domain.enums import ConflictStatus, EntityType, OperationType, SyncStatus
from ecb.domain.exceptions import AuthorizationError, NotFoundError
from ecb.domain.models import ConflictDTO, utc_now
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext
from ecb.services._common import record_mutation


class SyncService:
    """Exposes historical provenance status and explicit conflict resolution."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def status(self, caller: CallerContext, *, project_id: str | None = None) -> dict[str, Any]:
        if project_id is not None:
            caller.require_project_access(project_id)
            target_projects: list[str] | None = [project_id]
        elif caller.is_admin:
            target_projects = None
        else:
            target_projects = sorted(caller.allowed_project_ids)

        counts = {s.value: 0 for s in SyncStatus}
        failures: list[dict[str, Any]] = []
        open_conflicts = 0

        with self._uow_factory() as uow:
            if target_projects is None:
                projects = [p.id for p in uow.projects.list_accessible(None)]
            else:
                projects = target_projects
            for pid in projects:
                for ev in uow.sync_events.list_by_project(pid, limit=500):
                    counts[ev.status.value] = counts.get(ev.status.value, 0) + 1
                    if ev.status in (
                        SyncStatus.RETRYING,
                        SyncStatus.DEAD_LETTER,
                        SyncStatus.CONFLICT,
                    ):
                        failures.append(
                            {
                                "event_id": ev.event_id,
                                "project_id": ev.project_id,
                                "entity_type": ev.entity_type.value,
                                "entity_id": ev.entity_id,
                                "status": ev.status.value,
                                "retry_count": ev.retry_count,
                                "last_error": ev.last_error,
                            }
                        )
                open_conflicts += len(
                    uow.conflicts.list_by_project(pid, status=ConflictStatus.OPEN, limit=200)
                )

        return {
            "mode": "local-only",
            "cloud_sync_retired": True,
            "counts": counts,
            "open_conflicts": open_conflicts,
            "failures": failures[:50],
        }

    def list_conflicts(
        self,
        caller: CallerContext,
        project_id: str,
        *,
        status: ConflictStatus | None = None,
        limit: int = 100,
    ) -> list[ConflictDTO]:
        caller.require_project_access(project_id)
        bounded = max(1, min(limit, 500))
        with self._uow_factory() as uow:
            return uow.conflicts.list_by_project(project_id, status=status, limit=bounded)

    def resolve_conflict(
        self,
        caller: CallerContext,
        conflict_id: str,
        *,
        resolution_note: str,
        status: ConflictStatus = ConflictStatus.RESOLVED,
    ) -> ConflictDTO:
        if status == ConflictStatus.OPEN:
            raise AuthorizationError("Cannot resolve a conflict back to OPEN status.")
        now = utc_now()
        with self._uow_factory() as uow:
            conflict = uow.conflicts.get_by_id(conflict_id)
            if conflict is None:
                raise NotFoundError(f"Conflict '{conflict_id}' not found.")
            caller.require_project_access(conflict.project_id)
            updated = conflict.model_copy(
                update={
                    "status": status,
                    "resolution_note": resolution_note,
                    "resolved_by_client_id": caller.client_id,
                    "resolved_at": now,
                }
            )
            saved = uow.conflicts.update(updated)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.CONFLICT,
                entity_id=saved.id,
                operation=OperationType.RESOLVE,
                entity_revision=None,
                provenance={
                    "status": saved.status.value,
                    "resolution_note": resolution_note,
                },
                emit_outbox=False,
            )
            uow.commit()
            return saved
