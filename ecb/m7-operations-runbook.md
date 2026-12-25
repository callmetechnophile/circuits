# ECB M7 Operations Runbook — OpenAI Secure MCP Tunnel

**Scope:** Local-first ECB (`feature/ecb-chatgpt-tunnel`) backed solely by persistent local SurrealDB (`127.0.0.1:8010`), exposing:
- **Antigravity:** Local MCP over STDIO (`apps.mcp.main --transport stdio`).
- **ChatGPT Web:** Loopback Streamable HTTP (`http://127.0.0.1:8000/mcp`) forwarded over outbound-only HTTPS:443 via official **`openai/tunnel-client`**.

Never commit credentials, `.env` files, API keys, backup keys, or tunnel IDs into Git.

---

## 1. Install Official `openai/tunnel-client` (Windows AMD64)

Download the official release archive and checksums to `D:\Packages\downloads\` (never download the raw source zip):

```powershell
$dlDir = 'D:\Packages\downloads'
$binDir = 'D:\Packages\tunnel-client-v0.0.23'
New-Item -ItemType Directory -Force -Path $dlDir, $binDir | Out-Null

curl.exe -fSL --retry 3 -o "$dlDir\tunnel-client-v0.0.23-windows-amd64.zip" `
  'https://github.com/openai/tunnel-client/releases/download/v0.0.23/tunnel-client-v0.0.23-windows-amd64.zip'
curl.exe -fSL --retry 3 -o "$dlDir\tunnel-client-v0.0.23-SHA256SUMS.txt" `
  'https://github.com/openai/tunnel-client/releases/download/v0.0.23/SHA256SUMS.txt'
curl.exe -fSL --retry 3 -o "$dlDir\tunnel-client-v0.0.23-provenance.sigstore.json" `
  'https://github.com/openai/tunnel-client/releases/download/v0.0.23/tunnel-client-v0.0.23-provenance.sigstore.json'

# Verify SHA-256 against SHA256SUMS.txt
$expected = ((Get-Content "$dlDir\tunnel-client-v0.0.23-SHA256SUMS.txt" |
  Where-Object { $_ -match 'tunnel-client-v0\.0\.23-windows-amd64\.zip' }) -split '\s+')[0].ToLower()
$actual = (Get-FileHash "$dlDir\tunnel-client-v0.0.23-windows-amd64.zip" -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $expected) { throw "SHA-256 mismatch: expected=$expected actual=$actual" }

Expand-Archive "$dlDir\tunnel-client-v0.0.23-windows-amd64.zip" -DestinationPath $binDir -Force
& "$binDir\tunnel-client.exe" --version
```

Optional: if `cosign` is installed, verify `tunnel-client-v0.0.23-provenance.sigstore.json` against the archive before executing.

Set `ECB_TUNNEL_CLIENT_BIN` (or add `D:\Packages\tunnel-client-v0.0.23` to `PATH`):

```powershell
$env:ECB_TUNNEL_CLIENT_BIN = 'D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe'
```

---

## 2. Provision OpenAI Secure MCP Tunnel

1. Open **OpenAI Platform → Tunnels management**:
   `https://platform.openai.com/settings/organization/tunnels`
2. Create a tunnel (requires organization self-serve tunnel access) and copy the issued `CONTROL_PLANE_TUNNEL_ID` (`tunnel_<32 chars>` or `tunnel_<ns>_<32 chars>`).
3. Create a **runtime** API key with **Tunnels Read + Use** permissions:
   `https://platform.openai.com/settings/organization/api-keys`
   *(Use an admin key from `https://platform.openai.com/settings/organization/admin-keys` only if you need `tunnel-client admin tunnels create/list/update/delete`.)*
4. Issue a **least-privilege, non-admin** ECB API key for ChatGPT Web scoped strictly to the target `project_id`(s) with role `READER` (read-only) or `AGENT` (may create handoffs, reports, test runs, experiments, and DRAFT/PROPOSED specs; cannot freeze/supersede decisions, run backups, or revoke credentials).

