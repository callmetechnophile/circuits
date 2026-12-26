# ECB M8 Platform Compatibility Matrix

**Verified Date:** 2026-12-26  
**Source of Truth (Machine-Readable):** `ecb/m8/registry.py` (`GET /api/v1/connections/matrix`)  
**ECB Gateway:** Shared Streamable HTTP (`/mcp`, `mcp==1.30.0`, 37 tools) + Local STDIO (Antigravity)

> Consumer web UIs and enterprise variants are tracked separately. No platform is classified as supported based on a different product surface.

| Platform ID | Platform | Interface | MCP Supported | Transport | Auth | HTTPS Required | Private Tunnel | Custom Headers | Localhost | Tool Limit | Status | Docs |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `chatgpt-web` | ChatGPT Web | Web (`chatgpt.com/plugins`) | Yes | Streamable HTTP / OpenAI Secure MCP Tunnel (SSE deprecated) | Tunnel-injected Bearer / OAuth 2.1 | Yes | Yes (OpenAI) | No (inject via `tunnel-client`) | No | None documented | **FUNCTIONALLY_VERIFIED** | [OpenAI Tunnels](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) |
| `claude-web` | Claude Web | Web (`claude.ai/customize/connectors`) | Yes | Streamable HTTP (SSE deprecated) | OAuth 2.1 (`https://claude.ai/api/mcp/auth_callback`) | Yes | No | No | No | None documented | **FUNCTIONALLY_VERIFIED** | [Claude Connectors](https://support.anthropic.com/en/articles/11175166-about-custom-integrations-using-remote-mcp) |
| `gemini-web` | Gemini Web (Consumer) | Web (`gemini.google.com`) | **No** | — | — | Yes | No | No | No | — | **UNSUPPORTED** | [Gemini Enterprise Docs](https://cloud.google.com/gemini/enterprise/docs) |
| `gemini-enterprise` | Gemini Enterprise / Team | Web (Google Cloud Gemini Enterprise) | Yes | **Streamable HTTP only** (no SSE) | OAuth 2.0 (`https://vertexaisearch.cloud.google.com/oauth-redirect`) / OAuth 2.1 DCR+PKCE (`oauth-redirect.googleusercontent.com`) / Cloud Run IAM | Yes (public CA or Agent Gateway) | No | No | No | None documented | **CONNECTION_VERIFIED** | [Gemini Enterprise Docs](https://cloud.google.com/gemini/enterprise/docs) |
| `perplexity-web` | Perplexity Web | Web (Plugins / Customize → Connectors) | Yes | Streamable HTTP (SSE deprecated) | OAuth 2.1 / API Key / None | Yes | No | Yes | No | None documented | **CONFIGURATION_GENERATED** | [Perplexity Docs](https://docs.perplexity.ai/) |
| `meta-muse` | Meta Muse | Web (`muse.ai` cloud agent) | Yes | Streamable HTTP | OAuth 2.1 / Bearer token vault | Yes | No | Yes | No | **200** (ECB exposes 37) | **CONFIGURATION_GENERATED** | [Muse](https://muse.ai/) |
| `generic-http` | Generic Streamable HTTP Client | Any MCP HTTP client | Yes | Streamable HTTP | Bearer API key / `X-API-Key` | Remote only | No | Yes | Yes | None documented | **FUNCTIONALLY_VERIFIED** | [MCP Spec](https://modelcontextprotocol.io/specification/) |
| `antigravity-stdio` | Antigravity Local STDIO | Desktop IDE / Agent | Yes | STDIO | Local OS trust boundary | No | No | No | Yes | None documented | **FUNCTIONALLY_VERIFIED** | [MCP](https://modelcontextprotocol.io/) |

## Evidence & Restrictions Summary

- **`chatgpt-web` (`FUNCTIONALLY_VERIFIED`):** Verified live in M7 (`1f0d7b3`) via OpenAI Secure MCP Tunnel `CIRCUIT` (`protocol_version=2025-11-25`, 4 reads, `handoff_create` `7058fb6b-1818-45ce-bb15-2fc6f067e212`, `INVALID_TRANSITION` rejection, audit row, and STDIO parity). Note: plan/workspace rollout controls custom connector availability on consumer tiers.
- **`claude-web` (`FUNCTIONALLY_VERIFIED`):** Verified live on 2026-12-26 via connector **`CIRCUIT`** over OAuth 2.1 DCR+PKCE `S256` + Cloudflare HTTPS (`160.79.106.x`): `project_list`, `handoff_get` (read ChatGPT Web handoff `7058fb6b-1818-45ce-bb15-2fc6f067e212`), `decision_list`, `handoff_create` (`774b24c1-025d-4e80-a1f6-a4d6a62808e5`), audit trail, and Antigravity STDIO parity all verified.
- **`gemini-web` (`UNSUPPORTED`):** Consumer `gemini.google.com` does not support custom remote MCP URLs.
- **`gemini-enterprise` (`CONNECTION_VERIFIED`):** Verified live on 2026-12-26 from Google (`66.249.82.x` / `108.177.77.x`, client `m8-gemini-enterprise-e6f1164f`): OAuth 2.1 DCR + PKCE `S256` (`oauth-redirect.googleusercontent.com`), `POST /oauth/token` `200`, Streamable HTTP `initialize` (`200`/`202`), and `ListToolsRequest` (`200`, `last_used_at` `2026-12-26T09:31:08.031129+00:00`). No `CallToolRequest` yet, so status is `CONNECTION_VERIFIED` (not `FUNCTIONALLY_VERIFIED`). Note: `HEAD /mcp` discovery probes are handled with `401` + `WWW-Authenticate` / `200`.
- **`perplexity-web` (`CONFIGURATION_GENERATED`):** Supports remote Streamable HTTP UI and `perplexity computer connectors create` CLI; requires public HTTPS ingress. OAuth callbacks: `https://www.perplexity.ai/rest/connections/oauth_callback` and `https://enterprise.perplexity.ai/rest/connections/oauth_callback`. Live connection is **NOT RUN**.
- **`meta-muse` (`CONFIGURATION_GENERATED`):** Requires public HTTPS ingress and vault-stored Bearer token / OAuth 2.1. ECB exposes 37 tools (safely under Muse's 200-tool limit). Live connection is **NOT RUN**.
- **`generic-http` (`FUNCTIONALLY_VERIFIED`):** Verified locally via `uvicorn` + official `streamable_http_client` and M8 automated read-only verifier.
- **`antigravity-stdio` (`FUNCTIONALLY_VERIFIED`):** Verified offline via real `apps.mcp.main --transport stdio` subprocess reading live ChatGPT Web writes from persistent SurrealDB.
