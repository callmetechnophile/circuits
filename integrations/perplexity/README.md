# CIRCUIT Integration — Perplexity Computer & Perplexity Web

Perplexity Computer does **not** support local STDIO MCP servers as custom remote connectors. Connect Perplexity to CIRCUIT using the **remote HTTPS Streamable HTTP** gateway (`apps/api/oauth_gateway.py` behind an outbound HTTPS tunnel such as Cloudflare Tunnel).

## Option 1: Upload Release Plugin ZIP
Download `circuit-perplexity-plugin-v0.1.0.zip` (and verify `SHA256SUMS.txt`) from GitHub Releases and upload it in Perplexity's plugin interface. The package ships the official 256×256 transparent CIRCUIT logo at `assets/icon.png` (Agent Plugins discovery path) and `assets/circuit-logo.png`.

## Option 2: Repository Plugin Discovery
Point Perplexity Computer connected-device discovery at this repository's `.agents/plugins/marketplace.json`.

## Option 3: Custom Remote MCP Connector (UI or CLI — Displays **`CIRCUIT`** Name + Custom Logo!)
> **Important Perplexity UI quirk:** Uploaded skill-only plugin ZIPs currently render Perplexity's default plug icon and lowercase `circuit` slug (`plugin.json` requires lowercase kebab-case and has no `icon` field). To display **`CIRCUIT`** with the official logo, create a **custom remote MCP connector** with `--icon` (or upload `plugin/assets/circuit-logo.png` in the web form and enable **"Add as plugin"**):

```bash
perplexity computer connectors create "CIRCUIT" \
  --url https://<YOUR_PUBLIC_HTTPS_DOMAIN>/mcp \
  --transport streamable-http \
  --auth oauth \
  --description "Connect web AI agents to local IDEs and engineering development environments." \
  --icon plugin/assets/circuit-logo.png
perplexity computer connectors connect "CIRCUIT"
```
Complete OAuth 2.1 PKCE consent using a **scoped non-admin** CIRCUIT API key (`python scripts/circuit_key.py perplexity-web`). Never paste API keys into URLs or Git.
