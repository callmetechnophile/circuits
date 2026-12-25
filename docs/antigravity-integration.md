# Global Antigravity Integration Guide

## Verified Antigravity MCP Configuration Schema

Per Antigravity's built-in customization docs (`agy-customizations/docs/mcp_servers.md`):
- **Global config location:** `~/.gemini/config/mcp_config.json` (applies to all sessions).
- Top-level JSON object with key `mcpServers`.
- Local `stdio` entries use `command`, `args`, and optional `env` (`cwd` is not part of the documented stdio schema, so `build_stdio_entry()` sets `PYTHONPATH` inside `env` to ensure imports work from any working directory).
- Remote Streamable HTTP entries use `url` (legacy `serverUrl` is also accepted) and optional `headers`.

## Safe Setup Tool (Non-Destructive Merge)

The configuration tool defaults to **dry-run preview** and never modifies an existing file unless `--apply` is explicitly supplied. When `--apply` is used on an existing file, it creates a timestamped `.bak.<UTC>` backup and merges only the ECB entry, preserving all other configured servers.

### Preview Local `stdio` Configuration

```powershell
.\.venv\Scripts\python.exe scripts/configure_antigravity_mcp.py `
  --transport stdio `
  --database-url "sqlite:///D:/mcp-connector/.ecb/ecb_local.db" `
  --python "D:\mcp-connector\.venv\Scripts\python.exe"
```

### Apply Safely (Creates Backup First)

```powershell
.\.venv\Scripts\python.exe scripts/configure_antigravity_mcp.py `
  --transport stdio `
  --database-url "sqlite:///D:/mcp-connector/.ecb/ecb_local.db" `
  --python "D:\mcp-connector\.venv\Scripts\python.exe" `
  --apply
```

### Remote Streamable HTTP Entry (Authenticated)

```powershell
.\.venv\Scripts\python.exe scripts/configure_antigravity_mcp.py `
  --transport http `
  --server-url "https://ecb.example.internal/mcp"
```

Replace `CHANGE_ME_ECB_CLIENT_API_KEY` locally inside `mcp_config.json`; never commit real credentials.

## Operating Guide for Antigravity Agents

1. **Discover project:** Call `workspace_resolve(local_path=..., repo_identity=...)` or `project_list()`. Never scan unrelated directories.
2. **Retrieve context & specs:** Call `context_search(project_id=..., query=...)` and `spec_get(...)` / `decision_get(...)`.
3. **Publish updates:** Use `context_publish(...)` / `context_revise(...)` for evolving notes; never attempt to edit `FROZEN` decisions or specs in place—use `decision_supersede(...)` / `spec_supersede(...)`.
4. **Handoffs & reports:** (Added in M6 services) Always link implementation reports to commit SHAs and actual executed test outputs.
5. **Audit check:** Use `audit_query(project_id=...)` to verify mutations were recorded with actor and provenance.

## Failure Behavior

| Failure Condition | Observed Behavior |
|---|---|
| Unregistered workspace path/repo | `workspace_resolve` returns explicit `NOT_FOUND` tool error (no guessing or scanning). |
| Cross-project workspace access | Returns `FORBIDDEN` error; context from other projects is never leaked. |
| Duplicate workspace path bound to another project | Rejected with `CONFLICT`. |
| Missing/invalid/revoked API key (remote HTTP) | Returns HTTP `401` JSON error before reaching MCP handlers. |
| Corrupt `mcp_config.json` | Config merger raises `ConfigMergeError` and leaves file untouched. |
| Existing `ecb` entry in `mcp_config.json` | Refuses to overwrite unless `--replace-existing` is passed. |
| Database unavailable | `/ready` returns HTTP `503` `not_ready`; MCP tool calls fail with explicit errors rather than silent success. |

## Verification Status

- Automated MCP client simulation for two isolated projects/workspaces, config backup+merge, restart persistence, and failure modes: **VERIFIED** (`tests/integration/test_antigravity_m3.py`).
- Live Antigravity desktop UI reload and interactive tool invocation pane: **NOT VERIFIED** (this build did not modify the user's live `~/.gemini/antigravity/mcp_config.json` or reload the desktop UI).
