---
name: circuit
description: Connect web agents to local IDEs and persistent engineering context via CIRCUIT (MCP Streamable HTTP with OAuth 2.1 PKCE or local STDIO). Use when reading/updating project specifications, frozen decisions, handoffs, implementation reports, test runs, or setting up CIRCUIT connectivity.
---

# CIRCUIT — Web Agent ↔ Local IDE Bridge Skill

CIRCUIT connects cloud-based AI agents to local IDEs and a persistent local SurrealDB engineering context store via the Model Context Protocol (MCP).

## Safety & Connection Rules

1. **Always check connectivity first** by calling `project_list`. Never claim local IDE access works solely because this plugin is installed.
2. **Never expose local databases or IDE ports directly.** SurrealDB stays on `127.0.0.1:8010`. Remote agents must use HTTPS Streamable HTTP (`/mcp`) through an authenticated outbound tunnel (such as `apps/api/oauth_gateway.py` + Cloudflare Tunnel, or OpenAI Secure MCP Tunnel).
3. **Never embed or print API keys, tokens, or secrets.** Authenticate via OAuth 2.1 PKCE (`S256`) or vault-stored scoped Bearer keys.
4. **Respect frozen decisions and specs.** Records in `FROZEN` state are immutable — never attempt in-place edits; use explicit `decision_supersede` / `spec_supersede` when authorized.
5. **Project isolation.** Always pass the explicit `project_id` returned by `project_list` when calling project-scoped tools.

## Core Workflow

1. **Discover scope:** Call `project_list` (or `project_get`).
2. **Load context:** Call `context_search`, `context_history`, `decision_list`, and `conflict_list`.
3. **Coordinate across agents/IDEs:** Use `handoff_create` / `handoff_get` / `handoff_status` to pass structured work between web agents (ChatGPT Web, Claude Web, Perplexity Computer) and local IDEs (Antigravity, Claude Code, Cursor, VS Code).
4. **Record evidence:** Use `implementation_report`, `test_report`, and `experiment_publish` with real commit SHAs and executed command outputs — never fabricate results.
5. **Verify provenance:** Use `audit_query` to inspect actor, origin, operation, and revision lineage.
