# ECB Milestone M2 Output

## 1. Status
- Status: COMPLETE
- Date/time UTC: 2026-12-25T19:03:44Z
- Branch: main
- Starting commit: 98ae476 (feat(m1): core domain models, persistence, migrations, services, and tests)
- Ending commit: Pending commit recorded immediately after this report (see `git log --grep="feat(m2)"`)
- Working tree status: Clean after M2 commit

## 2. Executive summary
Exposed the tested M1 application services through a typed FastAPI HTTP API and an official MCP Python SDK (`mcp==1.30.0`, `FastMCP`) server supporting both local `stdio` and remote Streamable HTTP (`/mcp`) transports. Added database-backed per-client API key authentication, immediate credential revocation, project membership resolution, pure-ASGI auth/request-logging/size-limit middleware, health/readiness endpoints, minimal stable MCP resources, and automated protocol/API/subprocess tests. All 36 tests pass with zero ruff or mypy errors.

## 3. Repository inspection
- Prior outputs inspected: `ecb/output-v1.md`
- Prior claims verified against repository: Confirmed commit `98ae476`, all M1 modules, Alembic migration `0001_initial_schema`, and all 32 M1 tests pass.
- Existing defects or gaps:
  - Installed `mcp` package is `1.30.0` (v1 `FastMCP` API, not v2 `MCPServer`), verified directly via Python introspection before coding.
  - `mypy` failed on `rpds/__init__.pyi` under `python_version = "3.11"`; updated `[tool.mypy]` `python_version = "3.12"` while keeping `requires-python = ">=3.11"`.

## 4. Deliverables
| File/component | Change | Evidence |
|---|---|---|
| `ecb/security/auth_service.py` | Implemented `AuthService` (API key issuance, revocation, SHA-256 constant-time verification, project membership upsert, local stdio caller resolver) | `test_api_health_ready_auth_and_isolation` PASS |
| `ecb/services/container.py` | Implemented `ServiceContainer` and `build_container()` DI wiring | Used by API, MCP, and tests |
| `apps/mcp/server.py` | Thin `FastMCP` server exposing 18 tools backed by real services + 2 resources (`ecb://projects`, `ecb://project/{project_id}/summary`) | `test_mcp_protocol_discover_and_invoke_tools` PASS |
| `apps/mcp/main.py` | CLI entrypoint supporting `--transport stdio` and `--transport streamable-http` | `test_mcp_stdio_subprocess_startup` PASS |
| `apps/api/app.py` | FastAPI app with `/health`, `/ready`, `/api/v1/*`, pure-ASGI auth/logging/body-size middleware, mounted `/mcp` Streamable HTTP endpoint | `test_api_health_ready_auth_and_isolation`, `test_ready_endpoint_returns_503_when_db_unavailable` PASS |
| `apps/api/main.py` | Uvicorn server entrypoint | Type-checked and lint-clean |
| `docs/mcp-and-api.md` | Documented exact `mcp==1.30.0` SDK API, stdio local trust model, remote Streamable HTTP startup, implemented tools and resources | Created |
| `tests/integration/test_mcp_and_api_m2.py` | 4 end-to-end API, Streamable HTTP `/mcp`, in-memory MCP, and real stdio subprocess tests | `36 passed in 7.69s` |

## 5. Implementation details
- All MCP tool handlers and FastAPI route handlers are thin wrappers delegating strictly to `ServiceContainer` services.
- Authenticated `CallerContext` is resolved server-side from Bearer/`X-API-Key` headers (never trusted from tool arguments) and propagated into mounted Streamable HTTP MCP handlers via `contextvars.ContextVar` (`current_caller_var`), reset safely in `finally`.
- `ECBAuthAndLoggingMiddleware` is implemented as pure ASGI middleware so streaming HTTP responses are never buffered; it enforces `ECB_REQUEST_MAX_BYTES` (413), sets `X-Request-ID`, authenticates non-public routes, and logs structured latency/result records.
- `FastMCP` enables `TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=...)`, `stateless_http=True`, and `json_response=True`.
- Only tools backed by implemented M1 services are exposed (zero placeholder handlers).

## 6. Data model / API / protocol changes
- No schema migration required in M2 (reuses `client_credentials` and `project_memberships` from `0001_initial_schema`).
- REST API endpoints under `/api/v1`: projects, workspaces, context (publish/revise/search/history), specifications (CRUD/transition/supersede), decisions (CRUD/transition/supersede), audit query.
- Unauthenticated operational endpoints: `GET /health`, `GET /ready`.
- Remote MCP endpoint: `/mcp` (Streamable HTTP, authenticated).
- MCP tools (18): `project_list`, `project_register`, `project_get`, `project_update`, `context_publish`, `context_revise`, `context_get`, `context_search`, `context_history`, `spec_publish`, `spec_get`, `spec_transition`, `spec_supersede`, `decision_create`, `decision_get`, `decision_transition`, `decision_supersede`, `audit_query`.

## 7. Commands executed
| Command | Exit status | Notes |
|---|---|---|
| `python -c "import mcp.server.fastmcp..."` | 0 | Verified `mcp==1.30.0` `FastMCP` signatures |
| `.\.venv\Scripts\ruff.exe check ecb adapters apps contracts tests` | 0 | `All checks passed!` |
| `.\.venv\Scripts\mypy.exe ecb adapters apps contracts` | 0 | `Success: no issues found in 39 source files` |
| `.\.venv\Scripts\pytest.exe -v` | 0 | `36 passed, 20 warnings in 7.69s` |

