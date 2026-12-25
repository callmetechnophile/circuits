# ECB M7 Specification — ChatGPT Web Secure MCP Tunnel Integration

**Branch:** `feature/ecb-chatgpt-tunnel` (from `feature/ecb-local-surrealdb` at `196d866`)  
**MCP SDK:** `mcp==1.30.0` (`FastMCP`, Streamable HTTP)  
**Database:** Local persistent SurrealDB (`surrealdb-2.7.0`, `rocksdb://`, loopback-only)

## 1. Goal

Enable ChatGPT Web to access the locally running ECB instance securely through **OpenAI Secure MCP Tunnel** (`openai/tunnel-client`) using a dual-transport architecture sharing one domain/policy/persistence stack:

- **Antigravity:** `Antigravity → Local STDIO MCP → ECB Services/Policy → Local SurrealDB`
- **ChatGPT Web:** `ChatGPT Web → OpenAI Secure MCP Tunnel (outbound HTTPS:443) → Local Streamable HTTP /mcp → ECB Services/Policy → Local SurrealDB`

## 2. Frozen Constraints

- Local SurrealDB remains the sole authoritative database (no PostgreSQL, no cloud DB, no public DB exposure).
- FastAPI + official Python MCP SDK (`mcp==1.30.0`) serve the loopback-bound Streamable HTTP endpoint (default `http://127.0.0.1:8000/mcp`).
- Zero inbound firewall ports opened; outbound-only polling via official `openai/tunnel-client`.
- No separate business-logic layer for ChatGPT Web.
- Google Drive remains exclusively for encrypted AES-256-GCM backups.
- Existing Antigravity STDIO integration and config remain untouched and regression-free.
- All credentials live outside Git (`CONTROL_PLANE_API_KEY`, `CONTROL_PLANE_TUNNEL_ID`, ECB per-client Bearer keys).

## 3. Configuration Additions (`ecb/config.py`)

- `ECB_MCP_PATH` (default `"/mcp"`): configurable Streamable HTTP endpoint path.
- `ECB_MCP_STATELESS_HTTP` (default `true`): stateless self-contained HTTP request mode suited for queued tunnel forwarding.
- `ECB_TUNNEL_CLIENT_BIN` (default `"tunnel-client"`): path/name of official OpenAI `tunnel-client` binary.
- `ECB_TUNNEL_ID` (placeholder only): references OpenAI `CONTROL_PLANE_TUNNEL_ID` (never committed).
- `ECB_TUNNEL_PROFILE` (default `"ecb-local"`): optional named `tunnel-client` profile.

## 4. Tool Inventory (37 Tools)

- **Projects (4):** `project_list`, `project_register`, `project_get`, `project_update`
- **Workspaces (3):** `workspace_register`, `workspace_list`, `workspace_resolve`
- **Context (5):** `context_publish`, `context_revise`, `context_get`, `context_search`, `context_history`
- **Specifications (4):** `spec_publish`, `spec_get`, `spec_transition`, `spec_supersede`
- **Decisions (5):** `decision_create`, `decision_get`, **`decision_list` (new)**, `decision_transition`, `decision_supersede`
- **Audit (1):** `audit_query`
- **Historical Provenance / Conflicts (3):** `sync_status` (local provenance only; cloud sync retired), `conflict_list`, `conflict_resolve`
- **Encrypted Backups (4, admin-only):** `backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention`
- **Coordination & Intelligence (8):** `handoff_create`, `handoff_get`, `handoff_status`, `implementation_report`, `test_report`, `experiment_publish`, `git_commit_lookup`, `architecture_review`
- **Retired (not exposed):** `sync_trigger` (and HTTP `POST /api/v1/sync/ingest`, `POST /api/v1/sync/trigger`)

## 5. Official OpenAI `tunnel-client` Contract

Verified from `https://github.com/openai/tunnel-client` and `https://developers.openai.com/api/docs/guides/secure-mcp-tunnels`:

- Environment variables: `CONTROL_PLANE_API_KEY`, `CONTROL_PLANE_TUNNEL_ID`
- Verified CLI subcommands/flags:
  - `tunnel-client --version`
  - `tunnel-client help quickstart`
  - `tunnel-client doctor`
  - `tunnel-client run --control-plane.tunnel-id <ID> --mcp.server-url <URL>`
  - Operator endpoints: `/healthz`, `/readyz`, `/metrics` (optional `/ui`)
- **No invented YAML fields:** Local helper script invokes verified official CLI flags and env vars directly.

## 6. Security Model

- Per-client Bearer / `X-API-Key` authentication hashed with SHA-256 and checked in constant time.
- Least-privilege roles recommended for ChatGPT Web (non-admin `AGENT` or `READER` scoped to specific `project_id`s; cannot call `backup_*` or revoke credentials).
- DNS rebinding protection enabled with explicit loopback `allowed_hosts`.
- Request body limits (`ECB_REQUEST_MAX_BYTES`, HTTP `413`), sliding-window rate limiting (`ECB_RATE_LIMIT_PER_MINUTE`, HTTP `429`), structured JSON audit/access logs with secret redaction.
- Zero shell execution, zero direct database credentials exposed to MCP clients.

## 7. Verification Matrix

- Local STDIO Antigravity regression tests
- Live loopback `uvicorn` + official `mcp.client.streamable_http` initialization, tool discovery (37 tools), invocation, project isolation, read-only vs authorized vs unauthorized mutation, frozen-decision rejection, audit logging, server restart, and dual-transport shared SurrealDB state
- Tunnel helper prerequisite/readiness verification
- Live OpenAI tunnel provisioning & ChatGPT Web E2E marked `NOT RUN` with exact blocker when `tunnel-client` / `CONTROL_PLANE_API_KEY` / `CONTROL_PLANE_TUNNEL_ID` are absent
