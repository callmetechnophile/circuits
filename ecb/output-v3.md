# ECB Milestone M3 Output

## 1. Status
- Status: COMPLETE
- Date/time UTC: 2026-12-25T19:05:00Z
- Branch: main
- Starting commit: 573313e (feat(m2): FastAPI API, AuthService, and official FastMCP stdio/Streamable HTTP server)
- Ending commit: Pending commit recorded immediately after this report (see `git log --grep="feat(m3)"`)
- Working tree status: Clean after M3 commit

## 2. Executive summary
Added global Antigravity MCP configuration tooling (`merge_mcp_config` and CLI script with dry-run default, timestamped backups, and non-destructive merge), explicit workspace-to-project registration and resolution (`WorkspaceService` with normalized paths and canonical SSH/HTTPS Git remote identity—no unrestricted filesystem scanning), MCP tools (`workspace_register`, `workspace_list`, `workspace_resolve`), REST route (`POST /api/v1/workspaces/resolve`), operating documentation, and multi-workspace isolation/restart tests. All 41 tests pass. Live Antigravity desktop UI reload/interaction is explicitly marked `NOT VERIFIED`.

## 3. Repository inspection
- Prior outputs inspected: `ecb/output-v1.md`, `ecb/output-v2.md`
- Prior claims verified against repository: Confirmed commits `98ae476` and `573313e`, all 36 prior tests pass, and Antigravity's local `~/.gemini/antigravity/mcp_config.json` uses top-level `mcpServers` with `command`/`args` (stdio) and `serverUrl`/`headers` (HTTP).
- Existing defects or gaps: None blocking M3.

## 4. Deliverables
| File/component | Change | Evidence |
|---|---|---|
| `ecb/integration/antigravity_config.py` | Safe non-destructive `mcp_config.json` merger (dry-run default, timestamped backup, preserves existing servers, rejects corrupt JSON and duplicates) | `test_antigravity_config_merge_is_non_destructive` PASS |
| `scripts/configure_antigravity_mcp.py` | CLI wrapper for previewing or safely applying stdio/HTTP ECB config entries | Dry-run exited `0` |
| `ecb/services/workspace_service.py` | Explicit workspace binding + canonical path & SSH/HTTPS repo identity normalization and resolution | `test_repo_identity_normalization`, `test_two_workspaces_isolated_read_write_and_restart` PASS |
| `ecb/services/container.py`, `apps/mcp/server.py`, `apps/api/app.py` | Wired `WorkspaceService`, exposed 3 workspace MCP tools (21 total) and `POST /api/v1/workspaces/resolve` | Integration tests PASS |
| `docs/antigravity-integration.md` | Accurate config guide, agent operating guide, failure table, and explicit `NOT VERIFIED` UI label | Created |
| `tests/integration/test_antigravity_m3.py` | 5 new integration tests covering config merge, dual-workspace isolation, restart, credential failure, duplicate conflicts | `41 passed in 6.95s` |

## 5. Implementation details
- Verified local Antigravity config keys without reading or echoing secrets. Did NOT modify the user's live `~/.gemini/antigravity/mcp_config.json`.
- `merge_mcp_config()` writes atomically via temp file + `Path.replace()` only when `apply=True`, after copying any existing file to `<name>.bak.<UTC>`.
- `WorkspaceService` normalizes Windows paths (resolved, forward slashes, lowercased) and canonicalizes SSH (`git@host:org/repo.git`) and HTTPS (`https://host/org/repo.git`) remote URLs identically to `host/org/repo`.
- Cross-project workspace resolution raises `AuthorizationError`; duplicate path across different projects raises `ConflictError`.

## 6. Data model / API / protocol changes
- No database migration required (reuses `workspaces` table from `0001_initial_schema`).
- Added MCP tools: `workspace_register`, `workspace_list`, `workspace_resolve` (total: 21 tools).
- Added REST endpoint: `POST /api/v1/workspaces/resolve`.

## 7. Commands executed
| Command | Exit status | Notes |
|---|---|---|
| `python -c "import json, pathlib..."` (key names only) | 0 | Verified `~/.gemini/antigravity/mcp_config.json` schema (`mcpServers`: `args`, `command`, `headers`, `serverUrl`, `url`) |
| `.\.venv\Scripts\ruff.exe check ecb adapters apps contracts scripts tests` | 0 | `All checks passed!` |
| `.\.venv\Scripts\mypy.exe ecb adapters apps contracts scripts` | 0 | `Success: no issues found in 43 source files` |
| `.\.venv\Scripts\pytest.exe -v` | 0 | `41 passed, 29 warnings in 6.95s` |
| `.\.venv\Scripts\python.exe scripts/configure_antigravity_mcp.py --transport stdio ...` | 0 | Dry-run preview succeeded |

