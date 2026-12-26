"""Verified 2026 platform compatibility registry for ECB M8.

Every entry is grounded in official vendor documentation checked on 2026-12-26.
Consumer web UIs and enterprise variants are kept strictly separate so we never
claim support based on a different product surface.
"""

from __future__ import annotations

from ecb.domain.exceptions import NotFoundError
from ecb.m8.models import CompatibilityStatus, ConnectionMode, PlatformSpec

PLATFORM_REGISTRY: dict[str, PlatformSpec] = {
    "chatgpt-web": PlatformSpec(
        id="chatgpt-web",
        name="ChatGPT Web",
        interface="Web (chatgpt.com/plugins)",
        mcp_supported=True,
        connection_mode=ConnectionMode.TUNNEL,
        supported_transports=["Streamable HTTP", "OpenAI Secure MCP Tunnel"],
        deprecated_transports=["SSE"],
        auth_methods=[
            "OpenAI Secure MCP Tunnel (outbound HTTPS:443)",
            "OAuth 2.1",
            "None (tunnel-injected header)",
        ],
        requires_https=True,
        supports_private_tunnel=True,
        supports_custom_headers=False,
        supports_localhost=False,
        form_fields=[
            "Name",
            "Description",
            "Connection type (Tunnel or Server URL)",
            "Authentication",
        ],
        tool_limit=None,
        account_restrictions=(
            "Custom MCP plugins require eligible plan/workspace rollout (officially "
            "Business/Enterprise/Edu full R/W, Pro read/fetch; some Go/Plus accounts may "
            "be restricted by rollout)."
        ),
        unsupported_capabilities=[
            "Direct http://127.0.0.1 URLs without OpenAI Secure MCP Tunnel",
            "Custom request headers in web form (inject locally via tunnel-client)",
        ],
        docs_url="https://developers.openai.com/api/docs/guides/secure-mcp-tunnels",
        notes=(
            "Verified live end-to-end in ECB M7 (CIRCUIT tunnel, protocol 2025-11-25, "
            "reads, handoff_create write, frozen-decision rejection, audit log, STDIO parity)."
        ),
        baseline_status=CompatibilityStatus.FUNCTIONALLY_VERIFIED,
        baseline_evidence=(
            "M7 live acceptance PASS (commit 1f0d7b3): ChatGPT Web connected via tunnel "
            "CIRCUIT, listed tools, ran 4 reads, created handoff "
            "7058fb6b-1818-45ce-bb15-2fc6f067e212, and rejected invalid FROZEN->DRAFT transition."
        ),
    ),
    "claude-web": PlatformSpec(
        id="claude-web",
        name="Claude Web",
        interface="Web (claude.ai/customize/connectors)",
        mcp_supported=True,
        connection_mode=ConnectionMode.OAUTH,
        supported_transports=["Streamable HTTP"],
        deprecated_transports=["SSE"],
        auth_methods=[
            "OAuth 2.1 (CIMD / DCR / manual redirect)",
            "Bearer token (via remote proxy)",
        ],
        requires_https=True,
        supports_private_tunnel=False,
        supports_custom_headers=False,
        supports_localhost=False,
        oauth_redirect_uris=["https://claude.ai/api/mcp/auth_callback"],
        form_fields=["Name", "Server URL (public HTTPS)", "Sign-in Method (OAuth)"],
        tool_limit=None,
        account_restrictions=(
            "Pro/Max/Team/Enterprise can add custom connectors; Team/Enterprise owners configure "
            "organization connectors globally."
        ),
        unsupported_capabilities=[
            "Direct localhost / private LAN URLs (requires public HTTPS ingress)",
            "OpenAI Secure MCP Tunnel (vendor-specific)",
        ],
        docs_url=(
            "https://support.anthropic.com/en/articles/"
            "11175166-about-custom-integrations-using-remote-mcp"
        ),
        notes=(
            "Requires a publicly reachable HTTPS Streamable HTTP URL and OAuth 2.1 discovery "
            "(or a reverse-proxy OAuth gateway in front of loopback http://127.0.0.1:8000/mcp)."
        ),
        baseline_status=CompatibilityStatus.FUNCTIONALLY_VERIFIED,
        baseline_evidence=(
            "Live Claude Web CIRCUIT verified (2026-12-26): OAuth 2.1 DCR+PKCE S256 "
            "(160.79.106.x), project_list, handoff_get (ChatGPT 7058fb6b), decision_list, "
            "handoff_create (774b24c1-025d-4e80-a1f6-a4d6a62808e5), and STDIO parity."
        ),
    ),
    "gemini-web": PlatformSpec(
        id="gemini-web",
        name="Gemini Web (Consumer)",
        interface="Web (gemini.google.com)",
        mcp_supported=False,
        connection_mode=ConnectionMode.UNSUPPORTED,
        supported_transports=[],
        deprecated_transports=[],
        auth_methods=[],
        requires_https=True,
        supports_private_tunnel=False,
        supports_custom_headers=False,
        supports_localhost=False,
        form_fields=[],
        account_restrictions=(
            "Consumer gemini.google.com web UI does not support custom remote MCP server URLs."
        ),
        unsupported_capabilities=[
            "Custom remote MCP connector registration in consumer web UI",
            "Local STDIO MCP servers",
            "OpenAI Secure MCP Tunnel",
        ],
        docs_url="https://cloud.google.com/gemini/enterprise/docs",
        notes=(
            "Use 'gemini-enterprise' for Google Cloud Gemini Enterprise / Team editions, "
            "which support remote Streamable HTTP custom MCP connectors."
        ),
        baseline_status=CompatibilityStatus.UNSUPPORTED,
        baseline_evidence=(
            "Official Google docs restrict custom remote MCP connectors to "
            "Gemini Enterprise/Team, not consumer gemini.google.com."
        ),
    ),
    "gemini-enterprise": PlatformSpec(
        id="gemini-enterprise",
        name="Gemini Enterprise / Team",
        interface="Web (Google Cloud Gemini Enterprise)",
        mcp_supported=True,
        connection_mode=ConnectionMode.OAUTH,
        supported_transports=["Streamable HTTP"],
        deprecated_transports=[],
        auth_methods=["OAuth 2.0 (IdP registration)", "Cloud Run IAM (roles/run.invoker)"],
        requires_https=True,
        supports_private_tunnel=False,
        supports_custom_headers=False,
        supports_localhost=False,
        oauth_redirect_uris=["https://vertexaisearch.cloud.google.com/oauth-redirect"],
        form_fields=[
            "Data Store / Connector Name",
            "Server URL (public HTTPS or Agent Gateway)",
            "OAuth 2.0 Client Config",
        ],
        tool_limit=None,
        account_restrictions=(
            "Requires Gemini Enterprise, Business, or Team edition with Google Cloud permissions. "
            "Publicly trusted TLS CA chain required unless routed through Agent Gateway."
        ),
        unsupported_capabilities=[
            "SSE transport (strictly Streamable HTTP only)",
            "Direct localhost URLs without public HTTPS or Agent Gateway",
            "Self-signed TLS certificates outside Agent Gateway",
        ],
        docs_url="https://cloud.google.com/gemini/enterprise/docs",
        notes=(
            "Tools appear as Actions in Gemini Enterprise. "
            "IdP endpoints must be reachable from Google Cloud."
        ),
        baseline_status=CompatibilityStatus.CONNECTION_VERIFIED,
        baseline_evidence=(
            "Live Google Gemini Connected Apps verification (2026-12-26): OAuth 2.1 DCR+PKCE "
            "S256 (client m8-gemini-enterprise-e6f1164f, googleusercontent.com callback), "
            "POST /oauth/token 200, Streamable HTTP POST /mcp initialize 200/202, and "
            "ListToolsRequest 200 (last_used_at 2026-12-26T09:31:08.031129+00:00). "
            "No CallToolRequest executed yet (not FUNCTIONALLY_VERIFIED)."
        ),
    ),
    "perplexity-web": PlatformSpec(
        id="perplexity-web",
        name="Perplexity Web",
        interface="Web (Plugins / Customize -> Connectors)",
        mcp_supported=True,
        connection_mode=ConnectionMode.DIRECT_HTTP,
        supported_transports=["Streamable HTTP"],
        deprecated_transports=["SSE"],
        auth_methods=["OAuth 2.1", "API Key (Bearer)", "None"],
        requires_https=True,
        supports_private_tunnel=False,
        supports_custom_headers=True,
        supports_localhost=False,
        oauth_redirect_uris=[
            "https://www.perplexity.ai/rest/connections/oauth_callback",
            "https://enterprise.perplexity.ai/rest/connections/oauth_callback",
        ],
        form_fields=[
            "Name (max 64 chars)",
            "MCP Server URL (HTTPS)",
            "Transport (Streamable HTTP)",
            "Authentication",
        ],
        tool_limit=None,
        account_restrictions=(
            "Custom remote MCP connectors require eligible Perplexity Pro/Max/Enterprise tier."
        ),
        unsupported_capabilities=[
            "Direct localhost URLs without public HTTPS ingress",
            "OpenAI Secure MCP Tunnel",
        ],
        docs_url="https://docs.perplexity.ai/",
        notes=(
            "Also supports `perplexity computer connectors create` CLI syntax "
            "for remote Streamable HTTP connectors."
        ),
        baseline_status=CompatibilityStatus.CONFIGURATION_GENERATED,
        baseline_evidence=(
            "Researched from official Perplexity remote MCP connector docs; "
            "public HTTPS ingress not yet provisioned."
        ),
    ),
    "meta-muse": PlatformSpec(
        id="meta-muse",
        name="Meta Muse",
        interface="Web (muse.ai cloud agent)",
        mcp_supported=True,
        connection_mode=ConnectionMode.DIRECT_HTTP,
        supported_transports=["Streamable HTTP"],
        deprecated_transports=[],
        auth_methods=["OAuth 2.1", "Bearer Token (credential vault)"],
        requires_https=True,
        supports_private_tunnel=False,
        supports_custom_headers=True,
        supports_localhost=False,
        form_fields=[
            "Server Name",
            "serverUrl (public HTTPS)",
            "transport (streamable-http)",
            "headers (Authorization)",
        ],
        tool_limit=200,
        account_restrictions=(
            "Requires public HTTPS endpoint; runs in cloud agent VMs with an isolated vault."
        ),
        unsupported_capabilities=[
            "Direct localhost / private LAN URLs",
            "More than 200 tools per connector (ECB exposes 37 tools — well within limit)",
        ],
        docs_url="https://muse.ai/",
        notes="ECB exposes 37 MCP tools, safely under Muse's 200-tool connector limit.",
        baseline_status=CompatibilityStatus.CONFIGURATION_GENERATED,
        baseline_evidence=(
            "Researched from Muse remote MCP connector docs; "
            "public HTTPS ingress not yet provisioned."
        ),
    ),
    "generic-http": PlatformSpec(
        id="generic-http",
        name="Generic Streamable HTTP Client",
        interface="Any MCP 2025-03-26 / 2025-11-25 HTTP Client",
        mcp_supported=True,
        connection_mode=ConnectionMode.DIRECT_HTTP,
        supported_transports=["Streamable HTTP"],
        deprecated_transports=[],
        auth_methods=["Bearer API Key (Authorization header)", "X-API-Key header"],
        requires_https=False,
        supports_private_tunnel=False,
        supports_custom_headers=True,
        supports_localhost=True,
        form_fields=["serverUrl", "transport", "headers.Authorization"],
        tool_limit=None,
        account_restrictions=(
            "Loopback http://127.0.0.1:8000/mcp works locally; "
            "remote clients require public HTTPS reverse proxy."
        ),
        unsupported_capabilities=["Legacy HTTP+SSE split-endpoint transport"],
        docs_url="https://modelcontextprotocol.io/specification/",
        notes=(
            "Shared vendor-neutral gateway endpoint tested with official "
            "Python MCP SDK streamable_http_client."
        ),
        baseline_status=CompatibilityStatus.FUNCTIONALLY_VERIFIED,
        baseline_evidence=(
            "Verified locally via uvicorn + streamable_http_client (M7 tests: 70/70 passed)."
        ),
    ),
    "antigravity-stdio": PlatformSpec(
        id="antigravity-stdio",
        name="Antigravity Local STDIO",
        interface="Desktop IDE / Agent (local STDIO)",
        mcp_supported=True,
        connection_mode=ConnectionMode.STDIO,
        supported_transports=["STDIO"],
        deprecated_transports=[],
        auth_methods=["Local OS trust boundary (optional ECB_CLIENT_API_KEY)"],
        requires_https=False,
        supports_private_tunnel=False,
        supports_custom_headers=False,
        supports_localhost=True,
        form_fields=["command", "args", "cwd", "env"],
        tool_limit=None,
        account_restrictions="Local workstation only; zero internet dependency.",
        unsupported_capabilities=[
            "Remote multi-tenant web access (use Streamable HTTP or tunnel instead)"
        ],
        docs_url="https://modelcontextprotocol.io/",
        notes=(
            "Existing primary local transport; works fully offline even when "
            "API and tunnel are stopped."
        ),
        baseline_status=CompatibilityStatus.FUNCTIONALLY_VERIFIED,
        baseline_evidence=(
            "Verified in M7 G8 live parity check (real apps.mcp.main --transport stdio "
            "subprocess read ChatGPT Web handoff 7058fb6b-1818-45ce-bb15-2fc6f067e212)."
        ),
    ),
}


def list_platform_specs() -> list[PlatformSpec]:
    """Return all registered platform compatibility specifications in display order."""
    return list(PLATFORM_REGISTRY.values())


def get_platform_spec(platform_id: str) -> PlatformSpec:
    """Return a single platform spec or raise NotFoundError."""
    spec = PLATFORM_REGISTRY.get(platform_id)
    if spec is None:
        raise NotFoundError(f"Unknown MCP platform '{platform_id}'.")
    return spec
