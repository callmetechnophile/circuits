# ECB M8 Endpoint Generation & Connections Guide

## 1. Open the Self-Contained Copy-Paste UI

Start the local ECB server (`python -m apps.api.main`), then open:

```text
http://127.0.0.1:8000/connections
```

- **100% offline:** Zero external CDNs, fonts, or scripts.
- Enter your **admin ECB Bearer key** in the top-right input (kept strictly in browser `sessionStorage` for your session — never embedded in HTML or sent externally).
- Pick any AI platform on the left to inspect its verified compatibility status, blockers, required headers, JSON/CLI configuration, and step-by-step instructions.

## 2. Create Scoped Profiles & Rotate Keys

1. Select a supported platform (e.g., `chatgpt-web`, `claude-web`, `perplexity-web`, `meta-muse`, `generic-http`, `antigravity-stdio`). Unsupported platforms like consumer `gemini-web` block profile creation.
2. Provide a label, comma-separated `project_ids`, and a least-privilege role (`READER`, `AGENT`, or `MAINTAINER`; `ADMIN` is rejected).
3. Click **Create Scoped Profile** — the plaintext API key is displayed **once** for copying and is stored solely as a SHA-256 hash in SurrealDB (`client_credentials`).
4. Use **Rotate Key** to issue a versioned replacement (`-r2`, `-r3`, ...) and immediately revoke the previous key (`401` on next request).
5. Use **Revoke** to disable a profile immediately.

## 3. Automated Read-Only Verification

Click **Verify Connection** (or call `POST /api/v1/connections/profiles/{id}/verify`) to run:
- `tls_scheme` — checks HTTPS (or explicitly flags loopback HTTP)
- `reachability` — `GET /health` returns `200`
- `auth_enforced` — unauthenticated `POST /mcp` returns `401`
- `mcp_initialize` — full MCP handshake & negotiated `protocol_version` *(when `probe_api_key` is supplied)*
- `tool_discovery` — discovers tools and scans serialized schemas for secret/path leaks
- `project_isolation` — invokes read-only `project_list` and verifies returned projects are a subset of the profile's granted `project_ids`

Status upgrades to `CONNECTION_VERIFIED` or `FUNCTIONALLY_VERIFIED` **only** when the live probe actually passes.

## 4. Configuring Public HTTPS Ingress (For Remote-Only Web Platforms)

Platforms other than ChatGPT Web (via OpenAI Secure MCP Tunnel) and Antigravity (local STDIO) require a **real public HTTPS Streamable HTTP URL** — never localhost:

1. Provision an outbound-only HTTPS tunnel/reverse proxy (for example, Cloudflare Tunnel) pointing strictly to `http://127.0.0.1:8000/mcp` (**never** expose SurrealDB `127.0.0.1:8010`).
2. Set `ECB_PUBLIC_MCP_BASE_URL=https://<your-real-domain>` in your runtime environment (leave blank when unprovisioned — M8 never invents placeholder domains).
3. For browser OAuth platforms (`claude-web`, `gemini-enterprise`), place an OAuth 2.1 authorization proxy/IdP in front of the HTTPS ingress using the exact redirect URI shown in the platform card.

## 5. REST API Reference (`/api/v1/connections/*`, Auth Required)

- `GET /api/v1/connections/platforms` — list all 8 platform specs
- `GET /api/v1/connections/matrix` — machine-readable compatibility matrix & counts
- `GET /api/v1/connections/platforms/{platform_id}/preview` — preview artifact (read-only, never fabricates URLs)
- `GET /api/v1/connections/profiles` — list profiles (admin only; zero plaintext keys)
- `POST /api/v1/connections/profiles` — create profile & issue one-time key (admin only)
- `GET /api/v1/connections/profiles/{profile_id}` — profile metadata + generated artifact (admin only)
- `POST /api/v1/connections/profiles/{profile_id}/rotate` — rotate key cleanly (admin only)
- `POST /api/v1/connections/profiles/{profile_id}/revoke` — revoke immediately (admin only)
- `POST /api/v1/connections/profiles/{profile_id}/verify` — run safe read-only verifier (admin only)