## 8. Tests and verification
| Test | Result | Evidence |
|---|---|---|
| `test_repo_identity_normalization` | PASS | SSH and HTTPS remotes normalize identically |
| `test_antigravity_config_merge_is_non_destructive` | PASS | Dry-run leaves file untouched; apply creates backup and preserves existing servers; duplicates & corrupt JSON rejected |
| `test_two_workspaces_isolated_read_write_and_restart` | PASS | Two independent projects/workspaces resolved by path & repo identity; zero cross-project leakage; survives restart |
| `test_credential_failure_behavior_for_stdio_key` | PASS | Invalid API key raises `AuthenticationError` |
| `test_workspace_duplicate_project_conflict` | PASS | Cross-project path collision raises `ConflictError` |
| Live Antigravity desktop UI reload & interactive pane | NOT VERIFIED | Intentionally not modifying live user `mcp_config.json` automatically |

## 9. Acceptance criteria
- **PASS** — Global MCP configuration instructions are accurate and tested where possible. (Verified schema against installed config; CLI dry-run and temp-file merge tests PASS)
- **PASS** — Existing user configuration is not destructively overwritten by setup tooling. (`test_antigravity_config_merge_is_non_destructive`)
- **PASS** — Two projects can be registered and resolved independently. (`test_two_workspaces_isolated_read_write_and_restart`)
- **PASS** — Project context is scoped correctly. (`test_two_workspaces_isolated_read_write_and_restart`)
- **PASS** — A test client can complete a read/write workflow for each project. (`test_two_workspaces_isolated_read_write_and_restart`)
- **PASS** — Failure behavior is documented. (`docs/antigravity-integration.md`)
- **PASS** — Any unverified Antigravity UI behavior is explicitly labelled NOT VERIFIED. (Labelled in `docs/antigravity-integration.md` and Section 8 above)

## 10. Security and reliability review
- No unrestricted filesystem scanning exists; project resolution uses explicit DB bindings only.
- Existing `mcp_config.json` is never touched in dry-run mode and is backed up atomically before writes when `--apply` is specified.
- Secrets are never emitted by the config generator (HTTP template uses placeholder `Bearer CHANGE_ME_ECB_CLIENT_API_KEY`).

## 11. Deviations and rationale
- Did not mutate the live user `~/.gemini/antigravity/mcp_config.json` during automated build; tested against disposable temporary files and left an exact one-command opt-in CLI invocation in `docs/antigravity-integration.md`.

## 12. Known defects and limitations
- Live Antigravity desktop UI MCP reload/invocation is `NOT VERIFIED`.
- Live PostgreSQL tests remain `NOT RUN`.

## 13. Next milestone handoff
- What is ready: M1 persistence/outbox, M2 FastAPI + FastMCP server (21 tools), M3 safe Antigravity config tooling & multi-workspace resolution.
- What is incomplete: M4 transactional inbox ingestion, idempotency, bounded retry/backoff/dead-letter sync worker, conflict preservation/resolution engine, and dual-DB fault-injection tests.
- Exact files the next milestone must inspect: `ecb/services/_common.py`, `adapters/persistence/orm.py` (`SyncEventORM`, `SyncInboxORM`, `ConflictORM`), `adapters/persistence/repositories.py`, `contracts/schemas.py`.
- Risks: Never apply last-write-wins to specifications or decisions; frozen decision updates must always preserve a conflict record rather than mutating content.
- Recommended first action: Implement `ecb/synchronization/engine.py`, `ecb/services/sync_service.py`, sync REST/MCP endpoints, and dual-DB fault-injection test suite.

## 14. Final assessment
COMPLETE — All M3 acceptance criteria pass with verified evidence (`ruff=0`, `mypy=0`, full suite verified).

## 15. Post-Milestone Validation Addendum (2026-12-25T19:20:33Z)
- **Global Antigravity MCP config applied & verified:**
  - Target file: `C:\Users\worka\.gemini\antigravity\mcp_config.json`
  - Backup created: `C:\Users\worka\.gemini\antigravity\mcp_config.json.bak.20261225T191952Z`
  - Unrelated servers verified bit-for-bit identical against backup: `['context7', 'gsd', 'surrealdb']`
  - Active servers: `['context7', 'ecb', 'gsd', 'surrealdb']`
- **Security defect found & fixed:** `scripts/configure_antigravity_mcp.py` previously printed raw `merged_config` (including existing third-party `headers`) to stdout. Fixed to pass output through `redact_value()` and verified via automated temp-config CLI test (`REDACT_CLI_OK`). **Advisory:** Consider rotating the `surrealdb` bearer token since the pre-fix run printed it to local task output.
- **Exact-config stdio probe:** Spawned the exact `command`, `args`, and `env` from `mcpServers.ecb`; discovered **33 tools** and invoked `project_list` and `sync_status` cleanly (`exit=0`).
- **Desktop UI reload:** `NOT VERIFIED` from this shell (requires reloading MCP servers or restarting the Antigravity desktop app).
- **Verified commits:** M3 baseline commit `e55a8f4`; validation fix committed in the follow-up validation commit on `main`.
