# CIRCUIT Agent Plugin (`v0.1.0`)

Portable **Agent Plugins 1.0 / Perplexity Computer**-compatible plugin for **CIRCUIT** — *A tool that connects web agents to local IDEs.*

## Important Architecture Note

Perplexity Computer and remote web agents **do not support local STDIO MCP servers** as custom remote connectors.

- This plugin contains **zero credentials** and declares only the **remote Streamable HTTP over HTTPS** interface (`mcp.json`).
- Your local **SurrealDB** (`127.0.0.1:8010`) and local **IDE** remain private on loopback.
- Connect the remote agent via an authenticated outbound-established HTTPS tunnel (for example, `apps/api/oauth_gateway.py` behind a Cloudflare Tunnel, or OpenAI Secure MCP Tunnel for ChatGPT Web).

## Setup

1. Start your local CIRCUIT bridge (`127.0.0.1:8000`) and minimal OAuth 2.1 `/mcp`-only gateway (`127.0.0.1:8050`) behind an outbound HTTPS tunnel.
2. Verify `/api/v1/*`, `/docs`, and `/connections` return `404` publicly and `POST /mcp` returns `401` with `WWW-Authenticate: Bearer resource_metadata=...`.
3. Install this plugin ZIP (or point repository discovery at `.agents/plugins/marketplace.json`).
4. Set `CIRCUIT_REMOTE_MCP_URL` to your real HTTPS `.../mcp` endpoint and complete OAuth 2.1 PKCE consent using a **scoped non-admin** CIRCUIT API key.
5. Verify connection by calling `project_list`.

Never commit API keys or embed secrets in plugin archives.
