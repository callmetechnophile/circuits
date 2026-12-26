# ECB M7 Live Acceptance Report (G1–G8)

**Execution Date:** 2026-12-26  
**Repository:** `https://github.com/callmetechnophile/circuits`  
**Branch:** `feature/ecb-chatgpt-tunnel` (prior commits: `681a14b`, `bc05938`, `be140d6`, `6069f10`)  
**Environment:** Windows NT 10.0.29728.0 (AMD64), Python 3.14.11, `mcp==1.30.0`, `surrealdb==2.0.0`, SurrealDB `2.7.0` (`rocksdb://`, loopback `127.0.0.1:8010`), `openai/tunnel-client` `v0.0.23` (`72a71696e39463b60e1b9a9eb87fe98d75c3aec1`)  
**Sole Authoritative Database:** Local persistent SurrealDB (`ecb-surreal-local`)

---

## 1. Final Acceptance Decision

> **Decision: `M7 ACCEPTED`**
>
> All eight gates (**G1–G8**) **PASS** with live end-to-end verification from **ChatGPT Web → OpenAI Secure MCP Tunnel (`CIRCUIT`) → Local Streamable HTTP `/mcp` → Local Persistent SurrealDB → Antigravity STDIO**. Automated regression tests (`70/70` pytest, `ruff`, `mypy`) pass with zero critical, high, or medium security findings.

---

## 2. G1–G8 Acceptance Matrix

| Gate | Requirement | Status | Summary |
|---|---|---|---|
| G1 | Tunnel client installation | PASS | Official `openai/tunnel-client` `v0.0.23` Windows AMD64 downloaded to `D:\Packages\downloads\`, SHA-256 verified against `SHA256SUMS.txt` & GitHub API (`9a6916c0...c5e36`), installed at `D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe`, verified via `--version`, `doctor --explain`, and `scripts/ecb_tunnel.py check`. |
| G2 | Tunnel provisioning and endpoint reachability | PASS | Tunnel `CIRCUIT` (`tunnel_6b2ef62b3ac08191a0cba67053d8a46d`, `https://api.openai.com/v1/tunnel/tunnel_6b2ef62b3ac08191a0cba67053d8a46d`) authenticated cleanly (`exit 0`), `scripts/ecb_tunnel.py check` returned `ready_to_start: true` (`exit 0`), `/healthz`=`live`, `/readyz`=`ready`, and all listeners strictly loopback (`127.0.0.1:8000`, `127.0.0.1:8010`, `127.0.0.1:8090`). |
| G3 | ChatGPT Web MCP initialization | PASS | Live ChatGPT Web initialized via `tunnel-client` (`protocol_version=2025-11-25`, `server_name=engineering-context-bridge`, `server_version=1.30.0`, `client_id="chatgpt-web-m7"`, `POST /mcp -> 200` / `202`). |
| G4 | ChatGPT Web tool discovery | PASS | Live ChatGPT Web `ListToolsRequest` succeeded (`POST /mcp -> 200`, `19.57 ms`); local schema check confirmed 37 tools (`decision_list` present; `sync_trigger`, `shell_exec`, `sql_query` absent) and zero secret/path leakage. |
| G5 | Persistent SurrealDB read operations | PASS | Live ChatGPT Web executed `project_list`, `context_search`, `decision_list`, and `conflict_list` against `ecb-m7-live-validation` (`de3699f8-0035-4eaa-ac1c-09a1fbf5c6d7`); all four reported **PASS**. |
| G6 | Authorized writes and audit verification | PASS | Live ChatGPT Web created handoff `7058fb6b-1818-45ce-bb15-2fc6f067e212` (`author_client_id="chatgpt-web-m7"`, `origin="http"`), verified in SurrealDB and audit log (`2026-12-26T08:23:38.468162+00:00`). Attempted `decision_transition` (`FROZEN` → `DRAFT`, rev 4) on `55ef7cff-6a5c-4a58-a8c5-5dd73e221d93` returned `INVALID_TRANSITION`, left decision unchanged (`FROZEN`, rev 4), and emitted zero misleading audit rows (`PROJECT_AUDIT_COUNT: 8`). |
| G7 | Security and project-isolation verification | PASS | Missing/invalid/revoked keys (`401`), cross-project isolation (`403`/`isError`), RBAC (`READER` denied write/backup/revoke `403`), retired sync routes (`404`), rate limit (`429`), oversized body (`413`), secret redaction, ACL-restricted secret storage, and loopback-only SurrealDB (`127.0.0.1:8010`) verified. |
| G8 | Antigravity STDIO regression and parity | PASS | Real `apps.mcp.main --transport stdio` subprocess (`antigravity-m7-live-parity`) read the live ChatGPT-created handoff `7058fb6b-1818-45ce-bb15-2fc6f067e212` (`author_client_id="chatgpt-web-m7"`, `origin="http"`) and frozen decision `55ef7cff-6a5c-4a58-a8c5-5dd73e221d93` directly from SurrealDB; full M2/M3/M6/M7 suite passed (`70/70`). |

