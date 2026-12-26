# CIRCUIT Dual-Transport MCP Server & HTTP API

> **Canonical identity:** **CIRCUIT** — *A tool that connects web agents to local IDEs.* *(Formerly ECB / Engineering Context Bridge.)*

## SDK Verification

Targets the official MCP Python SDK (`mcp==1.30.0`, v1.x `FastMCP` API):
- Server class: `mcp.server.fastmcp.FastMCP`
- Transports:
  - **`stdio`** — local Antigravity connection (unchanged)
  - **Streamable HTTP (`streamable_http_app()`)** — mounted at `ECB_MCP_PATH` (default `/mcp`, `stateless_http=True`, `json_response=True`) for **OpenAI Secure MCP Tunnel** → ChatGPT Web
- Both transports invoke the exact same `ServiceContainer`, deterministic policy engine, audit logger, and local persistent **SurrealDB** (`rocksdb://`).

## Local `stdio` Startup (Antigravity)

```powershell
$env:ECB_SURREALDB_URL = "ws://127.0.0.1:8010/rpc"
$env:ECB_SURREALDB_NAMESPACE = "ecb"
$env:ECB_SURREALDB_DATABASE = "ecb"
$env:ECB_LOCAL_CLIENT_ID = "antigravity-local"
.\.venv\Scripts\python.exe -m apps.mcp.main --transport stdio
```

## Local Streamable HTTP Startup (for OpenAI Secure MCP Tunnel)

```powershell
$env:ECB_AUTH_ENABLED = "true"
$env:ECB_API_HOST = "127.0.0.1"
$env:ECB_API_PORT = "8000"
$env:ECB_MCP_PATH = "/mcp"
$env:ECB_MCP_STATELESS_HTTP = "true"
.\.venv\Scripts\python.exe -m apps.api.main
```

- Health check: `GET /health` (unauthenticated)
- Readiness check: `GET /ready` (unauthenticated; returns `503` if SurrealDB is unreachable)
- Remote MCP endpoint: `POST/GET /mcp` (requires valid, non-revoked per-client Bearer key or `X-API-Key`; DNS rebinding protection enabled)
- **Tunnel forwarding:** See [`deployment/tunnel/README.md`](../deployment/tunnel/README.md) and `scripts/ecb_tunnel.py`.

## MCP Tool Inventory (37 Tools)

- **Projects (4):** `project_list`, `project_register`, `project_get`, `project_update`
- **Workspaces (3):** `workspace_register`, `workspace_list`, `workspace_resolve`
- **Context (5):** `context_publish`, `context_revise`, `context_get`, `context_search`, `context_history`
- **Specifications (4):** `spec_publish`, `spec_get`, `spec_transition`, `spec_supersede`
- **Decisions (5):** `decision_create`, `decision_get`, `decision_list`, `decision_transition`, `decision_supersede`
- **Audit (1):** `audit_query`
- **Historical Provenance & Conflicts (3):** `sync_status` (local provenance only; cloud sync retired), `conflict_list`, `conflict_resolve`
- **Encrypted Backups (4, admin-only):** `backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention`
- **Coordination & Intelligence (8):** `handoff_create`, `handoff_get`, `handoff_status`, `implementation_report`, `test_report`, `experiment_publish`, `git_commit_lookup`, `architecture_review`
- **Retired (not exposed):** `sync_trigger`

## ChatGPT Web Least-Privilege Recommendation

Issue a dedicated non-admin API key scoped strictly to the required `project_id`(s) with role `READER` (read-only) or `AGENT` (may create handoffs, implementation reports, test reports, experiments, and DRAFT/PROPOSED specs; cannot approve/freeze/supersede decisions, run backups, or revoke keys).
