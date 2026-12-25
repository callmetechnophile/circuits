"""Caller identity, authorization checks, and constant-time secret hashing."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

from ecb.domain.enums import Role
from ecb.domain.exceptions import AuthorizationError


@dataclass(frozen=True, slots=True)
class CallerContext:
    """Authenticated caller identity passed into application services."""

    client_id: str
    origin: str = "local"
    roles: frozenset[Role] = field(default_factory=lambda: frozenset({Role.AGENT}))
    allowed_project_ids: frozenset[str] = field(default_factory=frozenset)
    is_admin: bool = False
    request_id: str | None = None

    def can_access_project(self, project_id: str) -> bool:
        """Return True if caller may access the given project."""
        if self.is_admin:
            return True
        return project_id in self.allowed_project_ids

    def require_project_access(self, project_id: str) -> None:
        """Raise AuthorizationError if caller cannot access project_id."""
        if not self.can_access_project(project_id):
            raise AuthorizationError(
                f"Client '{self.client_id}' is not authorized for project '{project_id}'."
            )

    def with_project(self, project_id: str) -> CallerContext:
        """Return a copy granting access to a newly registered project."""
        return CallerContext(
            client_id=self.client_id,
            origin=self.origin,
            roles=self.roles,
            allowed_project_ids=self.allowed_project_ids | {project_id},
            is_admin=self.is_admin,
            request_id=self.request_id,
        )


def generate_api_key(prefix: str = "ecb_key_") -> tuple[str, str, str]:
    """Generate a new API key returning (plaintext, key_prefix, sha256_hash)."""
    secret = secrets.token_urlsafe(32)
    plaintext = f"{prefix}{secret}"
    key_prefix = plaintext[:14]
    key_hash = hash_api_key(plaintext)
    return plaintext, key_prefix, key_hash


def hash_api_key(api_key: str) -> str:
    """Compute SHA-256 hex digest of an API key."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def verify_api_key(api_key: str, expected_hash: str) -> bool:
    """Constant-time verification of an API key against its SHA-256 hash."""
    computed = hash_api_key(api_key)
    return hmac.compare_digest(computed, expected_hash)