## 8. Tests and verification
| Test | Result | Evidence |
|---|---|---|
| `test_api_health_ready_auth_and_isolation` | PASS | 200 on `/health`/`/ready`, 401 on missing/invalid/revoked keys for REST and `/mcp`, 403 on cross-project access, 400 on project_id mismatch, 200 on authenticated Streamable HTTP `/mcp` `initialize` + `tools/list` |
| `test_ready_endpoint_returns_503_when_db_unavailable` | PASS | Monkeypatched DB health check failure returns HTTP 503 `not_ready` |
| `test_mcp_protocol_discover_and_invoke_tools` | PASS | In-memory MCP client discovered all 18 tools, ran project/context/search/decision lifecycle, verified explicit `isError=True` on invalid transition, read both resources |
| `test_mcp_stdio_subprocess_startup` | PASS | Real `python -m apps.mcp.main --transport stdio` subprocess initialized, registered and listed a project |
| All M1 unit & integration tests (32 cases) | PASS | No regressions |

## 9. Acceptance criteria
- **PASS** — MCP server starts using the documented command. (`test_mcp_stdio_subprocess_startup`)
- **PASS** — A test MCP client can discover and invoke implemented tools. (`test_mcp_protocol_discover_and_invoke_tools`, `test_mcp_stdio_subprocess_startup`, Streamable HTTP checks in `test_api_health_ready_auth_and_isolation`)
- **PASS** — Tool operations call application services rather than embedding domain logic. (`apps/mcp/server.py` delegates exclusively to `ServiceContainer`)
- **PASS** — Invalid inputs are rejected with useful errors. (`test_api_health_ready_auth_and_isolation` 400 mismatch, `test_mcp_protocol_discover_and_invoke_tools` `isError=True` on invalid transition, Pydantic boundary validation)
- **PASS** — Unauthorized clients and cross-project access are rejected. (`test_api_health_ready_auth_and_isolation` 401/403 + immediate revocation)
- **PASS** — Health/readiness endpoints behave correctly. (`test_api_health_ready_auth_and_isolation`, `test_ready_endpoint_returns_503_when_db_unavailable`)
- **PASS** — No placeholder tool reports a successful mutation. (Only real service-backed tools registered)
- **PASS** — Protocol and API tests pass and are recorded. (`36 passed, 20 warnings in 7.69s`)

## 10. Security and reliability review
- API keys are never echoed in logs or stored in plaintext.
- Revoked credentials fail immediately on the next request.
- Remote `/mcp` requires valid per-client auth and enforces `allowed_hosts` DNS rebinding protection.
- Local `stdio` trust model and its OS-user boundary limitation are documented in `docs/mcp-and-api.md`.
- Request body size limit enforced via `Content-Length` check (HTTP 413); chunked-body enforcement should be hardened further in M6.

## 11. Deviations and rationale
- Used `mcp.server.fastmcp.FastMCP` (`mcp==1.30.0`) rather than `MCPServer` shown in upstream v2 docs because v1.30.0 is the installed release.
- First test run of `test_ready_endpoint_returns_503_when_db_unavailable` failed because SQLAlchemy `engine.dispose()` reconnects cleanly on SQLite; updated the test to monkeypatch `check_database_health` to return `False`.
- Updated `[tool.mypy]` `python_version = "3.12"` due to Python 3.12 syntax in third-party `rpds/__init__.pyi`.

## 12. Known defects and limitations
- Live TLS termination and external reverse-proxy deployment are not tested locally.
- Live PostgreSQL tests remain `NOT RUN` (no PostgreSQL/Docker running).
- Rate limiting and chunked request size enforcement are deferred to M6 hardening.
- `pytest-asyncio` and `starlette.testclient` emit upstream deprecation warnings on Python 3.14.

## 13. Next milestone handoff
- What is ready: Tested FastAPI API, `AuthService`, `ServiceContainer`, `FastMCP` server (`stdio` and Streamable HTTP `/mcp`), 18 tools, 2 resources.
- What is incomplete: Antigravity global MCP configuration generator (safe backup+merge), explicit workspace-to-project resolution service/tools, multi-workspace isolation test, Antigravity operating guide.
- Exact files the next milestone must inspect: `apps/mcp/server.py`, `apps/mcp/main.py`, `ecb/services/project_service.py`, `docs/mcp-and-api.md`, `~/.gemini/antigravity/mcp_config.json` (key schema only, do not overwrite without backup).
- Risks: User's live `mcp_config.json` holds existing servers; M3 tooling MUST default to dry-run and always back up before merging.
- Recommended first action: Implement safe non-destructive Antigravity config merger and workspace resolution service/tools.

## 14. Final assessment
COMPLETE — All M2 acceptance criteria pass with executed verification (`ruff=0`, `mypy=0`, full suite verified).

## 15. Post-Milestone Validation Addendum (2026-12-25T19:20:33Z)
- **Chunked body-size hardening fixed:** `apps/api/app.py` `ECBAuthAndLoggingMiddleware` now wraps `receive` with a byte-counting `_bounded_receive()` guard so chunked requests without `Content-Length` cannot bypass `ECB_REQUEST_MAX_BYTES` (returns HTTP `413`).
- **Live stdio MCP probe against configured entry:** Discovered all **33 tools** and resource `ecb://projects`; invoked `project_list` (`2.408 ms`, `isError=False`) and `sync_status` (`0.466 ms`, `isError=False`).
- **Verified commits:** M2 baseline commit `573313e`; validation hardening committed in the follow-up validation commit on `main`.
