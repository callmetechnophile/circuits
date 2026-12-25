# ECB M7 Engineering Report — ChatGPT Web Secure MCP Tunnel Integration

**Branch:** `feature/ecb-chatgpt-tunnel` (branched from `feature/ecb-local-surrealdb` at `196d866`)  
**Preserved branches (untouched):** `main`, `feature/ecb-rust-v0.1`, `feature/ecb-surrealdb-v0.1`, `feature/ecb-local-surrealdb`  
**Installed SDKs:** `mcp==1.30.0`, `surrealdb==2.0.0`, `fastapi==0.168.5`, `uvicorn==0.58.0`  
**Sole authoritative DB:** Local persistent SurrealDB (`surrealdb-2.7.0`, `rocksdb://`, `127.0.0.1:8010`)

---

## 1. Dual-Transport Architecture

```text
Antigravity ──► Local STDIO MCP ──────────────────────────────► ECB ServiceContainer / Policy ──► Local SurrealDB (127.0.0.1:8010)
ChatGPT Web ──► OpenAI Secure MCP Tunnel (outbound HTTPS:443) ─► Local Streamable HTTP /mcp ───► (same ServiceContainer / Policy)
```

Both transports invoke the exact same `ServiceContainer`, deterministic policy engine, audit logger, and local persistent SurrealDB instance. No second business-logic layer exists.

---

## 2. Files Changed

- **Created:**
  - `ecb/m7-chatgpt-tunnel-spec.md`
  - `ecb/m7-chatgpt-tunnel-report.md`
  - `deployment/tunnel/README.md`
  - `scripts/ecb_tunnel.py`
  - `tests/integration/test_chatgpt_tunnel_m7.py`
- **Modified:**
  - `ecb/config.py`: added `mcp_path`, `mcp_stateless_http`, `tunnel_client_bin`, `tunnel_id`, `tunnel_profile`, and `normalized_mcp_path`.
  - `.env.example`: added placeholders for `ECB_MCP_PATH`, `ECB_MCP_STATELESS_HTTP`, `ECB_TUNNEL_CLIENT_BIN`, `ECB_TUNNEL_ID`, `ECB_TUNNEL_PROFILE`, and commented `CONTROL_PLANE_API_KEY`/`CONTROL_PLANE_TUNNEL_ID`.
  - `apps/mcp/server.py`: wired configurable `streamable_http_path` & `stateless_http`, added `decision_list`, refined instructions and ChatGPT-facing docstrings on `decision_get`, `implementation_report`, and `test_report` (preserving existing names for Antigravity compatibility).
  - `tests/integration/test_surrealdb_live.py`: updated tool-count assertion (`36` → `37`, asserting `decision_list` present and `sync_trigger` absent).
  - `docs/mcp-and-api.md`, `docs/architecture.md`, `README.md`.

---

## 3. MCP Tool Inventory (37 Tools, 2 Resources)

- **Projects (4):** `project_list`, `project_register`, `project_get`, `project_update`
- **Workspaces (3):** `workspace_register`, `workspace_list`, `workspace_resolve`
- **Context (5):** `context_publish`, `context_revise`, `context_get`, `context_search`, `context_history`
- **Specifications (4):** `spec_publish`, `spec_get`, `spec_transition`, `spec_supersede`
- **Decisions (5):** `decision_create`, `decision_get`, `decision_list` *(new)*, `decision_transition`, `decision_supersede`
- **Audit (1):** `audit_query`
- **Historical Provenance & Conflicts (3):** `sync_status` *(local provenance only; cloud sync retired)*, `conflict_list`, `conflict_resolve`
- **Encrypted Backups (4, admin-only):** `backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention`
- **Coordination & Intelligence (8):** `handoff_create`, `handoff_get`, `handoff_status`, `implementation_report`, `test_report`, `experiment_publish`, `git_commit_lookup`, `architecture_review`
- **Retired (not exposed):** `sync_trigger`

---

## 4. OpenAI Secure MCP Tunnel Inspection & Blocker

Verified against official references (`https://github.com/openai/tunnel-client` and `https://developers.openai.com/api/docs/guides/secure-mcp-tunnels`):

- Official client uses outbound-only HTTPS:443 polling with `CONTROL_PLANE_API_KEY`, `CONTROL_PLANE_TUNNEL_ID`, and:
  `tunnel-client run --control-plane.tunnel-id <ID> --mcp.server-url http://127.0.0.1:8000/mcp`
- Executed `.\.venv\Scripts\python.exe scripts/ecb_tunnel.py check` (exit code `2`):
  1. Official OpenAI `tunnel-client` binary is **not installed** on `PATH`.
  2. `CONTROL_PLANE_TUNNEL_ID` (or `ECB_TUNNEL_ID`) is **not set**.
  3. `CONTROL_PLANE_API_KEY` is **not set**.
  4. Local ECB API (`http://127.0.0.1:8000/ready`) was not running as a permanent background daemon at check time.
- **Result:** Local Streamable HTTP MCP transport and tunnel lifecycle helper (`scripts/ecb_tunnel.py`) are fully implemented and tested locally. **Live OpenAI tunnel connection & ChatGPT Web end-to-end test are `NOT RUN`** due to missing `tunnel-client` binary and OpenAI organization tunnel credentials.

---

## 5. Verification Results

