---
name: circuit
description: Connect web AI agents to local IDEs and engineering development environments through CIRCUIT. Use to discover CIRCUIT capabilities, establish authenticated MCP connections, coordinate handoffs/specs/decisions across web agents and local IDEs, verify bridge status, and troubleshoot connectivity.
---

# CIRCUIT — Connect Web Agents to Local IDEs

**CIRCUIT** connects cloud-based AI agents (ChatGPT Web, Claude Web, Perplexity Computer, and other MCP-compatible agents) to locally hosted development environments and a persistent local **SurrealDB** engineering context store via the **Model Context Protocol (MCP)**.

> **Important:** Installing this skill alone does **not** grant access to a user's local computer, filesystem, IDE, or database. Local access works **only** after the user runs their local CIRCUIT bridge and establishes an authenticated remote MCP connection (outbound HTTPS tunnel + OAuth 2.1 PKCE or OpenAI Secure MCP Tunnel).

## 1. Discover Available CIRCUIT Capabilities

Once an authenticated CIRCUIT MCP connector is active, inspect available tools (37 tools across 9 domains):
- **Projects & Workspaces:** `project_list`, `project_get`, `project_register`, `project_update`, `workspace_list`, `workspace_register`, `workspace_resolve`
- **Context & Search:** `context_search`, `context_get`, `context_history`, `context_publish`, `context_revise`
- **Specifications & Decisions:** `spec_publish`, `spec_get`, `spec_transition`, `spec_supersede`, `decision_create`, `decision_get`, `decision_list`, `decision_transition`, `decision_supersede`
- **Cross-Agent Coordination & Evidence:** `handoff_create`, `handoff_get`, `handoff_status`, `implementation_report`, `test_report`, `experiment_publish`, `git_commit_lookup`, `architecture_review`
- **Audit & Diagnostics:** `audit_query`, `sync_status`, `conflict_list`, `conflict_resolve`
- **Admin-Only Encrypted Backups:** `backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention`

## 2. Establish a Connection

This repository does **not** ship a hardcoded shared public endpoint in `plugin/` (so no ephemeral tunnel or placeholder URL is falsely presented as operational).

To connect a remote web agent to your own local IDE:
1. Run local persistent SurrealDB on `127.0.0.1:8010` (never expose it publicly).
2. Run the CIRCUIT API & Streamable HTTP MCP server (`python -m apps.api.main`, loopback `127.0.0.1:8000/mcp`).
3. Expose **strictly** `/mcp` + OAuth 2.1 metadata via `apps/api/oauth_gateway.py` (`127.0.0.1:8050`) behind an outbound HTTPS tunnel (e.g., named Cloudflare Tunnel) — or use OpenAI Secure MCP Tunnel for ChatGPT Web.
4. Register that real `https://<your-domain>/mcp` URL in your agent's custom MCP connector settings using **Streamable HTTP** and **OAuth 2.1 (PKCE S256)**.
5. For local IDEs (Antigravity, Claude Code, Cursor, VS Code), run `install/install.ps1` (Windows) or `install/install.sh` (macOS/Linux) to configure local **STDIO**.

## 3. Interact With Local IDEs Through the Bridge

1. **Always start with `project_list`** to discover authorized project IDs.
2. **Load authoritative state:** `context_search`, `decision_list`, and `conflict_list`.
3. **Pass work across web agents and IDEs:** use `handoff_create`, `handoff_get`, and `handoff_status` (for example, ChatGPT Web or Perplexity → Antigravity).
4. **Record executed evidence:** use `implementation_report` and `test_report` with real commit SHAs and test outputs — never fabricate results.

## 4. Verify Connection Status

- Call `project_list` to confirm authenticated connectivity and project scoping.
- Call `audit_query` to confirm actor, origin (`http` vs `stdio`), and operation provenance.
- On the local workstation, run `python install/install.py check` to confirm `127.0.0.1:8010` (SurrealDB) and `127.0.0.1:8000` (CIRCUIT API) are reachable.

## 5. Security & Permission Requirements

- Never expose SurrealDB (`127.0.0.1:8010`) or internal REST routes (`/api/v1/*`, `/docs`, `/connections`) publicly.
- Issue **least-privilege, non-admin** API keys (`READER` or `AGENT`) scoped to specific project IDs.
- Never paste credentials into URLs, prompts, plugin manifests, or Git commits.
- `FROZEN` decisions and specifications are immutable — never modify in place; use explicit `decision_supersede` / `spec_supersede`.
- Revoke compromised credentials immediately via `/api/v1/admin/credentials/<client_id>/revoke`.

## 6. Troubleshooting

- **`401 Unauthorized`:** Missing, expired, or revoked Bearer/OAuth token — re-authorize with a valid scoped CIRCUIT API key.
- **`403 Forbidden` / MCP error:** Insufficient role (`READER` cannot mutate; non-admin cannot run backups) or missing project membership.
- **`INVALID_TRANSITION`:** Attempted to mutate or revert a `FROZEN` decision — create a new revision via `decision_supersede`.
- **Remote connector unreachable:** Confirm your HTTPS tunnel and `apps/api/oauth_gateway.py` are running and `POST /mcp` returns `401` with `WWW-Authenticate: Bearer resource_metadata=...`.
- **More docs:** `https://github.com/callmetechnophile/circuit`