---

## 3. Secret Configuration (Outside Git)

Provide secrets strictly via runtime environment variables or files outside the repository:

```powershell
# Load local SurrealDB credentials from gitignored file (never print password)
$creds = Get-Content '.ecb/local_surreal.json' -Raw | ConvertFrom-Json
$env:ECB_SURREALDB_URL = 'ws://127.0.0.1:8010/rpc'
$env:ECB_SURREALDB_NAMESPACE = 'ecb'
$env:ECB_SURREALDB_DATABASE = 'ecb'
$env:ECB_SURREALDB_USERNAME = $creds.username
$env:ECB_SURREALDB_PASSWORD = $creds.password

# OpenAI Tunnel credentials (keep out of Git and logs)
$env:CONTROL_PLANE_TUNNEL_ID = '<tunnel_id_from_platform>'
$env:CONTROL_PLANE_API_KEY = '<runtime_api_key_from_platform>'
$env:ECB_TUNNEL_CLIENT_BIN = 'D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe'

# Optional: pass least-privilege ECB Bearer key to local /mcp when not using OAuth/DCR
$env:ECB_CHATGPT_API_KEY = '<ecb_key_for_chatgpt>'
$env:MCP_OAUTH_DISCOVERY = 'disabled'
$env:MCP_EXTRA_HEADERS = 'Authorization: env:ECB_CHATGPT_API_KEY'
```

*(Reference syntax verified directly from `tunnel-client.exe run --help`: `MCP_EXTRA_HEADERS` accepts `env:VAR` or `file:/path`; `MCP_OAUTH_DISCOVERY` accepts `auto` or `disabled`.)*

---

## 4. Startup Procedure

1. Ensure persistent local SurrealDB (`ecb-surreal-local`) is running on `127.0.0.1:8010` only.
2. Start the local ECB Streamable HTTP API on loopback:
   ```powershell
   $env:ECB_AUTH_ENABLED = 'true'
   $env:ECB_API_HOST = '127.0.0.1'
   $env:ECB_API_PORT = '8000'
   $env:ECB_MCP_PATH = '/mcp'
   $env:ECB_MCP_STATELESS_HTTP = 'true'
   .\.venv\Scripts\python.exe -m apps.api.main
   ```
3. Verify prerequisites and local readiness (never prints secret values):
   ```powershell
   .\.venv\Scripts\python.exe scripts/ecb_tunnel.py check
   ```
   Expected exit code: `0` (`"ready_to_start": true`).
4. Run the official diagnostic check:
   ```powershell
   & $env:ECB_TUNNEL_CLIENT_BIN doctor --explain
   ```
5. Start outbound-only tunnel forwarding (with bounded exponential backoff reconnect):
   ```powershell
   .\.venv\Scripts\python.exe scripts/ecb_tunnel.py run
   ```
   Underlying official command:
   ```text
   tunnel-client.exe run --control-plane.tunnel-id <CONTROL_PLANE_TUNNEL_ID> --mcp.server-url http://127.0.0.1:8000/mcp
   ```
   Keep both the ECB API and `tunnel-client` running while ChatGPT Web discovers tools and invokes MCP calls.

---

## 5. ChatGPT Web Connector Setup

1. Open **ChatGPT Connector Settings**: `https://chatgpt.com/#settings/Connectors`
2. Add a custom MCP connector using connection type **Tunnel** and select your provisioned `CONTROL_PLANE_TUNNEL_ID`.
3. Complete any required connector auth configuration (if not injecting `Authorization` via `MCP_EXTRA_HEADERS`, pass the least-privilege ECB Bearer key as client auth).
4. Verify tool discovery returns **37 ECB tools** (including `decision_list`, excluding retired `sync_trigger`).

---

## 6. Health Checks & Network Exposure Verification

