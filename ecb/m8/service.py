"""Connection profile persistence, credential lifecycle, and automated verifier for ECB M8."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from adapters.surrealdb.client import SurrealDatabase
from ecb.config import Settings
from ecb.domain.enums import Role
from ecb.domain.exceptions import AuthorizationError, DomainError, NotFoundError
from ecb.domain.models import new_uuid, utc_now
from ecb.m8.generator import generate_platform_artifact
from ecb.m8.models import (
    CompatibilityStatus,
    ConnectionProfileCreate,
    ConnectionProfileDTO,
    ConnectionVerificationResult,
    GeneratedConnectionArtifact,
    PlatformSpec,
    VerificationCheckItem,
)
from ecb.m8.registry import get_platform_spec, list_platform_specs
from ecb.security.auth_service import AuthService
from ecb.security.context import CallerContext

_PROFILE_TABLE = "mcp_connection_profiles"
_LEAK_PATTERNS = (
    re.compile(r"ecb_key_[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"local_surreal\.json", re.IGNORECASE),
    re.compile(r"backup\.key", re.IGNORECASE),
    re.compile(r"ECB_SURREALDB_PASSWORD"),
    re.compile(r"CONTROL_PLANE_API_KEY"),
)
_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def _slugify(value: str) -> str:
    cleaned = _SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return cleaned[:24] or "client"


def _row_to_profile(row: dict[str, Any]) -> ConnectionProfileDTO:
    data = dict(row)
    data.pop("id_record", None)
    raw_id = data.get("id")
    if raw_id is not None:
        inner = getattr(raw_id, "id", None)
        if inner is not None:
            data["id"] = str(inner)
        else:
            text = str(raw_id)
            if ":" in text:
                text = text.split(":", 1)[1]
            data["id"] = text.strip("⟨⟩`")
    return ConnectionProfileDTO.model_validate(data)


class ConnectionService:
    """Manages AI-platform connection profiles, artifacts, keys, and safe read-only probes."""

    def __init__(
        self,
        settings: Settings,
        surreal_db: SurrealDatabase,
        auth: AuthService,
        uow_factory: Any,
    ) -> None:
        self._settings = settings
        self._db = surreal_db
        self._auth = auth
        self._uow_factory = uow_factory

    def list_platforms(self) -> list[PlatformSpec]:
        return list_platform_specs()

    def get_platform(self, platform_id: str) -> PlatformSpec:
        return get_platform_spec(platform_id)

    def _probe_tunnel_ready(self) -> bool:
        url = f"{self._settings.tunnel_health_url.rstrip('/')}/readyz"
        try:
            r = httpx.get(url, timeout=1.5)
            return r.status_code == 200
        except Exception:
            return False

    def preview_artifact(
        self,
        platform_id: str,
        *,
        label: str = "ECB",
        tunnel_id: str | None = None,
        public_mcp_url: str | None = None,
    ) -> GeneratedConnectionArtifact:
        spec = get_platform_spec(platform_id)
        tunnel_ready = self._probe_tunnel_ready() if spec.supports_private_tunnel else False
        return generate_platform_artifact(
            spec,
            self._settings,
            profile_label=label,
            tunnel_id=tunnel_id,
            public_mcp_url=public_mcp_url,
            tunnel_ready_live=tunnel_ready,
        )

    def compatibility_matrix(self) -> dict[str, Any]:
        platforms = list_platform_specs()
        counts: dict[str, int] = {}
        rows: list[dict[str, Any]] = []
        for spec in platforms:
            counts[spec.baseline_status.value] = counts.get(spec.baseline_status.value, 0) + 1
            rows.append(
                {
                    "platform_id": spec.id,
                    "name": spec.name,
                    "interface": spec.interface,
                    "mcp_supported": spec.mcp_supported,
                    "connection_mode": spec.connection_mode.value,
                    "supported_transports": spec.supported_transports,
                    "deprecated_transports": spec.deprecated_transports,
                    "auth_methods": spec.auth_methods,
                    "requires_https": spec.requires_https,
                    "supports_private_tunnel": spec.supports_private_tunnel,
                    "supports_custom_headers": spec.supports_custom_headers,
                    "supports_localhost": spec.supports_localhost,
                    "oauth_redirect_uris": spec.oauth_redirect_uris,
                    "tool_limit": spec.tool_limit,
                    "account_restrictions": spec.account_restrictions,
                    "unsupported_capabilities": spec.unsupported_capabilities,
                    "status": spec.baseline_status.value,
                    "evidence": spec.baseline_evidence,
                    "docs_url": spec.docs_url,
                }
            )
        return {
            "total_platforms": len(platforms),
            "status_counts": counts,
            "platforms": rows,
        }

    def list_profiles(self, caller: CallerContext) -> list[ConnectionProfileDTO]:
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to list connection profiles.")
        rows = self._db.query_rows(
            f"SELECT * FROM {_PROFILE_TABLE} ORDER BY created_at DESC;"
        )
        return [_row_to_profile(r) for r in rows]

    def get_profile(self, caller: CallerContext, profile_id: str) -> ConnectionProfileDTO:
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to inspect connection profiles.")
        rows = self._db.query_rows(
            f"SELECT * FROM type::thing('{_PROFILE_TABLE}', $rid);",
            {"rid": profile_id},
        )
        if not rows:
            raise NotFoundError(f"Connection profile '{profile_id}' not found.")
        return _row_to_profile(rows[0])

    def _save_profile(self, profile: ConnectionProfileDTO) -> ConnectionProfileDTO:
        payload = profile.model_dump(mode="json")
        payload.pop("id", None)
        self._db.query_checked(
            "UPSERT type::thing($table, $rid) CONTENT $data;",
            {"table": _PROFILE_TABLE, "rid": profile.id, "data": payload},
        )
        return profile

    def create_profile(
        self, caller: CallerContext, payload: ConnectionProfileCreate
    ) -> tuple[ConnectionProfileDTO, str, GeneratedConnectionArtifact]:
        """Create a connection profile and issue a scoped non-admin API key (returned once)."""
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to create connection profiles.")
        spec = get_platform_spec(payload.platform_id)
        if not spec.mcp_supported:
            raise DomainError(
                f"Platform '{spec.name}' does not support custom remote MCP connections.",
                code="UNSUPPORTED_PLATFORM",
            )
        if payload.role == Role.ADMIN:
            raise AuthorizationError(
                "Connection profiles must use least-privilege non-admin roles "
                "(READER, AGENT, MAINTAINER)."
            )

        profile_id = new_uuid()
        base_client_id = f"m8-{_slugify(spec.id)}-{profile_id[:8]}"
        cred, plaintext_key = self._auth.issue_credential(
            caller,
            client_id=base_client_id,
            label=f"M8 {spec.name}: {payload.label}",
            is_admin=False,
        )
        for project_id in payload.project_ids:
            self._auth.grant_membership(
                caller,
                project_id=project_id,
                client_id=base_client_id,
                role=payload.role,
            )

        tunnel_ready = self._probe_tunnel_ready() if spec.supports_private_tunnel else False
        artifact = generate_platform_artifact(
            spec,
            self._settings,
            profile_label=payload.label,
            tunnel_id=payload.tunnel_id,
            public_mcp_url=payload.public_mcp_url,
            tunnel_ready_live=tunnel_ready,
        )
        now = utc_now()
        profile = ConnectionProfileDTO(
            id=profile_id,
            platform_id=spec.id,
            label=payload.label,
            client_id=cred.client_id,
            base_client_id=base_client_id,
            key_prefix=cred.key_prefix,
            role=payload.role,
            project_ids=list(payload.project_ids),
            is_admin=False,
            is_revoked=False,
            rotation_version=1,
            tunnel_id=payload.tunnel_id,
            public_mcp_url=payload.public_mcp_url,
            status=artifact.readiness_status,
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        self._save_profile(profile)
        return profile, plaintext_key, artifact

    def rotate_profile_key(
        self, caller: CallerContext, profile_id: str
    ) -> tuple[ConnectionProfileDTO, str]:
        """Rotate a profile's API key by issuing a new versioned client_id and revoking the old."""
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to rotate connection profile keys.")
        profile = self.get_profile(caller, profile_id)
        if profile.is_revoked:
            raise DomainError(
                f"Connection profile '{profile_id}' is revoked; create a new profile instead.",
                code="PROFILE_REVOKED",
            )
        next_ver = profile.rotation_version + 1
        new_client_id = f"{profile.base_client_id}-r{next_ver}"
        cred, plaintext_key = self._auth.issue_credential(
            caller,
            client_id=new_client_id,
            label=f"M8 rotated v{next_ver}: {profile.label}",
            is_admin=False,
        )
        for project_id in profile.project_ids:
            self._auth.grant_membership(
                caller,
                project_id=project_id,
                client_id=new_client_id,
                role=profile.role,
            )
        self._auth.revoke_credential(caller, profile.client_id)
        updated = profile.model_copy(
            update={
                "client_id": cred.client_id,
                "key_prefix": cred.key_prefix,
                "rotation_version": next_ver,
                "updated_at": utc_now(),
            }
        )
        self._save_profile(updated)
        return updated, plaintext_key

    def revoke_profile(self, caller: CallerContext, profile_id: str) -> ConnectionProfileDTO:
        """Immediately revoke a profile's underlying credential."""
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to revoke connection profiles.")
        profile = self.get_profile(caller, profile_id)
        if not profile.is_revoked:
            self._auth.revoke_credential(caller, profile.client_id)
        updated = profile.model_copy(
            update={
                "is_revoked": True,
                "status": CompatibilityStatus.BLOCKED,
                "last_health_ok": False,
                "last_verification_summary": "Credential revoked by operator.",
                "updated_at": utc_now(),
            }
        )
        self._save_profile(updated)
        return updated

    def get_profile_artifact(
        self, caller: CallerContext, profile_id: str
    ) -> GeneratedConnectionArtifact:
        profile = self.get_profile(caller, profile_id)
        spec = get_platform_spec(profile.platform_id)
        tunnel_ready = self._probe_tunnel_ready() if spec.supports_private_tunnel else False
        return generate_platform_artifact(
            spec,
            self._settings,
            profile_label=profile.label,
            tunnel_id=profile.tunnel_id,
            public_mcp_url=profile.public_mcp_url,
            verified_status=profile.status,
            tunnel_ready_live=tunnel_ready,
        )

    async def verify_connection(
        self,
        caller: CallerContext,
        profile_id: str,
        *,
        target_url: str | None = None,
        probe_api_key: str | None = None,
    ) -> ConnectionVerificationResult:
        """Run safe read-only verification probes against the profile's MCP endpoint."""
        if not caller.is_admin:
            raise AuthorizationError("Admin role required to verify connections.")
        profile = self.get_profile(caller, profile_id)
        spec = get_platform_spec(profile.platform_id)
        checks: list[VerificationCheckItem] = []
        blockers: list[str] = []
        now = utc_now()

        host = self._settings.api_host if self._settings.api_host != "0.0.0.0" else "127.0.0.1"
        resolved_url = (
            target_url
            or profile.public_mcp_url
            or self._settings.public_mcp_base_url
            or f"http://{host}:{self._settings.api_port}{self._settings.normalized_mcp_path}"
        )
        if not resolved_url.endswith(self._settings.normalized_mcp_path):
            resolved_url = f"{resolved_url.rstrip('/')}{self._settings.normalized_mcp_path}"

        is_https = resolved_url.startswith("https://")
        checks.append(
            VerificationCheckItem(
                check="tls_scheme",
                passed=(
                    is_https
                    or not spec.requires_https
                    or resolved_url.startswith("http://127.0.0.1")
                ),
                detail=(
                    "HTTPS scheme present (certificate verified by httpx)."
                    if is_https
                    else "Loopback HTTP endpoint (HTTPS required for remote web platforms)."
                ),
            )
        )

        # 1. Reachability & unauthenticated 401 check
        base_health = resolved_url.rsplit(self._settings.normalized_mcp_path, 1)[0] + "/health"
        try:
            async with httpx.AsyncClient(timeout=5.0, verify=True) as client:
                rh = await client.get(base_health)
                checks.append(
                    VerificationCheckItem(
                        check="reachability",
                        passed=rh.status_code == 200,
                        detail=f"GET /health -> {rh.status_code}",
                    )
                )
                ru = await client.post(resolved_url, json={})
                checks.append(
                    VerificationCheckItem(
                        check="auth_enforced",
                        passed=ru.status_code == 401,
                        detail=f"Unauthenticated POST /mcp -> {ru.status_code}",
                    )
                )
        except Exception as exc:
            checks.append(
                VerificationCheckItem(
                    check="reachability",
                    passed=False,
                    detail=f"Endpoint unreachable: {type(exc).__name__}",
                )
            )
            blockers.append(f"Endpoint unreachable at {resolved_url}.")

        protocol_version: str | None = None
        server_name: str | None = None
        tool_count: int | None = None

        if probe_api_key:
            try:
                headers = {"Authorization": f"Bearer {probe_api_key}"}
                async with (
                    httpx.AsyncClient(headers=headers, timeout=10.0, verify=True) as http_client,
                    streamable_http_client(resolved_url, http_client=http_client) as (
                        read,
                        write,
                        _,
                    ),
                    ClientSession(read, write) as session,
                ):
                    init = await session.initialize()
                    protocol_version = str(init.protocolVersion)
                    server_name = init.serverInfo.name
                    checks.append(
                        VerificationCheckItem(
                            check="mcp_initialize",
                            passed=True,
                            detail=f"Initialized {server_name} (protocol {protocol_version})",
                        )
                    )
                    tools_resp = await session.list_tools()
                    tool_count = len(tools_resp.tools)
                    serialized = json.dumps([t.model_dump(mode="json") for t in tools_resp.tools])
                    leaked = any(p.search(serialized) for p in _LEAK_PATTERNS)
                    checks.append(
                        VerificationCheckItem(
                            check="tool_discovery",
                            passed=tool_count > 0 and not leaked,
                            detail=f"Discovered {tool_count} tools; secret_leak={leaked}",
                        )
                    )
                    # Safe read-only invocation & project isolation check
                    pl_res = await session.call_tool("project_list", {})
                    if pl_res.isError:
                        checks.append(
                            VerificationCheckItem(
                                check="read_only_invocation",
                                passed=False,
                                detail="project_list returned MCP error.",
                            )
                        )
                    else:
                        raw_text = str(getattr(pl_res.content[0], "text", "{}"))
                        visible_ids = {
                            p["id"]
                            for p in json.loads(raw_text).get("projects", [])
                        }
                        expected_ids = set(profile.project_ids)
                        isolated = visible_ids.issubset(expected_ids)
                        checks.append(
                            VerificationCheckItem(
                                check="project_isolation",
                                passed=isolated,
                                detail=(
                                    f"Visible projects={len(visible_ids)} "
                                    f"(subset of granted {len(expected_ids)}: {isolated})"
                                ),
                            )
                        )
            except Exception as exc:
                checks.append(
                    VerificationCheckItem(
                        check="mcp_initialize",
                        passed=False,
                        detail=f"MCP handshake/check failed: {type(exc).__name__}",
                    )
                )
                blockers.append(f"Authenticated MCP check failed: {type(exc).__name__}.")
        else:
            blockers.append(
                "probe_api_key not supplied; authenticated MCP initialize/tool discovery skipped."
            )

        all_passed = bool(checks) and all(c.passed for c in checks)
        has_mcp_init = any(c.check == "mcp_initialize" and c.passed for c in checks)
        has_read_ok = any(c.check == "project_isolation" and c.passed for c in checks)

        if all_passed and has_read_ok:
            new_status = CompatibilityStatus.FUNCTIONALLY_VERIFIED
        elif has_mcp_init:
            new_status = CompatibilityStatus.CONNECTION_VERIFIED
        elif blockers:
            new_status = CompatibilityStatus.BLOCKED
        else:
            new_status = CompatibilityStatus.ENDPOINT_PROVISIONED

        summary = f"{sum(1 for c in checks if c.passed)}/{len(checks)} checks passed"
        updated = profile.model_copy(
            update={
                "status": new_status,
                "last_verified_at": now,
                "last_connected_at": now if has_mcp_init else profile.last_connected_at,
                "last_health_ok": all_passed,
                "last_verification_summary": summary,
                "updated_at": now,
            }
        )
        self._save_profile(updated)
        return ConnectionVerificationResult(
            profile_id=profile.id,
            platform_id=profile.platform_id,
            target_url=resolved_url,
            verified_at=now,
            status=new_status,
            overall_ok=all_passed,
            protocol_version=protocol_version,
            server_name=server_name,
            tool_count=tool_count,
            checks=checks,
            blockers=blockers,
        )
