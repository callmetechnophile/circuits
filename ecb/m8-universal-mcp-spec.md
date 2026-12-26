# ECB M8 Specification — Universal AI Platform MCP Endpoint Generator

**Branch:** `feature/ecb-m8-universal-mcp` (branched from M7-accepted `feature/ecb-chatgpt-tunnel` at `1f0d7b3`)  
**MCP SDK:** `mcp==1.30.0` (`FastMCP`, STDIO + Streamable HTTP)  
**Database:** Local persistent SurrealDB (`surrealdb-2.7.0`, `rocksdb://`, loopback-only `127.0.0.1:8010`)

## 1. Objective

Provide a vendor-neutral MCP connectivity hub and copy-paste endpoint generator so operators can select an AI platform, inspect its verified compatibility status, generate exact platform-native connection artifacts (URL, transport, auth schema, headers, JSON/CLI config, and setup steps), manage least-privilege per-platform credentials, and run safe read-only automated connection verification — all sharing the single ECB `ServiceContainer`, policy engine, audit logger, and local persistent SurrealDB.

## 2. Frozen Architecture Constraints

- Python + FastAPI + official Python MCP SDK (`mcp==1.30.0`).
- Local persistent SurrealDB remains the sole authoritative application database (no PostgreSQL, no cloud DB, no public database exposure).
- Antigravity STDIO integration remains unchanged and operational offline.
- Remote web clients connect through the single shared Streamable HTTP `/mcp` gateway (no duplicated business logic).
- Google Drive MCP remains exclusively for encrypted AES-256-GCM backups.
- Existing M1–M7 specifications remain unmodified.
- **No fabricated endpoints:** Never invent domains, tunnel IDs, OAuth client IDs, or API keys. Never mark an endpoint `READY`, `CONNECTION_VERIFIED`, or `FUNCTIONALLY_VERIFIED` before real verification succeeds.
- **No secrets in shareable URLs:** Plaintext API keys are returned exactly once at issuance/rotation, stored only as SHA-256 hashes in SurrealDB, and never embedded in URLs, logs, or Git commits.

## 3. Target Platforms

1. **ChatGPT Web** (`chatgpt-web`) — OpenAI Secure MCP Tunnel or public HTTPS Streamable HTTP (live `FUNCTIONALLY_VERIFIED` in M7 via `CIRCUIT`).
2. **Claude Web** (`claude-web`) — `claude.ai` custom connector, public HTTPS Streamable HTTP (preferred) or legacy SSE, OAuth 2.1.
3. **Gemini Web (Consumer)** (`gemini-web`) — `gemini.google.com` consumer UI: **UNSUPPORTED** for custom remote MCP URLs.
4. **Gemini Enterprise / Team** (`gemini-enterprise`) — Streamable HTTP **only** (SSE unsupported), public HTTPS or Agent Gateway, OAuth 2.0 (`https://vertexaisearch.cloud.google.com/oauth-redirect`).
5. **Perplexity Web** (`perplexity-web`) — Plugins / Customize → Connectors → Remote, Streamable HTTP (preferred) / SSE, OAuth 2.1 / API key / CLI config.
6. **Meta Muse** (`meta-muse`) — Remote Streamable HTTP over public HTTPS, OAuth 2.1 / Bearer token vault (no localhost, up to 200 tools).
7. **Generic Streamable HTTP Client** (`generic-http`) — Vendor-neutral `mcpServers` JSON and curl probe for any compatible remote MCP client.
8. **Antigravity Local STDIO** (`antigravity-stdio`) — Existing local `mcp_config.json` STDIO entry.

## 4. Compatibility & Readiness Lifecycle Statuses

- `NOT_INVESTIGATED`
- `UNSUPPORTED`
- `CONFIGURATION_GENERATED`
- `ENDPOINT_PROVISIONED`
- `CONNECTION_VERIFIED`
- `FUNCTIONALLY_VERIFIED`
- `BLOCKED`

## 5. Components

- `ecb/m8/models.py` — Typed domain DTOs and lifecycle enums.
- `ecb/m8/registry.py` — Verified 2026 platform compatibility catalog.
- `ecb/m8/generator.py` — Artifact generator (URL, headers, JSON/CLI config, instructions, blockers, readiness state).
- `ecb/m8/service.py` — Profile persistence (`mcp_connection_profiles` table), credential issuance/rotation/revocation via `AuthService`, automated safe read-only verifier, compatibility matrix exporter.
- `apps/api/connections_ui.py` — Authenticated `/api/v1/connections/*` routes and self-contained offline `/connections` copy-paste UI.

## 6. Security Model

- Admin role required to create, rotate, or revoke connection profiles.
- Issued credentials are non-admin (`is_admin=False`) by default and scoped strictly to specified `project_ids` and role (`READER` or `AGENT`).
- Rotation issues a new versioned client ID with identical project memberships, immediately revokes the prior key, and returns the new key exactly once.
- Verification uses safe read-only probes (`GET /health`, unauthenticated `401` check, MCP `initialize`, `tools/list` leak scan, `project_list` isolation check).
- Plaintext secrets never appear in generated shareable URLs, verification results, logs, or persisted profile documents.
