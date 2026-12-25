# ECB MCP Server and HTTP API

## SDK Verification

This repository targets the official MCP Python SDK (`mcp==1.30.0`, v1.x `FastMCP` API):
- Server class: `mcp.server.fastmcp.FastMCP`
- Transports: `stdio` (local) and `streamable_http_app()` mounted at `/mcp` (remote)
- Lifespan integration: host FastAPI app enters `async with mcp_server.session_manager.run():`

## Local `stdio` Startup

```powershell
$env:ECB_DATABASE_URL = "sqlite:///./.ecb/ecb_local.db"
$env:ECB_LOCAL_CLIENT_ID = "antigravity-local"
.\.venv\Scripts\python.exe -m apps.mcp.main --transport stdio
```

### Local Trust Model

- Over `stdio`, the MCP process inherits the local OS user's trust boundary.
- When `ECB_CLIENT_API_KEY` is unset (or left as a `CHANGE_ME` placeholder), the server resolves `ECB_LOCAL_CLIENT_ID` via `resolve_local_caller()`.
- Setting `ECB_LOCAL_ADMIN=false` restricts local stdio access to explicitly granted `project_memberships`.
- Setting `ECB_CLIENT_API_KEY` enforces database-backed API key verification even on `stdio`.
- Limitation: any local process running as the same OS user can invoke the stdio binary and access its configured database.

## Remote `Streamable HTTP` & FastAPI Startup

```powershell
$env:ECB_NODE_MODE = "cloud"
$env:ECB_AUTH_ENABLED = "true"
$env:ECB_DATABASE_URL = "sqlite:///./.ecb/ecb_cloud.db"  # or PostgreSQL DSN
$env:ECB_API_HOST = "127.0.0.1"
$env:ECB_API_PORT = "8000"
.\.venv\Scripts\python.exe -m apps.api.main
```

- Health check: `GET /health` (unauthenticated)
- Readiness check: `GET /ready` (unauthenticated; returns `503` when DB check fails)
- REST API base: `/api/v1/*` (requires `Authorization: Bearer <key>` or `X-API-Key: <key>`)
- Remote MCP endpoint: `POST/GET /mcp` (requires valid, non-revoked per-client API key)
- For production multi-client deployments, always terminate TLS at a reverse proxy or ingress and set `ECB_ALLOWED_HOSTS` to the exact external hostname.

## Implemented MCP Tools (M2)

Only tools backed by implemented and tested services are registered:
- Projects: `project_list`, `project_register`, `project_get`, `project_update`
- Context: `context_publish`, `context_revise`, `context_get`, `context_search`, `context_history`
- Specifications: `spec_publish`, `spec_get`, `spec_transition`, `spec_supersede`
- Decisions: `decision_create`, `decision_get`, `decision_transition`, `decision_supersede`
- Audit: `audit_query`

## Implemented MCP Resources (M2)

- `ecb://projects` — accessible project catalog JSON
- `ecb://project/{project_id}/summary` — project summary with spec/decision/context counts
