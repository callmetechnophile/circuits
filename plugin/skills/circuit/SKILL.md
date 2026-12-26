---
name: circuit
description: Connect web AI agents to local IDEs and engineering development environments through CIRCUIT.
---

# CIRCUIT — Connect Web Agents to Local IDEs

## A. Product Introduction

**CIRCUIT** (*A tool that connects web agents to local IDEs.*) is a connectivity and orchestration layer that enables cloud-based AI agents — such as Perplexity Computer, ChatGPT Web, and Claude Web — to securely interact with locally hosted development environments, engineering tools, and a persistent engineering context store via the **Model Context Protocol (MCP)**.

Instead of isolating context inside individual chat sessions, CIRCUIT bridges web agents and local IDEs (Antigravity, Claude Code, Cursor, VS Code) over shared, audited, project-scoped records backed by local persistent **SurrealDB**.

## B. Architecture

```text
Web AI Agents (Perplexity / ChatGPT / Claude)
        │  HTTPS Streamable HTTP (/mcp) + OAuth 2.1 PKCE (or OpenAI Secure MCP Tunnel)
        ▼
Remote Relay / OAuth 2.1 /mcp-Only Facade (apps/api/oauth_gateway.py, 127.0.0.1:8050)
        │  Loopback HTTP forwarding (internal API/docs/UI return 404 publicly)
        ▼
CIRCUIT Local Bridge & FastAPI Server (apps/api/app.py, 127.0.0.1:8000)
        │  Shared 37-tool MCP Server (apps/mcp/server.py — Streamable HTTP & STDIO)
        ▼
Local Persistent SurrealDB 2.7.0 (rocksdb://, loopback-only 127.0.0.1:8010)
        ▲
Local IDEs (Antigravity / Claude Code / Cursor / VS Code via local STDIO MCP)
```

- **Web AI Agents:** Cloud reasoning interfaces connecting over remote HTTPS MCP.
- **MCP Protocol:** Standard JSON-RPC 2.0 transport (`2025-03-26` / `2025-11-25`).
- **Local MCP Server:** `apps/mcp/server.py` (`FastMCP`, 37 tools, shared across transports).
- **CIRCUIT Local Bridge:** `apps/api/app.py` enforcing Bearer auth, RBAC, rate limits (`429`), body limits (`413`), and audit logging.
- **Secure Remote Connectivity:** Outbound-established HTTPS tunnel + `apps/api/oauth_gateway.py` (PKCE `S256`, RFC 7591 DCR, RFC 9728 / RFC 8414 metadata), or OpenAI Secure MCP Tunnel for ChatGPT Web.
- **IDE Integration:** Local STDIO MCP configured via `install/install.ps1` or `install/install.sh`.
- **Engineering Context Storage:** Local persistent SurrealDB (`rocksdb://`, loopback `127.0.0.1:8010`) with AES-256-GCM encrypted backup support.

## C. Supported Workflows (When Bridge Is Connected)

1. **Discover local environments & projects:** `project_list`, `project_get`, `workspace_list`, `workspace_resolve`
2. **Inspect project context:** `context_get`, `context_history`, `context_publish`, `context_revise`
3. **Retrieve engineering decisions & specs:** `decision_list`, `decision_get`, `spec_get`, `spec_publish`
4. **Search project documentation & context:** `context_search` (BM25 full-text search)
5. **Create & track engineering handoffs:** `handoff_create`, `handoff_get`, `handoff_status`
6. **Record authorized development evidence:** `implementation_report`, `test_report`, `experiment_publish`, `git_commit_lookup`, `architecture_review`
7. **Verify connection health & provenance:** `audit_query`, `sync_status`, `conflict_list`, `conflict_resolve`

*(Admin-only backup tools — `backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention` — require explicit admin credentials and are denied to non-admin agent tokens.)*

## D. Connection Workflow

### 1. Start the local CIRCUIT bridge (on the developer's workstation)
1. Start local persistent **SurrealDB** on `127.0.0.1:8010` (never expose publicly).
2. Start the CIRCUIT API & Streamable HTTP MCP server:
   `python -m apps.api.main` (listens on `127.0.0.1:8000`).
3. Start the minimal OAuth 2.1 `/mcp`-only gateway:
   `python -m apps.api.oauth_gateway --host 127.0.0.1 --port 8050 --upstream http://127.0.0.1:8000 --public-base-url https://<your-domain>`
4. Publish `127.0.0.1:8050` via an outbound HTTPS tunnel (e.g., named Cloudflare Tunnel).

### 2. Connect Perplexity Computer
1. Open **Plugins → Add custom → Add MCP connector → Remote**.
2. Set **MCP Server URL** to `https://<your-domain>/mcp`, **Transport** to `Streamable HTTP`, and **Authentication** to `OAuth`.
3. Authorize with a **scoped non-admin** CIRCUIT API key on the PKCE `S256` consent page.
4. For local IDEs (Antigravity, Claude Code, Cursor, VS Code), run `install/install.ps1` (Windows) or `install/install.sh` (macOS/Linux).

### 3. Verify Connectivity
- Call `project_list` to confirm authenticated connectivity and project isolation.
- Call `audit_query` to confirm actor identity and origin (`http` vs `stdio`).
- Locally, run `python install/install.py check` to confirm `127.0.0.1:8010` and `127.0.0.1:8000` are reachable.

### 4. Troubleshooting
- **`401 Unauthorized`:** Missing, expired, or revoked Bearer/OAuth token. Re-authorize with an active scoped CIRCUIT API key.
- **`403 Forbidden` / MCP tool error:** Insufficient role (`READER` cannot mutate) or missing project membership.
- **`INVALID_TRANSITION`:** Attempted to modify or revert a `FROZEN` decision — use explicit `decision_supersede`.
- **Unreachable endpoint:** Verify your HTTPS tunnel, `oauth_gateway` (`127.0.0.1:8050`), and `apps.api.main` (`127.0.0.1:8000`) are running and `POST /mcp` returns `401` with `WWW-Authenticate: Bearer resource_metadata=...`.

## E. Security

- **Authenticated communication only:** All `/mcp` requests require valid OAuth 2.1 tokens or SHA-256-hashed Bearer API keys checked in constant time.
- **Database isolation:** Never expose SurrealDB publicly; preserve loopback binding at `127.0.0.1:8010`.
- **Minimal public surface:** Public HTTPS gateway exposes only `/health`, `/.well-known/*`, `/oauth/*`, and `/mcp` (`/api/v1/*`, `/docs`, `/connections` return `404`).
- **Least-privilege permissions:** Issue non-admin `READER` or `AGENT` keys scoped strictly to target `project_id`s.
- **Explicit approval & immutability:** Sensitive operations (superseding frozen decisions, credential revocation, backups) require explicit authorization. `FROZEN` decisions are immutable.
- **No secrets in plugins or Git:** Never place API keys, tokens, or `.env` files inside plugin archives, manifests, or chat prompts.

## Functional Limitations (Read Carefully)

Installing this plugin/skill **does NOT** by itself grant access to a developer's machine. This skill cannot:

- Execute shell commands on a developer's machine.
- Read local IDE files without an active, authenticated CIRCUIT bridge connection.
- Access a local MCP server (`localhost` / `127.0.0.1`) directly from Perplexity's cloud.
- Modify GitHub repositories without an authorized GitHub integration.
- Query SurrealDB without a valid, running bridge connection and scoped credentials.

When no live bridge is connected, state clearly that remote MCP connectivity is not yet configured and guide the user through Section D above.

Repository: `https://github.com/callmetechnophile/circuit`
