"""Deterministic copy-paste MCP connection artifact generator for ECB M8.

Strict anti-fabrication rules:
- Never invents domains, tunnel IDs, OAuth client IDs, or API keys.
- Never embeds credentials inside shareable endpoint URLs.
- Clearly marks endpoints `ready=False` until actually provisioned/verified.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from ecb.config import Settings
from ecb.m8.models import (
    CompatibilityStatus,
    ConnectionMode,
    GeneratedConnectionArtifact,
    PlatformSpec,
)


def _normalize_public_mcp_url(base_or_url: str, mcp_path: str) -> str | None:
    raw = base_or_url.strip().rstrip("/")
    if not raw:
        return None
    if not (raw.startswith("https://") or raw.startswith("http://")):
        return None
    if raw.endswith(mcp_path):
        return raw
    return f"{raw}{mcp_path}"


def _local_mcp_url(settings: Settings) -> str:
    host = settings.api_host if settings.api_host != "0.0.0.0" else "127.0.0.1"
    return f"http://{host}:{settings.api_port}{settings.normalized_mcp_path}"


def _effective_tunnel_id(settings: Settings, override_tunnel_id: str | None) -> str | None:
    candidate = (
        (override_tunnel_id or "").strip()
        or os.environ.get("CONTROL_PLANE_TUNNEL_ID", "").strip()
        or settings.tunnel_id.strip()
    )
    return candidate or None


def generate_platform_artifact(
    spec: PlatformSpec,
    settings: Settings,
    *,
    profile_label: str = "ECB",
    tunnel_id: str | None = None,
    public_mcp_url: str | None = None,
    verified_status: CompatibilityStatus | None = None,
    tunnel_ready_live: bool = False,
) -> GeneratedConnectionArtifact:
    """Build copy-paste connection details strictly from real configuration."""
    mcp_path = settings.normalized_mcp_path
    local_url = _local_mcp_url(settings)
    eff_public_url = _normalize_public_mcp_url(
        public_mcp_url or settings.public_mcp_base_url, mcp_path
    )
    eff_tunnel_id = _effective_tunnel_id(settings, tunnel_id)

    blockers: list[str] = []
    warnings: list[str] = []
    headers: dict[str, str] = {}
    cfg_payload: dict[str, Any]

    if not spec.mcp_supported or spec.connection_mode == ConnectionMode.UNSUPPORTED:
        return GeneratedConnectionArtifact(
            platform_id=spec.id,
            platform_name=spec.name,
            connection_mode=ConnectionMode.UNSUPPORTED,
            readiness_status=CompatibilityStatus.UNSUPPORTED,
            ready=False,
            endpoint_url=None,
            transport="None",
            auth_method="None",
            config_format="none",
            config_text="",
            setup_instructions=[
                f"{spec.name} does not support custom remote MCP connectors.",
                "Use a supported platform (e.g. 'gemini-enterprise', 'chatgpt-web', "
                "'claude-web', or 'perplexity-web').",
            ],
            blockers=[
                spec.account_restrictions or "Custom remote MCP unsupported on this surface."
            ],
            docs_url=spec.docs_url,
        )

    # 1. Antigravity local STDIO
    if spec.id == "antigravity-stdio":
        repo_root = str(Path.cwd().resolve()).replace("\\", "/")
        config_payload: dict[str, Any] = {
            "mcpServers": {
                "ecb": {
                    "command": sys.executable,
                    "args": [
                        "-m",
                        "apps.mcp.main",
                        "--transport",
                        "stdio",
                        "--surreal-url",
                        settings.surrealdb_url,
                        "--namespace",
                        settings.surrealdb_namespace,
                        "--database",
                        settings.surrealdb_database,
                    ],
                    "cwd": repo_root,
                    "env": {
                        "ECB_LOCAL_CLIENT_ID": "antigravity-local",
                        "PYTHONPATH": repo_root,
                    },
                }
            }
        }
        status = verified_status or spec.baseline_status
        return GeneratedConnectionArtifact(
            platform_id=spec.id,
            platform_name=spec.name,
            connection_mode=ConnectionMode.STDIO,
            readiness_status=status,
            ready=status in (
                CompatibilityStatus.CONNECTION_VERIFIED,
                CompatibilityStatus.FUNCTIONALLY_VERIFIED,
            ),
            endpoint_url=None,
            transport="STDIO",
            auth_method="Local OS trust boundary (no credentials in config)",
            config_format="json",
            config_payload=config_payload,
            config_text=json.dumps(config_payload, indent=2),
            setup_instructions=[
                "Add the JSON entry to Antigravity's mcp_config.json "
                "(preserve unrelated MCP servers).",
                "Supply ECB_SURREALDB_USERNAME and ECB_SURREALDB_PASSWORD via env outside Git.",
                "Reload MCP servers in Antigravity and verify project_list executes.",
            ],
            docs_url=spec.docs_url,
        )

    # 2. ChatGPT Web (OpenAI Secure MCP Tunnel preferred; public HTTPS optional)
    if spec.id == "chatgpt-web":
        if eff_tunnel_id:
            tunnel_url = f"https://api.openai.com/v1/tunnel/{eff_tunnel_id}"
            tunnel_details: dict[str, Any] = {
                "tunnel_id": eff_tunnel_id,
                "tunnel_url": tunnel_url,
                "local_target_url": local_url,
                "tunnel_health_url": f"{settings.tunnel_health_url.rstrip('/')}/readyz",
                "tunnel_ready_live": tunnel_ready_live,
                "official_cli": (
                    f"{settings.tunnel_client_bin} run "
                    f"--control-plane.tunnel-id {eff_tunnel_id} "
                    f"--mcp.server-url {local_url} "
                    "--mcp.oauth-discovery disabled "
                    "--mcp.extra-headers \"Authorization: file:<path-to-bearer-header-file>\""
                ),
            }
            if verified_status in (
                CompatibilityStatus.CONNECTION_VERIFIED,
                CompatibilityStatus.FUNCTIONALLY_VERIFIED,
            ):
                status = verified_status
            elif tunnel_ready_live:
                status = CompatibilityStatus.ENDPOINT_PROVISIONED
            else:
                status = CompatibilityStatus.ENDPOINT_PROVISIONED
                blockers.append(
                    "Tunnel ID is configured, but tunnel-client /readyz is not reporting ready."
                )
            cfg_payload = {
                "platform": "chatgpt-web",
                "connection_type": "tunnel",
                "tunnel_id": eff_tunnel_id,
                "tunnel_url": tunnel_url,
                "local_mcp_target": local_url,
                "transport": "streamable-http",
                "auth_injection": "tunnel-client MCP_EXTRA_HEADERS (Authorization: file:...)",
            }
            return GeneratedConnectionArtifact(
                platform_id=spec.id,
                platform_name=spec.name,
                connection_mode=ConnectionMode.TUNNEL,
                readiness_status=status,
                ready=status in (
                    CompatibilityStatus.CONNECTION_VERIFIED,
                    CompatibilityStatus.FUNCTIONALLY_VERIFIED,
                )
                or tunnel_ready_live,
                endpoint_url=tunnel_url,
                transport="OpenAI Secure MCP Tunnel (Streamable HTTP)",
                auth_method="Tunnel-injected Bearer header (no secret in URL)",
                required_headers={
                    "Authorization": "Bearer <ECB_CHATGPT_API_KEY> (injected locally)"
                },
                config_format="json",
                config_payload=cfg_payload,
                config_text=json.dumps(cfg_payload, indent=2),
                cli_command=tunnel_details["official_cli"],
                tunnel_details=tunnel_details,
                setup_instructions=[
                    "Start local SurrealDB (127.0.0.1:8010) and ECB API (python -m apps.api.main).",
                    "Run official openai/tunnel-client with CONTROL_PLANE_API_KEY "
                    "and the Authorization header file.",
                    "Open ChatGPT Plugins (chatgpt.com/plugins) -> Add -> Add custom MCP server.",
                    f"Select Connection type 'Tunnel' and choose tunnel ID {eff_tunnel_id}.",
                    "Keep tunnel-client running during tool discovery and every MCP request.",
                ],
                blockers=blockers,
                warnings=[
                    "Never put ECB or OpenAI API keys in ChatGPT connector URLs or Git commits."
                ],
                docs_url=spec.docs_url,
            )

        blockers.append(
            "No OpenAI CONTROL_PLANE_TUNNEL_ID configured and no public HTTPS "
            "ECB_PUBLIC_MCP_BASE_URL set."
        )
        return GeneratedConnectionArtifact(
            platform_id=spec.id,
            platform_name=spec.name,
            connection_mode=ConnectionMode.TUNNEL,
            readiness_status=CompatibilityStatus.BLOCKED,
            ready=False,
            endpoint_url=eff_public_url,
            transport="OpenAI Secure MCP Tunnel (Streamable HTTP)",
            auth_method="OpenAI Tunnel + local Bearer header injection",
            required_headers={"Authorization": "Bearer <ECB_CHATGPT_API_KEY> (injected locally)"},
            config_format="json",
            config_payload={
                "platform": "chatgpt-web",
                "connection_type": "tunnel",
                "tunnel_id": "<PROVISION_IN_OPENAI_PLATFORM>",
                "local_mcp_target": local_url,
            },
            config_text=json.dumps(
                {
                    "platform": "chatgpt-web",
                    "connection_type": "tunnel",
                    "tunnel_id": "<PROVISION_IN_OPENAI_PLATFORM>",
                    "local_mcp_target": local_url,
                },
                indent=2,
            ),
            setup_instructions=[
                "Provision a tunnel at https://platform.openai.com/settings/organization/tunnels.",
                "Set CONTROL_PLANE_TUNNEL_ID and CONTROL_PLANE_API_KEY outside Git.",
                "Run scripts/ecb_tunnel.py check, then scripts/ecb_tunnel.py run.",
            ],
            blockers=blockers,
            docs_url=spec.docs_url,
        )

    # 3. Generic local/remote Streamable HTTP
    if spec.id == "generic-http":
        target = eff_public_url or local_url
        headers = {"Authorization": "Bearer <ECB_CLIENT_API_KEY>"}
        cfg_payload = {
            "mcpServers": {
                "ecb": {
                    "serverUrl": target,
                    "transport": "streamable-http",
                    "headers": headers,
                }
            }
        }
        curl_cmd = (
            f'curl -sS -X POST "{target}" '
            '-H "Authorization: Bearer $ECB_CLIENT_API_KEY" '
            '-H "Accept: application/json, text/event-stream" '
            '-H "Content-Type: application/json" '
            '-d \'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\''
        )
        status = verified_status or (
            CompatibilityStatus.ENDPOINT_PROVISIONED
            if eff_public_url
            else CompatibilityStatus.CONFIGURATION_GENERATED
        )
        if not eff_public_url:
            warnings.append(
                "Using loopback URL (http://127.0.0.1:8000/mcp). For remote cloud clients, "
                "configure ECB_PUBLIC_MCP_BASE_URL behind an HTTPS reverse proxy/tunnel."
            )
        return GeneratedConnectionArtifact(
            platform_id=spec.id,
            platform_name=spec.name,
            connection_mode=ConnectionMode.DIRECT_HTTP,
            readiness_status=status,
            ready=status in (
                CompatibilityStatus.CONNECTION_VERIFIED,
                CompatibilityStatus.FUNCTIONALLY_VERIFIED,
            ),
            endpoint_url=target,
            transport="Streamable HTTP",
            auth_method="Bearer API Key (Authorization header)",
            required_headers=headers,
            config_format="json",
            config_payload=cfg_payload,
            config_text=json.dumps(cfg_payload, indent=2),
            cli_command=curl_cmd,
            setup_instructions=[
                "Issue a scoped non-admin ECB API key via Connections -> Create Profile.",
                "Export ECB_CLIENT_API_KEY outside Git and pass it via the Authorization header.",
                "Run Verify Connection to confirm initialize, tools/list, and project isolation.",
            ],
            warnings=warnings,
            docs_url=spec.docs_url,
        )

    # 4. Remote-HTTPS-only web platforms: Claude Web, Gemini Enterprise, Perplexity Web, Meta Muse
    if not eff_public_url or not eff_public_url.startswith("https://"):
        blockers.append(
            f"{spec.name} requires a publicly reachable HTTPS Streamable HTTP URL "
            "(localhost is not reachable). Set ECB_PUBLIC_MCP_BASE_URL or provide public_mcp_url."
        )
        status = CompatibilityStatus.CONFIGURATION_GENERATED
    elif verified_status in (
        CompatibilityStatus.CONNECTION_VERIFIED,
        CompatibilityStatus.FUNCTIONALLY_VERIFIED,
    ):
        status = verified_status
    else:
        status = CompatibilityStatus.ENDPOINT_PROVISIONED

    oauth_details: dict[str, Any] | None = None
    if spec.oauth_redirect_uris:
        oauth_details = {
            "protocol": "OAuth 2.1 / 2.0",
            "redirect_uris": spec.oauth_redirect_uris,
            "scopes": ["ecb:read", "ecb:write"],
            "note": (
                "Loopback ECB uses Bearer API keys. To satisfy browser OAuth flows directly, "
                "place an OAuth 2.1 authorization proxy (or IdP) in front of the HTTPS ingress."
            ),
        }
        if not eff_public_url or spec.id in ("claude-web", "gemini-enterprise"):
            warnings.append(
                "OAuth 2.1 authorization server metadata is required by this web UI; "
                "ECB's native /mcp endpoint accepts static Bearer keys directly."
            )

    display_url = eff_public_url  # None when unprovisioned — NEVER invent a domain!
    cli_cmd: str | None = None
    if spec.id == "claude-web":
        cfg_payload = {
            "name": profile_label,
            "server_url": display_url or "<PUBLIC_HTTPS_MCP_URL>",
            "transport": "streamable-http",
            "auth": "oauth",
            "oauth_callback_uri": "https://claude.ai/api/mcp/auth_callback",
        }
        instructions = [
            "Expose http://127.0.0.1:8000/mcp via a public HTTPS ingress with OAuth 2.1 proxy "
            "(e.g. Cloudflare Tunnel + Access/OAuth).",
            "Open https://claude.ai/customize/connectors -> Add -> Add custom connector.",
            "Paste the real provisioned HTTPS Server URL and complete OAuth sign-in.",
            "Return to ECB and click Verify Connection.",
        ]
    elif spec.id == "gemini-enterprise":
        cfg_payload = {
            "connector_name": profile_label,
            "server_url": display_url or "<PUBLIC_HTTPS_OR_AGENT_GATEWAY_MCP_URL>",
            "transport": "StreamableHTTP",
            "auth": {
                "type": "oauth2",
                "redirect_uri": "https://vertexaisearch.cloud.google.com/oauth-redirect",
            },
        }
        instructions = [
            "Ensure TLS uses a publicly trusted CA chain (or Google Agent Gateway).",
            "Register Gemini Enterprise as an OAuth 2.0 client with redirect URI "
            "https://vertexaisearch.cloud.google.com/oauth-redirect.",
            "Create a Custom MCP Data Store using Streamable HTTP only (SSE unsupported).",
            "Return to ECB and click Verify Connection.",
        ]
    elif spec.id == "perplexity-web":
        headers = {"Authorization": "Bearer <ECB_CLIENT_API_KEY>"}
        cfg_payload = {
            "name": profile_label[:64],
            "url": display_url or "<PUBLIC_HTTPS_MCP_URL>",
            "transport": "streamable-http",
            "auth": "api-key",
        }
        cli_cmd = (
            f'perplexity computer connectors create "{profile_label[:64]}" '
            f'--url {display_url or "<PUBLIC_HTTPS_MCP_URL>"} '
            "--transport streamable-http --auth oauth"
        )
        instructions = [
            "Expose http://127.0.0.1:8000/mcp via a public HTTPS ingress (e.g. Cloudflare Tunnel).",
            "Open Perplexity Plugins / Customize -> Connectors -> Add custom -> Remote.",
            "Enter the HTTPS URL, select Streamable HTTP, and configure OAuth or Bearer key.",
            "Return to ECB and click Verify Connection.",
        ]
    elif spec.id == "meta-muse":
        headers = {"Authorization": "Bearer <ECB_CLIENT_API_KEY>"}
        cfg_payload = {
            "mcpServers": {
                "ecb": {
                    "serverUrl": display_url or "<PUBLIC_HTTPS_MCP_URL>",
                    "transport": "streamable-http",
                    "headers": headers,
                }
            }
        }
        instructions = [
            "Expose http://127.0.0.1:8000/mcp via a public HTTPS ingress "
            "(Muse cloud VMs cannot reach localhost).",
            "Store your scoped ECB Bearer key in Muse's isolated credential vault.",
            "Register the Streamable HTTP endpoint (37 tools; Muse limit is 200).",
            "Return to ECB and click Verify Connection.",
        ]
    else:
        cfg_payload = {
            "serverUrl": display_url or "<PUBLIC_HTTPS_MCP_URL>",
            "transport": "streamable-http",
        }
        instructions = ["Configure the remote Streamable HTTP MCP URL in your client."]

    return GeneratedConnectionArtifact(
        platform_id=spec.id,
        platform_name=spec.name,
        connection_mode=spec.connection_mode,
        readiness_status=status,
        ready=status in (
            CompatibilityStatus.CONNECTION_VERIFIED,
            CompatibilityStatus.FUNCTIONALLY_VERIFIED,
        ),
        endpoint_url=display_url,
        transport="Streamable HTTP",
        auth_method=spec.auth_methods[0] if spec.auth_methods else "Bearer / OAuth",
        required_headers=headers,
        config_format="json",
        config_payload=cfg_payload,
        config_text=json.dumps(cfg_payload, indent=2),
        cli_command=cli_cmd,
        oauth_details=oauth_details,
        setup_instructions=instructions,
        blockers=blockers,
        warnings=warnings,
        docs_url=spec.docs_url,
    )
