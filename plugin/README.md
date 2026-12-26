# CIRCUIT Agent Plugin (`v0.1.0`)

Portable **Agent Plugins 1.0 / Perplexity Computer**-compatible plugin for **CIRCUIT** — *Connect web AI agents to local IDEs and engineering development environments.*

## Why `mcp.json` Is Omitted Here

CIRCUIT is a **self-hosted, local-first bridge** — it has no permanent public SaaS endpoint. To avoid committing a placeholder or ephemeral tunnel URL, `plugin/mcp.json` is intentionally omitted so this package imports cleanly as an **independently installable Agent Plugin + Skill**.

> Installing this skill alone does **not** grant access to your local computer, IDE, or SurrealDB.

## Connecting Your Live Remote MCP Endpoint

1. Run your local SurrealDB (`127.0.0.1:8010`), CIRCUIT API (`127.0.0.1:8000`), and minimal OAuth 2.1 `/mcp`-only gateway (`127.0.0.1:8050`) behind an outbound HTTPS tunnel (e.g., Cloudflare Tunnel).
2. Add your real `https://<your-domain>/mcp` URL as a custom remote MCP connector (**Streamable HTTP** + **OAuth 2.1 PKCE `S256`**) — see [`integrations/perplexity/README.md`](../integrations/perplexity/README.md).
3. Verify connectivity by calling `project_list`.

Never commit API keys or embed secrets in plugin archives.
