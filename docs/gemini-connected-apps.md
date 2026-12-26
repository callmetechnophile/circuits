# CIRCUIT — Google Gemini Connected Apps Integration

## 1. Architecture & Requirements

- **Transport:** **Streamable HTTP only** at `https://<your-domain>/mcp` (SSE is **not** supported by Gemini Connected Apps).
- **Public HTTPS:** Terminated by an outbound-only HTTPS tunnel (e.g., named Cloudflare Tunnel) forwarding strictly to `apps/api/oauth_gateway.py` on `127.0.0.1:8050`.
- **Database isolation:** Local persistent **SurrealDB** stays strictly on `127.0.0.1:8010`. Internal routes (`/api/v1/*`, `/docs`, `/connections`) return `404` on the public relay.
- **Supported surfaces:** **Gemini Enterprise / Team / Business** Connected Apps (custom remote MCP data store/connector). Consumer `gemini.google.com` does **not** expose custom remote MCP registration.

## 2. Configure Static OAuth 2.0 Client (Outside Git)

For manual OAuth 2.0 registration in Gemini Connected Apps, supply a confidential client via environment variables:

```powershell
$env:ECB_OAUTH_STATIC_CLIENT_ID = "<your-gemini-client-id>"
$env:ECB_OAUTH_STATIC_CLIENT_SECRET = "<strong-random-secret>"
$env:ECB_OAUTH_STATIC_REDIRECT_URIS = "https://vertexaisearch.cloud.google.com/oauth-redirect"

.\.venv\Scripts\python.exe -m apps.api.oauth_gateway `
  --host 127.0.0.1 --port 8050 `
  --upstream http://127.0.0.1:8000 `
  --public-base-url https://<your-domain>
```

*(Secrets are hashed with SHA-256 in memory and compared in constant time via `hmac.compare_digest`. Both `client_secret_post` and `client_secret_basic` are supported, and PKCE `S256` is verified whenever supplied.)*

## 3. Register in Gemini Connected Apps

| Field | Value |
|---|---|
| **Connector / Data Store Name** | `CIRCUIT` |
| **MCP Server URL** | `https://<your-domain>/mcp` |
| **Transport** | `Streamable HTTP` (do not select SSE) |
| **Authorization URL** | `https://<your-domain>/oauth/authorize` |
| **Token URL** | `https://<your-domain>/oauth/token` |
| **Revocation URL** | `https://<your-domain>/oauth/revoke` |
| **Scopes** | `ecb:read ecb:write` |
| **Redirect URI** | `https://vertexaisearch.cloud.google.com/oauth-redirect` |

Approve the browser consent prompt by clicking **Approve on This Computer (One Click)** — no API key copy-paste or CLI command is required on your workstation. CIRCUIT opens the loopback-only page `http://127.0.0.1:8000/connections/approve` (unreachable from the internet), verifies the matching 6-character pairing code + `SameSite=Strict` CSRF token, automatically mints a fresh least-privilege revocable `ecb_key_...` behind the scenes, hands it over loopback to `127.0.0.1:8050` using `.ecb/oauth_loopback.secret`, and redirects straight back to Gemini.

*(Headless / remote fallback: expand **Remote / headless? Paste a CIRCUIT API key manually** on the consent page, or generate a key with `python scripts/circuit_key.py gemini-enterprise`.)*

> **Frictionless consent & discovery notes:**
> - Keys must start with `ecb_key_` (do **not** paste an OpenAI `sk-` key).
> - Surrounding whitespace and quotes are trimmed automatically, and invalid keys re-render the consent form inline (HTTP `403`) while preserving all OAuth state so you never have to restart the flow.
> - `HEAD /mcp` discovery probes sent by Google return `401` with `WWW-Authenticate: Bearer resource_metadata=...` when unauthenticated (or `200` when valid), instead of `405 Method Not Allowed`.

## 4. Exposed Capabilities (37 MCP Tools)

- **Project discovery:** `project_list`, `project_get`, `workspace_list`, `workspace_resolve`
- **Context search & history:** `context_search`, `context_get`, `context_history`
- **Frozen decisions & specs:** `decision_list`, `decision_get`, `spec_get`
- **Conflict inspection:** `conflict_list`, `sync_status`
- **Handoffs & authorized evidence:** `handoff_create`, `handoff_get`, `handoff_status`, `implementation_report`, `test_report`
- **Revocation:** `POST /oauth/revoke` immediately invalidates OAuth access/refresh tokens; revoking the underlying CIRCUIT key immediately returns `401` on all requests.

## 5. Verification Status

- Automated integration tests: [`tests/integration/test_gemini_connected_apps.py`](../tests/integration/test_gemini_connected_apps.py) covers static confidential client (`client_secret_post` & `client_secret_basic`), redirect URI enforcement, invalid secret rejection (`401`), MCP initialize, 37-tool discovery, reads, authorized `handoff_create`, frozen-decision `INVALID_TRANSITION` rejection, cross-project isolation, token revocation (`POST /oauth/revoke` → `401`), and `404` blocking of internal routes.
- **Live Google Gemini Connected Apps (`FUNCTIONALLY_VERIFIED` — 2026-12-26):** Live Google traffic (`108.177.77.x` / `66.249.82.x` / `108.177.69.201`, client `m8-gemini-enterprise-848c8f30` auto-minted via One-Click loopback approval) completed RFC 7591 DCR (`oauth-redirect.googleusercontent.com`), PKCE `S256` consent (`302`), `POST /oauth/token` (`200`), Streamable HTTP `initialize` (`serverInfo.name="CIRCUIT"`), 37-tool `ListToolsRequest` (`200`), and live `CallToolRequest` **`project_list`** (`200 OK`, `5.752 ms`, SurrealDB `last_used_at`: `2026-12-26T10:17:56.932154+00:00`). *(Note: Google's Custom Apps card displays the generic puzzle glyph because Gemini does not fetch/render `serverInfo.icons` on custom unverified remote connectors.)*
