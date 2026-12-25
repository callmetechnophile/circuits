"""Native SurrealDB cloud persistence adapter for ECB V0.1.

Requires official `surrealdb` Python SDK (>=2.0,<3). Verified against SurrealDB 2.7.0.
"""

from adapters.surrealdb.client import SurrealConfig, SurrealDatabase
from adapters.surrealdb.schema import apply_surrealdb_schema
from adapters.surrealdb.uow import SurrealUnitOfWork, make_surreal_uow_factory

__all__ = [
    "SurrealConfig",
    "SurrealDatabase",
    "SurrealUnitOfWork",
    "apply_surrealdb_schema",
    "make_surreal_uow_factory",
]