- **`ruff check ecb adapters apps contracts scripts tests`:** `All checks passed!`
- **`mypy ecb adapters apps contracts scripts`:** `Success: no issues found in 63 source files`
- **`pytest -v` (full suite):** **`67 passed, 0 failed, 0 skipped` in `48.77s`**
  - `tests/integration/test_chatgpt_tunnel_m7.py` (**2/2 passed**): real loopback `uvicorn` + official `mcp.client.streamable_http` client verified:
    - Unauthenticated HTTP `401` rejection
    - Initialization & discovery of all **37 tools** (`decision_list` present, `sync_trigger` absent)
    - Project isolation (`chatgpt-reader` sees only `m7-alpha`, cross-project `project_get` rejected)
    - Unauthorized mutation rejection (`READER` denied `handoff_create` and `backup_create`)
    - Authorized mutation (`AGENT` created `handoff`, `implementation_report`, `test_report`; denied `backup_create`)
    - Frozen decision modification rejection (`decision_transition` back to `DRAFT` returned error)
    - Local HTTP server restart persistence
    - Dual-transport shared state (local STDIO MCP retrieved the exact `chatgpt-agent` handoff created over Streamable HTTP)
    - Audit trail recorded `actor_client_id="chatgpt-agent"` and `origin="http"`
    - `scripts/ecb_tunnel.py` prerequisite reporting verified without leaking secrets
  - `tests/integration/test_mcp_and_api_m2.py` (**4/4 passed**) including real STDIO subprocess startup against local SurrealDB
  - `tests/integration/test_antigravity_m3.py` (**5/5 passed**), `test_local_surrealdb_backup_recovery.py` (**1/1 passed**), `test_surrealdb_live.py` (**5/5 passed**), `test_policy_and_e2e_m6.py` (**4/4 passed**), plus all unit/exchange/persistence tests.

---

## 6. Acceptance Criteria

| Criterion | Status | Evidence |
|---|---|---|
| Local SurrealDB remains the sole database | PASS | Zero PG/SQLite/SQLAlchemy deps; all 67 tests run on local SurrealDB |
| Existing Antigravity STDIO integration works | PASS | `test_mcp_stdio_subprocess_startup` + `test_antigravity_m3.py` (5/5) + global config untouched |
| Streamable HTTP MCP endpoint works locally | PASS | `test_streamable_http_mcp_auth_isolation_policies_and_shared_stdio` over loopback `uvicorn` |
| Same domain services shared across transports | PASS | Both transports share `ServiceContainer`; STDIO read exact HTTP-created handoff |
| MCP tool discovery works | PASS | 37 tools discovered over both STDIO and Streamable HTTP (`decision_list` added, `sync_trigger` absent) |
| Project and context retrieval work | PASS | Verified `project_list`, `project_get`, `decision_list`, `context_search`, `handoff_get` |
| Authorized mutations work | PASS | `chatgpt-agent` created `handoff`, `implementation_report`, `test_report` |
| Unauthorized mutations rejected | PASS | `READER` denied `handoff_create`/`backup_create`; `AGENT` denied `backup_create`; unauth `401` |
| Audit policies remain enforced | PASS | Audit rows record `actor_client_id="chatgpt-agent"` and `origin="http"` |
| OpenAI Secure MCP Tunnel configuration implemented | PASS | `scripts/ecb_tunnel.py`, `deployment/tunnel/README.md`, `ecb/config.py`, `.env.example` |
| No inbound firewall exposure required | PASS | Loopback-only `127.0.0.1:8000` + outbound HTTPS:443 `tunnel-client` |
| No public database endpoint exists | PASS | SurrealDB bound strictly to `127.0.0.1:8010` |
| No cloud database dependency introduced | PASS | Zero cloud DB config or runtime imports |
| Regression tests pass | PASS | `67/67` passed, `ruff` 0 errors, `mypy` 0 errors |
| Documentation is complete | PASS | `m7-chatgpt-tunnel-spec.md`, `m7-chatgpt-tunnel-report.md`, `deployment/tunnel/README.md`, `docs/mcp-and-api.md`, `docs/architecture.md`, `README.md` |
| Live OpenAI tunnel startup & reconnection | NOT RUN | Blocked: `tunnel-client` binary not installed; `CONTROL_PLANE_API_KEY` & `CONTROL_PLANE_TUNNEL_ID` not configured |
| Actual ChatGPT Web end-to-end connection | NOT RUN | Blocked: requires OpenAI Secure MCP Tunnel org eligibility + provisioned tunnel ID & API key |

---

## 7. Security Review & Next Steps

- **Verified controls:** Loopback-only API/DB binding, DNS rebinding protection, SHA-256 hashed Bearer keys (`hmac.compare_digest`), non-admin least-privilege scopes, frozen-decision immutability, chunked + header body-size limits (`413`), rate limiting (`429`), secret redaction, zero shell execution, and zero DB credential exposure.
- **Unresolved external blockers for live ChatGPT Web test:**
  1. Download official Windows `amd64` `tunnel-client` binary from `https://github.com/openai/tunnel-client/releases` onto `PATH`.
  2. Provision a tunnel in OpenAI Platform (`Settings -> Organization -> Tunnels`) and set `CONTROL_PLANE_TUNNEL_ID` and `CONTROL_PLANE_API_KEY` outside Git.
  3. Start `python -m apps.api.main`, run `scripts/ecb_tunnel.py run`, connect ChatGPT Web to the Tunnel ID using a non-admin ECB API key.
