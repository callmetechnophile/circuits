"""Project and workspace management service with project-scoped authorization."""

from __future__ import annotations

from collections.abc import Callable

from ecb.domain.enums import EntityType, OperationType, Role
from ecb.domain.exceptions import AuthorizationError, ConflictError, NotFoundError
from ecb.domain.models import (
    SCHEMA_VERSION,
    ProjectCreate,
    ProjectDTO,
    ProjectMembershipDTO,
    ProjectUpdate,
    WorkspaceCreate,
    WorkspaceDTO,
    new_uuid,
    utc_now,
)
from ecb.policies.engine import enforce_policy
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext
from ecb.services._common import record_mutation


class ProjectService:
    """Manages project registration, retrieval, updates, and workspace bindings."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def register(self, caller: CallerContext, payload: ProjectCreate) -> ProjectDTO:
        if Role.READER in caller.roles and not caller.is_admin and len(caller.roles) == 1:
            raise AuthorizationError("Read-only clients cannot register projects.")

        now = utc_now()
        with self._uow_factory() as uow:
            existing = uow.projects.get_by_slug(payload.slug)
            if existing is not None:
                raise ConflictError(f"Project with slug '{payload.slug}' already exists.")
            dto = ProjectDTO(
                id=new_uuid(),
                slug=payload.slug,
                name=payload.name,
                description=payload.description,
                repo_url=payload.repo_url,
                default_branch=payload.default_branch,
                metadata=dict(payload.metadata),
                revision=1,
                is_archived=False,
                schema_version=SCHEMA_VERSION,
                created_at=now,
                updated_at=now,
            )
            saved = uow.projects.create(dto)
            membership = ProjectMembershipDTO(
                id=new_uuid(),
                project_id=saved.id,
                client_id=caller.client_id,
                role=Role.ADMIN if caller.is_admin else Role.MAINTAINER,
                created_at=now,
            )
            uow.memberships.upsert(membership)
            record_mutation(
                uow,
                caller,
                project_id=saved.id,
                entity_type=EntityType.PROJECT,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=saved.revision,
                provenance={"slug": saved.slug},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def get(self, caller: CallerContext, project_id: str) -> ProjectDTO:
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            project = uow.projects.get_by_id(project_id)
            if project is None:
                raise NotFoundError(f"Project '{project_id}' not found.")
            return project

    def get_by_slug(self, caller: CallerContext, slug: str) -> ProjectDTO:
        with self._uow_factory() as uow:
            project = uow.projects.get_by_slug(slug)
            if project is None:
                raise NotFoundError(f"Project with slug '{slug}' not found.")
            caller.require_project_access(project.id)
            return project

    def list_projects(self, caller: CallerContext) -> list[ProjectDTO]:
        allowed = None if caller.is_admin else caller.allowed_project_ids
        with self._uow_factory() as uow:
            return uow.projects.list_accessible(allowed)

    def update(self, caller: CallerContext, project_id: str, payload: ProjectUpdate) -> ProjectDTO:
        caller.require_project_access(project_id)
        if Role.READER in caller.roles and not caller.is_admin and len(caller.roles) == 1:
            raise AuthorizationError("Read-only clients cannot update projects.")

        now = utc_now()
        with self._uow_factory() as uow:
            current = uow.projects.get_by_id(project_id)
            if current is None:
                raise NotFoundError(f"Project '{project_id}' not found.")
            if current.revision != payload.expected_revision:
                raise ConflictError(
                    f"Project '{project_id}' revision mismatch: "
                    f"current={current.revision}, expected={payload.expected_revision}."
                )
            updated_dto = current.model_copy(
                update={
                    "name": payload.name if payload.name is not None else current.name,
                    "description": (
                        payload.description
                        if payload.description is not None
                        else current.description
                    ),
                    "repo_url": (
                        payload.repo_url if payload.repo_url is not None else current.repo_url
                    ),
                    "default_branch": (
                        payload.default_branch
                        if payload.default_branch is not None
                        else current.default_branch
                    ),
                    "metadata": (
                        dict(payload.metadata) if payload.metadata is not None else current.metadata
                    ),
                    "is_archived": (
                        payload.is_archived
                        if payload.is_archived is not None
                        else current.is_archived
                    ),
                    "revision": current.revision + 1,
                    "updated_at": now,
                }
            )
            saved = uow.projects.update(updated_dto, payload.expected_revision)
            record_mutation(
                uow,
                caller,
                project_id=saved.id,
                entity_type=EntityType.PROJECT,
                entity_id=saved.id,
                operation=OperationType.UPDATE,
                entity_revision=saved.revision,
                provenance={"previous_revision": current.revision},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def register_workspace(self, caller: CallerContext, payload: WorkspaceCreate) -> WorkspaceDTO:
        caller.require_project_access(payload.project_id)
        enforce_policy(
            caller,
            entity_type=EntityType.WORKSPACE,
            operation=OperationType.CREATE,
            project_id=payload.project_id,
        )
        now = utc_now()
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(payload.project_id) is None:
                raise NotFoundError(f"Project '{payload.project_id}' not found.")
            existing = uow.workspaces.find_by_path(payload.local_path)
            if existing is not None:
                if existing.project_id != payload.project_id:
                    raise ConflictError(
                        f"Workspace path '{payload.local_path}' is already bound "
                        "to a different project."
                    )
                return existing
            dto = WorkspaceDTO(
                id=new_uuid(),
                project_id=payload.project_id,
                name=payload.name,
                local_path=payload.local_path,
                repo_identity=payload.repo_identity,
                host_label=payload.host_label,
                metadata=dict(payload.metadata),
                is_active=True,
                created_at=now,
                updated_at=now,
            )
            saved = uow.workspaces.create(dto)
            record_mutation(
                uow,
                caller,
                project_id=saved.project_id,
                entity_type=EntityType.WORKSPACE,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={"local_path": saved.local_path, "repo_identity": saved.repo_identity},
                outbox_payload=saved.model_dump(mode="json"),
            )
            uow.commit()
            return saved

    def list_workspaces(self, caller: CallerContext, project_id: str) -> list[WorkspaceDTO]:
        caller.require_project_access(project_id)
        with self._uow_factory() as uow:
            return uow.workspaces.list_by_project(project_id)
