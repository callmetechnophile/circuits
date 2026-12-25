"""Explicit workspace registration and canonical project resolution service."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path

from ecb.domain.exceptions import AuthorizationError, NotFoundError
from ecb.domain.models import ProjectDTO, WorkspaceCreate, WorkspaceDTO
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext
from ecb.services.project_service import ProjectService

_GIT_SSH_RE = re.compile(r"^git@([^:]+):(.+?)(?:\.git)?/?$")


def normalize_local_path(raw_path: str) -> str:
    """Normalize a local workspace path deterministically without scanning parent directories."""
    expanded = os.path.expandvars(os.path.expanduser(raw_path.strip()))
    resolved = Path(expanded).resolve(strict=False)
    normalized = resolved.as_posix()
    if os.name == "nt":
        normalized = normalized.lower()
    return normalized.rstrip("/")


def normalize_repo_identity(repo_url: str | None) -> str | None:
    """Canonicalize Git HTTPS or SSH remote URLs for stable cross-machine identity."""
    if not repo_url:
        return None
    cleaned = repo_url.strip()
    if not cleaned:
        return None
    ssh_match = _GIT_SSH_RE.match(cleaned)
    if ssh_match:
        host, path = ssh_match.group(1), ssh_match.group(2)
        return f"{host.lower()}/{path.strip('/').lower()}"
    lowered = cleaned.lower()
    for prefix in ("https://", "http://", "ssh://", "git://"):
        if lowered.startswith(prefix):
            lowered = lowered[len(prefix) :]
            break
    if lowered.endswith(".git"):
        lowered = lowered[:-4]
    return lowered.rstrip("/")


class WorkspaceService:
    """Resolves projects strictly from explicit workspace bindings and canonical repo identity."""

    def __init__(
        self, uow_factory: Callable[[], UnitOfWork], project_service: ProjectService
    ) -> None:
        self._uow_factory = uow_factory
        self._projects = project_service

    def register(self, caller: CallerContext, payload: WorkspaceCreate) -> WorkspaceDTO:
        normalized = payload.model_copy(
            update={
                "local_path": normalize_local_path(payload.local_path),
                "repo_identity": normalize_repo_identity(payload.repo_identity),
            }
        )
        return self._projects.register_workspace(caller, normalized)

    def list_accessible(
        self, caller: CallerContext, *, project_id: str | None = None
    ) -> list[WorkspaceDTO]:
        if project_id is not None:
            return self._projects.list_workspaces(caller, project_id)
        allowed = None if caller.is_admin else caller.allowed_project_ids
        with self._uow_factory() as uow:
            return uow.workspaces.list_accessible(allowed)

    def resolve(
        self,
        caller: CallerContext,
        *,
        local_path: str | None = None,
        repo_identity: str | None = None,
    ) -> tuple[WorkspaceDTO, ProjectDTO]:
        """Resolve a workspace to its bound project. Enforces project-scoped authorization."""
        if not local_path and not repo_identity:
            raise NotFoundError(
                "Provide either local_path or repo_identity to resolve a workspace."
            )

        norm_path = normalize_local_path(local_path) if local_path else None
        norm_repo = normalize_repo_identity(repo_identity) if repo_identity else None

        with self._uow_factory() as uow:
            workspace: WorkspaceDTO | None = None
            if norm_path:
                workspace = uow.workspaces.find_by_path(norm_path)
            if workspace is None and norm_repo:
                workspace = uow.workspaces.find_by_repo_identity(norm_repo)
            if workspace is None:
                raise NotFoundError(
                    "No registered workspace matches the supplied path or repository identity."
                )
            if not caller.can_access_project(workspace.project_id):
                raise AuthorizationError(
                    f"Client '{caller.client_id}' is not authorized for the resolved project."
                )
            project = uow.projects.get_by_id(workspace.project_id)
            if project is None:
                raise NotFoundError(f"Project '{workspace.project_id}' not found.")
            return workspace, project
