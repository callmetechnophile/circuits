"""SQLAlchemy Unit of Work managing atomic transactions across repositories."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from adapters.persistence.repositories import (
    SqlAlchemyAuditRepository,
    SqlAlchemyConflictRepository,
    SqlAlchemyContextRepository,
    SqlAlchemyCredentialRepository,
    SqlAlchemyDecisionRepository,
    SqlAlchemyExperimentRepository,
    SqlAlchemyHandoffRepository,
    SqlAlchemyImplementationReportRepository,
    SqlAlchemyMembershipRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemySpecificationRepository,
    SqlAlchemySyncEventRepository,
    SqlAlchemyTestRunRepository,
    SqlAlchemyWorkspaceRepository,
)


class SqlAlchemyUnitOfWork:
    """Transactional Unit of Work backed by a SQLAlchemy session factory."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("UnitOfWork must be used as a context manager.")
        return self._session

    def __enter__(self) -> SqlAlchemyUnitOfWork:
        self._session = self._session_factory()
        self.projects = SqlAlchemyProjectRepository(self._session)
        self.workspaces = SqlAlchemyWorkspaceRepository(self._session)
        self.specifications = SqlAlchemySpecificationRepository(self._session)
        self.decisions = SqlAlchemyDecisionRepository(self._session)
        self.context = SqlAlchemyContextRepository(self._session)
        self.handoffs = SqlAlchemyHandoffRepository(self._session)
        self.reports = SqlAlchemyImplementationReportRepository(self._session)
        self.test_runs = SqlAlchemyTestRunRepository(self._session)
        self.experiments = SqlAlchemyExperimentRepository(self._session)
        self.audit = SqlAlchemyAuditRepository(self._session)
        self.sync_events = SqlAlchemySyncEventRepository(self._session)
        self.conflicts = SqlAlchemyConflictRepository(self._session)
        self.credentials = SqlAlchemyCredentialRepository(self._session)
        self.memberships = SqlAlchemyMembershipRepository(self._session)
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._session is None:
            return
        try:
            if exc_type is not None:
                self._session.rollback()
        finally:
            self._session.close()
            self._session = None

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()


def make_uow_factory(
    session_factory: sessionmaker[Session],
) -> Callable[[], SqlAlchemyUnitOfWork]:
    """Return a zero-arg callable that builds a new SqlAlchemyUnitOfWork."""

    def _factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(session_factory)

    return _factory
