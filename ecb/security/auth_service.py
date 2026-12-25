"""Per-client credential issuance, verification, revocation, and membership resolution."""

from __future__ import annotations

from collections.abc import Callable

from ecb.domain.enums import EntityType, OperationType, Role
from ecb.domain.exceptions import AuthenticationError, AuthorizationError, ConflictError
from ecb.domain.models import (
    ClientCredentialDTO,
    ProjectMembershipDTO,
    new_uuid,
    utc_now,
)
from ecb.repositories.interfaces import UnitOfWork
from ecb.security.context import CallerContext, generate_api_key, hash_api_key, verify_api_key
from ecb.services._common import record_mutation


class AuthService:
    """Manages client API keys, revocation, and server-side CallerContext resolution."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def issue_credential(
        self,
        caller: CallerContext,
        *,
        client_id: str,
        label: str,
        is_admin: bool = False,
    ) -> tuple[ClientCredentialDTO, str]:
        """Issue a new per-client API key. Returns (metadata, plaintext_key_once)."""
        if not caller.is_admin:
            raise AuthorizationError("Only admin callers can issue client credentials.")
        plaintext, prefix, key_hash = generate_api_key()
        now = utc_now()
        with self._uow_factory() as uow:
            if uow.credentials.get_by_client_id(client_id) is not None:
                raise ConflictError(f"Client credential '{client_id}' already exists.")
            dto = ClientCredentialDTO(
                id=new_uuid(),
                client_id=client_id,
                label=label,
                key_prefix=prefix,
                is_admin=is_admin,
                is_revoked=False,
                revoked_at=None,
                created_at=now,
                last_used_at=None,
            )
            saved = uow.credentials.create(dto, key_hash)
            record_mutation(
                uow,
                caller,
                project_id=None,
                entity_type=EntityType.CLIENT_CREDENTIAL,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={"target_client_id": client_id, "is_admin": is_admin},
                emit_outbox=False,
            )
            uow.commit()
            return saved, plaintext

    def revoke_credential(self, caller: CallerContext, client_id: str) -> ClientCredentialDTO:
        """Revoke an existing client credential immediately."""
        if not caller.is_admin:
            raise AuthorizationError("Only admin callers can revoke client credentials.")
        now = utc_now()
        with self._uow_factory() as uow:
            revoked = uow.credentials.revoke(client_id, now)
            record_mutation(
                uow,
                caller,
                project_id=None,
                entity_type=EntityType.CLIENT_CREDENTIAL,
                entity_id=revoked.id,
                operation=OperationType.REVOKE,
                entity_revision=None,
                provenance={"target_client_id": client_id},
                emit_outbox=False,
            )
            uow.commit()
            return revoked

    def grant_membership(
        self,
        caller: CallerContext,
        *,
        project_id: str,
        client_id: str,
        role: Role = Role.AGENT,
    ) -> ProjectMembershipDTO:
        """Grant or update a client's role on a project."""
        if not caller.is_admin:
            caller.require_project_access(project_id)
            if Role.MAINTAINER not in caller.roles and Role.ADMIN not in caller.roles:
                raise AuthorizationError("Insufficient role to manage project memberships.")
        now = utc_now()
        with self._uow_factory() as uow:
            dto = ProjectMembershipDTO(
                id=new_uuid(),
                project_id=project_id,
                client_id=client_id,
                role=role,
                created_at=now,
            )
            saved = uow.memberships.upsert(dto)
            record_mutation(
                uow,
                caller,
                project_id=project_id,
                entity_type=EntityType.PROJECT_MEMBERSHIP,
                entity_id=saved.id,
                operation=OperationType.CREATE,
                entity_revision=1,
                provenance={"target_client_id": client_id, "role": role.value},
                emit_outbox=False,
            )
            uow.commit()
            return saved

    def authenticate_api_key(
        self, api_key: str, *, origin: str = "http", request_id: str | None = None
    ) -> CallerContext:
        """Verify an API key and construct a server-side CallerContext."""
        if not api_key or len(api_key) < 12:
            raise AuthenticationError("Missing or malformed API key.")
        key_hash = hash_api_key(api_key)
        now = utc_now()
        with self._uow_factory() as uow:
            found = uow.credentials.get_by_key_hash(key_hash)
            if found is None:
                raise AuthenticationError("Invalid API key.")
            cred, stored_hash = found
            if not verify_api_key(api_key, stored_hash):
                raise AuthenticationError("Invalid API key.")
            if cred.is_revoked:
                raise AuthenticationError("Client credential has been revoked.")
            memberships = uow.memberships.list_for_client(cred.client_id)
            allowed = frozenset(m.project_id for m in memberships)
            roles: frozenset[Role]
            if cred.is_admin:
                roles = frozenset({Role.ADMIN})
            elif memberships:
                roles = frozenset(m.role for m in memberships)
            else:
                roles = frozenset({Role.READER})
            uow.credentials.touch_last_used(cred.client_id, now)
            uow.commit()
            return CallerContext(
                client_id=cred.client_id,
                origin=origin,
                roles=roles,
                allowed_project_ids=allowed,
                is_admin=cred.is_admin,
                request_id=request_id,
            )

    def resolve_local_caller(
        self,
        client_id: str,
        *,
        is_local_admin: bool = True,
        origin: str = "stdio",
        request_id: str | None = None,
    ) -> CallerContext:
        """Resolve local stdio caller identity using explicit OS-local trust boundary."""
        with self._uow_factory() as uow:
            memberships = uow.memberships.list_for_client(client_id)
            allowed = frozenset(m.project_id for m in memberships)
            if is_local_admin:
                roles = frozenset({Role.ADMIN})
            elif memberships:
                roles = frozenset(m.role for m in memberships)
            else:
                roles = frozenset({Role.AGENT})
            return CallerContext(
                client_id=client_id,
                origin=origin,
                roles=roles,
                allowed_project_ids=allowed,
                is_admin=is_local_admin,
                request_id=request_id,
            )
