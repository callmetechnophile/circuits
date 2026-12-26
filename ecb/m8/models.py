"""Domain models and lifecycle statuses for ECB M8 Universal MCP Endpoint Generator."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ecb.domain.enums import Role


class CompatibilityStatus(StrEnum):
    """Exact platform/endpoint verification lifecycle statuses mandated by M8."""

    NOT_INVESTIGATED = "NOT_INVESTIGATED"
    UNSUPPORTED = "UNSUPPORTED"
    CONFIGURATION_GENERATED = "CONFIGURATION_GENERATED"
    ENDPOINT_PROVISIONED = "ENDPOINT_PROVISIONED"
    CONNECTION_VERIFIED = "CONNECTION_VERIFIED"
    FUNCTIONALLY_VERIFIED = "FUNCTIONALLY_VERIFIED"
    BLOCKED = "BLOCKED"


class ConnectionMode(StrEnum):
    """How a target AI platform reaches the local ECB MCP gateway."""

    TUNNEL = "tunnel"
    DIRECT_HTTP = "direct_http"
    OAUTH = "oauth"
    STDIO = "stdio"
    UNSUPPORTED = "unsupported"


class PlatformSpec(BaseModel):
    """Factual, documentation-grounded MCP capability metadata for an AI platform."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    interface: str
    mcp_supported: bool
    connection_mode: ConnectionMode
    supported_transports: list[str] = Field(default_factory=list)
    deprecated_transports: list[str] = Field(default_factory=list)
    auth_methods: list[str] = Field(default_factory=list)
    requires_https: bool = True
    supports_private_tunnel: bool = False
    supports_custom_headers: bool = False
    supports_localhost: bool = False
    oauth_redirect_uris: list[str] = Field(default_factory=list)
    form_fields: list[str] = Field(default_factory=list)
    tool_limit: int | None = None
    account_restrictions: str = ""
    unsupported_capabilities: list[str] = Field(default_factory=list)
    docs_url: str = ""
    notes: str = ""
    baseline_status: CompatibilityStatus = CompatibilityStatus.NOT_INVESTIGATED
    baseline_evidence: str = ""


class VerificationCheckItem(BaseModel):
    """Outcome of a single safe read-only verification check."""

    check: str
    passed: bool
    detail: str


class ConnectionVerificationResult(BaseModel):
    """Result of running the automated read-only connection verifier."""

    profile_id: str | None = None
    platform_id: str
    target_url: str
    verified_at: datetime
    status: CompatibilityStatus
    overall_ok: bool
    protocol_version: str | None = None
    server_name: str | None = None
    tool_count: int | None = None
    checks: list[VerificationCheckItem] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)


class GeneratedConnectionArtifact(BaseModel):
    """Copy-paste connection details generated strictly from real config (no invented URLs)."""

    platform_id: str
    platform_name: str
    connection_mode: ConnectionMode
    readiness_status: CompatibilityStatus
    ready: bool
    endpoint_url: str | None = None
    transport: str
    auth_method: str
    required_headers: dict[str, str] = Field(default_factory=dict)
    config_format: str = "json"
    config_payload: dict[str, Any] | None = None
    config_text: str = ""
    cli_command: str | None = None
    oauth_details: dict[str, Any] | None = None
    tunnel_details: dict[str, Any] | None = None
    setup_instructions: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    docs_url: str = ""


class ConnectionProfileCreate(BaseModel):
    """Request payload to create a scoped AI-platform connection profile."""

    platform_id: str = Field(min_length=2, max_length=64)
    label: str = Field(min_length=2, max_length=120)
    project_ids: list[str] = Field(default_factory=list)
    role: Role = Role.AGENT
    tunnel_id: str | None = Field(default=None, max_length=128)
    public_mcp_url: str | None = Field(default=None, max_length=512)
    notes: str = Field(default="", max_length=500)


class ConnectionProfileDTO(BaseModel):
    """Persisted connection profile metadata (NEVER stores plaintext API keys)."""

    id: str
    platform_id: str
    label: str
    client_id: str
    base_client_id: str
    key_prefix: str
    role: Role
    project_ids: list[str] = Field(default_factory=list)
    is_admin: bool = False
    is_revoked: bool = False
    rotation_version: int = 1
    tunnel_id: str | None = None
    public_mcp_url: str | None = None
    status: CompatibilityStatus = CompatibilityStatus.CONFIGURATION_GENERATED
    last_verified_at: datetime | None = None
    last_connected_at: datetime | None = None
    last_health_ok: bool | None = None
    last_verification_summary: str | None = None
    notes: str = ""
    created_at: datetime
    updated_at: datetime