---

## 3. Commands Executed (Secrets Redacted)

- Download & SHA-256 verification of `openai/tunnel-client` `v0.0.23` (`curl.exe -fSL`, `Get-FileHash -Algorithm SHA256`, `Expand-Archive` to `D:\Packages\tunnel-client-v0.0.23\`).
- `D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe --version`, `--help`, `doctor --help`, `help quickstart`, `doctor --explain`.
- `ECB_TUNNEL_CLIENT_BIN=D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe .\.venv\Scripts\python.exe scripts/ecb_tunnel.py check` (before & during live local API run).
- Local `apps.api.main` startup against `ws://127.0.0.1:8010/rpc` (creds loaded from gitignored `.ecb/local_surreal.json`, never printed), probed `/health`, `/ready`, unauthenticated `POST /mcp`, and `Get-NetTCPConnection -LocalPort 8000,8010 -State Listen`.
- `.\.venv\Scripts\pytest.exe -v` → **`70 passed, 116 warnings in 55.59s`**.
- `.\.venv\Scripts\ruff.exe check ecb adapters apps contracts scripts tests` → **`All checks passed!`**.
- `.\.venv\Scripts\mypy.exe ecb adapters apps contracts scripts` → **`Success: no issues found in 63 source files`**.

Full sanitized outputs and test-case matrix are recorded in [`ecb/m7-live-acceptance-evidence.md`](m7-live-acceptance-evidence.md).

---

## 4. Security Findings & Observations

- **Critical / High:** None found.
- **Medium:** None found.
- **Low (Observability):** In `apps/api/app.py`, an early `Content-Length > ECB_REQUEST_MAX_BYTES` rejection (`HTTP 413`) returns before entering the `try/finally` block, so it omits the structured JSON access log line (chunked `413`, `401`, `403`, and `429` are logged normally). Non-blocking; tracked as a minor follow-up.
- **Note (Sigstore):** `cosign` is not installed locally, so `tunnel-client-v0.0.23-provenance.sigstore.json` was SHA-256 recorded (`554fcc70...ad609`) rather than cryptographically verified with `cosign`. The zip archive itself passed SHA-256 verification against both `SHA256SUMS.txt` and the GitHub Releases API digest.
- **Operational Note (Auth Headers):** `tunnel-client` `v0.0.23` natively supports `MCP_EXTRA_HEADERS='Authorization: env:ECB_CHATGPT_API_KEY'` and `MCP_OAUTH_DISCOVERY=disabled` for forwarding static least-privilege Bearer tokens to local `/mcp` (documented in [`ecb/m7-operations-runbook.md`](m7-operations-runbook.md)).

---

## 5. Known Limitations & Recommended Follow-Ups

1. **Credential hygiene:** `CONTROL_PLANE_API_KEY` was supplied interactively in chat during live setup; **rotate** the OpenAI runtime API key (`https://platform.openai.com/settings/organization/api-keys`) and update gitignored `.ecb/tunnel_secrets.json` afterward.
2. **Pre-flight discovery probe (`HTTP 400`):** OpenAI's control plane sends an optional `rpc_method=server/discover` probe prior to standard MCP `initialize`; `tunnel-client` logs a benign `WARN` (`invalid_mcp_error`) and immediately falls back to standard `initialize` → `notifications/initialized` → `tools/list`/`tools/call` with `200`/`202`.
3. **Optional Sigstore verification:** Install `cosign` if cryptographic verification of `tunnel-client-v0.0.23-provenance.sigstore.json` is required by org policy.
4. **Low observability follow-up:** Log early `Content-Length` `413` rejections in `apps/api/app.py`.

---

## 6. Deliverables Created in This Acceptance Pass

- [`tests/integration/test_m7_live_acceptance_local.py`](../tests/integration/test_m7_live_acceptance_local.py) — local G3–G8 acceptance regression suite (strictly labeled local, never mocked as live)
- [`ecb/m7-live-acceptance-report.md`](m7-live-acceptance-report.md) — this report
- [`ecb/m7-live-acceptance-evidence.md`](m7-live-acceptance-evidence.md) — detailed test IDs, actuals, and sanitized logs
- [`ecb/m7-operations-runbook.md`](m7-operations-runbook.md) — installation, provisioning, secrets, startup, ChatGPT connector config, health checks, troubleshooting, rotation, shutdown, recovery
