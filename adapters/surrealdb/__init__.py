"""Native SurrealDB persistence adapter for local-first ECB."""

from adapters.surrealdb.client import SurrealConfig, SurrealDatabase
from adapters.surrealdb.schema import ECB_TABLES, apply_surrealdb_schema
from adapters.surrealdb.server import LocalSurrealManager, LocalSurrealServerSpec
from adapters.surrealdb.uow import SurrealUnitOfWork, make_surreal_uow_factory

__all__ = [
    "ECB_TABLES",
    "LocalSurrealManager",
    "LocalSurrealServerSpec",
    "SurrealConfig",
    "SurrealDatabase",
    "SurrealUnitOfWork",
    "apply_surrealdb_schema",
    "make_surreal_uow_factory",
]