```powershell
# Local API health & readiness
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/ready

# Verify loopback-only bindings (never 0.0.0.0 on host)
Get-NetTCPConnection -LocalPort 8000,8010 -State Listen |
  Select-Object LocalAddress, LocalPort, State, OwningProcess

# Verify unauthenticated /mcp returns HTTP 401
try {
  Invoke-WebRequest http://127.0.0.1:8000/mcp -Method Post -ContentType 'application/json' -Body '{}' -UseBasicParsing
} catch {
  [int]$_.Exception.Response.StatusCode  # Must be 401
}
```

Official `tunnel-client` daemon operator endpoints (on configured `--health.listen-addr`): `/healthz`, `/readyz`, `/metrics` (and `/ui` only when started with `--admin-ui.enabled`).

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ecb_tunnel.py check` exits `2` with missing binary | `tunnel-client.exe` not on `PATH` or `ECB_TUNNEL_CLIENT_BIN` unset | Set `$env:ECB_TUNNEL_CLIENT_BIN = 'D:\Packages\tunnel-client-v0.0.23\tunnel-client.exe'` |
| `doctor` fails on `tunnel_id` | `CONTROL_PLANE_TUNNEL_ID` missing or malformed | Provision tunnel at `platform.openai.com/settings/organization/tunnels` and export exact ID |
| `/ready` returns `503` | Local SurrealDB (`127.0.0.1:8010`) stopped/unreachable | Restart `ecb-surreal-local` container and re-check `/ready` |
| ChatGPT Web returns `401` | Missing/invalid/revoked ECB API key | Re-check `MCP_EXTRA_HEADERS` or connector auth; issue a fresh non-admin key |
| HTTP `403` on tool or route | Least-privilege RBAC / project scope | Verify client membership role (`READER` vs `AGENT` vs `MAINTAINER`) and `project_id` |
| HTTP `429` | Per-client sliding window rate limit exceeded | Wait for retry window or adjust `ECB_RATE_LIMIT_PER_MINUTE` |
| HTTP `413` | Request body exceeds `ECB_REQUEST_MAX_BYTES` | Reduce payload size (default limit: `1 MiB`) |
| Antigravity STDIO check | Should remain unaffected by tunnel state | Local STDIO connects directly to local DB with no tunnel or API required |

---

## 8. Credential Rotation

### Rotate ECB ChatGPT Web API Key
1. Revoke the compromised/old key via admin API or service:
   `POST http://127.0.0.1:8000/api/v1/admin/credentials/<client_id>/revoke` (requires admin Bearer key).
   Revocation is immediate (`401` on next request).
2. Issue a new key for a new client ID (or re-issue after policy approval) and grant minimal project memberships (`READER` or `AGENT`).
3. Update `ECB_CHATGPT_API_KEY` (or connector auth) and restart `tunnel-client`.

### Rotate OpenAI Tunnel Runtime Key
1. Create a new runtime API key in `https://platform.openai.com/settings/organization/api-keys` with **Tunnels Read + Use**.
2. Update `CONTROL_PLANE_API_KEY` in the runtime environment.
3. Restart `scripts/ecb_tunnel.py run`.
4. Revoke the old key in OpenAI Platform once `tunnel-client` reports healthy polling.

---

## 9. Shutdown & Recovery

### Clean Shutdown
1. Stop `scripts/ecb_tunnel.py run` (`Ctrl+C`). This immediately closes outbound polling; **Antigravity local STDIO continues working unaffected**.
2. Stop `python -m apps.api.main` (`Ctrl+C`).
3. Leave `ecb-surreal-local` running (or stop cleanly with `podman stop ecb-surreal-local` when shutting down the workstation).

### Secure Disaster Recovery
- All authoritative data resides on the persistent RocksDB volume `ecb-surreal-local-vol`.
- Encrypted AES-256-GCM backups live in Google Drive folder `ECB-Backups` (encryption key stored strictly outside Git and backups at `C:\Users\worka\.ecb\backup.key`).
- To recover, follow `docs/backup-and-recovery.md`: download → verify manifest & SHA-256 → decrypt locally → import into an **isolated temporary namespace** → verify counts, frozen decisions, and audit history → perform explicit operator-approved cutover only after validation passes.
