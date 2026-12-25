"""Dependency wiring container for ECB application services."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from adapters.persistence.database import create_session_factory
from adapters.persistence.uow import SqlAlchemyUnitOfWork, make_uow_factory
from adapters.postgres import init_postgres_database
from adapters.sqlite import init_sqlite_database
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
    """Holds engine, session factory, and all wired application services."""

    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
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

    def uow(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(self.session_factory)

    def close(self) -> None:
        self.engine.dispose()


def build_container(settings: Settings, *, engine: Engine | None = None) -> ServiceContainer:
    """Build a ServiceContainer, running migrations automatically if engine is not supplied."""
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
