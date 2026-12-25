"""Dependency wiring container for ECB application services."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from adapters.persistence.database import check_database_health, create_session_factory
from adapters.persistence.uow import make_uow_factory
from adapters.postgres import init_postgres_database
from adapters.sqlite import init_sqlite_database
from adapters.surrealdb import (
    SurrealConfig,
    SurrealDatabase,
    apply_surrealdb_schema,
    make_surreal_uow_factory,
)
from ecb.config import Settings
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
    """Holds persistence backend handle and all wired application services."""

    settings: Settings
    engine: Engine | None
    session_factory: sessionmaker[Session] | None
    surreal_db: SurrealDatabase | None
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

    def uow(self) -> UnitOfWork:
        return self.uow_factory()

    def health_check(self) -> bool:
        if self.surreal_db is not None:
            return self.surreal_db.health_check()
        if self.engine is not None:
            return check_database_health(self.engine)
        return False

    def close(self) -> None:
        if self.surreal_db is not None:
            self.surreal_db.close()
        if self.engine is not None:
            self.engine.dispose()


def build_container(
    settings: Settings,
    *,
    engine: Engine | None = None,
    surreal_db: SurrealDatabase | None = None,
) -> ServiceContainer:
    """Build a ServiceContainer for SQLite, PostgreSQL, or SurrealDB cloud backend."""
    sf: sessionmaker[Session] | None = None
    active_surreal: SurrealDatabase | None = surreal_db

    if active_surreal is not None:
        apply_surrealdb_schema(active_surreal)
        uow_factory = cast(Callable[[], UnitOfWork], make_surreal_uow_factory(active_surreal))
    elif settings.is_surrealdb:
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
    else:
        if engine is None:
            if settings.is_sqlite:
                engine = init_sqlite_database(settings.database_url)
            elif settings.is_postgres:
                engine = init_postgres_database(settings.database_url)
            else:
                raise ValueError(f"Unsupported database URL scheme: {settings.database_url}")
        sf = create_session_factory(engine)
        uow_factory = cast(Callable[[], UnitOfWork], make_uow_factory(sf))

    project_service = ProjectService(uow_factory)

    return ServiceContainer(
        settings=settings,
        engine=engine,
        session_factory=sf,
        surreal_db=active_surreal,
        uow_factory=uow_factory,
        projects=project_service,
        workspaces=WorkspaceService(uow_factory, project_service),
        context=ContextService(uow_factory),
        specs=SpecificationService(uow_factory),
        decisions=DecisionService(uow_factory),
        audit=AuditService(uow_factory),
        auth=AuthService(uow_factory),
        sync=SyncService(uow_factory),
        coordination=CoordinationService(uow_factory),
        intelligence=IntelligenceService(uow_factory),
    )
