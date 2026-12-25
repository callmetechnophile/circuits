"""Append-only audit query service."""

from __future__ import annotations

from collections.abc import Callable

from ecb.domain.enums import EntityType, OperationType
from ecb.domain.models import AuditEventDTO
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext


class AuditService:
    """Provides project-scoped read access to append-only audit events."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def query(
        self,
        caller: CallerContext,
        *,
        project_id: str | None = None,
        entity_type: EntityType | None = None,
        entity_id: str | None = None,
        actor_client_id: str | None = None,
        operation: OperationType | None = None,
        limit: int = 100,
    ) -> list[AuditEventDTO]:
        bounded_limit = max(1, min(limit, 500))
        if project_id is not None:
            caller.require_project_access(project_id)
            allowed: frozenset[str] | None = None
        else:
            allowed = None if caller.is_admin else caller.allowed_project_ids

        with self._uow_factory() as uow:
            return uow.audit.query(
                project_id=project_id,
                allowed_project_ids=allowed,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_client_id=actor_client_id,
                operation=operation,
                limit=bounded_limit,
            )
