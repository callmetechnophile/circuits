# ECB M7 Live Acceptance Report (G1–G8)

**Execution Date:** 2026-12-26  
**Repository:** `https://github.com/callmetechnophile/circuits`  
**Branch:** `feature/ecb-chatgpt-tunnel` (prior implementation commits: `681a14b`, `bc05938`, `be140d6`)  
**Environment:** Windows NT 10.0.29728.0 (AMD64), Python 3.14.11, `mcp==1.30.0`, `surrealdb==2.0.0`, SurrealDB `2.7.0` (`rocksdb://`, loopback `127.0.0.1:8010`), `openai/tunnel-client` `v0.0.23` (`72a71696e39463b60e1b9a9eb87fe98d75c3aec1`)  
**Sole Authoritative Database:** Local persistent SurrealDB (`ecb-surreal-local`)

---

## 1. Final Acceptance Decision

> **Decision: `M7 CONDITIONALLY ACCEPTED`**
>
> All local implementation, `openai/tunnel-client` `v0.0.23` binary installation/integrity checks (G1), local security & isolation negative controls (G7), Antigravity STDIO regression & dual-transport parity (G8), and automated verification (`70/70` pytest, `ruff`, `mypy`) **PASS** with zero critical or high-severity security findings.
>
> Live OpenAI tunnel provisioning and ChatGPT Web end-to-end verification (G2–G6) are **`BLOCKED`** solely by missing external OpenAI Platform tunnel credentials (`CONTROL_PLANE_TUNNEL_ID` and `CONTROL_PLANE_API_KEY`). No tunnel ID, endpoint URL, credential, or live ChatGPT Web result was fabricated.

---

## 2. G1–G8 Acceptance Matrix

| Gate | Requirement | Status | Summary |
|---|---|---|---|
| G1 | Tunnel client installation | PASS | Official `openai/tunnel-client` `v0.0.23` Windows AMD64 downloaded to `D:\Packages\downloads\`, SHA-256 verified against `SHA256SUMS.txt` & GitHub API (`9a6916c0...c5e36`), installed at `D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe`, verified via `--version`, `doctor --explain`, and `scripts/ecb_tunnel.py check`. |
| G2 | Tunnel provisioning and endpoint reachability | BLOCKED | Local ECB API startup (`/health` `200`, `/ready` `200`, `/mcp` unauth `401`) and loopback bindings (`127.0.0.1:8000`, `127.0.0.1:8010`) PASS. Live OpenAI tunnel provisioning/connection is blocked: `CONTROL_PLANE_TUNNEL_ID` and `CONTROL_PLANE_API_KEY` are not configured. |
| G3 | ChatGPT Web MCP initialization | BLOCKED | Live ChatGPT Web initialization blocked on G2. **Local** `streamable_http_client` initialization & protocol negotiation verified (`G3-LOCAL`). |
| G4 | ChatGPT Web tool discovery | BLOCKED | Live ChatGPT Web discovery blocked on G2/G3. **Local** discovery verified 37 tools (`decision_list` present, `sync_trigger` absent), valid object schemas, and zero secret/path leakage (`G4-LOCAL`). |
| G5 | Persistent SurrealDB read operations | BLOCKED | Live ChatGPT Web reads blocked on G2–G4. **Local** reads (`project_get`, `context_search`, `context_history`, `decision_list`, `decision_get`, `conflict_list`) and API restart persistence verified (`G5-LOCAL`). |
| G6 | Authorized writes and audit verification | BLOCKED | Live ChatGPT Web writes blocked on G2–G4. **Local** `handoff_create`, explicit `decision_supersede`, frozen-original preservation, failed-write audit cleanliness, and full audit provenance (`actor_client_id`, `origin="http"`) verified (`G6-LOCAL`). |
| G7 | Security and project-isolation verification | PASS | Missing/invalid/revoked keys (`401`), cross-project isolation (`403`/`isError`), RBAC (`READER` denied write/backup/revoke `403`), retired sync routes (`404`), rate limit (`429`), oversized body (`413`), secret redaction, and loopback-only SurrealDB (`127.0.0.1:8010`) verified. |
| G8 | Antigravity STDIO regression and parity | PASS | Real `apps.mcp.main --transport stdio` subprocess initialized with no tunnel/API running, discovered 37 tools, read HTTP-created handoff (`g8-http-agent`), wrote decision (`origin="stdio"`), and passed full M2/M3/M6/M7 regressions. |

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

## 5. Known Limitations & Remaining Manual Actions

1. Provision a tunnel in OpenAI Platform (`https://platform.openai.com/settings/organization/tunnels`) — requires organization self-serve tunnel access.
2. Create a runtime API key (`https://platform.openai.com/settings/organization/api-keys`) with **Tunnels Read + Use** permissions.
3. Export `CONTROL_PLANE_TUNNEL_ID`, `CONTROL_PLANE_API_KEY`, `ECB_TUNNEL_CLIENT_BIN=D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe`, and a least-privilege non-admin ECB API key outside Git.
4. Start `python -m apps.api.main` and `scripts/ecb_tunnel.py run`.
5. Configure the connector in ChatGPT Web (`https://chatgpt.com/#settings/Connectors`) and execute live G3–G6 verification.
6. Optional: install `cosign` if Sigstore attestation verification is required by org policy.

---

## 6. Deliverables Created in This Acceptance Pass

- [`tests/integration/test_m7_live_acceptance_local.py`](../tests/integration/test_m7_live_acceptance_local.py) — local G3–G8 acceptance regression suite (strictly labeled local, never mocked as live)
- [`ecb/m7-live-acceptance-report.md`](m7-live-acceptance-report.md) — this report
- [`ecb/m7-live-acceptance-evidence.md`](m7-live-acceptance-evidence.md) — detailed test IDs, actuals, and sanitized logs
- [`ecb/m7-operations-runbook.md`](m7-operations-runbook.md) — installation, provisioning, secrets, startup, ChatGPT connector config, health checks, troubleshooting, rotation, shutdown, recovery
