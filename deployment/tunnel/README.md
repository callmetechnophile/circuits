# CIRCUIT — OpenAI Secure MCP Tunnel Setup (`openai/tunnel-client`)

CIRCUIT exposes a loopback-only Streamable HTTP MCP endpoint at `http://127.0.0.1:8000/mcp` (configurable via `ECB_MCP_PATH`). OpenAI's official **`tunnel-client`** forwards queued requests from ChatGPT Web over **outbound HTTPS:443 only** — no inbound firewall ports and no public database exposure.

## Prerequisites (External to Repo)

1. OpenAI Platform account/organization with **Secure MCP Tunnels** enabled (`Settings -> Organization -> Tunnels`).
2. Provision a tunnel in the OpenAI Platform dashboard (or `tunnel-client admin tunnels create`) to obtain:
   - `CONTROL_PLANE_TUNNEL_ID` (e.g., `tunnel_...`)
   - `CONTROL_PLANE_API_KEY` (API key scoped with `Tunnels Read/Use` permissions)
3. Install the official Windows `amd64` release of `openai/tunnel-client` from `https://github.com/openai/tunnel-client/releases` (never download the raw source zip) and add `tunnel-client.exe` to `PATH` (or set `ECB_TUNNEL_CLIENT_BIN`).
4. Issue a **least-privilege, non-admin** ECB API key for ChatGPT Web (scoped strictly to authorized `project_id`s with `READER` or `AGENT` role — never grant admin/`backup_*` access unless explicitly required).

## Quickstart

1. Start local persistent SurrealDB (`ecb-surreal-local` on `127.0.0.1:8010`).
2. Start the local ECB Streamable HTTP server:
   ```powershell
   $env:ECB_AUTH_ENABLED = "true"
   $env:ECB_API_HOST = "127.0.0.1"
   $env:ECB_API_PORT = "8000"
   $env:ECB_MCP_PATH = "/mcp"
   .\.venv\Scripts\python.exe -m apps.api.main
   ```
3. Check prerequisites and readiness (never prints secret values):
   ```powershell
   .\.venv\Scripts\python.exe scripts/ecb_tunnel.py check
   ```
4. Export tunnel credentials outside Git and start outbound-only forwarding with bounded reconnect:
   ```powershell
   $env:CONTROL_PLANE_API_KEY = "<secret>"
   $env:CONTROL_PLANE_TUNNEL_ID = "tunnel_<id>"
   .\.venv\Scripts\python.exe scripts/ecb_tunnel.py run
   ```
   (Underlying official command: `tunnel-client run --control-plane.tunnel-id <ID> --mcp.server-url http://127.0.0.1:8000/mcp`.)
5. Diagnose issues via the official built-in check:
   ```powershell
   .\.venv\Scripts\python.exe scripts/ecb_tunnel.py doctor
   ```
6. Connect ChatGPT Web by selecting connection type **Tunnel** and choosing your `tunnel_id`, passing the least-privilege ECB Bearer key as client auth.

## Reference

- Official repo: `https://github.com/openai/tunnel-client`
- Official guide: `https://developers.openai.com/api/docs/guides/secure-mcp-tunnels`
