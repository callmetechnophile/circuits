"""Dependency wiring container for local-first ECB backed solely by SurrealDB."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from adapters.surrealdb import (
    LocalSurrealManager,
    LocalSurrealServerSpec,
    SurrealConfig,
    SurrealDatabase,
    apply_surrealdb_schema,
    make_surreal_uow_factory,
)
from ecb.config import Settings
from ecb.m8.service import ConnectionService
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.auth_service import AuthService
from ecb.services.audit_service import AuditService
from ecb.services.context_service import ContextService
from ecb.services.coordination_service import CoordinationService
from ecb.services.decision_service import DecisionService
from ecb.services.intelligence import IntelligenceService
from ecb.services.project_service import ProjectService
from ecb.services.spec_service import SpecificationService
from ecb.services.sync_service import SyncService
from ecb.services.workspace_service import WorkspaceService


@dataclass(slots=True)
class ServiceContainer:
    """Holds the local SurrealDB handle and all wired ECB application services."""

    settings: Settings
    surreal_db: SurrealDatabase
    uow_factory: Callable[[], UnitOfWork]
    projects: ProjectService
    workspaces: WorkspaceService
    context: ContextService
    specs: SpecificationService
    decisions: DecisionService
    audit: AuditService
    auth: AuthService
    sync: SyncService
    coordination: CoordinationService
    intelligence: IntelligenceService
    connections: ConnectionService
    server_manager: LocalSurrealManager | None = None

    def uow(self) -> UnitOfWork:
        return self.uow_factory()

    def health_check(self) -> bool:
        return self.surreal_db.health_check()

    def close(self) -> None:
        self.surreal_db.close()


def build_container(
    settings: Settings,
    *,
    surreal_db: SurrealDatabase | None = None,
) -> ServiceContainer:
    """Build a ServiceContainer connected to local persistent SurrealDB."""
    manager: LocalSurrealManager | None = None
    active_surreal = surreal_db

    if active_surreal is None:
        if settings.surrealdb_auto_start:
            spec = LocalSurrealServerSpec(
                url=settings.surrealdb_url,
                namespace=settings.surrealdb_namespace,
                database=settings.surrealdb_database,
                username=settings.surrealdb_username,
                password=settings.surrealdb_password,
                container_name=settings.surrealdb_container_name,
                volume_name=settings.surrealdb_volume_name,
                data_dir=settings.surrealdb_data_dir,
            )
            manager = LocalSurrealManager(spec)
            manager.start()
        cfg = SurrealConfig(
            url=settings.surrealdb_url,
            namespace=settings.surrealdb_namespace,
            database=settings.surrealdb_database,
            username=settings.surrealdb_username,
            password=settings.surrealdb_password,
        )
        active_surreal = SurrealDatabase(cfg)

    apply_surrealdb_schema(active_surreal)
    uow_factory = cast(Callable[[], UnitOfWork], make_surreal_uow_factory(active_surreal))
    project_service = ProjectService(uow_factory)

    auth_service = AuthService(uow_factory)
    return ServiceContainer(
        settings=settings,
        surreal_db=active_surreal,
        uow_factory=uow_factory,
        projects=project_service,
        workspaces=WorkspaceService(uow_factory, project_service),
        context=ContextService(uow_factory),
        specs=SpecificationService(uow_factory),
        decisions=DecisionService(uow_factory),
        audit=AuditService(uow_factory),
        auth=auth_service,
        sync=SyncService(uow_factory),
        coordination=CoordinationService(uow_factory),
        intelligence=IntelligenceService(uow_factory),
        connections=ConnectionService(settings, active_surreal, auth_service, uow_factory),
        server_manager=manager,
    )
