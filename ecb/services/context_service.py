"""Project-scoped versioned context record service with search and history."""

from __future__ import annotations

from collections.abc import Callable

from ecb.domain.enums import EntityType, OperationType, Role
from ecb.domain.exceptions import AuthorizationError, ConflictError, NotFoundError
from ecb.domain.models import (
    SCHEMA_VERSION,
    ContextRecordCreate,
    ContextRecordDTO,
    ContextRecordRevise,
    new_uuid,
    utc_now,
)
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext
from ecb.services._common import record_mutation


class ContextService:
    """Creates, revises, retrieves, and searches versioned context records."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def publish(self, caller: CallerContext, payload: ContextRecordCreate) -> ContextRecordDTO:
        caller.require_project_access(payload.project_id)
        if Role.READER in caller.roles and not caller.is_admin and len(caller.roles) == 1:
            raise AuthorizationError("Read-only clients cannot publish context records.")

        now = utc_now()
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(payload.project_id) is None:
                raise NotFoundError(f"Project '{payload.project_id}' not found.")
            existing = uow.context.get_latest_by_key(payload.project_id, payload.key)
            if existing is not None:
                uow.context.mark_not_latest(existing.id)
                lineage_id = existing.lineage_id
                revision = existing.revision + 1
                operation = OperationType.UPDATE
                provenance = {"previous_id": existing.id, "previous_revision": existing.revision}
            else:
                lineage_id = new_uuid()
                revision = 1
                operation = OperationType.CREATE
                provenance = {"key": payload.key}

            dto = ContextRecordDTO(
                id=new_uuid(),
                project_id=payload.project_id,
                lineage_id=lineage_id,
                key=payload.key,
                title=payload.title,
                content=payload.content,
                category=payload.category,
                revision=revision,
                is_latest=True,
                tags=list(payload.tags),
                metadata=dict(payload.metadata),
                provenance_ref=payload.provenance_ref,
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
            )
            saved = uow.context.create(dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.CONTEXT_RECORD,
                entity_id=saved.id,
                operation=operation,
                entity_revision=saved.revision,
                provenance=provenance,
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def revise(
        self, caller: CallerContext, record_id: str, payload: ContextRecordRevise
    ) -> ContextRecordDTO:
        now = utc_now()
        with self._uow_factory() as uow:
            current = uow.context.get_by_id(record_id)
            if current is None:
                raise NotFoundError(f"Context record '{record_id}' not found.")
            caller.require_project_access(current.project_id)
            if Role.READER in caller.roles and not caller.is_admin and len(caller.roles) == 1:
                raise AuthorizationError("Read-only clients cannot revise context records.")
            if not current.is_latest or current.revision != payload.expected_revision:
                raise ConflictError(
                    f"Context record '{record_id}' revision conflict: "
                    f"current={current.revision}, is_latest={current.is_latest}, "
                    f"expected={payload.expected_revision}."
                )
            uow.context.mark_not_latest(current.id)
            next_dto = ContextRecordDTO(
                id=new_uuid(),
                project_id=current.project_id,
                lineage_id=current.lineage_id,
                key=current.key,
                title=payload.title if payload.title is not None else current.title,
                content=payload.content,
                category=payload.category if payload.category is not None else current.category,
                revision=current.revision + 1,
                is_latest=True,
                tags=list(payload.tags) if payload.tags is not None else list(current.tags),
                metadata=(
                    dict(payload.metadata)
                    if payload.metadata is not None
                    else dict(current.metadata)
                ),
                provenance_ref=(
                    payload.provenance_ref
                    if payload.provenance_ref is not None
                    else current.provenance_ref
                ),
                author_client_id=caller.client_id,
                origin=caller.origin,
                schema_version=SCHEMA_VERSION,
                created_at=now,
            )
            saved = uow.context.create(next_dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.CONTEXT_RECORD,
                entity_id=saved.id,
                operation=OperationType.UPDATE,
                entity_revision=saved.revision,
                provenance={"previous_id": current.id, "previous_revision": current.revision},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def get(self, caller: CallerContext, record_id: str) -> ContextRecordDTO:
        with self._uow_factory() as uow:
            record = uow.context.get_by_id(record_id)
            if record is None:
                raise NotFoundError(f"Context record '{record_id}' not found.")
            caller.require_project_access(record.project_id)
            return record

    def get_by_key(self, caller: CallerContext, project_id: str, key: str) -> ContextRecordDTO:
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            record = uow.context.get_latest_by_key(project_id, key)
            if record is None:
                raise NotFoundError(f"Context record '{key}' not found in project '{project_id}'.")
            return record

    def list_latest(
        self,
        caller: CallerContext,
        project_id: str,
        *,
        category: str | None = None,
        limit: int = 100,
    ) -> list[ContextRecordDTO]:
        caller.require_project_access(project_id)
        bounded_limit = max(1, min(limit, 500))
        with self._uow_factory() as uow:
            return uow.context.list_latest(project_id, category=category, limit=bounded_limit)

    def history(
        self, caller: CallerContext, project_id: str, key_or_lineage: str
    ) -> list[ContextRecordDTO]:
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            latest = uow.context.get_latest_by_key(project_id, key_or_lineage)
            lineage_id = latest.lineage_id if latest is not None else key_or_lineage
            return uow.context.list_history(project_id, lineage_id)

    def search(
        self,
        caller: CallerContext,
        project_id: str,
        query: str,
        *,
        category: str | None = None,
        limit: int = 20,
    ) -> list[ContextRecordDTO]:
        caller.require_project_access(project_id)
        bounded_limit = max(1, min(limit, 100))
        with self._uow_factory() as uow:
            return uow.context.search(project_id, query, category=category, limit=bounded_limit)
